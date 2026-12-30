"""Plan, generate and review keyframes for one private TakeLab bundle."""

import argparse
import hashlib
import io
import json
from pathlib import Path
import re
import tempfile
import time
from urllib.error import HTTPError

from PIL import Image
import requests

from foliocase.artwork import artwork_providers
from foliocase.artwork.comfyui import ComfyUI, ExecutionError, MAX_IMAGE_BYTES
from foliocase.artwork.visual_direction import compact_text
from foliocase.trials import takelab_storyboard as storyboard
from foliocase.trials.takelab import FPS, WIDTH, HEIGHT, bundle_plan, fingerprint, read_json, sha256, write_json


VERSION = 1
MAX_SHOT_FRAMES = round(FPS * 4.5)
MAX_ATTEMPTS = 4
IDENTITY_MINIMUM = 0.72
NEGATIVE = "visible text, typography, subtitles, logos, watermarks, duplicate faces, broken anatomy"
CHARACTER_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
REFERENCE_ENGINE = artwork_providers.CLOUDFLARE_FLUX_MODEL
MAX_PROVIDER_REFERENCES = 4
# Cloudflare answers 400 when it refuses a request, most often its filter flagging the generated picture of a tense
# scene. The retries are shorter, ask for non-graphic staging and use the next seeds, with the same portraits.
SAFE_RETRIES = 2
SAFE_PROMPT_LIMIT = 900
SAFE_DIRECTION = ("All-ages, non-graphic staging: no blood, injury, weapons or violence on screen. "
                  "Keep the moment calm and restrained.")
# A busy provider (rate limit, server error) gets one more try after a short wait; a used-up daily quota does not.
BUSY_STATUSES = {429, 500, 502, 503, 504}
BUSY_WAIT_SECONDS = 20
QUOTA_CODES = {4006}


class ReferenceGenerationError(RuntimeError):
    """The reference-capable image provider could not deliver a keyframe."""


class ProviderQuotaExhausted(ReferenceGenerationError):
    """The provider's daily allowance is used up. Saved work resumes on the next run."""


def quota_used(status, code, message):
    return status == 429 and (code in QUOTA_CODES or "daily free allocation" in message.lower())


def identity_issue(issue):
    return issue == "Wrong identity" or issue.startswith("Identity score below")


def cloudflare_reason(error):
    """Cloudflare's code and short message for a refused request. It names the rule, never the prompt."""
    try:
        body = json.loads(error.read(4096) or b"{}")
    except (OSError, ValueError):
        body = {}
    rows = body.get("errors") if isinstance(body, dict) else None
    first = rows[0] if isinstance(rows, list) and rows and isinstance(rows[0], dict) else {}
    code = first.get("code") if type(first.get("code")) is int else None
    message = re.sub(r"^(?:AiError:\s*)+", "", " ".join(str(first.get("message") or "").split()))[:160]
    return code, message


def provider_detail(status, code, message):
    return f"HTTP {status}" + (f", code {code}" if code else "") + (f": {message}" if message else "")


def safe_prompt(prompt, correction):
    return " ".join(filter(None, (compact_text(prompt, SAFE_PROMPT_LIMIT), SAFE_DIRECTION, compact_text(correction, 300))))


def publish_file(path, *, data=None, metadata=None):
    with tempfile.TemporaryDirectory(prefix=".write-", dir=path.parent) as scratch:
        temporary = Path(scratch) / path.name
        if metadata is not None:
            write_json(temporary, metadata)
        else:
            temporary.write_bytes(data)
        temporary.replace(path)


