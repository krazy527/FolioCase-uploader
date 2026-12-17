"""Store and restore voice tracks, word timing and cache identities."""

import http.client
import math
from pathlib import Path
import subprocess

from googleapiclient.errors import HttpError

from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import download_file, read_json, upsert_bytes, upsert_json
from foliocase.video.media_tools import ffmpeg, media_duration
from foliocase.audio.scene_sfx import CACHE_ERRORS
from foliocase.audio.speech_audio import PCM_RATE
from foliocase.audio.speech_providers import log_provider_failure
from foliocase.audio.speech_tracks import performance_path
from foliocase.video.visual_pacing import timing_filename


def cached_narration(cache, filename, work_dir, provider):
    drive, files, _ = cache
    if filename in files:
        try:
            path = restore_voice_track(drive, files[filename], filename, work_dir)
        except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
            log_provider_failure(f"Cached {provider} track", error)
        else:
            cost.cache_hit("voice")
            print(f"Reused {filename}.", flush=True)
            return path
    return None


def restore_voice_track(drive, file_id, filename, work_dir):
    flac_path = Path(work_dir) / filename
    wav_path = flac_path.with_suffix(".wav")
    download_file(drive, file_id, str(flac_path))
    ffmpeg("-xerror", "-i", str(flac_path), "-c:a", "pcm_s16le", str(wav_path))
    if media_duration(str(wav_path)) <= 0:
        raise ValueError(f"Cached audio has no duration: {filename}")
    return str(wav_path)


def save_voice_track(drive, folder_id, work_dir, filename, wav_path):
    flac_path = Path(work_dir) / filename
    ffmpeg("-i", str(wav_path), "-c:a", "flac", str(flac_path))
    file_id = upsert_bytes(drive, filename, flac_path.read_bytes(), "audio/flac", folder_id)
    print(f"Saved {filename} to Drive.", flush=True)
    return file_id


def cached_voice_timing(drive, folder, files, name):
    sidecar = timing_filename(name)
    if sidecar in files:
        try:
            saved = read_json(drive, sidecar, folder)
            if isinstance(saved, dict) and isinstance(saved.get("words"), list) and all(
                isinstance(row, list) and len(row) == 3 and isinstance(row[0], str)
                and all(type(value) in (int, float) and math.isfinite(value) for value in row[1:])
                for row in saved["words"]
            ):
                return saved["words"]
        except (HttpError, http.client.HTTPException, OSError, ValueError) as error:
            print(f"[Warn] Voice timing cache could not be read ({type(error).__name__}).", flush=True)
    return []


def save_voice_timing(drive, folder, name, words):
    if words:
        try:
            upsert_json(drive, timing_filename(name), {"words": words}, folder)
        except (HttpError, http.client.HTTPException, OSError) as error:
            print(f"[Warn] Voice saved without its timing cache ({type(error).__name__}).", flush=True)


def join_voice_timing(chunks, offsets, timings):
    if not all(timings):
        return []
    words = []
    for (audio, _, _, trim), offset, part in zip(chunks, offsets, timings, strict=True):
        left, right = trim / PCM_RATE, (trim + len(audio) // 2) / PCM_RATE
        for word, start, end in part:
            if end <= left or start >= right:
                continue
            shift = (offset - trim) / PCM_RATE
            words.append((word, max(left, start) + shift, min(right, end) + shift))
    return words


def restore_performance_cache(drive, files, path):
    sidecar = performance_path(path)
    if sidecar.name in files:
        try:
            download_file(drive, files[sidecar.name], str(sidecar))
        except CACHE_ERRORS as error:
            print(f"[Warn] Performance timing unavailable ({type(error).__name__}).", flush=True)
