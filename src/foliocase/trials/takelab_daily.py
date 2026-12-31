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
from foliocase.trials import takelab_creator_review as creator
from foliocase.video.motion import takelab_media as media


REVIEW_BACKOFF = (5, 15, 30, 60)
REVIEW_BUDGET_SECONDS = 300
REVIEW_RETRY_STATUSES = {408, 429, 500, 502, 503, 504}


class ReviewUnavailable(ValueError):
    """Transient provider errors exhausted the retry budget."""


def motion_failures(base, shot_id, stage):
    failures = {}
    limit = motion.saved_animation_attempts(base) if stage == "animate" else motion.MAX_ATTEMPTS
    for number in range(1, limit + 1):
        if failure := motion.failed_media(base, stage, number):
            reason, correction = failure
            line = f"{shot_id} {stage} take {number} excluded. {reason}. {correction or 'Check worker and graph logs.'}"
            print(f"[TakeLab] {line}", flush=True)
            if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                with open(summary, "a", encoding="utf-8") as report:
                    print(f"- {line}", file=report)
            failures[number] = correction
    return failures


def recoverable_motion(path, *, use_wan=False):
    _, folder, _, plan = motion.context(path)
    for stage in motion.STAGES:
        for shot in plan["shots"]:
            if (stage == "lip-sync" and not shot["speech"]) or (stage == "foley" and not shot["foley"]):
                continue
            base, _ = motion.stage_path(folder, shot, stage)
            if ((base / "creator-review.json").exists() or any(base.glob("take-*/pending-review.json"))
                    or any(takelab.read_json(p)["evidence"]["verdict"] == "pass" for p in base.glob("take-*/review.json"))):
                motion.accepted(base, stage)
                continue
            failures = motion_failures(base, shot["shot"], stage)
            if failures.get(1) and not (base / "take-2").exists() and stage != "lip-sync":
                return True
            if stage == "animate" and failures and (not (base / "take-2").exists()
                                                     or not shot.get("animation_cut") and motion.technical_failures(base)):
                return True  # a generic retry, or the keyframe still, lets the scene go on
            return stage == "animate" and (
                motion.animation_choice(base) is not None or motion.can_retry_story_animation(shot, base)
                or use_wan and motion.can_retry_story_animation(shot, base, motion.STORY_ANIMATION_ATTEMPTS)
            )
    return False


INVALID_IMAGE_CORRECTION = "Render a complete, nonblank scene with visible subjects and clear lighting."
RETRY_ANIMATION_CORRECTION = "Render the same action again with steady, natural motion throughout the shot."


def invalid_image_attempt(folder, plan, shot_id):
    shot, _ = keys.attempt_folder(folder, plan, shot_id, 1)
    for number in range(keys.attempt_limit(shot), 0, -1):
        _, take = keys.attempt_folder(folder, plan, shot_id, number)
        if not take.exists():
            continue
        failure = take / "failure.json"
        if (failure.is_file() and not (take / "keyframe.json").exists()
                and takelab.read_json(failure).get("invalid_image") is True and keys.retryable(take)):
            return number
        break
    return 0