def prepare(bundle):
    bundle = Path(bundle).resolve()
    parent = bundle_plan(bundle)
    config = read_json(bundle / "input" / "episode.json")
    text = config["beats"][0]["text"].strip()
    total = parent["frames"]
    if parent["fps"] != FPS or type(total) is not int or not 0 < total <= FPS * 240:
        raise ValueError("Expected a private 24 fps TakeLab scene up to four minutes.")
    source = parent.get("source_shots") or [{"number": 1, "start_frame": 0, "end_frame": total}]
    shots, cards, cursor = [], [], 0
    for row in source:
        start, end = row["start_frame"], row["end_frame"]
        if type(start) is not int or type(end) is not int or start != cursor or not start < end <= total:
            raise ValueError("TakeLab source shots must cover the scene in order.")
        cursor = end
        if row.get("card"):
            cards.append({"source_shot": row["number"], "start_frame": start, "end_frame": end})
            continue
        people = row.get("character_ids") or []
        if not isinstance(people, list) or any(not isinstance(k, str) or not CHARACTER_ID.fullmatch(k) for k in people):
            raise ValueError("A TakeLab shot contains an invalid character ID.")
        description = (row.get("visual_prompt") or text).strip()
        framing = (row.get("framing") or "").replace("_", " ").strip()
        count = (end - start + MAX_SHOT_FRAMES - 1) // MAX_SHOT_FRAMES
        for part in range(count):
            story = {field: row[field] for field in ("animation_cut", "action", "narration_anchor", "storyboard") if field in row}
            prompt = " ".join(filter(None, ("Original 2D cel-shaded film illustration.",
                                           f"{framing.capitalize()}." if framing else "",
                                           description, "Keep the image free of lettering.")))
            if brief := row.get("storyboard"):
                prompt = storyboard.opening_prompt(brief, row["animation_cut"])
            shots.append({"id": f"shot-{len(shots) + 1:03d}", "source_shot": row["number"],
                          "start_frame": start + (end - start) * part // count,
                          "end_frame": start + (end - start) * (part + 1) // count,
                          "character_ids": sorted(set(people)), **story,
                          "prompt": prompt})
    if cursor != total:
        raise ValueError("TakeLab source shots must cover the entire scene.")
    payload = {"version": VERSION, "bundle_sha256": sha256(bundle / "render_plan.json"), "frames": total,
               "fps": FPS, "size": [WIDTH, HEIGHT], "shots": shots, "preserved_cards": cards}
    revision = fingerprint(payload)
    folder = bundle / "keyframes" / revision[:24]
    folder.mkdir(parents=True, exist_ok=True)
    manifest = folder / "plan.json"
    if manifest.exists() and read_json(manifest) != payload:
        raise ValueError("TakeLab keyframe plan has changed on disk.")
    if not manifest.exists():
        publish_file(manifest, metadata=payload)
    return folder, payload


def image_format(raw, *, keyframe=False):
    if not raw or len(raw) > MAX_IMAGE_BYTES:
        raise ValueError("Use an image up to 16 MB.")
    with Image.open(io.BytesIO(raw)) as image:
        fmt = image.format
        if fmt not in {"PNG", "JPEG"} or image.width * image.height > 20_000_000:
            raise ValueError("Use a PNG or JPEG reference under 20 megapixels.")
        if keyframe and (fmt != "PNG" or image.size != (WIDTH, HEIGHT) or image.mode not in {"RGB", "RGBA"}):
            raise ValueError(f"The keyframe must be an RGB PNG at {WIDTH} × {HEIGHT}.")
        image.verify()
    if keyframe:
        with Image.open(io.BytesIO(raw)) as image:
            image.load()
            if image.mode == "RGBA" and image.getchannel("A").getextrema() != (255, 255):
                raise ValueError("The keyframe must be opaque.")
    return fmt


def references_for(shot, references):
    required = set(shot["character_ids"])
    if required and set(references) != required:
        raise ValueError(f"Provide the approved references for: {', '.join(sorted(required))}.")
    if len(references) > 8 or any(not CHARACTER_ID.fullmatch(key) for key in references):
        raise ValueError("Use up to eight references with valid character IDs.")
    images = {}
    for key, path in sorted(references.items()):
        with Path(path).open("rb") as file:
            raw = file.read(MAX_IMAGE_BYTES + 1)
        fmt = image_format(raw)
        images[key] = {"bytes": raw, "format": fmt, "sha256": hashlib.sha256(raw).hexdigest()}
    return images


def bind_graph(graph, output_node, values):
    node = graph.get(output_node, {})
    if node.get("class_type") != "SaveImage" or node.get("inputs", {}).get("filename_prefix") != "__FOLIOCASE_OUTPUT__":
        raise ValueError("Choose the SaveImage output node with a __FOLIOCASE_OUTPUT__ filename prefix.")
    used = set()
    bound = {}
    for key, spec in graph.items():
        if not isinstance(spec, dict) or not isinstance(spec.get("inputs"), dict) or not spec.get("class_type"):
            raise ValueError("Supply an API-format ComfyUI workflow with node inputs.")
        inputs = {}
        for name, value in spec["inputs"].items():
            if isinstance(value, str) and value.startswith("__FOLIOCASE_"):
                if value not in values:
                    raise ValueError(f"Unknown or unbound ComfyUI workflow marker: {value}.")
                used.add(value)
                value = values[value]
            inputs[name] = value
        bound[key] = {**spec, "inputs": inputs}
    if set(values) - {"__FOLIOCASE_NEGATIVE__"} - used:
        raise ValueError("The workflow needs prompt, seed, output and all supplied reference markers.")
    return bound


