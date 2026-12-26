"""Run a bounded, resumable TakeLab scene and save a private daily M2 preview."""

import base64
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import shutil
import tempfile
import time

import requests
from PIL import Image

from foliocase.services import cost_receipt as cost
from foliocase.services.retry_timing import retry_after_seconds
from foliocase.trials import takelab, takelab_cloud as cloud, takelab_keyframes as keys, takelab_motion as motion
from foliocase.video.motion import takelab_media as media


REVIEW_BACKOFF = (5, 15, 30, 60)
REVIEW_BUDGET_SECONDS = 300
REVIEW_RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


class SceneState:
    def __init__(self, episode, scene, *, source="", checkpoint="daily-state"):
        self.client, self.bucket = cloud.r2(), os.environ["R2_BUCKET"]
        self.prefix = f"takelab/{episode}/scene-{scene}/"
        self.pointer = self.prefix + checkpoint + ".json"
        self.state = None
        self.recovery_state = None
        self.source = source

    def resume(self, seed="", *, retry_shot=""):
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=self.pointer)
        except self.client.exceptions.ClientError as error:
            if error.response["Error"]["Code"] in {"NoSuchKey", "404", "NotFound"}:
                return None
            raise
        with result["Body"] as body:
            receipt = json.loads(body.read(4096))
        state = receipt["state"]
        self.validate(state)
        self.recovery_state = receipt.get("recovery_state")
        if retry_shot:
            if not receipt.get("hold") or not self.source or receipt.get("source") != self.source:
                raise ValueError("Retry requires a held checkpoint for the unchanged preview source.")
            self.state = state
            return state
        if self.source and receipt.get("source") and receipt["source"] != self.source:
            return None
        if receipt.get("hold"):
            if seed and seed != state and seed != self.recovery_state and seed.startswith(self.prefix):
                self.recovery_state = seed
                self.save(seed)
                return seed
            with self.bundle(state) as (bundle, _):
                if not list((bundle / "motion").glob("*/plan.json")):
                    folder, plan = keys.prepare(bundle)
                    for shot in plan["shots"]:
                        _, take = keys.attempt_folder(folder, plan, shot["id"], keys.MAX_ATTEMPTS)
                        if (take / "review.json").is_file() and keys.retryable(take):
                            describe_rejection(shot["id"], keys.MAX_ATTEMPTS, takelab.read_json(take / "review.json"))
                            raise ValueError(f"Run M2 Drive Preview with takelab_retry_shot={shot['id']} for the same episode.")
            raise ValueError(f"Daily TakeLab is held at {state}. Use a corrected state in TAKELAB_DAILY_SEED_STATE to resume.")
        self.state = state
        return state

    def validate(self, state):
        if not cloud.STATE.fullmatch(state) or not state.startswith(self.prefix):
            raise ValueError("The daily checkpoint belongs to a different episode or scene.")

    def save(self, state, *, hold=False):
        self.validate(state)
        receipt = {"state": state, "hold": hold, "recovery_state": self.recovery_state, "source": self.source}
        self.client.put_object(Bucket=self.bucket, Key=self.pointer, Body=json.dumps(receipt).encode(),
                               ContentType="application/json")
        self.state = state

    @contextmanager
    def bundle(self, state=None):
        checkpoint = state or self.state
        with tempfile.TemporaryDirectory(prefix="foliocase-takelab-daily-") as directory:
            work = Path(directory)
            archive, bundle = work / "state.zip", work / "bundle"
            if self.client.head_object(Bucket=self.bucket, Key=checkpoint)["ContentLength"] > cloud.MAX_ARCHIVE:
                raise ValueError("The daily state exceeds the hosted scene archive limit.")
            self.client.download_file(self.bucket, checkpoint, str(archive))
            cloud.unpack(archive, bundle, checkpoint)
            yield bundle, work

    def dispatch(self, step, worker=None, **values):
        request = cloud.parse_request(json.dumps({"step": step, "state": self.state or "", **values}))
        try:
            saved = cloud.dispatch(request, worker)
        except cloud.HostedShotError as error:
            self.save(error.state, hold=True)
            raise
        self.save(saved)


def fallback_reviewer():
    model = os.environ.get("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", "").strip()
    if model and not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", model):
        raise ValueError("Set TAKELAB_DAILY_REVIEW_FALLBACK_MODEL to a Gemini model ID or leave it blank.")
    return model