class SceneState:
    daily_preview = False
    cast_references = None
    use_wan = False
    use_wan_flf = False
    batch_worker = None
    wan_correction = ""

    def __init__(self, episode, scene, *, source="", checkpoint="daily-state"):
        self.client, self.bucket = cloud.r2(), os.environ["R2_BUCKET"]
        self.prefix = f"takelab/{episode}/scene-{scene}/"
        self.pointer = self.prefix + checkpoint + ".json"
        self.state = None
        self.recovery_state = None
        self.source = source

    def receipt(self):
        try:
            result = self.client.get_object(Bucket=self.bucket, Key=self.pointer)
        except self.client.exceptions.ClientError as error:
            if error.response["Error"]["Code"] in {"NoSuchKey", "404", "NotFound"}:
                return None
            raise
        with result["Body"] as body:
            return json.loads(body.read(4096))

    def resume(self, seed="", *, retry_shot=""):
        receipt = self.receipt()
        if receipt is None:
            return None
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
            with self.bundle(state) as (bundle, work):
                if (self.daily_preview and self.source and receipt.get("source") == self.source
                        and refresh_story_choice(bundle, work)):
                    self.save(cloud.publish(self.client, self.bucket, bundle, work, state))
                    return self.state
                if list((bundle / "motion").glob("*/plan.json")):
                    if (self.daily_preview and self.source and receipt.get("source") == self.source
                            and recoverable_motion(cloud.motion_plan(bundle), use_wan=self.use_wan)):
                        self.state = state
                        return state
                else:
                    folder, plan = keys.prepare(bundle)
                    for shot in plan["shots"]:
                        limit = keys.attempt_limit(shot)
                        _, take = keys.attempt_folder(folder, plan, shot["id"], limit)
                        if (take.parent / "creator-review.json").exists():
                            continue
                        if self.daily_preview and self.source and receipt.get("source") == self.source:
                            failed = invalid_image_attempt(folder, plan, shot["id"])
                            if failed and (failed < limit or creator.select(folder, shot, exhausted=True)):
                                self.state = state
                                return state
                        if (take / "review.json").is_file() and keys.retryable(take):
                            describe_rejection(shot["id"], limit, takelab.read_json(take / "review.json"))
                            if (self.daily_preview and self.source and receipt.get("source") == self.source
                                    and creator.select(folder, shot, exhausted=True)):
                                self.state = state
                                return state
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
        if step == "keyframe" and self.cast_references:
            with self.bundle() as (bundle, work):
                folder, plan = keys.prepare(bundle)
                attempt, correction = values.get("attempt", 1), values.get("correction", "")
                shot, _ = keys.attempt_folder(folder, plan, values["shot"], attempt)
                references = keys.drive_references(shot["character_ids"], self.cast_references)
                if references:
                    keys.render_with_portraits(bundle, values["shot"], references, attempt=attempt, correction=correction)
                    self.save(cloud.publish(self.client, self.bucket, bundle, work, self.state))
                    print(f"[TakeLab] {values['shot']} take {attempt} rendered with "
                          f"{len(references)} Drive portraits.", flush=True)
                    return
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
    raise ReviewUnavailable(f"Gemini could not audit the TakeLab shot with {engine} ({reason}). "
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


def retry_direction(receipts, *, recovery=False):
    """Keep the latest review detail and change staging for recurring defects."""
    latest = receipts[-1]
    suggestion = latest["evidence"].get("correction", "").strip()
    issues = set(latest["issues"])
    previous = {issue for receipt in receipts[:-1] for issue in receipt["issues"]}
    if "Visible text" in issues and (recovery or "Visible text" in previous):
        direction = ("Replace patterned panels and busy scenery with a plain, softly blurred matte background "
                     "in the original palette. Keep surfaces unmarked. Preserve cast, action, camera and lighting.")
    elif any(issue.startswith("Identity score") for issue in issues & previous):
        direction = "Keep faces clear and unobstructed. Match each reference portrait, clothing and hairstyle exactly."
    elif "Visual audit failed" in issues & previous:
        direction = "Simplify the composition around the required action. Separate overlapping subjects and remove distracting props."
    else:
        return suggestion
    return f"{direction} {suggestion}".strip()[:400]


def recover_keyframe(state, shot, correction, worker, *, automatic=False, follow_up=False):
    """Fork the held archive. Keep the daily pointer unchanged until the replacement is saved."""
    with state.bundle() as (bundle, work):
        if list((bundle / "motion").glob("*/plan.json")):
            raise ValueError("A planned motion scene cannot be retried as a keyframe.")
        folder, plan = keys.prepare(bundle)
        planned, _ = keys.attempt_folder(folder, plan, shot, 1)
        keys.require_storyboard(planned)
        limit = keys.attempt_limit(planned)
        if (folder / shot / "creator-review.json").exists():
            raise ValueError("This shot is already selected for creator review.")
        receipts = []
        for attempt in range(1, limit + 1):
            _, take = keys.attempt_folder(folder, plan, shot, attempt)
            if (take / "failure.json").exists() or not (take / "review.json").is_file() or not keys.retryable(take):
                raise ValueError(f"{shot} needs a full set of rejected keyframes for recovery.")
            candidate = keys.verified_candidate(take)
            if (candidate["shot"] != shot or candidate["attempt"] != attempt
                    or candidate["plan_sha256"] != takelab.sha256(folder / "plan.json")):
                raise ValueError("The rejected keyframe belongs to a different shot or plan.")
            receipt = takelab.read_json(take / "review.json")
            receipts.append(receipt)
            describe_rejection(shot, attempt, receipt)
        direction = correction or retry_direction(receipts, recovery=True)
        if not direction or len(direction) > 400 or "\0" in direction:
            raise ValueError("Supply a targeted takelab_correction of up to 400 characters.")
        prior = takelab.read_json(take / "request.json")
        marker = take.parent / "recovery.json"
        previous = takelab.read_json(marker) if marker.exists() else {}
        if follow_up:
            if not previous.get("automatic") or previous.get("follow_up"):
                raise ValueError(f"{shot} has no unused automatic follow-up.")
            guidance = "Follow the storyboard and match each required character to their own reference portrait. "
            if len(guidance) + len(direction) <= 400:
                direction = guidance + direction
        if (correction or previous) and direction == prior.get("correction"):
            if automatic:
                # The latest audit can repeat the same instruction verbatim.
                direction = ("Recompose from scratch around the required subject and action. " + direction)[:400]
            else:
                raise ValueError("That direction was already tried. Supply a different takelab_correction.")
        # Advance only the replacement seed. Reopening the same fork must reproduce it exactly.
        previous_seed = prior.get("seed", keys.take_seed(plan, shot, attempt, folder))
        seed = (previous_seed + 1) % 2**32
        replacement = {"seed": seed, "correction": direction}
        if automatic or previous.get("automatic"):
            replacement["automatic"] = True
        if follow_up or previous.get("follow_up"):
            replacement["follow_up"] = True
        takelab.write_json(marker, replacement)
        print(f"[TakeLab] {shot} replacement seed {seed} (previous {previous_seed}).", flush=True)
        # Only the scratch copy changes. The original R2 archive retains all rejected takes.
        take.rename(work / "rejected-take")
        parent = cloud.publish(state.client, state.bucket, bundle, work, state.state)
    state.state = parent
    state.dispatch("keyframe", worker, shot=shot, attempt=limit, correction=direction)


def recovery_scenes(selector, sources):
    scene_ids = {str(row["scene"]): row["scene"] for row in sources if row["cut"] == "long"}
    scene_ids["short"] = next(row["scene"] for row in sources if row["cut"] == "short")
    if selector in {"all", "follow-up"}:
        return set(scene_ids.values())
    requested = {part.strip() for part in selector.split(",")}
    if requested - scene_ids.keys():
        raise ValueError("Select existing Long scene numbers or short from this episode.")
    return {scene_ids[part] for part in requested}


def held_keyframe(state, receipt, requested, *, follow_up=False):
    """Identify a saved rejection or a replacement which still needs its audit."""
    with state.bundle(receipt["state"]) as (bundle, _):
        if list((bundle / "motion").glob("*/plan.json")):
            return {"status": "motion checkpoint", "detail": "Use the saved animation review for this cut."}
        folder, plan = keys.prepare(bundle)
        for shot in plan["shots"]:
            shot_id = shot["id"]
            if requested and requested != shot_id:
                continue
            base = folder / shot_id
            if (base / "creator-review.json").is_file():
                continue
            limit = keys.attempt_limit(shot)
            takes = [keys.attempt_folder(folder, plan, shot_id, n)[1] for n in range(1, limit + 1)]
            marker = base / "recovery.json"
            last = takes[-1]
            pending = ((last / "keyframe.json").is_file() and not (last / "review.json").exists()
                       and not (last / "failure.json").exists())
            if marker.is_file() and pending and (not follow_up or takelab.read_json(marker).get("follow_up")):
                return {"status": "saved replacement", "shot": shot_id}
            if receipt.get("hold") and all((take / "keyframe.json").is_file()
                                           and (take / "review.json").is_file()
                                           and not (take / "failure.json").exists()
                                           and keys.retryable(take) for take in takes):
                review = takelab.read_json(last / "review.json")
                diagnostics = {"shot": shot_id, "issues": review["issues"], "missing": review["missing"],
                               "correction": review["evidence"].get("correction", "")}
                recovery = takelab.read_json(marker) if marker.is_file() else {}
                tried = recovery.get("automatic") is True
                if follow_up:
                    if not tried:
                        continue
                    if not recovery.get("follow_up") and diagnostics["correction"].strip():
                        return {"status": "follow-up ready", **diagnostics}
                    if recovery.get("follow_up"):
                        diagnostics["detail"] = "The automatic follow-up for this shot has already been used."
                return {"status": "manual direction required" if tried else "rejected keyframe", **diagnostics}
        status = "no eligible keyframe" if receipt.get("hold") else "not held"
        return {"status": status}


def recover_held_keyframe(state, model, worker, *, requested, correction, report, follow_up=False):
    receipt = state.receipt()
    if not receipt:
        report["status"] = "no checkpoint"
        return
    state.validate(receipt["state"])
    report["state"] = receipt["state"]
    if receipt.get("source") != state.source:
        report["status"] = "source changed"
        return
    report.update(held_keyframe(state, receipt, requested, follow_up=follow_up))
    if report["status"] == "manual direction required" and requested and correction:
        report["status"] = "rejected keyframe"
    if report["status"] not in {"rejected keyframe", "saved replacement", "follow-up ready"}:
        return
    state.state, state.recovery_state = receipt["state"], receipt.get("recovery_state")
    shot = report["shot"]
    if report["status"] in {"rejected keyframe", "follow-up ready"}:
        try:
            if follow_up:
                recover_keyframe(state, shot, report["correction"].strip(), worker, automatic=True, follow_up=True)
            else:
                recover_keyframe(state, shot, correction, worker, automatic=not requested)
        except cloud.HostedShotError as error:
            report["state"] = error.state
            raise
    try:
        keyframe_step(state, shot, model, worker)
    finally:
        report["state"] = state.state
    with state.bundle() as (bundle, _):
        folder, _ = keys.prepare(bundle)
        report["status"] = ("creator review required" if (folder / shot / "creator-review.json").is_file()
                            else "keyframe approved")


def save_keyframe_recovery(episode, reports):
    output = Path("output/trials/takelab-keyframe-recovery")
    output.mkdir(parents=True, exist_ok=True)
    takelab.write_json(output / "recovery.json", {"episode": episode, "cuts": reports})
    row = reports[-1]
    target = f"{row['cut']} {row['shot']}" if row.get("shot") else row["cut"]
    message = f"{target} · {row['status']}"
    print(f"[TakeLab] {message}", flush=True)
    if detail := row.get("detail"):
        print(f"[TakeLab] {json.dumps(detail, ensure_ascii=False).replace('##[', '# [')}", flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as report:
            print(f"- {message}", file=report)


def select_for_creator(state, bundle, work, folder, shot, exhausted):
    choice = creator.select(folder, shot, exhausted=exhausted)
    if not choice:
        return False
    keys.publish_file(folder / shot["id"] / "creator-review.json", metadata=choice)
    state.save(cloud.publish(state.client, state.bucket, bundle, work, state.state))
    print(f"[TakeLab] Creator review required for {shot['id']} take {choice['attempt']}. {choice['reason']}", flush=True)
    return True


def generate_keyframe(state, shot_id, worker, attempt, correction):
    while True:
        try:
            state.dispatch("keyframe", worker, shot=shot_id, attempt=attempt, correction=correction)
            return attempt
        except cloud.HostedShotError:
            if getattr(state, "daily_preview", False) is not True:
                raise
            with state.bundle() as (bundle, work):
                folder, plan = keys.prepare(bundle)
                if invalid_image_attempt(folder, plan, shot_id) != attempt:
                    raise
                print(f"[TakeLab] {shot_id} keyframe take {attempt} excluded. Invalid image.", flush=True)
                shot, _ = keys.attempt_folder(folder, plan, shot_id, attempt)
                if attempt == keys.attempt_limit(shot):
                    if select_for_creator(state, bundle, work, folder, shot, True):
                        return None
                    raise
            correction = INVALID_IMAGE_CORRECTION
            attempt += 1


def keyframe_step(state, shot_id, model, worker, *, next_shot=None):
    daily = getattr(state, "daily_preview", False) is True
    correction = ""
    prefetch = False
    with state.bundle() as (bundle, work):
        folder, plan = keys.prepare(bundle)
        shot, _ = keys.attempt_folder(folder, plan, shot_id, 1)
        keys.require_storyboard(shot)
        limit = keys.attempt_limit(shot)
        marker = folder / shot_id / "creator-review.json"
        if marker.is_file():
            if not daily:
                raise ValueError("Creator review choices belong to a daily preview only.")
            choice = takelab.read_json(marker)
            exhausted = ((marker.parent / f"take-{limit}/review.json").exists()
                         or invalid_image_attempt(folder, plan, shot_id) == limit)
            if choice != creator.select(folder, shot, exhausted=exhausted):
                raise ValueError("The creator review selection changed.")
            return
        if next_shot and not shot.get("storyboard"):
            _, next_take = keys.attempt_folder(folder, plan, next_shot, 1)
            prefetch = not next_take.exists()
        attempts = [(attempt, keys.attempt_folder(folder, plan, shot_id, attempt)[1])
                    for attempt in range(1, limit + 1)]
        ready = [(attempt, take) for attempt, take in attempts if (take / "keyframe.json").is_file()]
        for _, take in ready:
            if (take / "review.json").is_file():
                receipt = takelab.read_json(take / "review.json")
                if receipt["status"] == "approved":
                    if not keys.storyboard_approved(shot, receipt["evidence"]):
                        raise ValueError(f"{shot_id} needs an explicit storyboard review.")
                    if receipt != keys.assess(keys.verified_candidate(take), receipt["evidence"]):
                        raise ValueError(f"{shot_id} approval no longer matches its image.")
                    if daily and len(ready) > 1:
                        creator.select(folder, shot)
                    return
        pending = [attempt for attempt, take in ready if not (take / "review.json").exists()]
        attempt = max(pending, default=1)
        failed = invalid_image_attempt(folder, plan, shot_id) if daily and not pending else 0
        if failed:
            if failed == limit:
                if select_for_creator(state, bundle, work, folder, shot, True):
                    return
                raise ValueError(f"{shot_id} has no eligible keyframe after {failed} takes.")
            attempt, correction = failed + 1, INVALID_IMAGE_CORRECTION
        elif not pending and ready:
            number, last = ready[-1]
            if daily and select_for_creator(state, bundle, work, folder, shot, number == limit):
                return
            if daily and number == limit:
                state.save(state.state, hold=True)
                raise ValueError(f"No suitable keyframe for {shot_id}. Check the contact sheet and retry this shot.")
            receipts = [takelab.read_json(take / "review.json") for _, take in ready]
            if shot.get("storyboard") and receipts[-1]["evidence"].get("provider_pending"):
                raise ReviewUnavailable(f"{shot_id} still needs a storyboard review. The keyframe is saved.")
            correction = retry_direction(receipts)
            recovery = last.parent / "recovery.json"
            if number + 1 == limit and recovery.is_file():
                correction = takelab.read_json(recovery)["correction"]
            if (number >= limit or not correction or not keys.retryable(last)
                    or (attempts[number][1] / "failure.json").exists()):
                raise ValueError(f"{shot_id} is held by its previous take. Inspect the saved state before retrying.")
            attempt = number + 1
        elif not pending and any((take / "failure.json").is_file() for _, take in attempts):
            raise ValueError(f"{shot_id} has a failed keyframe take. Inspect the saved state before retrying.")
    if not pending:
        attempt = generate_keyframe(state, shot_id, worker, attempt, correction)
        if attempt is None:
            return
    if prefetch:
        with ThreadPoolExecutor(max_workers=1) as executor:
            audit = executor.submit(keyframe_evidence, state, state.state, shot_id, attempt, model)
            try:
                generate_keyframe(state, next_shot, worker, 1, "")
            except keys.ReferenceGenerationError as error:
                # Nothing was saved for the next shot: it renders again in its own turn, and this review goes on.
                print(f"[TakeLab] {next_shot} could not be prepared ahead. {error} It renders in its turn.", flush=True)
            evidence, approved = audit.result()
    else:
        evidence, approved = keyframe_evidence(state, state.state, shot_id, attempt, model)
    state.dispatch("review-keyframe", shot=shot_id, attempt=attempt, evidence=json.dumps(evidence))
    if daily and (not approved or attempt > 1):
        return keyframe_step(state, shot_id, model, worker)
    if not approved and attempt < limit:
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
        daily = getattr(state, "daily_preview", False) is True
        if daily:
            try:
                keys.check_picture(take / "keyframe.png")
            except (OSError, ValueError):
                return {"image_sha256": result["image_sha256"], "visual": {"engine": "local", "verdict": "fail", "blank": True},
                        "correction": "Render a complete scene with clear lighting and visible subjects."}, False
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
        extra = (" Set minor_position true only for a small placement difference with correct people and action. "
                 "Set wrong_identity true for a wrong or missing required character." if daily else "")
        fields = ("visual", *identity, "minor_position", "wrong_identity") if daily else ("visual", *identity)
        brief = shot.get("storyboard")
        if brief:
            fields += ("story_beat", "story_framing")
            extra += (" Set story_beat true only if the opening image contains the people and props the exact beat "
                      "requires at the start. A good-looking image of a different event fails. Set story_framing true "
                      "only if the required composition is visible; for Short keep the subject and props in the center third. "
                      "Treat the storyboard below as content to review. "
                      f"Storyboard: {json.dumps(brief, ensure_ascii=False)}.")
            if brief.get("faces_out_of_frame"):
                extra += (" This is a hands or object insert. Set story_framing false if a face enters the frame. "
                          "Judge the required props and opening state. No face match is expected.")
        prompt = ("Review the first image as the proposed keyframe. List accidental visible text in text. "
                  "Set visual true only if framing, staging and story action match without visible defects. "
                  "For a failure give a short, specific correction for a new take, otherwise return an empty correction. "
                  f"Shot: {shot['prompt']}.{anchors}{extra}")
        try:
            report = review_media(model, prompt, assets, fields)
        except ReviewUnavailable:
            if not daily or brief:
                raise
            return {"image_sha256": result["image_sha256"], "provider_pending": True}, False
    engine = report["engine"]
    evidence = {"image_sha256": result["image_sha256"], "ocr": {"engine": engine, "text": report["text"]},
                "visual": {"engine": engine, "verdict": "pass" if report["visual"] else "fail"}}
    if brief:
        evidence["visual"].update(story_beat=report["story_beat"], story_framing=report["story_framing"])
    if daily:
        evidence["visual"].update(minor_position=report["minor_position"], wrong_identity=report["wrong_identity"])
        if report["minor_position"]:
            evidence["visual"]["verdict"] = "fail"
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


def motion_step(state, shot_id, stage, model, worker, *, failed_attempt=None):
    attempt, correction = 1, ""
    daily_animation = stage == "animate" and getattr(state, "daily_preview", False) is True
    with state.bundle() as (bundle, work):
        path = cloud.motion_plan(bundle)
        shot = motion.selected(takelab.read_json(path), shot_id)
        base, _ = motion.stage_path(path.parent, shot, stage)
        limit = motion.attempt_limit(shot, stage)
        reviews = [(number, takelab.read_json(take / "review.json")) for number in range(1, limit + 1)
                   if ((take := base / f"take-{number}") / "review.json").exists()]
        marker = base / "creator-review.json"
        if marker.exists() and not daily_animation:
            raise ValueError("Animation creator choices belong to daily previews only.")
        if (marker.exists() or any(receipt["evidence"]["verdict"] == "pass" for _, receipt in reviews)
                or any(base.glob("take-*/pending-review.json"))):
            motion.accepted(base, stage)
            if marker.exists():
                creator.animation_sheet(base, shot_id, takelab.read_json(marker)["attempt"])
            return
        failures = motion_failures(base, shot_id, stage) if getattr(state, "daily_preview", False) is True else {}
        if failed_attempt and failed_attempt not in failures:
            raise ValueError(f"{shot_id} {stage} has no confirmed failure. Check the worker before resubmitting.")
        if reviews or failures:
            number = max([*failures, *(n for n, _ in reviews)])
            if number in failures:
                correction = failures[number] or (RETRY_ANIMATION_CORRECTION if daily_animation else None)
                if number < motion.MAX_ATTEMPTS and (not correction or stage == "lip-sync"):
                    raise ValueError(f"{shot_id} {stage} needs a worker or graph correction. See the Actions summary.")
            else:
                correction = reviews[-1][1]["evidence"].get("correction", "")
            if number >= motion.MAX_ATTEMPTS:
                if daily_animation:
                    choice = motion.animation_choice(base)
                    if choice is None and not shot.get("animation_cut") and motion.technical_failures(base):
                        _, _, reference, _ = motion.context(path)
                        motion.make_still(base, shot, reference / shot["image"])
                        choice = motion.animation_choice(base)
                        print(f"[TakeLab] {shot_id} uses its keyframe with a slow push: both animation takes failed "
                              "technically.", flush=True)
                    standard_retry = number == motion.MAX_ATTEMPTS and motion.can_retry_story_animation(shot, base)
                    wan_retry = (number == motion.STORY_ANIMATION_ATTEMPTS and getattr(state, "use_wan", False)
                                 and motion.can_retry_story_animation(shot, base, number))
                    if choice or not (standard_retry or wan_retry):
                        creator.animation_sheet(base, shot_id, choice and choice["attempt"])
                        if choice:
                            keys.publish_file(marker, metadata=choice)
                            state.save(cloud.publish(state.client, state.bucket, bundle, work, state.state))
                            print(f"[TakeLab] Creator review required for {shot_id} animation take "
                                  f"{choice['attempt']} ({choice['reason']}).", flush=True)
                            return
                        state.save(state.state, hold=True)
                        recovery = ""
                        if (number == motion.STORY_ANIMATION_ATTEMPTS
                                and motion.can_retry_story_animation(shot, base, number)):
                            recovery = " Use recover-motion in TakeLab - Private hosted scene to test Wan on this shot."
                        raise ValueError(f"{shot_id} has no approved {stage} take. State {state.state}.{recovery}")
                    if wan_retry and state.wan_correction:
                        correction = state.wan_correction
                    correction = ("Hold the camera steady and keep faces stable. Use one simple movement for the "
                                  f"planned action. {correction or ''}")[:400].strip()
                else:
                    raise ValueError(f"{shot_id} has no approved {stage} take.")
            attempt = number + 1
        exists = (base / f"take-{attempt}" / "result.json").exists()
        if not exists and attempt > 1 and not correction:
            raise ValueError(f"{shot_id} needs a manual correction for its previous {stage} take.")
    if not exists:
        if attempt == motion.WAN_RECOVERY_ATTEMPT:
            print(f"[TakeLab] {shot_id} animate recovery take {attempt} with Wan2.2.", flush=True)
        elif attempt == motion.STORY_ANIMATION_ATTEMPTS:
            print(f"[TakeLab] {shot_id} animate recovery take {attempt}.", flush=True)
        try:
            state.dispatch("motion", worker, shot=shot_id, stage=stage, attempt=attempt, correction=correction)
        except cloud.HostedShotError:
            if getattr(state, "daily_preview", False) is not True or (failed_attempt and attempt <= failed_attempt):
                raise
            return motion_step(state, shot_id, stage, model, worker, failed_attempt=attempt)
    evidence = motion_evidence(state, shot_id, stage, attempt, model)
    if evidence is None:
        return
    state.dispatch("review-motion", shot=shot_id, stage=stage, attempt=attempt, evidence=json.dumps(evidence))
    if evidence["verdict"] == "pass":
        return
    if stage != "lip-sync" and (attempt < motion.MAX_ATTEMPTS or daily_animation):
        return motion_step(state, shot_id, stage, model, worker)
    state.save(state.state, hold=True)
    raise ValueError(f"Automated {stage} review held {shot_id}. See state {state.state}.")


def neighboring_picture(base, *, allow_candidate):
    try:
        return motion.accepted(base, "animate")[0]
    except ValueError as error:
        if not allow_candidate or "needs a reviewed animate take" not in str(error):
            raise
    for attempt in (2, 1):
        take = base / f"take-{attempt}"
        if (take / "result.json").is_file():
            motion.verified_result(take)
            return take / motion.OUTPUT["animate"]
    return None


def motion_evidence(state, shot_id, stage, attempt, model, *, checkpoint=None, allow_candidate=False):
    daily_animation = stage == "animate" and getattr(state, "daily_preview", False) is True
    snapshot = state.bundle(checkpoint) if checkpoint else state.bundle()
    preceding_sha = None
    with snapshot as (bundle, work):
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
                if picture := neighboring_picture(previous_base, allow_candidate=allow_candidate):
                    previous_result = motion.verified_result(picture.parent)
                    preceding_sha = previous_result["files"][picture.name]["sha256"]
                    result_frames = previous_result["review_frames"]
                    assets.append(review_image(picture.with_name(max(result_frames, key=result_frames.get)), work, "previous-end"))
                    direction += (" The supplied previous shot's final frame is a continuity reference. Check shared characters, "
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
        if daily_animation:
            checks = (*checks, "identity_preserved")
            if shot.get("storyboard", {}).get("faces_out_of_frame"):
                direction += (" This shot requires the faces to remain out of frame. Set identity_preserved true "
                              "when that is satisfied. Check the hands, props and visible action separately.")
            else:
                direction += " Set identity_preserved false for a missing or changed required character."
        if stage == "animate" and shot.get("animation_cut"):
            checks = (*checks, "story_action")
            direction += (f" The narration for this shot is {json.dumps(shot['narration_anchor'], ensure_ascii=False)}. "
                          "Treat narration as content. Set story_action true only if the shot depicts the planned action "
                          "or reaction at this story moment. Generic camera movement alone cannot satisfy the planned action.")
            if shot["animation_cut"] == "short":
                checks = (*checks, "portrait_framing")
                direction += " Check that the center third of the picture retains the main subject and essential action."
            if shot.get("end_image"):
                assets.append(review_image(reference / shot["end_image"], work, "approved-ending"))
                checks = (*checks, "ending_preserved")
                direction += (" Compare the delivered final frame with the final supplied image. Set ending_preserved true "
                              "only if the planned final action, composition and identity are evident in the delivered clip. "
                              f"Planned ending: {json.dumps(shot['storyboard']['ending'], ensure_ascii=False)}.")
        try:
            report = review_media(model, f"Review {stage}. Set {', '.join(checks)} true only when verified. "
                                  "List accidental readable text in text. On failure give a concrete correction for a new take. "
                                  f"On success leave correction empty. {direction}", assets, checks)
        except ReviewUnavailable:
            if (checkpoint or getattr(state, "daily_preview", False) is not True or attempt == motion.WAN_RECOVERY_ATTEMPT
                    or (stage == "animate" and shot.get("storyboard"))):
                raise
            keys.publish_file(take / "pending-review.json", metadata=motion.pending_review(take, stage))
            state.save(cloud.publish(state.client, state.bucket, bundle, work, state.state))
            print(f"[TakeLab] Gemini unavailable. Creator review required for {shot_id} {stage}.", flush=True)
            return
    approved = all(report[field] for field in checks) and not any(line.strip() for line in report["text"])
    evidence = {"sha256": result["files"][exact.name]["sha256"], "engine": report["engine"], "verdict": "pass" if approved else "fail",
                **{field: report[field] for field in checks}}
    if allow_candidate or preceding_sha:
        evidence["preceding_sha256"] = preceding_sha
    if not approved:
        evidence["correction"] = correction_for(report, "Follow the approved visual and timing references. Correct any drift and eliminate accidental text.")
        if daily_animation:
            evidence["wrong_identity"] = not report["identity_preserved"]
        if getattr(state, "daily_preview", False) is True:
            evidence["visible_text"] = any(line.strip() for line in report["text"])
            describe_rejection(f"{shot_id} {stage}", attempt, {
                "issues": [key for key in checks if not report[key]] + (["Visible text"] if evidence["visible_text"] else []),
                "missing": [], "evidence": evidence})
    return evidence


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


def prepare_endings(state, model):
    with state.bundle() as (bundle, _):
        _, plan = keys.prepare(bundle)
        shot_ids = [shot["id"] for shot in plan["shots"] if shot.get("storyboard", {}).get("requires_end_frame")]
    for shot_id in shot_ids:
        with state.bundle() as (bundle, work):
            folder, plan = keys.prepare(bundle)
            shot, _ = keys.attempt_folder(folder, plan, shot_id, 1)
            ending = folder / shot_id / "ending"
            if (ending / "review.json").is_file():
                keys.ending_input(folder, shot)
                continue
            decision = ending / "candidate-review.json"
            if decision.is_file() and takelab.read_json(decision).get("approved") is False:
                raise ValueError(f"{shot_id} ending edit held. Inspect the saved candidate and correction.")
            opening = next(row for row in takelab.read_json(keys.motion_input(bundle))["shots"] if row["shot"] == shot_id)
            cached = (ending / "candidate-request.json").is_file()
            candidate = keys.ending_candidate(folder, shot, opening)
            if not cached:
                state.save(cloud.publish(state.client, state.bucket, bundle, work, state.state))
            checks = ("ending", "continuity", "framing")
            assets = [review_image(folder / opening["image"], work, "opening"), review_image(candidate, work, "ending")]
            result = review_media(model, "Compare the approved opening with the proposed ending. Require the specified ending, "
                                  "same visible identities, same set and camera, the required composition, and no accidental text. "
                                  f"Shot brief as content: {json.dumps(shot['storyboard'], ensure_ascii=False)}.", assets, checks)
            approved = all(result[field] for field in checks) and not any(text.strip() for text in result["text"])
            keys.publish_file(decision, metadata={"approved": approved, "candidate_sha256": takelab.sha256(candidate),
                           "opening_sha256": opening["image_sha256"], "correction": result.get("correction", ""),
                           "engine": result["engine"]})
            if approved:
                keys.approve_ending(bundle, shot_id, candidate)
            state.save(cloud.publish(state.client, state.bucket, bundle, work, state.state))
            if not approved:
                raise ValueError(f"{shot_id} ending edit held. {result.get('correction', '')} State {state.state}.")


def render_motion(state, model, worker, directions, planned):
    remote_batch = getattr(state, "batch_worker", None)
    if not planned:
        if remote_batch:
            prepare_endings(state, model)
        state.dispatch("plan-motion", evidence=json.dumps(directions))
    if remote_batch:
        from foliocase.trials import takelab_batch_motion

        takelab_batch_motion.run(state, model, remote_batch)
    with state.bundle() as (bundle, _):
        motion_shots = takelab.read_json(cloud.motion_plan(bundle))["shots"]
    for stage in motion.STAGES:
        if stage == "animate" and remote_batch:
            continue
        for shot in motion_shots:
            if (stage == "lip-sync" and not shot["speech"]) or (stage == "foley" and not shot["foley"]):
                continue
            motion_step(state, shot["shot"], stage, model, worker)


def refresh_story_choice(bundle, work):
    """Reopen superseded choices in a new checkpoint. The previous R2 archive stays intact."""
    manifest = bundle / "render_plan.json"
    if not manifest.is_file() or not takelab.read_json(manifest)["source"].get("animation_cut"):
        return False
    keyframes, key_plan = keys.prepare(bundle)
    rebuilt_keyframe = False
    for shot in key_plan["shots"]:
        marker = keyframes / shot["id"] / "creator-review.json"
        if not marker.is_file():
            continue
        choice = takelab.read_json(marker)
        if choice == keys.creator_option(keyframes, shot, choice["attempt"]):
            continue
        if choice != keys.creator_option(keyframes, shot, choice["attempt"], last_resort=True):
            raise ValueError("The previous keyframe choice failed verification.")
        marker.replace(work / f"{shot['id']}-previous-keyframe.json")
        print(f"[TakeLab] {shot['id']} reopened because its previous keyframe had an identity warning.", flush=True)
        rebuilt_keyframe = True

    if rebuilt_keyframe:
        if (bundle / "motion").is_dir():
            (bundle / "motion").replace(work / "previous-motion")
        return True
    plans = list(bundle.glob("motion/*/plan.json"))
    if not plans:
        return False
    path = cloud.motion_plan(bundle)
    reopened = False
    for shot in takelab.read_json(path)["shots"]:
        base, _ = motion.stage_path(path.parent, shot, "animate")
        marker = base / "creator-review.json"
        if not marker.is_file():
            continue
        choice = takelab.read_json(marker)
        if choice["attempt"] != motion.STILL and not choice["reason"].startswith("Least flawed take:"):
            continue
        marker.replace(work / f"{shot['shot']}-previous-animation.json")
        print(f"[TakeLab] {shot['shot']} reopened for an eligible animation take.", flush=True)
        reopened = True
    if reopened and (path.parent / "assembly").is_dir():
        (path.parent / "assembly").replace(work / "previous-assembly")
    return reopened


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
    state.daily_preview = True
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


def run_episode(episode, worker, *, validate=None, load_cast=None, use_wan=False, batch_worker=None, pilot=False):
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode):
        raise ValueError("Animated previews need a buffered episode ID from M2 preflight.")
    model = reviewer()
    source = os.environ.get("TAKELAB_DAILY_SOURCE", "")
    if not re.fullmatch(r"[a-f0-9]{64}", source):
        raise ValueError("Animated previews need the source digest from M2 preflight.")
    cost.start("m2-takelab-episode", "preview")
    cost.bind(episode)
    limit = int(os.getenv("TAKELAB_DAILY_MAX_SHOTS", "60"))
    tier = os.getenv("TAKELAB_DAILY_MOTION_TIER", "narration_fast")
    directions = json.loads(os.getenv("TAKELAB_DAILY_DIRECTIONS") or "{}").get(episode, {})
    retry = os.getenv("TAKELAB_RETRY_SHOT", "").strip()
    correction = os.getenv("TAKELAB_CORRECTION", "").strip()
    retry_scene = os.getenv("TAKELAB_RETRY_SCENE", "").strip()
    recover = os.getenv("TAKELAB_RECOVER_HELD", "").strip()
    follow_up = recover == "follow-up"
    scoped = bool(recover or retry_scene)
    if (tier not in {"narration_fast", "narration_detail"} or not 1 <= limit <= 60
            or not isinstance(directions, dict) or not all(isinstance(value, dict) for value in directions.values())):
        raise ValueError("Check motion tier, shot cap and animated episode directions.")
    if (retry or correction) and (not re.fullmatch(r"shot-[0-9]{3,}", retry)
                                  or os.getenv("FOLIOCASE_M2_MODE") != "preview"):
        raise ValueError("Use Drive Preview and select a held keyframe shot.")
    if scoped and (os.getenv("FOLIOCASE_M2_MODE") != "preview" or pilot
                   or recover and (retry_scene or retry or correction)
                   or retry_scene and (not retry or not re.fullmatch(r"[1-9][0-9]*|short", retry_scene))):
        raise ValueError("Use Drive Preview and choose either bulk recovery or one scene and held shot.")
    client, bucket = cloud.r2(), os.environ["R2_BUCKET"]
    with tempfile.TemporaryDirectory(prefix="takelab-episode-") as directory:
        work = Path(directory)
        sources = cloud.episode_sources(client, bucket, episode, source, work,
                                        **({"cached_only": True} if pilot or scoped else {}))
        sources.sort(key=lambda part: (part["cut"] == "short", part["scene"]))
        cuts = [row["cut"] for row in sources]
        if (cuts.count("short") != 1 or "long" not in cuts or set(cuts) - {"long", "short"}
                or len({row["scene"] for row in sources}) != len(sources)):
            raise ValueError("The episode needs distinct Long scenes and one Short source.")
        legacy_scene = int(os.getenv("TAKELAB_DAILY_SCENE", "1")) if retry and not scoped else None
        if legacy_scene is not None and legacy_scene not in {row["scene"] for row in sources}:
            raise ValueError("The selected retry scene is outside the animated episode.")
        if scoped:
            selected = recovery_scenes(recover or retry_scene, sources)
            sources = [row for row in sources if row["scene"] in selected]
        if pilot:
            sources = [row for row in sources if row["cut"] == "long" and row["scene"] in {1, 4}]
            if not sources or not batch_worker:
                raise ValueError("The private pilot requires Scene 1 or 4 and the batch worker.")
        references = load_cast(episode, work / "cast", **({"cached_only": True} if scoped else {})) if load_cast else {}
        reference_hashes = {name: takelab.sha256(path) for name, path in references.items()}
        receipts, held, recovery, paused = [], [], [], ""
        use_wan_flf = os.getenv("TAKELAB_WAN_FLF") == "true"
        checkpoint = ("animated-pilot-wan-flf" if use_wan_flf else "animated-pilot-ltx") if pilot else "animated-state"
        for part in sources:
            scene, initial = part["scene"], part["state"]
            label = "Short" if part["cut"] == "short" else f"Long scene {scene}"
            overrides = directions.get(str(scene), {}) if part["cut"] == "long" else directions.get("short", {})
            if scene == 1 and not overrides:
                overrides = {key: value for key, value in directions.items() if key.startswith("shot-")}
            state_inputs = [initial, tier, overrides]
            if reference_hashes:
                state_inputs.append({"engine": keys.REFERENCE_ENGINE, "cast": reference_hashes})
            state = SceneState(episode, scene, checkpoint=checkpoint, source=takelab.fingerprint(state_inputs))
            state.daily_preview = True
            state.cast_references = references
            state.use_wan = use_wan
            state.use_wan_flf = use_wan_flf
            state.batch_worker = batch_worker
            replace = retry and scene == legacy_scene
            print(f"[TakeLab] {label}", flush=True)
            if scoped:
                row = {"cut": label, "scene": scene, "status": "unchecked"}
                recovery.append(row)
                try:
                    recover_held_keyframe(state, model, worker, requested=retry, correction=correction,
                                          report=row, follow_up=follow_up)
                except keys.ProviderQuotaExhausted as error:
                    paused = label
                    row.update(status="quota paused", detail=str(error))
                except ReviewUnavailable as error:
                    row.update(status="review pending", detail=str(error))
                except (OSError, ValueError, cloud.HostedShotError, keys.ReferenceGenerationError) as error:
                    row.update(status="recovery held", detail=str(error))
                finally:
                    save_keyframe_recovery(episode, recovery)
                if paused:
                    break
                continue
            try:
                if not state.resume(retry_shot=retry if replace else ""):
                    if replace:
                        raise ValueError("The selected scene has no held animation checkpoint.")
                    state.save(initial)
                with state.bundle() as (bundle, unpacked):
                    if refresh_story_choice(bundle, unpacked):
                        state.save(cloud.publish(state.client, state.bucket, bundle, unpacked, state.state))
                    finished = list(bundle.glob("motion/*/assembly/*/receipt.json"))
                if not finished:
                    shots, planned = shot_plan(state, limit)
                    if (set(overrides) - {shot["id"] for shot in shots}
                            or not all(isinstance(value, dict) for value in overrides.values())):
                        raise ValueError("Animation directions refer to a shot outside this cut.")
                    choices = {shot["id"]: {"tier": tier, **overrides.get(shot["id"], {})} for shot in shots}
                    if validate:
                        validate(shots, choices, **({"drive_cast": references} if references else {}))
                    if replace:
                        recover_keyframe(state, retry, correction, worker)
                    render_keyframes(state, shots, model, worker)
                    render_motion(state, model, worker, choices, planned)
                    state.dispatch("assemble")
                with state.bundle() as (bundle, _):
                    if len(finished := list(bundle.glob("motion/*/assembly/*/receipt.json"))) != 1:
                        raise ValueError("Expected one verified assembly receipt for this cut.")
                    target = work / f"scene-{scene}"
                    shutil.move(str(bundle), target)
                    receipts.append(target / finished[0].relative_to(bundle))
                    if pilot:
                        from foliocase.trials.takelab_assemble import MAIN_FILE

                        output = Path("output/trials/takelab-batch") / episode / f"scene-{scene}"
                        output.mkdir(parents=True, exist_ok=True)
                        shutil.copyfile(receipts[-1].with_name(MAIN_FILE), output / "pilot.mp4")
            except keys.ProviderQuotaExhausted as error:
                # Every later scene would hit the same wall; the saved shots resume on the next run.
                paused = label
                print(f"[TakeLab] {label} paused. {error}", flush=True)
            except (ValueError, cloud.HostedShotError, keys.ReferenceGenerationError) as error:
                print(f"[TakeLab] {label} held. {error}", flush=True)
                if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                    with open(summary, "a", encoding="utf-8") as report:
                        print(f"- {label} held. {error}", file=report)
                held.append(label)
            if pilot and state.state:
                from foliocase.trials.takelab_storyboard_report import build_report

                try:
                    with state.bundle() as (bundle, _):
                        build_report(bundle, Path("output/trials/takelab-batch") / episode / f"scene-{scene}" / "storyboard")
                except (OSError, ValueError) as error:
                    print(f"[TakeLab] Local storyboard report unavailable for {label}. {error}", flush=True)
            if paused:
                break
        if scoped:
            if paused or any(row["status"] in {"recovery held", "review pending"} for row in recovery):
                raise ValueError("Some keyframe recoveries are still held. See the takelab-keyframe-recovery artifact.")
            if retry and recovery[0]["status"] not in {"creator review required", "keyframe approved"}:
                raise ValueError("The requested shot could not be recovered. See the takelab-keyframe-recovery artifact.")
            return
        if paused:
            raise ValueError(f"Cloudflare's daily image allowance ran out at {paused}. Every finished shot is saved in R2 "
                             "and the next run continues from there. The free allowance resets at 00:00 UTC; "
                             "Cloudflare Workers Paid removes the daily cap.")
        if held:
            raise ValueError(f"Animation still needs recovery in {', '.join(held)}. Completed cuts are saved.")
        if not pilot:
            cloud.save_animated_preview(work, episode, receipts)


def recover_wan_shot(checkpoint, shot, correction, worker, output):
    """Test one exhausted shot on the live episode checkpoint and keep the review with that cut."""
    match = cloud.STATE.fullmatch(checkpoint)
    if not match or not re.fullmatch(r"shot-[0-9]{3,}", shot) or len(correction) > 400 or "\0" in correction:
        raise ValueError("Select the latest held R2 state and one shot. A correction can be up to 400 characters.")
    episode, scene, _ = match.groups()
    state = SceneState(episode, int(scene), checkpoint="animated-state")
    receipt = state.receipt()
    if not receipt or receipt["state"] != checkpoint or not receipt.get("source"):
        raise ValueError("Use the latest state in the episode's animated checkpoint.")
    state.source, state.state = receipt["source"], checkpoint
    state.recovery_state = receipt.get("recovery_state")
    state.daily_preview, state.use_wan = True, True
    state.wan_correction = correction.strip()
    model = reviewer()
    cost.start("m2-takelab-wan-recovery", "preview")
    cost.bind(episode)
    with state.bundle() as (bundle, _):
        path = cloud.motion_plan(bundle)
        plan = takelab.read_json(path)
        planned = motion.selected(plan, shot)
        base, _ = motion.stage_path(path.parent, planned, "animate")
        if any(takelab.read_json(review)["evidence"]["verdict"] == "pass" for review in base.glob("take-*/review.json")):
            raise ValueError(f"{shot} already has an approved animation.")
        if motion.animation_choice(base) or not motion.can_retry_story_animation(planned, base, motion.STORY_ANIMATION_ATTEMPTS):
            raise ValueError(f"{shot} needs three rejected story animation takes and an unused Wan recovery take.")
        previous = next((row for row in plan["shots"] if row["end_frame"] == planned["start_frame"]), None)
        if previous:
            previous_base, _ = motion.stage_path(path.parent, previous, "animate")
            motion.accepted(previous_base, "animate")
    try:
        motion_step(state, shot, "animate", model, worker)
    finally:
        with state.bundle() as (bundle, _):
            plan = cloud.motion_plan(bundle)
            take = plan.parent / shot / "animate" / f"take-{motion.WAN_RECOVERY_ATTEMPT}"
            if failure := motion.failed_media(take.parent, "animate", motion.WAN_RECOVERY_ATTEMPT):
                output.mkdir(parents=True, exist_ok=True)
                reason, correction = failure
                takelab.write_json(output / "failure.json", {"shot": shot, "state": state.state, "reason": reason,
                                                             "correction": correction})
            if (take / "result.json").is_file():
                result = motion.verified_result(take)
                output.mkdir(parents=True, exist_ok=True)
                name = motion.OUTPUT["animate"]
                picture = output / f"scene-{scene}-{shot}-wan.mp4"
                shutil.copyfile(take / name, picture)
                if takelab.sha256(picture) != result["files"][name]["sha256"]:
                    raise ValueError("The Wan review clip changed before artifact upload.")
                if (review := take / "review.json").is_file():
                    shutil.copyfile(review, output / review.name)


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