def attempt_folder(folder, plan, shot_id, attempt):
    shot = next((row for row in plan["shots"] if row["id"] == shot_id), None)
    if shot is None or not 1 <= attempt <= MAX_ATTEMPTS:
        raise ValueError("Select a planned shot and a take from 1 to 4.")
    return shot, folder / shot_id / f"take-{attempt}"


def verified_candidate(take):
    candidate = read_json(take / "keyframe.json")
    if (candidate.get("image_sha256") != sha256(take / "keyframe.png")
            or candidate.get("request_sha256") != sha256(take / "request.json")):
        raise ValueError("The saved keyframe or its request has changed.")
    return candidate


def require_storyboard(shot):
    if issues := (shot.get("storyboard") or {}).get("issues"):
        raise ValueError(f"{shot['id']} needs a storyboard correction. {' '.join(issues)}")


def attempt_limit(shot):
    return 2 if shot.get("storyboard") else MAX_ATTEMPTS


def storyboard_approved(shot, evidence):
    if not shot.get("storyboard"):
        return True
    visual = evidence.get("visual") or {}
    return all(visual.get(field) is True for field in ("story_beat", "story_framing"))


def ending_input(folder, shot):
    brief = shot.get("storyboard") or {}
    if brief.get("requires_end_frame") is not True:
        return {}
    ending = folder / shot["id"] / "ending"
    image, review_path = ending / "keyframe.png", ending / "review.json"
    if not image.is_file() or not review_path.is_file():
        raise ValueError(f"{shot['id']} needs an explicitly reviewed end frame before animation.")
    digest = sha256(image)
    review = read_json(review_path)
    if (review != {"storyboard_sha256": fingerprint(brief), "image_sha256": digest, "verdict": "pass"}):
        raise ValueError(f"{shot['id']} end frame review no longer matches its storyboard and image.")
    check_picture(image)
    return {"end_image": image.relative_to(folder).as_posix(), "end_image_sha256": digest,
            "end_review_sha256": sha256(review_path)}


def approve_ending(bundle, shot_id, image):
    """Record a human-reviewed ending image for one exact storyboard revision."""
    folder, plan = prepare(bundle)
    shot, _ = attempt_folder(folder, plan, shot_id, 1)
    require_storyboard(shot)
    brief = shot.get("storyboard") or {}
    if brief.get("requires_end_frame") is not True:
        raise ValueError(f"{shot_id} does not require an end frame.")
    check_picture(image)
    ending = folder / shot_id / "ending"
    ending.mkdir(exist_ok=True, parents=True)
    target, receipt = ending / "keyframe.png", ending / "review.json"
    digest = sha256(image)
    if receipt.is_file():
        if ending_input(folder, shot)["end_image_sha256"] != digest:
            raise ValueError("The existing approved end frame is locked to this storyboard revision.")
        return receipt
    data = image.read_bytes()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError("The end frame changed during approval.")
    publish_file(target, data=data)
    publish_file(receipt, metadata={"storyboard_sha256": fingerprint(brief), "image_sha256": digest, "verdict": "pass"})
    return receipt


