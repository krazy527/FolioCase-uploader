"""Render and qualify motion, lip-sync and Foley for one private TakeLab scene."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import tempfile

import requests

from foliocase.artwork.comfyui import ComfyUI, ExecutionError
from foliocase.trials import takelab_keyframes as keys
from foliocase.trials import takelab_storyboard as storyboard
from foliocase.trials.takelab import FPS, SAMPLE_RATE, SAMPLES_PER_FRAME, bundle_plan, file_manifest, fingerprint, read_json, sha256, verify_files
from foliocase.video.media_tools import require_media_tools
from foliocase.video.motion import takelab_media as media


VERSION = 1
TIERS = ("hero_14b", "dialogue_14b", "narration_fast", "narration_detail")
STAGES = ("animate", "lip-sync", "foley")
MAX_ATTEMPTS = 2
STORY_ANIMATION_ATTEMPTS = 3
WAN_RECOVERY_ATTEMPT = 4
WAN_RECOVERY_REVISION = "c4f60d30c55a624e35427060fdd217579a6c1d77"
QA = {"animate": ("continuity", "motion"), "lip-sync": ("continuity", "motion", "lip_sync"),
      "foley": ("sync", "foley_only")}
OUTPUT = {"animate": "picture.mp4", "lip-sync": "picture.mp4", "foley": "foley.wav"}
# When every animation take of a shot failed technically, a daily preview uses its approved keyframe with a slow push
# instead of stopping the scene. It is listed for the creator like any other substitute.
STILL = "still"
STILL_ZOOM = 0.06
STILL_REASON = "Keyframe still with a slow push; both animation takes failed technically"


def direction(shot, prompt, settings):
    if not isinstance(settings, dict) or set(settings) - {
        "tier", "action", "speech", "foley", "foley_prompt", "foley_replaces", "allow_hold", "seed",
    }:
        raise ValueError(f"Unexpected motion direction for {shot['shot']}.")
    tier = settings.get("tier", "narration_fast")
    if tier not in TIERS:
        raise ValueError(f"Unknown motion tier for {shot['shot']}.")
    spoken = settings.get("speech")
    duration = shot["end_frame"] - shot["start_frame"]
    if spoken is None and tier == "dialogue_14b":
        raise ValueError("Dialogue needs a named speaker and a local speech range, or an explicit false for an off-camera shot.")
    if spoken is not None and spoken is not False:
        if (not isinstance(spoken, dict) or not isinstance(spoken.get("speaker"), str) or not spoken["speaker"].strip()
                or any(type(spoken.get(name)) is not int for name in ("start_frame", "end_frame"))
                or not 0 <= spoken["start_frame"] < spoken["end_frame"] <= duration):
            raise ValueError(f"Invalid local dialogue range for {shot['shot']}.")
    hold, foley = settings.get("allow_hold", False), settings.get("foley", False)
    if type(hold) is not bool or type(foley) is not bool:
        raise ValueError("allow_hold and foley must be booleans.")
    if hold and shot.get("animation_cut"):
        raise ValueError("Fully animated cuts require visible motion in each story shot.")
    action = settings.get("action", shot.get("action", "Keep staging and identities consistent, with a clear natural movement and settle."))
    sound = settings.get("foley_prompt", "")
    if not isinstance(action, str) or not action.strip() or len(action) > 800 or not isinstance(sound, str) or len(sound) > 500:
        raise ValueError("Provide a concise motion direction and Foley cue description.")
    if shot.get("animation_cut") and not shot.get("storyboard"):
        action = (f"Animate this as a continuous shot. {action.strip()} Start the visible action early. "
                  "Maintain natural motion through the cut and preserve the faces, staging and props from the keyframe.")
    if foley and not sound.strip():
        raise ValueError(f"Describe the visible Foley contact for {shot['shot']}.")
    replaces = settings.get("foley_replaces", [])
    if (not isinstance(replaces, list) or len(replaces) > 8 or (replaces and not foley)
            or any(not isinstance(kind, str) or not re.fullmatch(r"[a-z][a-z0-9_]{0,47}", kind) for kind in replaces)):
        raise ValueError("Foley replacements must name the stock effect kinds covered by that shot.")
    seed = settings.get("seed")
    if seed is not None and (type(seed) is not int or not 0 <= seed < 2**32):
        raise ValueError("Use a 32-bit unsigned motion seed.")
    text = (storyboard.motion_prompt(shot["storyboard"], shot["animation_cut"], action.strip())
            if shot.get("storyboard") else f"{prompt} {action.strip()}")
    return {**shot, "tier": tier, "prompt": text, "speech": spoken or None,
            "allow_hold": hold, "foley": foley, "foley_prompt": sound.strip(),
            **({"foley_replaces": sorted(set(replaces))} if replaces else {}),
            **({"seed": seed} if seed is not None else {})}


def prepare(bundle, directions=None):
    bundle = Path(bundle).resolve()
    parent = bundle_plan(bundle)
    handoff = keys.motion_input(bundle)
    approved = read_json(handoff)
    keyframe_shots = {row["id"]: row for row in read_json(handoff.with_name("plan.json"))["shots"]}
    choices = read_json(Path(directions)) if directions else {}
    if set(choices) - set(keyframe_shots):
        raise ValueError("Motion directions refer to an unknown shot.")
    planned = []
    for shot in approved["shots"]:
        keyframe = keyframe_shots[shot["shot"]]
        story = {field: keyframe[field] for field in ("animation_cut", "action", "narration_anchor", "storyboard")
                 if field in keyframe}
        story.update(keys.ending_input(handoff.parent, keyframe))
        planned.append(direction({**shot, **story}, keyframe["prompt"], choices.get(shot["shot"], {})))
    plan = {"version": VERSION, "bundle_sha256": sha256(bundle / "render_plan.json"),
            "keyframes_sha256": sha256(handoff), "fps": FPS, "frames": parent["frames"],
            "shots": planned,
            "preserved_cards": approved["preserved_cards"]}
    folder = bundle / "motion" / fingerprint(plan)[:24]
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "plan.json"
    if path.exists() and read_json(path) != plan:
        raise ValueError("The saved motion plan has changed.")
    if not path.exists():
        keys.publish_file(path, metadata=plan)
    return path


def context(path):
    path = Path(path).resolve()
    plan = read_json(path)
    if (path.name != "plan.json" or path.parent.parent.name != "motion" or plan.get("version") != VERSION
            or path.parent.name != fingerprint(plan)[:24]):
        raise ValueError("Supply an intact TakeLab motion plan from a private bundle.")
    bundle = path.parents[2]
    handoff = keys.motion_input(bundle)
    if (sha256(bundle / "render_plan.json") != plan["bundle_sha256"] or sha256(handoff) != plan["keyframes_sha256"]):
        raise ValueError("The private bundle or approved keyframes changed. Prepare a new motion plan.")
    for shot in plan["shots"]:
        if shot.get("end_image"):
            endpoint = keys.ending_input(handoff.parent, {**shot, "id": shot["shot"]})
            if any(shot.get(key) != value for key, value in endpoint.items()):
                raise ValueError("The approved end frame changed. Prepare a new motion plan.")
    return bundle, path.parent, handoff.parent, plan


def profile(path, shot, stage):
    profiles = read_json(path)
    key = shot["tier"] if stage == "animate" else stage
    row = profiles.get(key)
    if not isinstance(row, dict) or any(not isinstance(row.get(name), str) or not row[name].strip()
                                       for name in ("workflow", "output_node", "engine")):
        raise ValueError(f"Configure the local ComfyUI profile for {key}.")
    fps, step = row.get("fps", FPS), row.get("frame_step", 1)
    if type(fps) is not int or not 12 <= fps <= 60 or type(step) is not int or not 1 <= step <= 16:
        raise ValueError("Choose a supported model frame rate and frame step.")
    graph = read_json(path.parent / row["workflow"])
    if "generation_size" in row:
        size = row["generation_size"]
        nodes = [node for node in graph.values() if node.get("class_type") == "LTXVImgToVideo"]
        if (stage != "animate" or len(nodes) != 1 or not isinstance(size, list) or len(size) != 2
                or any(type(value) is not int or not 64 <= value <= 1536 or value % 32 for value in size)):
            raise ValueError("A generation size needs one LTXVImgToVideo node and dimensions on the 32-pixel grid.")
        nodes[0]["inputs"].update(width=size[0], height=size[1])
    node = graph.get(row["output_node"], {})
    types = {"animate": {"SaveVideo", "VHS_VideoCombine"}, "lip-sync": {"SaveVideo", "VHS_VideoCombine"},
             "foley": {"SaveAudio", "SaveAudioAdvanced"}}
    if (node.get("class_type") not in types[stage]
            or node.get("inputs", {}).get("filename_prefix") != "__FOLIOCASE_OUTPUT__"):
        raise ValueError(f"Choose a supported output node for {stage} with the __FOLIOCASE_OUTPUT__ prefix.")
    return row, graph, fps, step


def ltx_end_frame_graph(graph):
    """Attach an ending image to the pinned native LTX graph, then drop the guide latents before decode."""
    expected = {"6": "LTXVImgToVideo", "7": "LTXVConditioning", "8": "LTXVScheduler",
                "10": "SamplerCustom", "11": "VAEDecode"}
    if any(graph.get(key, {}).get("class_type") != name for key, name in expected.items()) or set(graph) & {"14", "15", "16"}:
        raise ValueError("A reviewed end frame requires the built-in LTX first/last-frame workflow.")
    graph["14"] = {"class_type": "LoadImage", "inputs": {"image": "__FOLIOCASE_END_KEYFRAME__"}}
    graph["15"] = {"class_type": "LTXVAddGuide", "inputs": {"positive": ["7", 0], "negative": ["7", 1],
                   "vae": graph["6"]["inputs"]["vae"], "latent": ["6", 2], "image": ["14", 0],
                   "frame_idx": -1, "strength": 1.0}}
    graph["8"]["inputs"]["latent"] = ["15", 2]
    graph["10"]["inputs"].update(positive=["15", 0], negative=["15", 1], latent_image=["15", 2])
    graph["16"] = {"class_type": "LTXVCropGuides", "inputs": {"positive": ["15", 0], "negative": ["15", 1],
                   "latent": ["10", 0]}}
    graph["11"]["inputs"]["samples"] = ["16", 2]


def animation_profile(path, shot, stage):
    row, graph, fps, step = profile(path, shot, stage)
    portrait = False
    if stage == "animate":
        if shot.get("end_image") and not any(node.get("class_type") == "WanFirstLastFrameToVideo" for node in graph.values()):
            ltx_end_frame_graph(graph)
        nodes = [node["inputs"] for node in graph.values()
                 if node.get("class_type") in {"LTXVImgToVideo", "Wan22ImageToVideoLatent", "WanFirstLastFrameToVideo"}]
        if len(nodes) == 1 and shot.get("animation_cut") == "short":
            size = nodes[0]
            size["width"], size["height"] = min(size["width"], size["height"]), max(size["width"], size["height"])
            portrait = True
    return row, graph, fps, step, portrait


def animation_controls(graph):
    fields = {"LTXVImgToVideo": ("width", "height", "strength", "length"),
              "Wan22ImageToVideoLatent": ("width", "height", "length"),
              "WanFirstLastFrameToVideo": ("width", "height", "length"),
              "LTXVAddGuide": ("strength", "frame_idx"), "LTXVScheduler": ("steps", "base_shift", "max_shift"),
              "KSamplerSelect": ("sampler_name",), "SamplerCustom": ("cfg", "noise_seed"),
              "KSamplerAdvanced": ("steps", "cfg", "sampler_name", "scheduler", "noise_seed", "start_at_step", "end_at_step"),
              "KSampler": ("steps", "cfg", "sampler_name", "scheduler", "seed")}
    return {f"KSamplerAdvanced:{node_id}" if kind == "KSamplerAdvanced" else kind:
            {key: node["inputs"][key] for key in fields[kind] if key in node["inputs"]}
            for node_id, node in graph.items() if (kind := node["class_type"]) in fields}


def bind(graph, values):
    bound, used = {}, set()
    for key, node in graph.items():
        if not isinstance(node.get("inputs"), dict) or not node.get("class_type"):
            raise ValueError("Supply an API-format ComfyUI workflow.")
        inputs = {}
        for name, value in node["inputs"].items():
            if isinstance(value, str) and value.startswith("__FOLIOCASE_"):
                if value not in values:
                    raise ValueError(f"Unbound ComfyUI workflow marker: {value}.")
                used.add(value)
                value = values[value]
            inputs[name] = value
        bound[key] = {**node, "inputs": inputs}
    return bound, used


def verified_result(take):
    result = read_json(take / "result.json")
    if result["request_sha256"] != sha256(take / "request.json"):
        raise ValueError("The saved motion request has changed.")
    verify_files(take, result["files"])
    return result


def assess(take, stage, evidence):
    result = verified_result(take)
    if evidence.get("sha256") != result["files"][OUTPUT[stage]]["sha256"]:
        raise ValueError("Review the exact delivered picture or Foley SHA-256.")
    required = QA[stage]
    if stage == "animate" and (cut := (request := read_json(take / "request.json")).get("animation_cut")):
        required += ("identity_preserved", "story_action")
        if cut == "short":
            required += ("portrait_framing",)
        if "END_KEYFRAME" in request.get("inputs", {}):
            required += ("ending_preserved",)
    verdict = evidence.get("verdict")
    if verdict not in {"pass", "fail"} or (verdict == "pass" and any(evidence.get(key) is not True for key in required)):
        raise ValueError(f"Approval for {stage} requires explicit checks for {', '.join(required)}.")
    return {"evidence": evidence, "result_sha256": sha256(take / "result.json")}


def pending_review(take, stage):
    result = verified_result(take)
    if not result.get("technical") or (take / "failure.json").exists() or (take / "review.json").exists():
        raise ValueError("Only a technically verified, unreviewed take can await creator review.")
    return {"stage": stage, "reason": "Gemini unavailable", "result_sha256": sha256(take / "result.json"),
            "sha256": result["files"][OUTPUT[stage]]["sha256"]}


def failed_media(base, stage, number):
    """Return a safe diagnosis only for a confirmed failure of this exact request."""
    take = base / f"take-{number}"
    if not (take / "failure.json").is_file():
        return None
    series = base.parent if stage == "animate" else base.parent.parent
    plan = series.parent / "plan.json"
    shot = selected(read_json(plan), series.name)
    request = read_json(take / "request.json")
    failure = read_json(take / "failure.json")
    inputs = request["inputs"]
    if (failure.get("request_sha256") != sha256(take / "request.json")
            or request["plan_sha256"] != sha256(plan) or request["shot"] != shot["shot"]
            or request["stage"] != stage or request["attempt"] != number
            or (inputs["KEYFRAME"] != shot["image_sha256"] if stage == "animate" else inputs["VIDEO"][:24] != base.name)
            or any((take / name).exists() for name in ("result.json", "review.json", "pending-review.json"))):
        raise ValueError("Motion failure does not match the planned take.")
    reason = failure.get("reason", "")
    # Never print arbitrary provider errors, command lines or signed URLs.
    for prefix, advice in (
        ("An unexpected freeze", "Keep natural subject movement visible throughout the shot, without a static hold."),
        ("A black interval", "Keep the scene continuously lit without cuts or fades to black."),
        ("Motion output is too short", "Maintain continuous action for the full shot duration."),
        ("The guided picture did not deliver", "Keep motion continuous through the planned ending frame."),
        ("A motion take needs a landscape video stream close to 16:9", None),
        ("Conformed picture does not match its locked frame count and stream format", None),
        ("Could not extract the continuity review frames", None),
        ("Foley output is more than one frame shorter than the accepted picture", "Cover the complete duration of the picture."),
        ("Foley has no audible samples", "Generate clearly audible synchronized effects."),
    ):
        if reason.startswith(prefix):
            return prefix, advice
    return "Worker execution or media processing failed", None


def animation_choice(base):
    """Rank only fully reviewed animation takes from this exact motion plan.

    Takes that pass the identity and story checks come first, as before. When none does, the least flawed
    technically sound take is used so the preview can finish: it keeps its rejected review and the preview lists it
    for the creator. Only a shot whose takes all failed technically has no choice.
    """
    plan_path = base.parent.parent / "plan.json"
    shot = selected(read_json(plan_path), base.parent.name)
    if shot.get("storyboard"):
        return None
    options, fallbacks = [], []
    for number in range(1, saved_animation_attempts(base) + 1):
        take = base / f"take-{number}"
        review = take / "review.json"
        if failed_media(base, "animate", number):
            continue
        if not review.is_file() or (take / "pending-review.json").exists():
            return None
        receipt = read_json(review)
        evidence = receipt["evidence"]
        if evidence.get("verdict") != "fail" or any(type(evidence.get(key)) is not bool for key in QA["animate"]):
            return None
        if receipt != assess(take, "animate", evidence):
            raise ValueError("Animation review no longer matches its take.")
        request = read_json(take / "request.json")
        result = read_json(take / "result.json")
        qc = result["technical"]
        if (request["plan_sha256"] != sha256(plan_path) or request["shot"] != shot["shot"]
                or request["attempt"] != number or request["stage"] != "animate"
                or request["inputs"]["KEYFRAME"] != shot["image_sha256"]
                or qc["frames"] != shot["end_frame"] - shot["start_frame"] or qc["fps"] != FPS
                or qc["size"] != list(media.SIZE) or qc["time_base"] != "1/24000"
                or (qc["freeze_detected"] and not shot["allow_hold"] and not shot.get("animation_cut"))):
            raise ValueError("Animation does not match its shot or technical checks.")
        paused = bool(qc["freeze_detected"] and not shot["allow_hold"])
        issues = [key for key in QA["animate"] if not evidence[key]]
        if evidence.get("visible_text") or not issues:
            # Older reviews failed despite passing both checks only when OCR found text.
            issues.append("visible text")
        if paused:
            issues.append("still interval")
        wrong = evidence.get("wrong_identity", False) is not False or evidence.get("identity_preserved", True) is not True
        story = not shot.get("animation_cut") or (
            evidence.get("story_action") is True and evidence.get("motion") is True
            and evidence.get("identity_preserved") is True and evidence.get("portrait_framing", True) is True)
        if not wrong and story:
            rank = (paused, len(issues), not evidence["continuity"], -number)
            options.append((rank, {"attempt": number, "reason": ", ".join(issues), "sha256": evidence["sha256"],
                                   "review_sha256": sha256(review)}))
            continue
        if shot.get("animation_cut"):
            continue
        flaws = [*issues, *(["story action"] if evidence.get("story_action") is False else []),
                 *(["portrait framing"] if evidence.get("portrait_framing") is False else []),
                 *(["identity"] if wrong else [])]
        rank = (wrong, paused, evidence.get("motion") is not True, len(flaws), not evidence["continuity"], -number)
        fallbacks.append((rank, {"attempt": number, "reason": "Least flawed take: " + ", ".join(flaws),
                                 "sha256": evidence["sha256"], "review_sha256": sha256(review)}))
    chosen = options or fallbacks
    if chosen:
        return min(chosen)[1]
    if shot.get("animation_cut"):
        return None
    still = base / STILL
    if technical_failures(base) and (still / "result.json").is_file():
        result = verified_still(still, shot)
        return {"attempt": STILL, "reason": STILL_REASON, "sha256": result["files"][OUTPUT["animate"]]["sha256"],
                "review_sha256": sha256(still / "result.json")}
    return None


def technical_failures(base):
    """True when every animation take of the shot failed technically, so no take can be shown."""
    return all(failed_media(base, "animate", number) for number in range(1, MAX_ATTEMPTS + 1))


def verified_still(still, shot):
    request = read_json(still / "request.json")
    if request != {"kind": STILL, "shot": shot["shot"], "keyframe_sha256": shot["image_sha256"],
                   "frames": shot["end_frame"] - shot["start_frame"], "zoom": STILL_ZOOM}:
        raise ValueError("The keyframe still no longer matches its shot.")
    return verified_result(still)


def make_still(base, shot, keyframe):
    """Render the approved keyframe as a gentle push-in at the locked picture spec, ready for assembly."""
    if sha256(keyframe) != shot["image_sha256"]:
        raise ValueError("The approved keyframe changed before its still was made.")
    frames = shot["end_frame"] - shot["start_frame"]
    still = base / STILL
    still.mkdir(parents=True, exist_ok=True)
    request = {"kind": STILL, "shot": shot["shot"], "keyframe_sha256": shot["image_sha256"], "frames": frames,
               "zoom": STILL_ZOOM}
    keys.publish_file(still / "request.json", metadata=request)
    portrait = shot.get("animation_cut") == "short"
    width, height = (608, 1080) if portrait else media.SIZE
    length = frames + media.TAIL_FRAMES
    with tempfile.TemporaryDirectory(prefix=".still-", dir=still) as work:
        work = Path(work)
        raw, output = work / "raw.mp4", work / OUTPUT["animate"]
        progress = f"min(1,on/{max(1, length - 1)})"
        media.run_ffmpeg("-loop", 1, "-i", keyframe, "-vf",
                         f"scale=1920:1080,crop={width}:{height},scale={width * 2}:{height * 2},"
                         f"zoompan=z='1+{STILL_ZOOM}*{progress}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2'"
                         f":d={length}:s={width}x{height}:fps={FPS},format=yuv420p",
                         "-frames:v", length, "-c:v", "libx264", "-preset", "veryfast", "-crf", 16, raw, timeout=300)
        technical = media.conform_video(raw, output, frames, animate=True, allow_hold=True, portrait=portrait)
        samples = media.review_frames(output, work, frames)
        files = file_manifest(work, (OUTPUT["animate"], *samples))
        for name in files:
            (work / name).replace(still / name)
    keys.publish_file(still / "result.json", metadata={"request_sha256": sha256(still / "request.json"),
                      "technical": technical, "review_frames": samples, "files": files})
    return still / OUTPUT["animate"]


def accepted(base, stage):
    marker = base / "creator-review.json"
    if stage == "animate" and marker.exists():
        choice = animation_choice(base)
        if not choice or read_json(marker) != choice:
            raise ValueError("The animation selected for creator review has changed.")
        folder = STILL if choice["attempt"] == STILL else f"take-{choice['attempt']}"
        return base / folder / OUTPUT[stage], choice["sha256"], sha256(marker)
    limit = saved_animation_attempts(base) if stage == "animate" else MAX_ATTEMPTS
    for attempt in range(1, limit + 1):
        take = base / f"take-{attempt}"
        review_path = take / "review.json"
        pending = take / "pending-review.json"
        if pending.exists():
            record = pending_review(take, stage)
            if read_json(pending) != record:
                raise ValueError("Pending creator review no longer matches the delivered take.")
            return take / OUTPUT[stage], record["sha256"], sha256(pending)
        if not review_path.is_file():
            continue
        raw = review_path.read_bytes()
        receipt = json.loads(raw)
        if receipt["evidence"].get("verdict") != "pass":
            continue
        if receipt != assess(take, stage, receipt["evidence"]):
            raise ValueError(f"The approved {stage} review has changed.")
        return take / OUTPUT[stage], receipt["evidence"]["sha256"], hashlib.sha256(raw).hexdigest()
    shot_folder = base.parent if stage == "animate" else base.parent.parent
    raise ValueError(f"{shot_folder.name} needs a reviewed {stage} take.")


def stage_path(folder, shot, stage):
    series = folder / shot["shot"]
    animate = series / "animate"
    if stage == "animate":
        return animate, None
    raw, digest, _ = accepted(animate, "animate")
    lips = series / "lip-sync" / digest[:24]
    if stage == "lip-sync":
        if not shot["speech"]:
            raise ValueError("The selected shot has no planned solo dialogue interval.")
        return lips, raw
    if not shot["foley"]:
        raise ValueError("The selected shot has no planned Foley contact.")
    picture, sha, _ = accepted(lips, "lip-sync") if shot["speech"] else accepted(animate, "animate")
    return series / "foley" / sha[:24], picture


def selected(plan, shot_id):
    shot = next((row for row in plan["shots"] if row["shot"] == shot_id), None)
    if shot is None:
        raise ValueError("Choose a planned generated shot.")
    return shot


def attempt_limit(shot, stage):
    return WAN_RECOVERY_ATTEMPT if stage == "animate" and shot.get("animation_cut") else MAX_ATTEMPTS


def saved_animation_attempts(base):
    if (base / f"take-{WAN_RECOVERY_ATTEMPT}").exists():
        return WAN_RECOVERY_ATTEMPT
    return STORY_ANIMATION_ATTEMPTS if (base / "take-3").exists() else MAX_ATTEMPTS


def can_retry_story_animation(shot, base, previous_attempt=MAX_ATTEMPTS):
    if not shot.get("animation_cut"):
        return False
    if shot.get("end_image") and previous_attempt == STORY_ANIMATION_ATTEMPTS:
        return False  # the installed Wan 5B recovery graph accepts only an opening frame
    retry = base / f"take-{previous_attempt + 1}"
    if any((retry / name).exists() for name in ("failure.json", "review.json", "pending-review.json")):
        return False
    if failure := failed_media(base, "animate", previous_attempt):
        return bool(failure[1])
    previous = base / f"take-{previous_attempt}"
    review = previous / "review.json"
    if not review.is_file():
        return False
    receipt = read_json(review)
    evidence = receipt["evidence"]
    if receipt != assess(previous, "animate", evidence):
        raise ValueError("Animation review no longer matches its take.")
    return evidence["verdict"] == "fail" and any(
        evidence.get(field) is False for field in ("continuity", "identity_preserved", "motion", "story_action",
                                                   "portrait_framing", "ending_preserved")
    )


def require_attempt(base, stage, attempt, correction, *, limit=MAX_ATTEMPTS):
    if not 1 <= attempt <= limit or len(correction) > 400:
        raise ValueError(f"Use attempt 1 through {limit} and a correction of at most 400 characters.")
    if attempt == 1:
        if correction:
            raise ValueError("Use corrections for a failed or rejected take.")
        return
    previous = base / f"take-{attempt - 1}"
    failure = previous / "failure.json"
    review_path = previous / "review.json"
    rejected = False
    if failure.is_file():
        rejected = read_json(failure).get("request_sha256") == sha256(previous / "request.json")
    elif review_path.is_file():
        receipt = read_json(review_path)
        rejected = (receipt["evidence"].get("verdict") == "fail" and receipt == assess(previous, stage, receipt["evidence"]))
    if not correction.strip() or not rejected:
        raise ValueError("The next take requires a confirmed failure or rejection and a correction.")


def submit(take, request, graph, inputs, node, stage, port, wait):
    kind = "audio" if stage == "foley" else "video"
    with requests.Session() as session:
        comfy = ComfyUI(port, session)
        job = take / "job.json"
        if not job.exists():
            starting = take / "submitting"
            if starting.exists():
                raise ValueError("Submission is unresolved. Check this prompt in the local ComfyUI queue.")
            for key, (path, mime) in inputs.items():
                raw = path.read_bytes()
                if hashlib.sha256(raw).hexdigest() != request["inputs"][key]:
                    raise ValueError("A media input changed before upload.")
                comfy.upload(f"foliocase-{request['inputs'][key]}{path.suffix}", raw, mime)
            try:
                starting.touch(exist_ok=False)
            except FileExistsError:
                raise ValueError("This take is being submitted. Repeat the same request to resume.") from None
            keys.publish_file(job, metadata={"prompt_id": comfy.submit(graph)})
        return comfy.output(read_json(job)["prompt_id"], node, kind, wait)


def render(path, shot_id, stage, profiles, *, port=8188, wait=300, attempt=1, correction="", alternate_profiles=None,
           wan_profiles=None, wan_flf_profiles=None):
    if stage not in STAGES or not 1 <= port <= 65535 or not 1 <= wait <= 1800:
        raise ValueError("Choose a supported stage, loopback port and wait time.")
    bundle, folder, keyframes, plan = context(path)
    shot = selected(plan, shot_id)
    base, picture = stage_path(folder, shot, stage)
    correction = correction.strip()
    require_attempt(base, stage, attempt, correction, limit=attempt_limit(shot, stage))
    profile_path = Path(profiles).resolve()
    render_shot = shot
    guided = stage == "animate" and bool(shot.get("end_image"))
    if guided and wan_flf_profiles:
        profile_path = Path(wan_flf_profiles).resolve()
        render_shot = {**shot, "tier": "wan_flf"}
    elif attempt == WAN_RECOVERY_ATTEMPT:
        if wan_profiles is None:
            raise ValueError("Install the Wan recovery profile before rendering this take.")
        profile_path = Path(wan_profiles).resolve()
        render_shot = {**shot, "tier": "wan_recovery"}
    elif stage == "animate" and attempt > 1 and shot.get("animation_cut"):
        failure = failed_media(base, stage, 1)
        if attempt == STORY_ANIMATION_ATTEMPTS or (failure and failure[0] == "An unexpected freeze"):
            same_request = base / f"take-{attempt}" / "request.json"
            if same_request.exists():
                retry_tier = read_json(same_request)["tier"]
            elif not guided and "hero_14b" in read_json(profile_path):
                retry_tier = "hero_14b"
            elif alternate_profiles and shot["tier"] == "narration_fast":
                retry_tier = "narration_detail"
            else:
                retry_tier = shot["tier"]
            render_shot = {**shot, "tier": retry_tier}
            if retry_tier == "narration_detail" and alternate_profiles:
                profile_path = Path(alternate_profiles).resolve()
    row, graph, fps, step, portrait = animation_profile(profile_path, render_shot, stage)
    frames = shot["end_frame"] - shot["start_frame"]
    take = base / f"take-{attempt}"
    take.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".stage-", dir=take) as work:
        work = Path(work)
        inputs = {"KEYFRAME": (keyframes / shot["image"], "image/png")} if stage == "animate" else {"VIDEO": (picture, "video/mp4")}
        if guided:
            inputs["END_KEYFRAME"] = (keyframes / shot["end_image"], "image/png")
        if stage == "lip-sync":
            voice = work / "dialogue.wav"
            media.dialogue_slice(bundle / "input" / "voice.wav", voice, shot)
            inputs["AUDIO"] = (voice, "audio/wav")
        hashes = {key: sha256(file) for key, (file, _) in inputs.items()}
        if stage == "animate" and hashes["KEYFRAME"] != shot["image_sha256"]:
            raise ValueError("The approved keyframe changed before submission.")
        if guided and hashes["END_KEYFRAME"] != shot["end_image_sha256"]:
            raise ValueError("The approved end frame changed before submission.")
        if stage != "animate" and hashes["VIDEO"][:24] != base.name:
            raise ValueError("The approved input picture changed before submission.")
        request = {"version": VERSION, "plan_sha256": sha256(folder / "plan.json"), "shot": shot_id, "stage": stage,
                   "tier": render_shot["tier"], "attempt": attempt, "inputs": hashes, "engine": row["engine"],
                   "workflow_sha256": fingerprint(graph), "node": row["output_node"], "fps": fps, "step": step,
                   "port": port, "correction": correction}
        if stage == "animate" and shot.get("animation_cut"):
            request["animation_cut"] = shot["animation_cut"]
        if stage == "animate" and "seed" in shot:
            request["seed"] = (shot["seed"] + attempt - 1) % 2**32
        duration = frames + (12 if stage == "animate" and not guided else 0)
        if not guided and attempt > 1 and (base / "take-1" / "failure.json").exists():
            diagnosis, _ = failed_media(base, stage, 1)
            if diagnosis == "Motion output is too short" or diagnosis.startswith("Foley output is more than"):
                duration += FPS // 2
                request["duration_frames"] = duration
        native = (duration * fps + FPS - 1) // FPS
        native = 1 + (native - 1 + step - 1) // step * step
        if guided:
            native = max(9, native)
        prompts = {"animate": shot["prompt"],
                   "lip-sync": "Match the original visible character's mouth to the supplied solo dialogue and preserve staging.",
                   "foley": shot["foley_prompt"] + " Literal synchronized effects only. No music or speech."}
        prompt = " ".join(filter(None, (prompts[stage], correction)))
        values = {"__FOLIOCASE_PROMPT__": prompt, "__FOLIOCASE_NEGATIVE__": "music, singing, speech, voices" if stage == "foley" else "",
                  "__FOLIOCASE_FPS__": fps, "__FOLIOCASE_FRAMES__": native,
                  "__FOLIOCASE_SECONDS__": native / fps if stage == "animate" else duration / FPS,
                  "__FOLIOCASE_SEED__": request.get("seed", int(fingerprint(request)[:8], 16)),
                  "__FOLIOCASE_OUTPUT__": f"foliocase-{fingerprint(request)[:24]}",
                  **{f"__FOLIOCASE_{key}__": f"foliocase-{hashes[key]}{file.suffix}" for key, (file, _) in inputs.items()}}
        bound, used = bind(graph, values)
        required = {"OUTPUT", *inputs}
        required.update({"PROMPT", "FRAMES", "FPS", "SEED"} if stage == "animate" else
                        {"PROMPT", "NEGATIVE", "SECONDS"} if stage == "foley" else set())
        if any(f"__FOLIOCASE_{key}__" not in used for key in required):
            raise ValueError(f"The {stage} graph must bind: {', '.join(sorted(required))}.")
        if stage == "lip-sync" and attempt > 1 and not ({"__FOLIOCASE_PROMPT__", "__FOLIOCASE_SEED__"} & used):
            previous = read_json(base / f"take-{attempt - 1}" / "request.json")
            if previous["workflow_sha256"] == request["workflow_sha256"]:
                raise ValueError("Adjust the lip-sync graph before retrying a take without a prompt or seed control.")
        request_path = take / "request.json"
        try:
            with request_path.open("x", encoding="utf-8") as stream:
                json.dump(request, stream, ensure_ascii=False, indent=2)
        except FileExistsError:
            if read_json(request_path) != request:
                raise ValueError("This take belongs to different inputs or a different graph.") from None
        if (take / "result.json").is_file():
            verified_result(take)
            return take / OUTPUT[stage]
        if (take / "failure.json").is_file():
            raise ValueError("This take has a confirmed failure. Use a corrective take.")
        try:
            raw = submit(take, request, bound, inputs, row["output_node"], stage, port, wait)
            source = work / "raw"
            source.write_bytes(raw)
            output = work / OUTPUT[stage]
            if stage == "foley":
                technical = media.conform_foley(source, output, frames, work)
                samples = {}
            else:
                # In a story cut a short still interval is for the reviewer to judge, not a technical failure.
                technical = media.conform_video(source, output, frames, animate=stage == "animate",
                                               allow_hold=shot["allow_hold"], **({"portrait": True} if portrait else {}),
                                               **({"end_guided_frames": native} if guided else {}),
                                               **({"tolerate_freeze": True} if stage == "animate" and shot.get("animation_cut") else {}))
                samples = media.review_frames(output, work, frames)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
            if stage == "animate" and (work / "raw").exists():
                rejected = media.RejectedPicture("decode", "FFmpeg could not conform the completed animation.")
                keys.publish_file(take / "failure.json", metadata={"request_sha256": sha256(request_path),
                                  "reason": str(rejected), "code": rejected.code})
                raise rejected from None
            keys.publish_file(take / "failure.json", metadata={"request_sha256": sha256(request_path), "reason": str(error)})
            raise
        except ExecutionError as error:
            keys.publish_file(take / "failure.json", metadata={"request_sha256": sha256(request_path), "reason": str(error)})
            raise
        except ValueError as error:
            if (work / "raw").exists():
                keys.publish_file(take / "failure.json", metadata={"request_sha256": sha256(request_path), "reason": str(error),
                                  **({"code": error.code} if isinstance(error, media.RejectedPicture) else {})})
            raise
        context(path)  # Re-check the approved frame and voice before recording the candidate.
        if stage_path(folder, shot, stage)[0] != base:
            raise ValueError("The accepted input picture changed during rendering. Start this stage from the current review.")
        files = file_manifest(work, (OUTPUT[stage], *samples))
        for name in files:
            (work / name).replace(take / name)
        result = {"request_sha256": sha256(request_path), "technical": technical, "review_frames": samples, "files": files}
        if stage == "animate":
            result["generation"] = {"engine": row["engine"], "fps": fps, "native_frames": native,
                                    "inputs": hashes, "controls": animation_controls(bound)}
        keys.publish_file(take / "result.json", metadata=result)
    return take / OUTPUT[stage]


def review(path, shot_id, stage, attempt, evidence):
    _, folder, _, plan = context(path)
    shot = selected(plan, shot_id)
    if stage not in STAGES or not 1 <= attempt <= attempt_limit(shot, stage):
        raise ValueError("Choose a supported stage and take number.")
    base, _ = stage_path(folder, shot, stage)
    take = base / f"take-{attempt}"
    receipt = assess(take, stage, read_json(Path(evidence)))
    keys.publish_file(take / "review.json", metadata=receipt)
    return take / "review.json"


def assembly_input(path):
    bundle, folder, _, plan = context(path)
    parent = bundle_plan(bundle)
    tracks = []
    for shot in plan["shots"]:
        stage = "lip-sync" if shot["speech"] else "animate"
        base, _ = stage_path(folder, shot, stage)
        video, digest, review_sha = accepted(base, stage)
        item = {"kind": "motion", "shot": shot["shot"], "tier": shot["tier"], "start_frame": shot["start_frame"],
                "end_frame": shot["end_frame"], "picture": video.relative_to(folder).as_posix(),
                "picture_sha256": digest, "review_sha256": review_sha}
        if shot["foley"]:
            base, _ = stage_path(folder, shot, "foley")
            audio, audio_sha, audio_review = accepted(base, "foley")
            item.update(foley=audio.relative_to(folder).as_posix(), foley_sha256=audio_sha, foley_review_sha256=audio_review,
                        foley_start_sample=shot["start_frame"] * SAMPLES_PER_FRAME)
            if shot.get("foley_replaces"):
                item["foley_replaces"] = shot["foley_replaces"]
        tracks.append(item)
    cards = [{"kind": "preserved_card", **card} for card in plan["preserved_cards"]]
    payload = {"version": VERSION, "plan_sha256": sha256(folder / "plan.json"), "bundle_sha256": plan["bundle_sha256"],
               "fps": FPS, "frames": plan["frames"], "sample_rate": SAMPLE_RATE,
               "voice_sha256": parent["files"]["voice.wav"]["sha256"],
               "source_picture_sha256": parent["files"].get("picture.mp4", {}).get("sha256"),
               "shots": sorted([*tracks, *cards], key=lambda row: row["start_frame"])}
    manifest = folder / f"assembly-input-{fingerprint(payload)[:24]}.json"
    if manifest.exists() and read_json(manifest) != payload:
        raise ValueError("The saved assembly handoff has changed.")
    if not manifest.exists():
        keys.publish_file(manifest, metadata=payload)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    prepare_parser = commands.add_parser("plan")
    prepare_parser.add_argument("bundle", type=Path)
    prepare_parser.add_argument("--directions", type=Path)
    for mode in ("render", "review", "assembly-input"):
        child = commands.add_parser(mode)
        child.add_argument("plan", type=Path)
        if mode in {"render", "review"}:
            child.add_argument("--shot", required=True)
            child.add_argument("--stage", choices=STAGES, default="animate")
            child.add_argument("--attempt", type=int, default=1)
        if mode == "render":
            child.add_argument("--profiles", required=True, type=Path)
            child.add_argument("--port", type=int, default=8188)
            child.add_argument("--wait", type=int, default=300)
            child.add_argument("--correction", default="")
        if mode == "review":
            child.add_argument("--evidence", required=True, type=Path)
    args = parser.parse_args()
    try:
        if args.command == "plan":
            result = prepare(args.bundle, args.directions)
        elif args.command == "render":
            require_media_tools()
            result = render(args.plan, args.shot, args.stage, args.profiles, port=args.port, wait=args.wait,
                            attempt=args.attempt, correction=args.correction)
        elif args.command == "review":
            result = review(args.plan, args.shot, args.stage, args.attempt, args.evidence)
        else:
            result = assembly_input(args.plan)
    except (OSError, ValueError, KeyError, AttributeError, subprocess.SubprocessError, requests.RequestException) as error:
        parser.exit(1, f"TakeLab motion: {error}\n")
    print(result)


if __name__ == "__main__":
    main()
