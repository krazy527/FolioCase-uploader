"""Private, immutable R2 handoffs for hosted TakeLab scene operations."""

import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import time
from uuid import uuid4
from zipfile import ZipFile, ZipInfo

from foliocase.trials import takelab, takelab_assemble, takelab_audio, takelab_keyframes as keys, takelab_motion as motion
from foliocase.trials import takelab_storyboard


STATE = re.compile(r"takelab/(ep_[A-Za-z0-9_-]+_p[1-9][0-9]*)/scene-([1-9][0-9]*)/([a-f0-9]{64})\.zip")
GPU_STEPS = {"keyframe", "motion"}
CPU_STEPS = {"capture", "review-keyframe", "plan-motion", "review-motion", "preview", "assemble"}
MAX_ARCHIVE = 2 * 1024**3
MOTION_BATCH_SIZE = 6
ROOT = Path(__file__).resolve().parents[3]


class HostedShotError(RuntimeError):
    def __init__(self, status, state):
        super().__init__(f"GPU stage {status}. Resume from {state}.")
        self.state = state


def pack(bundle, archive):
    plan = takelab.bundle_plan(bundle)
    with ZipFile(archive, "w") as output:
        for path in sorted(bundle.rglob("*")):
            if path.is_symlink():
                raise ValueError("TakeLab archives require ordinary files.")
            if path.is_file():
                name = path.relative_to(bundle).as_posix()
                with path.open("rb") as src, output.open(ZipInfo(name), "w", force_zip64=True) as dst:
                    shutil.copyfileobj(src, dst)
    if archive.stat().st_size > MAX_ARCHIVE:
        raise ValueError("The scene archive exceeds the 2 GiB hosted pilot limit.")
    source = plan["source"]
    key = f"takelab/{source['episode_id']}/scene-{source['scene_id']}/{takelab.sha256(archive)}.zip"
    if not STATE.fullmatch(key):
        raise ValueError("The bundle has an invalid episode or scene identity.")
    return key


def unpack(archive, bundle, state):
    match = STATE.fullmatch(state)
    if not match or archive.stat().st_size > MAX_ARCHIVE or takelab.sha256(archive) != match[3]:
        raise ValueError("R2 state key and archive digest disagree.")
    with ZipFile(archive) as source:
        names = set()
        if sum(info.file_size for info in source.infolist()) > MAX_ARCHIVE:
            raise ValueError("The extracted scene state exceeds the hosted pilot limit.")
        for info in source.infolist():
            name = PurePosixPath(info.filename)
            if (name.is_absolute() or name.as_posix() != info.filename or ".." in name.parts
                    or not re.fullmatch(r"[A-Za-z0-9_.\-/]+", info.filename) or info.is_dir()
                    or stat.S_ISLNK(info.external_attr >> 16) or info.filename.casefold() in names):
                raise ValueError("Unsafe or repeated archive member.")
            names.add(info.filename.casefold())
            destination = bundle.joinpath(*name.parts)
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source.open(info) as src, destination.open("xb") as dst:
                shutil.copyfileobj(src, dst)
    plan = takelab.bundle_plan(bundle)
    if (plan["source"]["episode_id"], str(plan["source"]["scene_id"])) != (match[1], match[2]):
        raise ValueError("The archive belongs to a different scene.")
    return match[1]


def m2(work, episode, flag, value):
    options = {}
    if flag == "--takelab-episode-delivery":
        options["env"] = {**os.environ, "FOLIOCASE_FFMPEG_FINISH_TIMEOUT": "900"}
        print("[TakeLab] Assembling the Long and Short for Drive Preview.", flush=True)
    try:
        subprocess.run([sys.executable, str(ROOT / "src/m2_render_upload.py"), "--mode", "preview", "--episode", episode,
                        flag, str(value)], cwd=work, check=True, timeout=7200, **options)
    except subprocess.TimeoutExpired:
        raise ValueError(f"M2 stage {flag} exceeded its 7200-second budget. Earlier TakeLab checkpoints are saved.") from None


def motion_plan(bundle):
    plans = list((bundle / "motion").glob("*/plan.json"))
    if len(plans) != 1:
        raise ValueError("The hosted scene state needs exactly one motion plan.")
    return plans[0]