def ending_candidate(folder, shot, opening):
    """Cache one reference edit of the exact approved opening for this ending brief."""
    brief = shot["storyboard"]
    target = folder / shot["id"] / "ending"
    target.mkdir(parents=True, exist_ok=True)
    candidate, request_path = target / "candidate.png", target / "candidate-request.json"
    prompt = (f"Edit this same opening image into the end of the same shot. Ending: {brief['ending']}. "
              f"Change only what this action requires: {brief['action']}. Keep the {brief['framing']}, "
              "camera angle, lighting, wardrobe, identities and cel-shaded style. Avoid accidental text.")
    opening_file = folder / opening["image"]
    raw_opening = opening_file.read_bytes()
    if hashlib.sha256(raw_opening).hexdigest() != opening["image_sha256"]:
        raise ValueError("The approved opening changed before the ending edit.")
    request = {"engine": REFERENCE_ENGINE, "storyboard_sha256": fingerprint(brief),
               "opening_sha256": opening["image_sha256"], "prompt": prompt}
    if request_path.exists():
        saved = read_json(request_path)
        if saved != {**request, "candidate_sha256": sha256(candidate)}:
            raise ValueError(f"{shot['id']} ending edit no longer matches its source.")
        return candidate
    account, headers = artwork_providers.cloudflare_account()
    try:
        raw = artwork_providers.fetch_cloudflare_flux_image(
            prompt, "cinematic cel-shaded illustration", WIDTH, HEIGHT, account, headers, model=REFERENCE_ENGINE,
            seed=int(fingerprint(request)[:8], 16),
            references=((artwork_providers.CLOUDFLARE_PREVIOUS_FRAME_REF, raw_opening),),
        )
    except HTTPError as error:
        status, (code, message) = error.code, cloudflare_reason(error)
        error.close()
        kind = ProviderQuotaExhausted if quota_used(status, code, message) else ReferenceGenerationError
        raise kind(f"Cloudflare could not edit the ending for {shot['id']} ({provider_detail(status, code, message)}).") from None
    with Image.open(io.BytesIO(raw)) as image:
        encoded = io.BytesIO()
        image.convert("RGB").save(encoded, format="PNG")
    raw = encoded.getvalue()
    image_format(raw, keyframe=True)
    publish_file(candidate, data=raw)
    publish_file(request_path, metadata={**request, "candidate_sha256": sha256(candidate)})
    return candidate


def drive_references(names, references):
    if not 1 <= len(names) <= MAX_PROVIDER_REFERENCES or not set(names) <= references.keys():
        return {}
    return {name: references[name] for name in names}


def retryable(take):
    failure = take / "failure.json"
    if failure.is_file():
        stored = read_json(failure)
        return (stored.get("request_sha256") == sha256(take / "request.json")
                and stored.get("prompt_id") == read_json(take / "job.json")["prompt_id"])
    if not (take / "review.json").is_file():
        return False
    candidate = verified_candidate(take)
    report = read_json(take / "review.json")
    return report.get("status") == "rejected" and report == assess(candidate, report.get("evidence", {}))


def take_seed(plan, shot_id, attempt, folder):
    original = int(fingerprint([plan, shot_id, attempt])[:8], 16)
    recovery = folder / shot_id / "recovery.json"
    shot, _ = attempt_folder(folder, plan, shot_id, attempt)
    if attempt != attempt_limit(shot) or not recovery.is_file():
        return original
    seed = read_json(recovery)["seed"]
    if type(seed) is not int or not 0 <= seed < 2**32:
        raise ValueError("Invalid recovery seed.")
    return seed