def request_review(model, body):
    """Retry only provider outages, keeping the same media and evidence requirements."""
    backup = fallback_reviewer() or model
    headers = {"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()}
    deadline = time.monotonic() + REVIEW_BUDGET_SECONDS
    engine = model
    for attempt, backoff in enumerate((*REVIEW_BACKOFF, None), start=1):
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            reason = "review time budget exhausted"
            break
        row = cost.text_attempt("Gemini", engine, retry=attempt > 1)
        hint = None
        try:
            response = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{engine}:generateContent",
                                     headers=headers, json=body, timeout=(min(15, remaining), min(120, remaining)))
        except requests.RequestException:
            reason = "network error"
        else:
            if response.ok:
                return response.json(), engine, row
            reason = f"HTTP {response.status_code}"
            if response.status_code not in REVIEW_RETRY_STATUSES:
                raise ValueError(f"Gemini could not audit the TakeLab shot with {engine} ({reason}).")
            hint = retry_after_seconds(response.headers)
        if backoff is None:
            break
        delay = max(backoff, hint or 0)
        if delay >= deadline - time.monotonic():
            reason += ", retry delay exceeds remaining review budget"
            break
        next_engine = backup if attempt >= 2 else model
        print(f"[Warn] TakeLab review {attempt}/{len(REVIEW_BACKOFF) + 1} with {engine} failed ({reason}). "
              f"Retrying with {next_engine} in {delay:.1f}s.", flush=True)
        time.sleep(delay)
        engine = next_engine
    raise ValueError(f"Gemini could not audit the TakeLab shot with {engine} ({reason}). "
                     "Rerun the same episode and scene to resume review from the saved checkpoint.")


