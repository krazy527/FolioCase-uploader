"""Select an episode for voice workers and prepare sharded HF tracks."""

import os
from pathlib import Path
import re
import subprocess
import tempfile

from foliocase.drafting import cinematic
from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import channel_drive_root, find_folder, get_drive_service, list_files_in_folder, read_json, upsert_json
from foliocase.pipeline.render_queue import m2_input
from foliocase.audio.speech_cache import restore_voice_track, save_voice_track
from foliocase.audio.speech_pipeline import synthesize_performance
from foliocase.audio.speech_providers import synthesize_text
from foliocase.audio.speech_tracks import episode_voice_config, hf_audio_tracks, performance_path


HF_VOICE_SHARDS = 8


def find_episode_for_hf_audio(drive, episode_id):
    episode_id = episode_id.strip()
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode_id):
        raise ValueError("Enter a FolioCase episode ID such as ep_book_002_p1.")
    root_id = channel_drive_root(drive, find_folder)
    state_id = find_folder(drive, "state", root_id) if root_id else None
    if not state_id:
        raise FileNotFoundError("FolioCase/state was not found on Drive.")
    for location in ("buffer", "archive"):
        parent_id = find_folder(drive, location, root_id)
        folder_id = find_folder(drive, episode_id, parent_id) if parent_id else None
        if folder_id:
            episode = read_json(drive, "episode.json", folder_id)
            if episode.get("episode_id") != episode_id:
                raise ValueError(f"Drive folder {episode_id} has a mismatched episode.json.")
            cost.bind(episode_id, drive, folder_id)
            brand = read_json(drive, "brand.json", state_id)
            return brand, (folder_id, episode)
    raise FileNotFoundError(f"{episode_id} was not found in FolioCase buffer or archive.")


def hf_voice_batches(tracks):
    batches = [[] for _ in range(HF_VOICE_SHARDS)]
    load = [0] * HF_VOICE_SHARDS
    for filename in sorted(tracks, key=lambda name: len(tracks[name][0]), reverse=True):
        shard = min(range(HF_VOICE_SHARDS), key=load.__getitem__)
        batches[shard].append(filename)
        load[shard] += len(tracks[filename][0])
    return batches


async def build_hf_voice_shard(shard, *, episode_id=""):
    drive = get_drive_service()
    if episode_id:
        brand, (folder_id, episode) = find_episode_for_hf_audio(drive, episode_id)
    else:
        inputs = m2_input(drive, find_folder)
        if not inputs:
            print(f"No eligible buffered episode. HF voice job {shard} skipped.")
            return
        _, _, _, brand, (folder_id, episode) = inputs
        if episode.get("youtube_upload", {}).get("short_status") in {"uploaded", "failed"}:
            print(f"Episode {episode['episode_id']} is ready to archive. HF voice job {shard} skipped.")
            return

    voice_cfg = episode_voice_config(episode, brand.get("voice", {}))
    tracks = hf_audio_tracks(
        episode["script"], voice_cfg,
        include_outro=bool(episode_id) or not episode.get("youtube_upload", {}).get("youtube_video_id"),
    )
    batch = sorted(hf_voice_batches(tracks)[shard - 1])
    files = list_files_in_folder(drive, folder_id)
    print(f"HF voice job {shard}/{HF_VOICE_SHARDS}: {episode['episode_id']}, {len(batch)} tracks.", flush=True)
    with tempfile.TemporaryDirectory(prefix="foliocase_hf_") as work_dir:
        for filename in batch:
            if filename in files:
                try:
                    restore_voice_track(drive, files[filename], filename, work_dir)
                except (subprocess.CalledProcessError, ValueError):
                    print(f"Saved track is unreadable. Regenerating {filename}.", flush=True)
                else:
                    cost.cache_hit("voice")
                    print(f"Reused {filename}.", flush=True)
                    continue
            if os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip():
                raise RuntimeError("HF parallel synthesis requires the HF_TOKEN GitHub Actions secret.")
            wav_path = (Path(work_dir) / filename).with_suffix(".wav")
            narration, cue, chapter_style, line_styles, *extra = tracks[filename]
            beats = [item for item in extra if isinstance(item, list)]
            holds = next((item["story_holds"] for item in extra if isinstance(item, dict)), [])
            print(f"Generating {filename}.", flush=True)
            if beats:
                rows = await synthesize_performance(beats[0], cinematic.safe_cast(episode["script"].get("cast")),
                                                    voice_cfg, work_dir, wav_path, "indic",
                                                    cache=(drive, files, folder_id))
                upsert_json(drive, performance_path(filename).name, rows, folder_id)
            else:
                await synthesize_text(
                    narration, str(wav_path), voice_cfg, "indic", cue, chapter_style=chapter_style, line_styles=line_styles,
                    holds=holds,
                )
            save_voice_track(drive, folder_id, work_dir, filename, wav_path)
