"""2.5D motion clips across parallel Actions jobs: plan once, render picture-only clips in shards, merge in M2.

The plan job runs the render's own picture plan (``render_long_video`` with a plan-only ``MotionRenderer``) on the
voices and artwork this run already prepared, so every clip spec is exactly what the render job will ask for.
Shards render their share of clips and save them in the episode's ``motion_clips`` Drive folder under their spec
digest. The render job fetches each clip by that digest and checks it frame by frame, so a missing, stale or
broken clip is simply rendered there. Sound never leaves the render job.

Logs here are public on a public repository: they carry shard numbers, clip counts, frame counts and timings only.
"""

import json
import os
from pathlib import Path
import re
import tempfile
import time

from foliocase.services.drive_utils import (
    download_file, drive_call, find_folder, get_or_create_folder, iter_file_metadata, read_json,
    upload_review_asset, upsert_json,
)

MOTION_FOLDER = "motion_clips"
PLAN_FILE = "motion_plan.json"
PLAN_VERSION = 1
DEFAULT_SHARDS = 8
MAX_SHARDS = 16
MIN_SHARD_FRAMES = 1500  # about a minute of picture; fewer frames are not worth a runner's setup time
CLIP_NAME = re.compile(r"motion_[0-9a-f]{24}\.mp4")


class DriveMotionStore:
    """The episode's ``motion_clips`` folder: clips by spec digest, plus the shard plan."""

    def __init__(self, drive, episode_folder, *, folder_id=None):
        self.drive = drive
        self.episode_folder = episode_folder
        self.folder_id = folder_id
        self._files = None

    def folder(self, *, create=False):
        if self.folder_id is None:
            finder = get_or_create_folder if create else find_folder
            self.folder_id = finder(self.drive, MOTION_FOLDER, self.episode_folder)
        return self.folder_id

    def files(self):
        if self._files is None:
            folder = self.folder()
            self._files = {item["name"]: item for item in iter_file_metadata(self.drive, folder)} if folder else {}
        return self._files

    def fetch(self, name, path):
        item = self.files().get(name)
        if not item:
            return False
        download_file(self.drive, item["id"], str(path))
        return True

    def upload(self, name, path):
        existing = self.files().get(name)
        result = upload_review_asset(self.drive, name, path, "video/mp4", self.folder(create=True),
                                     existing_id=existing["id"] if existing else None)
        self.files()[name] = {"id": result["id"], "name": name, "md5Checksum": result.get("md5Checksum")}

    def remove(self):
        """Delete the clips once the render used them; a later render plans and renders again."""
        folder = self.folder()
        if folder:
            drive_call(lambda: self.drive.files().delete(fileId=folder).execute())
        self.folder_id, self._files = None, None


def requested_shards():
    value = os.environ.get("FOLIOCASE_MOTION_SHARDS", "").strip()
    if not value:
        return DEFAULT_SHARDS
    if not value.isdecimal() or int(value) > MAX_SHARDS:
        raise ValueError(f"FOLIOCASE_MOTION_SHARDS must be a whole number from 0 to {MAX_SHARDS}.")
    return int(value)