def render(bundle, shot_id, workflow, output_node, engine, references, *, attempt=1, correction="", port=8188, wait=180):
    folder, plan = prepare(bundle)
    shot, take = attempt_folder(folder, plan, shot_id, attempt)
    require_storyboard(shot)
    engine, correction = engine.strip(), correction.strip()
    if not engine or not 1 <= wait <= 1800 or not 1 <= port <= 65535 or len(correction) > 400 or "\0" in correction:
        raise ValueError("Supply an engine revision, a valid port and wait time, and a short correction for retries.")
    if attempt > 1:
        prior = take.with_name(f"take-{attempt - 1}")
        if not correction or not retryable(prior):
            raise ValueError("A retry requires a confirmed failure or rejection and a targeted correction.")
    elif correction:
        raise ValueError("Reserve corrections for a rejected take.")

    graph = read_json(Path(workflow))
    images = references_for(shot, references)
    seed = take_seed(plan, shot_id, attempt, folder)
    request = {"shot": shot_id, "attempt": attempt, "plan_sha256": sha256(folder / "plan.json"),
               "workflow": fingerprint(graph), "engine": engine, "output_node": output_node, "port": port,
               "seed": seed, "correction": correction, "references": {key: value["sha256"] for key, value in images.items()}}
    names = {key: f"foliocase-ref-{value['sha256']}.{value['format'].lower()}" for key, value in images.items()}
    values = {"__FOLIOCASE_PROMPT__": " ".join(filter(None, (shot["prompt"], correction))),
              "__FOLIOCASE_SEED__": seed, "__FOLIOCASE_OUTPUT__": f"foliocase-{fingerprint(request)[:24]}",
              "__FOLIOCASE_NEGATIVE__": NEGATIVE,
              **{f"__FOLIOCASE_REF_{key}__": name for key, name in names.items()}}
    bound = bind_graph(graph, output_node, values)
    take.mkdir(parents=True, exist_ok=True)
    request_path = take / "request.json"
    try:
        with request_path.open("x", encoding="utf-8") as stream:
            json.dump(request, stream, ensure_ascii=False, indent=2)
    except FileExistsError:
        if read_json(request_path) != request:
            raise ValueError("This take belongs to a different request. Keep its original settings.") from None
    if (take / "keyframe.json").exists():
        verified_candidate(take)
        return take / "keyframe.png"
    if (take / "failure.json").exists():
        raise ValueError("This take has a recorded failure. Use the next take with a correction.")

    job = take / "job.json"
    with requests.Session() as session:
        comfy = ComfyUI(port, session)
        if not job.exists():
            starting = take / "submitting"
            if starting.exists():
                raise ValueError("The last submission is unresolved. Check the local ComfyUI queue before any new take.")
            for key, image in images.items():
                comfy.upload(names[key], image["bytes"], f"image/{image['format'].lower()}")
            try:
                starting.touch(exist_ok=False)
            except FileExistsError:
                raise ValueError("This take is already being submitted. Repeat the same command to resume.") from None
            prompt_id = comfy.submit(bound)
            publish_file(job, metadata={"prompt_id": prompt_id})
        prompt_id = read_json(job)["prompt_id"]
        try:
            raw = comfy.image(prompt_id, output_node, wait)
        except ExecutionError as error:
            publish_file(take / "failure.json", metadata={"prompt_id": prompt_id, "reason": str(error),
                         "request_sha256": sha256(request_path)})
            raise
    try:
        image_format(raw, keyframe=True)
    except (OSError, ValueError) as error:
        publish_file(take / "failure.json", metadata={"prompt_id": prompt_id, "reason": str(error), "invalid_image": True,
                     "request_sha256": sha256(request_path)})
        raise
    digest = hashlib.sha256(raw).hexdigest()
    publish_file(take / "keyframe.png", data=raw)
    publish_file(take / "keyframe.json", metadata={"image_sha256": digest, "request_sha256": sha256(request_path),
                 "plan_sha256": request["plan_sha256"], "shot": shot_id, "attempt": attempt,
                 "references": request["references"], "prompt_id": prompt_id})
    return take / "keyframe.png"


def render_with_portraits(bundle, shot_id, references, *, attempt=1, correction=""):
    folder, plan = prepare(bundle)
    shot, take = attempt_folder(folder, plan, shot_id, attempt)
    require_storyboard(shot)
    correction = correction.strip()
    if not drive_references(shot["character_ids"], references):
        raise ValueError(f"{shot_id} requires every cast portrait and a maximum of four reference inputs.")
    if len(correction) > 400 or "\0" in correction or (attempt == 1 and correction):
        raise ValueError("Use a short correction only on a rejected take.")
    if attempt > 1 and (not correction or not retryable(take.with_name(f"take-{attempt - 1}"))):
        raise ValueError("A retry requires a confirmed rejection and a targeted correction.")
    images = references_for(shot, references)
    seed = take_seed(plan, shot_id, attempt, folder)
    request = {"shot": shot_id, "attempt": attempt, "plan_sha256": sha256(folder / "plan.json"),
               "engine": REFERENCE_ENGINE, "seed": seed, "correction": correction,
               "references": {key: value["sha256"] for key, value in images.items()}}
    request_path = take / "request.json"
    if request_path.exists() and read_json(request_path) != request:
        raise ValueError("This take belongs to different portraits or directions.")
    if (take / "keyframe.json").exists():
        verified_candidate(take)
        return take / "keyframe.png"

    saved_refs = folder / "references"
    saved_refs.mkdir(exist_ok=True)
    for row in images.values():
        path = saved_refs / f"{row['sha256']}.{row['format'].lower()}"
        if path.exists():
            if sha256(path) != row["sha256"]:
                raise ValueError("A saved cast reference failed its checksum.")
        else:
            publish_file(path, data=row["bytes"])
    def generate(text, picture_seed):
        account, headers = artwork_providers.cloudflare_account()
        picture = artwork_providers.fetch_cloudflare_flux_image(
            text, "cinematic cel-shaded illustration", WIDTH, HEIGHT, account, headers, model=REFERENCE_ENGINE,
            seed=picture_seed, references=tuple((key, row["bytes"]) for key, row in images.items()),
        )
        output = io.BytesIO()
        with Image.open(io.BytesIO(picture)) as image:
            image.convert("RGB").save(output, format="PNG")
        raw = output.getvalue()
        image_format(raw, keyframe=True)
        return raw

    prompt, picture_seed = " ".join(filter(None, (shot["prompt"], correction))), seed
    retry, refusals, waited = None, 0, False
    while True:
        try:
            raw = generate(prompt, picture_seed)
            break
        except HTTPError as error:
            status, (code, message) = error.code, cloudflare_reason(error)
            error.close()
            detail = provider_detail(status, code, message)
            if status == 400 and refusals < SAFE_RETRIES:
                refusals += 1
                picture_seed = (seed + refusals) % 2**32
                retry = {"status": 400, "reason": message, **({"code": code} if code else {}), "prompt": "safe",
                         "seed": picture_seed}
                print(f"[TakeLab] Cloudflare refused {shot_id} take {attempt} ({detail}). Retrying with a shorter, "
                      f"non-graphic prompt and seed {picture_seed} ({refusals}/{SAFE_RETRIES}).", flush=True)
                prompt = safe_prompt(shot["prompt"], correction)
                continue
            if status in BUSY_STATUSES and not quota_used(status, code, message) and not waited:
                waited = True
                print(f"[TakeLab] Cloudflare is busy for {shot_id} ({detail}). Retrying in {BUSY_WAIT_SECONDS}s.", flush=True)
                time.sleep(BUSY_WAIT_SECONDS)
                continue
            kind = ProviderQuotaExhausted if quota_used(status, code, message) else ReferenceGenerationError
            raise kind(f"Cloudflare could not generate {shot_id} with cast references ({detail}).") from None
        except (OSError, ValueError) as error:
            raise ReferenceGenerationError(f"Cloudflare could not generate {shot_id} with cast references ({type(error).__name__}).") from None

    take.mkdir(parents=True, exist_ok=True)
    publish_file(request_path, metadata=request)
    publish_file(take / "keyframe.png", data=raw)
    # The retry note stays out of request.json, so a resumed take still matches its request.
    publish_file(take / "keyframe.json", metadata={"image_sha256": hashlib.sha256(raw).hexdigest(),
                 "request_sha256": sha256(request_path), "plan_sha256": request["plan_sha256"], "shot": shot_id,
                 "attempt": attempt, "references": request["references"], **({"provider_retry": retry} if retry else {})})
    return take / "keyframe.png"