def review_media(model, prompt, assets, fields):
    if sum(path.stat().st_size for path, _ in assets) > 12 * 1024**2:
        raise ValueError("TakeLab review media exceeds the inline audit limit.")
    parts = [{"text": prompt}]
    for path, mime in assets:
        part = {"inline_data": {"mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode("ascii")}}
        if mime == "video/mp4":
            part["videoMetadata"] = {"fps": 4}
        parts.append(part)
    schema = {"type": "object", "properties": {"text": {"type": "array", "items": {"type": "string"}},
               "correction": {"type": "string"}, **{field: {"type": "boolean"} for field in fields}},
              "required": ["text", "correction", *fields]}
    payload, engine, row = request_review(model, {"contents": [{"parts": parts}], "generationConfig": {
        "responseMimeType": "application/json", "responseJsonSchema": schema, "maxOutputTokens": 2048, "temperature": 0}})
    usage = payload.get("usageMetadata", {})
    cost.tokens(row, usage.get("promptTokenCount"), usage.get("candidatesTokenCount"), prompt=prompt)
    response_parts = payload["candidates"][0]["content"]["parts"]
    report = json.loads("".join(part.get("text", "") for part in response_parts if not part.get("thought")))
    if (not isinstance(report, dict) or not isinstance(report.get("text"), list)
            or not all(isinstance(line, str) for line in report["text"])
            or not isinstance(report.get("correction"), str) or any(type(report.get(field)) is not bool for field in fields)):
        raise ValueError("Gemini returned incomplete TakeLab review evidence.")
    return {**report, "engine": engine}


def review_image(source, work, name):
    target = work / f"{name}.jpg"
    with Image.open(source) as image:
        image.thumbnail((960, 540), Image.Resampling.LANCZOS)
        image.convert("RGB").save(target, quality=90)
    return target, "image/jpeg"


def correction_for(report, fallback):
    return (" ".join(report["correction"].replace("\0", "").split()) or fallback)[:380]


def describe_rejection(shot, attempt, receipt):
    # Keep provider text on one line and out of Actions workflow commands.
    detail = {"issues": receipt["issues"], "missing": receipt["missing"],
              "correction": receipt["evidence"].get("correction", "")}
    message = json.dumps(detail, ensure_ascii=False).replace("##[", "# [")
    print(f"[TakeLab] {shot} take {attempt} rejected. {message}", flush=True)


def recover_keyframe(state, shot, correction, worker):
    """Fork the held archive. Keep the daily pointer unchanged until the replacement is saved."""
    with state.bundle() as (bundle, work):
        if list((bundle / "motion").glob("*/plan.json")):
            raise ValueError("A planned motion scene cannot be retried as a keyframe.")
        folder, plan = keys.prepare(bundle)
        for attempt in range(1, keys.MAX_ATTEMPTS + 1):
            _, take = keys.attempt_folder(folder, plan, shot, attempt)
            if (take / "failure.json").exists() or not (take / "review.json").is_file() or not keys.retryable(take):
                raise ValueError(f"{shot} needs a full set of rejected keyframes for recovery.")
            candidate = keys.verified_candidate(take)
            if (candidate["shot"] != shot or candidate["attempt"] != attempt
                    or candidate["plan_sha256"] != takelab.sha256(folder / "plan.json")):
                raise ValueError("The rejected keyframe belongs to a different shot or plan.")
            receipt = takelab.read_json(take / "review.json")
            describe_rejection(shot, attempt, receipt)
        direction = correction or receipt["evidence"].get("correction", "").strip()
        if not direction or len(direction) > 400 or "\0" in direction:
            raise ValueError("Supply a targeted takelab_correction of up to 400 characters.")
        if direction == takelab.read_json(take / "request.json").get("correction"):
            raise ValueError("That direction was already tried. Supply a different takelab_correction.")
        # Only the scratch copy changes. The original R2 archive retains all rejected takes.
        take.rename(work / "rejected-take")
        parent = cloud.publish(state.client, state.bucket, bundle, work, state.state)
    state.state = parent
    state.dispatch("keyframe", worker, shot=shot, attempt=keys.MAX_ATTEMPTS, correction=direction)


def keyframe_step(state, shot_id, model, worker, *, next_shot=None):
    correction = ""
    prefetch = False
    with state.bundle() as (bundle, _):
        folder, plan = keys.prepare(bundle)
        if next_shot:
            _, next_take = keys.attempt_folder(folder, plan, next_shot, 1)
            prefetch = not next_take.exists()
        attempts = [(attempt, keys.attempt_folder(folder, plan, shot_id, attempt)[1])
                    for attempt in range(1, keys.MAX_ATTEMPTS + 1)]
        ready = [(attempt, take) for attempt, take in attempts if (take / "keyframe.json").is_file()]
        for _, take in ready:
            if (take / "review.json").is_file():
                receipt = takelab.read_json(take / "review.json")
                if receipt["status"] == "approved":
                    if receipt != keys.assess(keys.verified_candidate(take), receipt["evidence"]):
                        raise ValueError(f"{shot_id} approval no longer matches its image.")
                    return
        pending = [attempt for attempt, take in ready if not (take / "review.json").exists()]
        attempt = max(pending, default=1)
        if not pending and ready:
            number, last = ready[-1]
            receipt = takelab.read_json(last / "review.json")
            correction = receipt["evidence"].get("correction", "")
            if (number >= keys.MAX_ATTEMPTS or not correction or not keys.retryable(last)
                    or (attempts[number][1] / "failure.json").exists()):
                raise ValueError(f"{shot_id} is held by its previous take. Inspect the saved state before retrying.")
            attempt = number + 1
        elif not pending and any((take / "failure.json").is_file() for _, take in attempts):
            raise ValueError(f"{shot_id} has a failed keyframe take. Inspect the saved state before retrying.")
    if not pending:
        state.dispatch("keyframe", worker, shot=shot_id, attempt=attempt, correction=correction)
    if prefetch:
        with ThreadPoolExecutor(max_workers=1) as executor:
            audit = executor.submit(keyframe_evidence, state, state.state, shot_id, attempt, model)
            state.dispatch("keyframe", worker, shot=next_shot)
            evidence, approved = audit.result()
    else:
        evidence, approved = keyframe_evidence(state, state.state, shot_id, attempt, model)
    state.dispatch("review-keyframe", shot=shot_id, attempt=attempt, evidence=json.dumps(evidence))
    if not approved and attempt < keys.MAX_ATTEMPTS:
        return keyframe_step(state, shot_id, model, worker)
    if not approved:
        state.save(state.state, hold=True)
        raise ValueError(f"Automated keyframe review held {shot_id}. See state {state.state}. "
                         f"Retry in M2 Drive Preview with takelab_retry_shot={shot_id}.")


def keyframe_evidence(state, checkpoint, shot_id, attempt, model):
    with state.bundle(checkpoint) as (bundle, work):
        folder, plan = keys.prepare(bundle)
        shot, take = keys.attempt_folder(folder, plan, shot_id, attempt)
        result = keys.verified_candidate(take)
        assets = [review_image(take / "keyframe.png", work, "keyframe")]
        identity = {}
        for index, (name, digest) in enumerate(sorted(result["references"].items()), start=1):
            paths = list((folder / "references").glob(f"{digest}.*"))
            if len(paths) != 1 or takelab.sha256(paths[0]) != digest:
                raise ValueError(f"{shot_id} needs its exact approved reference for {name} in the hosted bundle.")
            field = f"reference_{index}"
            identity[field] = name
            assets.append(review_image(paths[0], work, field))
        anchors = (" The images after the keyframe are reference portraits in this order: "
                   + ", ".join(f"{field} = {name}" for field, name in identity.items())
                   + ". Set each reference flag true only if the character's face, wardrobe and identity match.") if identity else ""
        report = review_media(model, "Review the first image as the proposed keyframe. List accidental visible text in text. "
                              "Set visual true only if framing, staging and story action match without visible defects. "
                              "For a failure give a short, specific correction for a new take, otherwise return an empty correction. "
                              f"Shot: {shot['prompt']}.{anchors}", assets, ("visual", *identity))
    engine = report["engine"]
    evidence = {"image_sha256": result["image_sha256"], "ocr": {"engine": engine, "text": report["text"]},
                "visual": {"engine": engine, "verdict": "pass" if report["visual"] else "fail"}}
    if identity:
        evidence["identity"] = {"engine": f"{engine} reference match review",
                                "scores": {name: int(report[field]) for field, name in identity.items()}}
    receipt = keys.assess(result, evidence)
    approved = receipt["status"] == "approved"
    if not approved:
        evidence["correction"] = correction_for(report, "Correct the framing and staging against the shot directions and reference portraits. Remove accidental lettering.")
        describe_rejection(shot_id, attempt, receipt)
    return evidence, approved


def render_keyframes(state, shots, model, worker):
    ids = [shot["id"] for shot in shots]
    for shot_id, next_shot in zip(ids, [*ids[1:], None], strict=True):
        keyframe_step(state, shot_id, model, worker, next_shot=next_shot)


def motion_step(state, shot_id, stage, model, worker):
    attempt, correction = 1, ""
    with state.bundle() as (bundle, _):
        path = cloud.motion_plan(bundle)
        shot = motion.selected(takelab.read_json(path), shot_id)
        base, _ = motion.stage_path(path.parent, shot, stage)
        reviews = [(number, takelab.read_json(take / "review.json")) for number in range(1, motion.MAX_ATTEMPTS + 1)
                   if ((take := base / f"take-{number}") / "review.json").exists()]
        if any(receipt["evidence"]["verdict"] == "pass" for _, receipt in reviews):
            motion.accepted(base, stage)
            return
        if reviews:
            number, last = reviews[-1]
            correction = last["evidence"].get("correction", "")
            if number >= motion.MAX_ATTEMPTS:
                raise ValueError(f"{shot_id} has no approved {stage} take.")
            attempt = number + 1
        exists = (base / f"take-{attempt}" / "result.json").exists()
        if not exists and attempt > 1 and not correction:
            raise ValueError(f"{shot_id} needs a manual correction for its previous {stage} take.")
    if not exists:
        state.dispatch("motion", worker, shot=shot_id, stage=stage, attempt=attempt, correction=correction)
    with state.bundle() as (bundle, work):
        path = cloud.motion_plan(bundle)
        shot = motion.selected(takelab.read_json(path), shot_id)
        base, upstream = motion.stage_path(path.parent, shot, stage)
        take = base / f"take-{attempt}"
        exact = take / motion.OUTPUT[stage]
        result = motion.verified_result(take)
        checks = motion.QA[stage]
        if stage == "animate":
            _, folder, reference, plan = motion.context(path)
            assets = [review_image(reference / shot["image"], work, "approved-keyframe"), (exact, "video/mp4")]
            assets.extend(review_image(take / name, work, f"current-{index}")
                          for index, name in enumerate(result["review_frames"], start=1))
            direction = shot["prompt"] + ". Compare the video and its frames to the approved keyframe. Look for flicker, warping and lost action."
            previous = next((row for row in plan["shots"] if row["end_frame"] == shot["start_frame"]), None)
            if previous:
                previous_base, _ = motion.stage_path(folder, previous, "animate")
                picture, _, _ = motion.accepted(previous_base, "animate")
                result_frames = motion.verified_result(picture.parent)["review_frames"]
                assets.append(review_image(picture.with_name(max(result_frames, key=result_frames.get)), work, "previous-end"))
                direction += (" The last still is the previous shot's final frame. Check continuity of any shared characters, "
                              "wardrobe, eye lines and set while allowing the planned change of angle or subject. "
                              f"Previous shot: {previous['prompt']}")
        else:
            video, audio = (upstream, exact) if stage == "foley" else (exact, work / "dialogue.wav")
            if stage == "lip-sync":
                media.dialogue_slice(bundle / "input" / "voice.wav", audio, shot)
            synced = work / "review.mp4"
            media.run_ffmpeg("-i", video, "-i", audio, "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy",
                             "-c:a", "aac", "-shortest", synced)
            assets = [(synced, "video/mp4")]
            if stage == "lip-sync":
                assets.insert(0, (upstream, "video/mp4"))
            direction = ("Verify the intended Foley contact hits at the visible action with no speech or music. "
                         + shot["foley_prompt"]) if stage == "foley" else (
                             "Compare the original silent clip to the delivered clip with dialogue. "
                             "Check picture continuity, motion and mouth sync with the supplied voice.")
        report = review_media(model, f"Review {stage}. Set {', '.join(checks)} true only when verified. "
                              "List accidental readable text in text. On failure give a concrete correction for a new take. "
                              f"On success leave correction empty. {direction}", assets, checks)
    approved = all(report[field] for field in checks) and not any(line.strip() for line in report["text"])
    evidence = {"sha256": result["files"][exact.name]["sha256"], "engine": report["engine"], "verdict": "pass" if approved else "fail",
                **{field: report[field] for field in checks}}
    if not approved:
        evidence["correction"] = correction_for(report, "Follow the approved visual and timing references. Correct any drift and eliminate accidental text.")
    state.dispatch("review-motion", shot=shot_id, stage=stage, attempt=attempt, evidence=json.dumps(evidence))
    if not approved and attempt < motion.MAX_ATTEMPTS and stage != "lip-sync":
        return motion_step(state, shot_id, stage, model, worker)
    if not approved:
        state.save(state.state, hold=True)
        raise ValueError(f"Automated {stage} review held {shot_id}. See state {state.state}.")


def reviewer():
    model = os.environ.get("TAKELAB_DAILY_REVIEW_MODEL", "").strip()
    if not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", model) or not os.environ.get("GEMINI_API_KEY", "").strip():
        raise ValueError("Set TAKELAB_DAILY_REVIEW_MODEL and GEMINI_API_KEY before the daily pilot.")
    fallback_reviewer()  # Validate configuration before dispatching any GPU work.
    return model


def shot_plan(state, limit):
    with state.bundle() as (bundle, _):
        _, plan = keys.prepare(bundle)
        shots = plan["shots"]
        planned = bool(list((bundle / "motion").glob("*/plan.json")))
        if not shots or len(shots) > limit:
            raise ValueError(f"The scene has {len(shots)} generated shots. Set a suitable scene and shot cap.")
    return shots, planned


def render_motion(state, model, worker, directions, planned):
    if not planned:
        state.dispatch("plan-motion", evidence=json.dumps(directions))
    with state.bundle() as (bundle, _):
        motion_shots = takelab.read_json(cloud.motion_plan(bundle))["shots"]
    for stage in motion.STAGES:
        for shot in motion_shots:
            if (stage == "lip-sync" and not shot["speech"]) or (stage == "foley" and not shot["foley"]):
                continue
            motion_step(state, shot["shot"], stage, model, worker)


def run(episode, worker, *, validate=None):
    model = reviewer()
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode):
        raise ValueError("Daily TakeLab needs an eligible buffered episode ID from M2 preflight.")
    scene = int(os.environ.get("TAKELAB_DAILY_SCENE", "1"))
    limit = int(os.environ.get("TAKELAB_DAILY_MAX_SHOTS", "12"))
    if scene < 1 or not 1 <= limit <= 60:
        raise ValueError("Choose a positive daily scene and a shot cap between 1 and 60.")
    directions = json.loads(os.environ.get("TAKELAB_DAILY_DIRECTIONS") or "{}").get(episode, {})
    tier = os.getenv("TAKELAB_DAILY_MOTION_TIER", "narration_fast")
    if tier not in {"narration_fast", "narration_detail"}:
        raise ValueError("Set the daily default motion profile to narration_fast or narration_detail.")
    if not isinstance(directions, dict) or any(not isinstance(row, dict) for row in directions.values()):
        raise ValueError("Daily motion directions must map shot IDs to direction objects.")
    cost.start("m2-takelab-daily", "preview")
    cost.bind(episode)
    source = os.environ.get("TAKELAB_DAILY_SOURCE", "")
    if directions or tier != "narration_fast":
        source = takelab.fingerprint([source, tier, directions])
    state = SceneState(episode, scene, source=source)
    seed = os.environ.get("TAKELAB_DAILY_SEED_STATE", "").strip()
    retry = os.getenv("TAKELAB_RETRY_SHOT", "").strip()
    correction = os.getenv("TAKELAB_CORRECTION", "").strip()
    if retry or correction:
        if seed or not re.fullmatch(r"shot-[0-9]{3,}", retry) or os.getenv("FOLIOCASE_M2_MODE") != "preview":
            raise ValueError("Use Drive Preview with a held shot ID and leave TAKELAB_DAILY_SEED_STATE blank.")
        if not state.resume(retry_shot=retry):
            raise ValueError("No held checkpoint for this episode and scene.")
    elif not state.resume(seed):
        if seed and seed != state.recovery_state and seed.startswith(state.prefix):
            state.recovery_state = seed
            state.save(seed)
        else:
            state.dispatch("capture", episode=episode, scene=scene)
    shots, planned = shot_plan(state, limit)
    if set(directions) - {shot["id"] for shot in shots}:
        raise ValueError("Daily motion directions refer to a shot outside this scene.")
    if tier != "narration_fast":
        directions = {shot["id"]: {"tier": tier, **directions.get(shot["id"], {})} for shot in shots}
    if validate:
        validate(shots, directions)
    if retry:
        recover_keyframe(state, retry, correction, worker)
    render_keyframes(state, shots, model, worker)
    render_motion(state, model, worker, directions, planned)
    state.dispatch("preview")


def compare(seed, worker, output, *, validate=None):
    """Use the same approved keyframes and motion seeds for two private scene assemblies."""
    match = cloud.STATE.fullmatch(seed)
    if not match:
        raise ValueError("Use an exact R2 capture or keyframe state for the motion comparison.")
    episode, scene, revision = match.groups()
    scene = int(scene)
    model = reviewer()
    limit = int(os.environ.get("TAKELAB_DAILY_MAX_SHOTS", "12"))
    if not 1 <= limit <= 12:
        raise ValueError("Compare one scene with a generated shot cap from 1 to 12.")
    cost.start("m2-takelab-comparison", "preview")
    cost.bind(episode)
    shared = SceneState(episode, scene, checkpoint=f"comparison-{revision}-keyframes")
    if not shared.resume():
        shared.save(seed)
    shots, planned = shot_plan(shared, limit)
    if planned:
        raise ValueError("Use a state from before motion planning so both variants can start from the same keyframes.")
    if validate:
        validate(shots, {})
    render_keyframes(shared, shots, model, worker)
    approved = shared.state
    output.mkdir(parents=True, exist_ok=True)
    comparisons = {}
    for tier in ("narration_fast", "narration_detail"):
        state = SceneState(episode, scene, source=approved, checkpoint=f"comparison-{revision}-{tier}")
        directions = {shot["id"]: {"tier": tier, "seed": int(takelab.fingerprint([approved, shot["id"]])[:8], 16)}
                      for shot in shots}
        try:
            if not state.resume():
                state.save(approved)
            _, already_planned = shot_plan(state, limit)
            render_motion(state, model, worker, directions, already_planned)
            state.dispatch("assemble")
            with state.bundle() as (bundle, _):
                receipts = list((cloud.motion_plan(bundle).parent / "assembly").glob("*/receipt.json"))
                if len(receipts) != 1:
                    raise ValueError("Expected one approved assembly for the comparison variant.")
                picture = receipts[0].with_name(cloud.takelab_assemble.MAIN_FILE)
                shutil.copyfile(picture, output / f"{tier}.mp4")
                comparisons[tier] = {"state": state.state, "sha256": takelab.sha256(picture)}
        except (ValueError, cloud.HostedShotError) as error:
            comparisons[tier] = {"state": state.state, "hold": str(error)}
            print(f"Comparison held for {tier}: {error}", flush=True)
        takelab.write_json(output / "comparison.json", {"approved_keyframe_state": approved, "variants": comparisons})
    if any("hold" in row for row in comparisons.values()):
        raise ValueError("At least one profile failed comparison QA. See the comparison report and saved state.")