def assign_shards(rows, requested):
    """Balance clips over shards by frame count (largest first onto the lightest shard); returns the shard count."""
    total = sum(row["spec"]["frames"] for row in rows)
    count = min(requested, len(rows), total // MIN_SHARD_FRAMES)
    if count < 1:
        return 0
    load = [0] * count
    for row in sorted(rows, key=lambda row: (-row["spec"]["frames"], row["name"])):
        shard = min(range(count), key=load.__getitem__)
        row["shard"] = shard + 1
        load[shard] += row["spec"]["frames"]
    return count


def write_outputs(shards, folder_id=""):
    path = os.environ.get("GITHUB_OUTPUT")
    if path:
        with open(path, "a", encoding="utf-8") as output:
            print(f"shards={json.dumps(list(range(1, shards + 1)))}", file=output)
            print(f"folder_id={folder_id}", file=output)


def skip(reason):
    print(f"Motion shards skipped: {reason}.", flush=True)
    write_outputs(0)


def plan_gate(episode, brand, has_preview):
    """Why the shard plan should not run for this episode, or None. Reads only."""
    from foliocase.video.motion.depth import engine_status
    from foliocase.video.video_style import planned_style, releasing

    if releasing(episode):
        return "the episode's release has started"
    if planned_style(episode, brand, has_preview=has_preview) != "2.5d":
        return "the episode uses still images"
    ready, reason = engine_status()
    if not ready:
        return f"the 2.5D engine is unavailable ({reason})"
    if requested_shards() == 0:
        return "FOLIOCASE_MOTION_SHARDS is 0"
    return None


def publish_plan(drive, episode_folder, episode_id, planner, episode_files):
    """Save the shard plan to Drive and the shard list to the job outputs.

    Only clips whose source image is the same file on Drive (by MD5) are sharded; the render job makes the rest.
    """
    drive_md5 = {name: item.get("md5Checksum") for name, item in episode_files.items()}
    unique, local_only = {}, 0
    for row in planner.planned:
        asset = Path(row["image"]).name
        if drive_md5.get(asset) != row["spec"]["image_md5"]:
            local_only += 1
            continue
        unique.setdefault(row["name"], {"name": row["name"], "asset": asset, "spec": row["spec"]})
    rows = list(unique.values())
    shards = assign_shards(rows, requested_shards())
    if not shards:
        skip(f"{len(rows)} clips, {sum(row['spec']['frames'] for row in rows)} frames are quicker in the render job")
        return 0
    store = DriveMotionStore(drive, episode_folder)
    folder = store.folder(create=True)
    upsert_json(drive, PLAN_FILE, {"version": PLAN_VERSION, "episode_id": episode_id, "episode_folder": episode_folder,
                                   "shards": shards, "clips": rows}, folder)
    frames = sum(row["spec"]["frames"] for row in rows)
    print(f"Motion plan: {len(rows)} clips, {frames} frames over {shards} shards"
          f"{f', {local_only} left to the render job' if local_only else ''}.", flush=True)
    write_outputs(shards, folder)
    return shards


def run_shard(shard):
    """Render this shard's clips from the saved plan and save them to Drive. Clips already saved are kept."""
    from foliocase.services.drive_utils import get_drive_service
    from foliocase.video.motion import depth as depth_model
    from foliocase.video.motion.renderer import render_many, valid_clip, worker_count

    folder_id = os.environ.get("FOLIOCASE_MOTION_FOLDER", "").strip()
    if not folder_id:
        raise ValueError("FOLIOCASE_MOTION_FOLDER is required for a motion shard.")
    ready, reason = depth_model.engine_status()
    if not ready:
        raise RuntimeError(f"The 2.5D engine is unavailable: {reason}")
    drive = get_drive_service()
    plan = read_json(drive, PLAN_FILE, folder_id)
    if plan.get("version") != PLAN_VERSION:
        raise ValueError("The motion plan was written by another engine version.")
    store = DriveMotionStore(drive, plan["episode_folder"], folder_id=folder_id)
    rows = [row for row in plan["clips"] if row.get("shard") == shard and row["name"] not in store.files()
            and CLIP_NAME.fullmatch(str(row["name"])) and Path(str(row["asset"])).name == row["asset"]]
    episode_files = {item["name"]: item for item in iter_file_metadata(drive, plan["episode_folder"])}
    started = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="foliocase_motion_") as work:
        work = Path(work)
        jobs = []
        for row in rows:
            source = work / "sources" / row["asset"]
            if not source.is_file():
                item = episode_files.get(row["asset"])
                if not item or item.get("md5Checksum") != row["spec"]["image_md5"]:
                    continue
                source.parent.mkdir(exist_ok=True)
                download_file(drive, item["id"], str(source))
            jobs.append((row, source))
        results = render_many([(row["spec"], str(source), work / row["name"], work / "depth") for row, source in jobs],
                              worker_count())
        saved = 0
        for row, _ in jobs:
            path = work / row["name"]
            if results.get(path) is None and valid_clip(path, row["spec"]):
                store.upload(row["name"], path)
                saved += 1
    frames = sum(row["spec"]["frames"] for row, _ in jobs)
    print(f"Motion shard {shard}/{plan['shards']}: {saved}/{len(rows)} clips, {frames} frames, "
          f"{time.monotonic() - started:.1f}s.", flush=True)
    if saved < len(jobs):
        raise RuntimeError(f"{len(jobs) - saved} clips failed in motion shard {shard}. The render job makes them.")