def assess(candidate, evidence):
    if evidence.get("image_sha256") != candidate["image_sha256"]:
        raise ValueError("Review evidence must name the exact keyframe SHA-256.")
    issues, missing = [], []
    ocr = evidence.get("ocr") or {}
    if not isinstance(ocr, dict):
        raise ValueError("OCR evidence must be an object.")
    entries = ocr.get("text")
    if not ocr.get("engine") or not isinstance(entries, list) or any(not isinstance(item, str) for item in entries):
        missing.append("OCR result")
    elif any(item.strip() for item in entries):
        issues.append("Visible text")
    visual = evidence.get("visual") or {}
    if not isinstance(visual, dict):
        raise ValueError("Visual evidence must be an object.")
    if not visual.get("engine") or visual.get("verdict") not in {"pass", "fail"}:
        missing.append("Visual audit")
    elif visual["verdict"] == "fail":
        issues.append("Visual audit failed")
    if visual.get("wrong_identity") is True:
        issues.append("Wrong identity")
    if visual.get("blank") is True:
        issues.append("Blank image")
    for field, label in (("story_beat", "Required story detail missing"), ("story_framing", "Storyboard framing mismatch")):
        if visual.get(field) is False:
            issues.append(label)
    if candidate["references"]:
        identity = evidence.get("identity") or {}
        if not isinstance(identity, dict):
            raise ValueError("Identity evidence must be an object.")
        scores = identity.get("scores") or {}
        if (not identity.get("engine") or not isinstance(scores, dict) or set(scores) != set(candidate["references"])
                or any(type(value) not in (int, float) or not -1 <= value <= 1 for value in scores.values())):
            missing.append("Identity score for every reference")
        else:
            issues.extend(f"Identity score below {IDENTITY_MINIMUM} for {key}" for key, value in scores.items()
                          if value < IDENTITY_MINIMUM)
    return {"status": "rejected" if issues else "held" if missing else "approved", "issues": issues,
            "missing": missing, "evidence": evidence}