def run_cpu(request, bundle, work, episode):
    step = request["step"]
    evidence = work / "evidence.json"
    if step in {"review-keyframe", "review-motion", "plan-motion"}:
        takelab.write_json(evidence, json.loads(request["evidence"] or "{}"))
    if step == "review-keyframe":
        keys.review(bundle, request["shot"], request["attempt"], evidence)
    elif step == "plan-motion":
        if list((bundle / "motion").glob("*/plan.json")):
            raise ValueError("Start a new revision from the last keyframe state to change motion directions.")
        motion.prepare(bundle, evidence)
    elif step == "review-motion":
        motion.review(motion_plan(bundle), request["shot"], request["stage"], request["attempt"], evidence)
    elif step in {"preview", "assemble"}:
        assembly = motion.assembly_input(motion_plan(bundle))
        mix = takelab_audio.mix(assembly)
        delivery = takelab_assemble.assemble(assembly, mix)
        if step == "assemble":
            return
        from foliocase.publishing import production_review as review
        from foliocase.services.drive_utils import channel_drive_root, find_folder, get_drive_service

        m2(work, episode, "--takelab-preview-delivery", delivery)
        drive = get_drive_service()
        root = channel_drive_root(drive, find_folder)
        buffer = find_folder(drive, "buffer", root) if root else None
        folder = find_folder(drive, episode, buffer) if buffer else None
        _, preview = review.existing_preview(drive, folder) if folder else (None, None)
        variant = preview["metadata"].get(review.TAKELAB_METADATA, {}) if preview else {}
        if variant.get("delivery_receipt_sha256") != takelab.sha256(delivery):
            raise ValueError("M2 did not save the exact TakeLab Drive Preview. Check its render or review hold.")


def r2():
    import boto3
    from botocore.config import Config

    account = os.environ["R2_ACCOUNT_ID"]
    if not re.fullmatch(r"[a-f0-9]{32}", account):
        raise ValueError("R2_ACCOUNT_ID must be the 32-character Cloudflare account ID.")
    return boto3.client("s3", endpoint_url=f"https://{account}.r2.cloudflarestorage.com", region_name="auto",
                        aws_access_key_id=os.environ["R2_ACCESS_KEY_ID"],
                        aws_secret_access_key=os.environ["R2_SECRET_ACCESS_KEY"],
                        config=Config(signature_version="s3v4", request_checksum_calculation="when_required"))


def publish(client, bucket, bundle, work, parent=None):
    output = work / "output.zip"
    state = pack(bundle, output)
    if state != parent:
        client.upload_file(str(output), bucket, state)
    print(f"TakeLab state: {state}", flush=True)
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as report:
            print(f"TakeLab state `{state}`", file=report)
    return state


def episode_sources(client, bucket, episode, source, work, *, cached_only=False):
    # This is a render-input cache. Keep the release fingerprint and reviewed archives independent of the compiler.
    version = takelab_storyboard.VERSION
    key = f"takelab/{episode}/episode-sources-v{version}-{source}.json"
    try:
        result = client.get_object(Bucket=bucket, Key=key)
    except client.exceptions.ClientError as error:
        if error.response["Error"]["Code"] not in {"NoSuchKey", "404", "NotFound"}:
            raise
    else:
        with result["Body"] as body:
            sources = json.loads(body.read(1024 * 1024))
        print(f"[TakeLab] Loaded {len(sources)} saved storyboard v{version} episode sources.", flush=True)
        return sources

    if cached_only:
        raise ValueError(f"No saved storyboard v{version} sources match this episode. The pilot did not start a full export.")

    destination = work / "sources"
    print(f"[TakeLab] Preparing episode narration and storyboard v{version} shot plans.", flush=True)
    m2(work, episode, "--takelab-export-episode", destination)
    index = destination / "episode-sources.json"
    if not index.is_file():
        raise ValueError("M2 did not capture every animated cut. Check its runtime and story review.")
    sources = []
    for path in takelab.read_json(index)["bundles"]:
        bundle = Path(path)
        plan = takelab.bundle_plan(bundle)
        identity = plan["source"]
        if identity["episode_id"] != episode or identity.get("animation_cut") not in {"long", "short"}:
            raise ValueError("M2 returned an unexpected animated episode source.")
        if identity.get("storyboard_version") != version:
            raise ValueError("M2 returned an animated episode source from a different storyboard version.")
        sources.append({"scene": identity["scene_id"], "cut": identity["animation_cut"],
                        "state": publish(client, bucket, bundle, work)})
    client.put_object(Bucket=bucket, Key=key, Body=json.dumps(sources).encode(), ContentType="application/json")
    print(f"[TakeLab] Saved {len(sources)} episode sources. Starting shot work.", flush=True)
    return sources


