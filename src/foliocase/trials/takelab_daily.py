"""Run a bounded, resumable TakeLab scene and save a private daily M2 preview."""

import base64
from contextlib import contextmanager
import json
import os
from pathlib import Path
import re
import tempfile

import requests

from foliocase.services import cost_receipt as cost
from foliocase.trials import takelab, takelab_cloud as cloud, takelab_keyframes as keys, takelab_motion as motion
from foliocase.video.motion import takelab_media as media


class SceneState:
    def __init__(self, episode, scene, *, source=""):
        self.client, self.bucket = cloud.r2(), os.environ["R2_BUCKET"]
        self.prefix = f"takelab/{episode}/scene-{scene}/"
        self.pointer = self.prefix + "daily-state.json"
        self.state = None
        self.recovery_state = None
        self.source = source

    def resume(self, seed=""):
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
        if self.source and receipt.get("source") and receipt["source"] != self.source:
            return None
        if receipt.get("hold"):
            if seed and seed != state and seed != self.recovery_state and seed.startswith(self.prefix):
                self.recovery_state = seed
                self.save(seed)
                return seed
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
    def bundle(self):
        with tempfile.TemporaryDirectory(prefix="foliocase-takelab-daily-") as directory:
            work = Path(directory)
            archive, bundle = work / "state.zip", work / "bundle"
            if self.client.head_object(Bucket=self.bucket, Key=self.state)["ContentLength"] > cloud.MAX_ARCHIVE:
                raise ValueError("The daily state exceeds the hosted scene archive limit.")
            self.client.download_file(self.bucket, self.state, str(archive))
            cloud.unpack(archive, bundle, self.state)
            yield bundle, work

    def dispatch(self, step, worker=None, **values):
        request = cloud.parse_request(json.dumps({"step": step, "state": self.state or "", **values}))
        try:
            saved = cloud.dispatch(request, worker)
        except cloud.HostedShotError as error:
            self.save(error.state, hold=True)
            raise
        self.save(saved)


def review_media(model, prompt, assets, fields):
    if sum(path.stat().st_size for path, _ in assets) > 12 * 1024**2:
        raise ValueError("TakeLab review media exceeds the inline audit limit.")
    parts = [{"text": prompt}]
    for path, mime in assets:
        parts.append({"inline_data": {"mime_type": mime, "data": base64.b64encode(path.read_bytes()).decode("ascii")}})
    schema = {"type": "object", "properties": {"text": {"type": "array", "items": {"type": "string"}},
               **{field: {"type": "boolean"} for field in fields}}, "required": ["text", *fields]}
    row = cost.text_attempt("Gemini", model)
    response = requests.post(f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
                             headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"].strip()},
                             json={"contents": [{"parts": parts}], "generationConfig": {
                                 "responseMimeType": "application/json", "responseJsonSchema": schema,
                                 "maxOutputTokens": 2048, "temperature": 0}}, timeout=(15, 120))
    if not response.ok:
        raise ValueError(f"Gemini could not audit the TakeLab shot (HTTP {response.status_code}).")
    payload = response.json()
    usage = payload.get("usageMetadata", {})
    cost.tokens(row, usage.get("promptTokenCount"), usage.get("candidatesTokenCount"), prompt=prompt)
    response_parts = payload["candidates"][0]["content"]["parts"]
    report = json.loads("".join(part.get("text", "") for part in response_parts if not part.get("thought")))
    if (not isinstance(report, dict) or not isinstance(report.get("text"), list)
            or not all(isinstance(line, str) for line in report["text"])
            or any(type(report.get(field)) is not bool for field in fields)):
        raise ValueError("Gemini returned incomplete TakeLab review evidence.")
    return report


def keyframe_step(state, shot_id, model, worker):
    with state.bundle() as (bundle, _):
        folder, plan = keys.prepare(bundle)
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
        if not pending and (ready or any((take / "failure.json").is_file() for _, take in attempts)):
            raise ValueError(f"{shot_id} is held by its previous take. Inspect the saved state before retrying.")
        attempt = max(pending, default=1)
    if not pending:
        state.dispatch("keyframe", worker, shot=shot_id)
    with state.bundle() as (bundle, _):
        folder, plan = keys.prepare(bundle)
        shot, take = keys.attempt_folder(folder, plan, shot_id, attempt)
        result = keys.verified_candidate(take)
        if result["references"]:
            raise ValueError(f"{shot_id} needs the configured identity review for its supplied character references.")
        report = review_media(model, "Review this generated keyframe against the following shot. Transcribe accidental "
                              "visible text in text (empty array if none). Set visual true only if staging and main "
                              f"story action match and there are no obvious visual defects. Shot: {shot['prompt']}",
                              [(take / "keyframe.png", "image/png")], ("visual",))
    state.dispatch("review-keyframe", shot=shot_id, attempt=attempt, evidence=json.dumps({"image_sha256": result["image_sha256"],
                   "ocr": {"engine": model, "text": report["text"]},
                   "visual": {"engine": model, "verdict": "pass" if report["visual"] else "fail"}}))
    if not report["visual"] or any(line.strip() for line in report["text"]):
        state.save(state.state, hold=True)
        raise ValueError(f"Automated keyframe review held {shot_id}. See state {state.state}.")