def review(bundle, shot_id, attempt, evidence_file):
    folder, plan = prepare(bundle)
    shot, take = attempt_folder(folder, plan, shot_id, attempt)
    report = assess(verified_candidate(take), read_json(Path(evidence_file)))
    if report["status"] == "approved" and not storyboard_approved(shot, report["evidence"]):
        raise ValueError(f"{shot_id} needs explicit story beat and framing evidence.")
    publish_file(take / "review.json", metadata=report)
    return report


def audit(bundle, shot_id, attempt, *, detection, recognition, references, weights, regions, vision_model):
    from foliocase.artwork import keyframe_qa

    folder, plan = prepare(bundle)
    shot, take = attempt_folder(folder, plan, shot_id, attempt)
    candidate = verified_candidate(take)
    raw = (take / "keyframe.png").read_bytes()
    if hashlib.sha256(raw).hexdigest() != candidate["image_sha256"]:
        raise ValueError("The keyframe changed before its audit.")
    images = references_for(shot, references)
    if {key: image["sha256"] for key, image in images.items()} != candidate["references"]:
        raise ValueError("Use the same approved reference files that were used for this take.")
    evidence = {"image_sha256": candidate["image_sha256"]}
    with tempfile.TemporaryDirectory(prefix=".audit-", dir=take) as scratch:
        snapshot = Path(scratch) / "keyframe.png"
        snapshot.write_bytes(raw)
        evidence["ocr"] = keyframe_qa.ocr_receipt(snapshot, detection, recognition)
    if assess(candidate, evidence)["status"] != "rejected" and images:
        evidence["identity"] = keyframe_qa.identity_receipt(raw, images, weights, regions)
    if assess(candidate, evidence)["status"] != "rejected":
        evidence["visual"] = keyframe_qa.vision_receipt(raw, shot, sorted(images), vision_model)
    if verified_candidate(take) != candidate:
        raise ValueError("The keyframe changed during its audit.")
    report = assess(candidate, evidence)
    publish_file(take / "review.json", metadata=report)
    return report


def check_picture(path):
    image_format(path.read_bytes(), keyframe=True)
    with Image.open(path) as image:
        low, high = image.convert("L").getextrema()
        if high - low < 4:
            raise ValueError("Blank keyframe")


def creator_option(folder, shot, attempt, *, last_resort=False):
    """A verified private preview candidate. Never change the original review verdict.

    ``last_resort`` also admits takes the reviewer flagged for identity, so a daily preview can always finish; they
    rank after every other take and the preview lists them for the creator.
    """
    take = folder / shot["id"] / f"take-{attempt}"
    candidate = verified_candidate(take)
    review = read_json(take / "review.json")
    evidence = review["evidence"]
    if (candidate["shot"] != shot["id"] or candidate["attempt"] != attempt
            or candidate["plan_sha256"] != sha256(folder / "plan.json")
            or set(candidate["references"]) != set(shot.get("character_ids", []))
            or review != assess(candidate, evidence)):
        raise ValueError("Creator review needs the exact shot, references, image and review.")
    issues = review["issues"]
    if not storyboard_approved(shot, evidence):
        return None
    allowed = {"Visual audit failed", "Visible text"}
    if (take / "failure.json").exists() or any(issue not in allowed and not (last_resort and identity_issue(issue))
                                               for issue in issues):
        return None
    if evidence.get("provider_pending") is True and not issues and review["status"] == "held":
        reason = "Gemini unavailable, review picture and identity"
    elif review["status"] == "rejected" and not review["missing"]:
        reason = ", ".join(issues)
        if issues == ["Visual audit failed"] and evidence["visual"].get("minor_position") is True:
            reason = "Minor positioning"
    else:
        return None
    return {"attempt": attempt, "reason": reason, "image_sha256": candidate["image_sha256"],
            "review_sha256": sha256(take / "review.json")}


