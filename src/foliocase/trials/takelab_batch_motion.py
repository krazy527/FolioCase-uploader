"""Stream two bounded animation rounds while reviewing immutable shot snapshots."""

from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path

from foliocase.trials import takelab, takelab_cloud as cloud, takelab_daily as daily, takelab_motion as motion


def unapproved(base):
    try:
        motion.accepted(base, "animate")
    except ValueError as error:
        if "needs a reviewed animate take" not in str(error):
            raise
        return True
    return False


def schedule(state, attempt):
    requests, saved = [], []
    with state.bundle() as (bundle, _):
        path = cloud.motion_plan(bundle)
        for shot in takelab.read_json(path)["shots"]:
            shot_id = shot["shot"]
            base, _ = motion.stage_path(path.parent, shot, "animate")
            if not unapproved(base):
                continue
            take = base / f"take-{attempt}"
            if (take / "review.json").exists() or motion.failed_media(base, "animate", attempt):
                continue
            if (take / "result.json").is_file():
                saved.append(shot_id)
                continue
            correction = ""
            if attempt == 2:
                prior = base / "take-1"
                if failure := motion.failed_media(base, "animate", 1):
                    correction = failure[1]
                elif (prior / "review.json").is_file():
                    receipt = takelab.read_json(prior / "review.json")
                    evidence = receipt["evidence"]
                    if evidence["verdict"] == "fail" and receipt == motion.assess(prior, "animate", evidence):
                        correction = evidence.get("correction", "").strip()
                if not correction:
                    continue
            requests.append({"step": "motion", "stage": "animate", "shot": shot_id, "attempt": attempt,
                             "correction": correction[:400]})
    return requests, saved


def round_of_motion(state, model, remote_batch, attempt, manifest):
    requests, saved = schedule(state, attempt)
    futures, pending = {}, []
    interrupted = None
    with ThreadPoolExecutor(max_workers=3) as pool:
        def submit(shot_id, checkpoint):
            futures[shot_id] = pool.submit(daily.motion_evidence, state, shot_id, "animate", attempt, model,
                                          checkpoint=checkpoint, allow_candidate=True)

        for shot_id in saved:
            submit(shot_id, state.state)
        chunk_size = 2 if getattr(state, "use_wan_flf", False) else cloud.MOTION_BATCH_SIZE
        try:
            for index in range(0, len(requests), chunk_size):
                initial = state.state
                chunk = [{**job, "state": initial} for job in requests[index:index + chunk_size]]
                for row, snapshot, status in cloud.stream_motion(initial, chunk, remote_batch):
                    state.save(snapshot)
                    manifest.setdefault(row["shot"], {})[str(attempt)] = {"status": status, "state": snapshot}
                    if status == "complete":
                        submit(row["shot"], snapshot)
        except Exception as error:
            # A later transport error should not discard reviews for checkpoints already published.
            interrupted = error
        # The GPU has returned. Only this thread publishes reviews onto the newest cumulative revision.
        for shot_id, future in futures.items():
            try:
                evidence = future.result()
            except daily.ReviewUnavailable:
                manifest.setdefault(shot_id, {})[str(attempt)] = {"status": "review pending", "state": state.state}
                pending.append(shot_id)
                continue
            state.dispatch("review-motion", shot=shot_id, stage="animate", attempt=attempt, evidence=json.dumps(evidence))
            manifest.setdefault(shot_id, {})[str(attempt)] = {"status": evidence["verdict"], "state": state.state,
                                                               "correction": evidence.get("correction", "")}
    if interrupted:
        raise interrupted
    return pending


def final_seams(state, model):
    stale, held = [], []
    with state.bundle() as (bundle, _):
        path = cloud.motion_plan(bundle)
        shots = takelab.read_json(path)["shots"]
        previous = None
        for shot in shots:
            base, _ = motion.stage_path(path.parent, shot, "animate")
            if unapproved(base):
                held.append(shot["shot"])
                previous = None
                continue
            picture, sha, _ = motion.accepted(base, "animate")
            review = picture.with_name("review.json")
            if previous and review.is_file():
                evidence = takelab.read_json(review)["evidence"]
                if "preceding_sha256" in evidence and evidence["preceding_sha256"] != previous:
                    stale.append((shot["shot"], int(picture.parent.name.removeprefix("take-"))))
            previous = sha
    if held:
        return held
    for shot_id, attempt in stale:
        evidence = daily.motion_evidence(state, shot_id, "animate", attempt, model, checkpoint=state.state)
        state.dispatch("review-motion", shot=shot_id, stage="animate", attempt=attempt, evidence=json.dumps(evidence))
        if evidence["verdict"] != "pass":
            return [shot_id]  # the next seam must use an eligible replacement
    return []


def run(state, model, remote_batch):
    manifest = {}
    try:
        pending = round_of_motion(state, model, remote_batch, 1, manifest)
        pending += round_of_motion(state, model, remote_batch, 2, manifest)
        held = final_seams(state, model)
        if held or pending:
            # Review outages can resume on the same rendered takes. A creative hold records the last exact state.
            state.save(state.state, hold=not pending)
            shots = ", ".join(sorted(set(held + pending)))
            raise ValueError(f"Animation needs review or correction for {shots}. State {state.state}.")
    finally:
        target = Path("output/trials/takelab-batch") / state.state.removeprefix("takelab/").rsplit("/", 1)[0]
        target.mkdir(parents=True, exist_ok=True)
        takelab.write_json(target / "review-manifest.json", {"state": state.state, "shots": manifest})