def save_animated_preview(work, episode, receipts):
    index = work / "episode-delivery.json"
    takelab.write_json(index, {"receipts": [str(receipt) for receipt in receipts]})
    m2(work, episode, "--takelab-episode-delivery", index)
    from foliocase.publishing import production_review as review
    from foliocase.services.drive_utils import channel_drive_root, find_folder, get_drive_service

    drive = get_drive_service()
    root = channel_drive_root(drive, find_folder)
    buffer = find_folder(drive, "buffer", root) if root else None
    folder = find_folder(drive, episode, buffer) if buffer else None
    _, preview = review.existing_preview(drive, folder) if folder else (None, None)
    variant = preview["metadata"].get(review.TAKELAB_METADATA, {}) if preview else {}
    expected = [takelab.sha256(receipt) for receipt in receipts]
    if (variant.get("coverage") != "long_and_short"
            or [row["delivery_receipt_sha256"] for row in variant.get("scenes", [])] != expected):
        raise ValueError("M2 did not save the fully animated Drive Preview for the exact assembled cuts.")


def stream_motion(initial, requests, remote_batch):
    if not STATE.fullmatch(initial) or not 1 <= len(requests) <= MOTION_BATCH_SIZE:
        raise ValueError("Use an exact checkpoint and a bounded scene animation batch.")
    if (len({row["shot"] for row in requests}) != len(requests)
            or any(row["step"] != "motion" or row["stage"] != "animate" or row["state"] != initial
                   or not re.fullmatch(r"shot-[0-9]{3,}", row["shot"]) or row["attempt"] not in (1, 2)
                   for row in requests)):
        raise ValueError("A motion batch requires distinct shots from the same checkpoint.")
    client, bucket = r2(), os.environ["R2_BUCKET"]
    pending = [f"takelab/pending/{uuid4().hex}.zip" for _ in requests]
    get = client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": initial}, ExpiresIn=3600)
    jobs = [(row, client.generate_presigned_url("put_object", Params={"Bucket": bucket, "Key": key}, ExpiresIn=3600))
            for row, key in zip(requests, pending, strict=True)]
    parent, count = initial, 0
    try:
        for index, state, status, stats in remote_batch(initial, get, jobs):
            if (index != count or index >= len(pending) or not STATE.fullmatch(state)
                    or state.rsplit("/", 1)[0] != initial.rsplit("/", 1)[0]):
                raise ValueError("The batch worker returned an unexpected scene checkpoint.")
            key = pending[index]
            with tempfile.TemporaryDirectory(prefix="takeLab-batch-") as directory:
                work = Path(directory)
                if client.head_object(Bucket=bucket, Key=key)["ContentLength"] > MAX_ARCHIVE:
                    raise ValueError("Hosted batch output exceeds the scene archive limit.")
                archive = work / "worker.zip"
                client.download_file(bucket, key, str(archive))
                bundle = work / "bundle"
                unpack(archive, bundle, state)
                parent = publish(client, bucket, bundle, work, parent)
            count += 1
            row = requests[index]
            print(f"[TakeLab] {row['shot']} take {row['attempt']} {status} · "
                  f"{'warm' if stats['warm'] else 'cold'} · render/QC {stats['render_seconds']:.1f}s", flush=True)
            yield row, parent, status
        if count != len(pending):
            raise ValueError("The batch ended early. Resume using the last saved shot checkpoint.")
    finally:
        for key in pending:
            client.delete_object(Bucket=bucket, Key=key)