def motion_input(bundle):
    folder, plan = prepare(bundle)
    accepted = []
    for shot in plan["shots"]:
        require_storyboard(shot)
        marker = folder / shot["id"] / "creator-review.json"
        if marker.is_file():
            choice = read_json(marker)
            attempt = choice["attempt"]
            if (type(attempt) is not int or not 1 <= attempt <= MAX_ATTEMPTS
                    or choice != creator_option(folder, shot, attempt, last_resort=not shot.get("animation_cut"))):
                raise ValueError("The creator review selection changed.")
            image = folder / shot["id"] / f"take-{attempt}" / "keyframe.png"
            check_picture(image)
            accepted.append({"shot": shot["id"], "start_frame": shot["start_frame"], "end_frame": shot["end_frame"],
                             "image": image.relative_to(folder).as_posix(), "image_sha256": choice["image_sha256"],
                             "review_sha256": choice["review_sha256"], "creator_review": choice["reason"]})
            continue
        for attempt in range(1, MAX_ATTEMPTS + 1):
            take = folder / shot["id"] / f"take-{attempt}"
            decision = take / "review.json"
            if not decision.is_file():
                continue
            raw_review = decision.read_bytes()
            report = json.loads(raw_review)
            if report.get("status") != "approved" or not storyboard_approved(shot, report["evidence"]):
                continue
            candidate = verified_candidate(take)
            if (candidate.get("plan_sha256") != sha256(folder / "plan.json") or candidate.get("shot") != shot["id"]
                    or candidate.get("attempt") != attempt or assess(candidate, report["evidence"]) != report):
                raise ValueError(f"The approved review for {shot['id']} no longer matches its keyframe.")
            accepted.append({"shot": shot["id"], "start_frame": shot["start_frame"], "end_frame": shot["end_frame"],
                             "image": (take / "keyframe.png").relative_to(folder).as_posix(),
                             "image_sha256": candidate["image_sha256"],
                             "review_sha256": hashlib.sha256(raw_review).hexdigest()})
            break
        else:
            raise ValueError(f"{shot['id']} needs an approved keyframe before motion.")
    payload = {"version": VERSION, "plan_sha256": sha256(folder / "plan.json"), "shots": accepted,
               "preserved_cards": plan["preserved_cards"]}
    handoff = folder / f"motion-input-{fingerprint(payload)[:24]}.json"
    if handoff.exists() and read_json(handoff) != payload:
        raise ValueError("The saved motion input manifest has changed.")
    if not handoff.exists():
        publish_file(handoff, metadata=payload)
    return handoff


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    for command in ("plan", "render", "review", "audit", "motion-input", "approve-ending"):
        child = commands.add_parser(command)
        child.add_argument("bundle", type=Path)
        if command in {"render", "review", "audit"}:
            child.add_argument("--shot", required=True)
            child.add_argument("--attempt", type=int, default=1)
        if command == "approve-ending":
            child.add_argument("--shot", required=True)
            child.add_argument("--image", type=Path, required=True)
        if command in {"render", "audit"}:
            child.add_argument("--reference", metavar="CHARACTER=FILE", action="append", default=[])
        if command == "render":
            child.add_argument("--workflow", required=True, type=Path)
            child.add_argument("--output-node", required=True)
            child.add_argument("--engine", required=True)
            child.add_argument("--correction", default="")
            child.add_argument("--port", type=int, default=8188)
            child.add_argument("--wait", type=int, default=180)
        if command == "review":
            child.add_argument("--evidence", required=True, type=Path)
        if command == "audit":
            child.add_argument("--ocr-detection", required=True, type=Path)
            child.add_argument("--ocr-recognition", required=True, type=Path)
            child.add_argument("--clip-weights", type=Path)
            child.add_argument("--regions", type=Path)
            child.add_argument("--vision-model", required=True)
    args = parser.parse_args()
    try:
        refs = {}
        if args.command in {"render", "audit"}:
            refs = dict(item.split("=", 1) for item in args.reference)
            if len(refs) != len(args.reference):
                raise ValueError("Supply one reference file per character.")
        if args.command == "plan":
            folder, _ = prepare(args.bundle)
            result = folder / "plan.json"
        elif args.command == "render":
            result = render(args.bundle, args.shot, args.workflow, args.output_node, args.engine, refs,
                            attempt=args.attempt, correction=args.correction, port=args.port, wait=args.wait)
        elif args.command == "review":
            result = json.dumps(review(args.bundle, args.shot, args.attempt, args.evidence), ensure_ascii=False)
        elif args.command == "audit":
            result = json.dumps(audit(args.bundle, args.shot, args.attempt, detection=args.ocr_detection,
                                      recognition=args.ocr_recognition, references=refs, weights=args.clip_weights,
                                      regions=read_json(args.regions) if args.regions else {},
                                      vision_model=args.vision_model), ensure_ascii=False)
        elif args.command == "approve-ending":
            result = approve_ending(args.bundle, args.shot, args.image)
        else:
            result = motion_input(args.bundle)
    except (OSError, ValueError, KeyError, AttributeError, ImportError, requests.RequestException) as error:
        parser.exit(1, f"TakeLab keyframes: {error}\n")
    print(result)


if __name__ == "__main__":
    main()