def motion_step(state, shot_id, stage, model, worker):
    with state.bundle() as (bundle, _):
        path = cloud.motion_plan(bundle)
        shot = motion.selected(takelab.read_json(path), shot_id)
        base, _ = motion.stage_path(path.parent, shot, stage)
        take = base / "take-1"
        exists = (take / "result.json").exists()
        if any((base / f"take-{attempt}" / "review.json").exists() for attempt in range(1, motion.MAX_ATTEMPTS + 1)):
            motion.accepted(base, stage)
            return
    if not exists:
        state.dispatch("motion", worker, shot=shot_id, stage=stage)
    with state.bundle() as (bundle, work):
        path = cloud.motion_plan(bundle)
        shot = motion.selected(takelab.read_json(path), shot_id)
        base, upstream = motion.stage_path(path.parent, shot, stage)
        take = base / "take-1"
        exact = take / motion.OUTPUT[stage]
        result = motion.verified_result(take)
        checks = motion.QA[stage]
        if stage == "animate":
            _, _, reference, _ = motion.context(path)
            assets = [(reference / shot["image"], "image/png"), (exact, "video/mp4")]
            direction = shot["prompt"] + ". Compare the video to the approved reference and check the motion."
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
                              f"List accidental readable text in text. {direction}", assets, checks)
    approved = all(report[field] for field in checks) and not any(line.strip() for line in report["text"])
    evidence = {"sha256": result["files"][exact.name]["sha256"], "engine": model, "verdict": "pass" if approved else "fail",
                **{field: report[field] for field in checks}}
    state.dispatch("review-motion", shot=shot_id, stage=stage, evidence=json.dumps(evidence))
    if not approved:
        state.save(state.state, hold=True)
        raise ValueError(f"Automated {stage} review held {shot_id}. See state {state.state}.")


def run(episode, worker):
    model = os.environ.get("TAKELAB_DAILY_REVIEW_MODEL", "").strip()
    if not re.fullmatch(r"gemini-[A-Za-z0-9.-]+", model) or not os.environ.get("GEMINI_API_KEY", "").strip():
        raise ValueError("Set TAKELAB_DAILY_REVIEW_MODEL and GEMINI_API_KEY before the daily pilot.")
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode):
        raise ValueError("Daily TakeLab needs an eligible buffered episode ID from M2 preflight.")
    scene = int(os.environ.get("TAKELAB_DAILY_SCENE", "1"))
    limit = int(os.environ.get("TAKELAB_DAILY_MAX_SHOTS", "12"))
    if scene < 1 or not 1 <= limit <= 60:
        raise ValueError("Choose a positive daily scene and a shot cap between 1 and 60.")
    directions = json.loads(os.environ.get("TAKELAB_DAILY_DIRECTIONS") or "{}").get(episode, {})
    cost.start("m2-takelab-daily", "preview")
    cost.bind(episode)
    state = SceneState(episode, scene, source=os.environ.get("TAKELAB_DAILY_SOURCE", ""))
    seed = os.environ.get("TAKELAB_DAILY_SEED_STATE", "").strip()
    if not state.resume(seed):
        if seed and seed != state.recovery_state and seed.startswith(state.prefix):
            state.recovery_state = seed
            state.save(seed)
        else:
            state.dispatch("capture", episode=episode, scene=scene)
    with state.bundle() as (bundle, _):
        _, plan = keys.prepare(bundle)
        shots = plan["shots"]
        planned = list((bundle / "motion").glob("*/plan.json"))
        if not shots or len(shots) > limit:
            raise ValueError(f"The daily scene has {len(shots)} generated shots. Set a suitable scene and shot cap.")
        if any(shot["character_ids"] for shot in shots):
            raise ValueError("The daily scene requires character reference scoring. Use a scene without required reference IDs.")
    for shot in shots:
        keyframe_step(state, shot["id"], model, worker)
    if not planned:
        state.dispatch("plan-motion", evidence=json.dumps(directions))
    with state.bundle() as (bundle, _):
        motion_shots = takelab.read_json(cloud.motion_plan(bundle))["shots"]
    for shot in motion_shots:
        for stage in ["animate", *(["lip-sync"] if shot["speech"] else []), *(["foley"] if shot["foley"] else [])]:
            motion_step(state, shot["shot"], stage, model, worker)
    state.dispatch("preview")