def dispatch(request, worker=None):
    step, state = request["step"], request["state"]
    if step == "capture":
        if state or not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", request["episode"]) or request["scene"] < 1:
            raise ValueError("Capture needs a buffered episode and positive scene number.")
    elif not STATE.fullmatch(state):
        raise ValueError("Use the exact scene state key printed by the previous cloud job.")
    if step in GPU_STEPS | {"review-keyframe", "review-motion"} and not re.fullmatch(r"shot-[0-9]{3,}", request["shot"]):
        raise ValueError("Select a shot such as shot-001.")
    client, bucket = r2(), os.environ["R2_BUCKET"]
    with tempfile.TemporaryDirectory(prefix="takeLab-cloud-") as directory:
        work = Path(directory)
        bundle = work / "bundle"
        if step == "capture":
            m2(work, request["episode"], "--takelab-export-scene", request["scene"])
            plans = list((work / takelab.OUTPUT_ROOT).glob("*/scene-*/*/render_plan.json"))
            if len(plans) != 1:
                raise ValueError("M2 did not export exactly one buffered scene.")
            return publish(client, bucket, plans[0].parent, work)
        if step in GPU_STEPS:
            if worker is None:
                raise ValueError("GPU stages must run through the configured Modal application.")
            pending = f"takelab/pending/{uuid4().hex}.zip"
            get = client.generate_presigned_url("get_object", Params={"Bucket": bucket, "Key": state}, ExpiresIn=3600)
            put = client.generate_presigned_url("put_object", Params={"Bucket": bucket, "Key": pending}, ExpiresIn=3600)
            try:
                started = time.monotonic()
                result, status, *stats = worker(request, get, put)
                elapsed = time.monotonic() - started
                if stats:
                    row = stats[0]
                    name = f"{request['shot']} {request['stage'] if step == 'motion' else step} take {request['attempt']}"
                    line = (f"{name} · {'warm' if row['warm'] else 'cold'} ComfyUI · {elapsed:.1f}s remote wall · "
                            f"read {row['read_seconds']:.1f}s · startup {row['startup_seconds']:.1f}s · "
                            f"render/QC {row['render_seconds']:.1f}s · write {row['write_seconds']:.1f}s")
                    if "gpu_samples" in row:
                        line += (f" · GPU mean {row['gpu_mean']:.0f}% ({row['gpu_samples']} samples during render) · "
                                 f"peak VRAM {row['gpu_peak_memory_mib']} MiB")
                    print(line, flush=True)
                    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
                        with open(summary, "a", encoding="utf-8") as report:
                            print(f"- {line}", file=report)
                returned = work / "worker.zip"
                if client.head_object(Bucket=bucket, Key=pending)["ContentLength"] > MAX_ARCHIVE:
                    raise ValueError("Hosted worker output exceeds the scene archive limit.")
                client.download_file(bucket, pending, str(returned))
                if result.rsplit("/", 1)[0] != state.rsplit("/", 1)[0]:
                    raise ValueError("Worker returned a state for a different episode or scene.")
                unpack(returned, bundle, result)
            finally:
                client.delete_object(Bucket=bucket, Key=pending)
            saved = publish(client, bucket, bundle, work, state)
            if status != "complete":
                raise HostedShotError(status, saved)
            return saved
        archive = work / "input.zip"
        if client.head_object(Bucket=bucket, Key=state)["ContentLength"] > MAX_ARCHIVE:
            raise ValueError("R2 state exceeds the hosted pilot limit.")
        client.download_file(bucket, state, str(archive))
        episode = unpack(archive, bundle, state)
        run_cpu(request, bundle, work, episode)
        return publish(client, bucket, bundle, work, state)


def parse_request(value):
    request = {"state": "", "episode": "", "scene": 0, "shot": "", "stage": "animate", "attempt": 1,
               "evidence": "", "correction": "", **json.loads(value)}
    # Actions can serialize dispatch numbers as strings in the runner environment.
    for field in ("scene", "attempt"):
        number = request[field]
        if isinstance(number, str) and re.fullmatch(r"[0-9]+", number):
            number = int(number)
        if type(number) is not int:
            raise ValueError(f"Hosted {field} must be a whole number.")
        request[field] = number
    if request["step"] not in GPU_STEPS | CPU_STEPS | {"compare", "recover-motion"}:
        raise ValueError("Unknown hosted step.")
    if request["stage"] not in motion.STAGES:
        raise ValueError("Unknown motion stage.")
    is_keyframe = request["step"] in {"keyframe", "review-keyframe"}
    limit = keys.MAX_ATTEMPTS if is_keyframe else (
        motion.WAN_RECOVERY_ATTEMPT if request["stage"] == "animate" else motion.MAX_ATTEMPTS
    )
    if not 1 <= request["attempt"] <= limit:
        raise ValueError(f"Hosted {request['step']} attempt must be between 1 and {limit}.")
    return request


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--request", default=os.environ.get("TAKELAB_REQUEST", ""))
    args = parser.parse_args()
    request = parse_request(args.request)
    if request["step"] == "compare":
        raise ValueError("Run the motion comparison through the hosted Modal workflow.")
    dispatch(request)


if __name__ == "__main__":
    main()
