"""Generate and checkpoint paid ElevenLabs tracks for the selected episode."""

import http.client
import math
import os
from pathlib import Path
import subprocess
import tempfile
import wave

from googleapiclient.errors import HttpError

from foliocase.services import cost_receipt as cost
from foliocase.channel.channel_profile import authored_episode
from foliocase.services.drive_utils import find_folder, get_drive_service, list_files_in_folder, upsert_json
from foliocase.audio.elevenlabs_voice import (
    decode_elevenlabs_part, elevenlabs_audio_tracks, elevenlabs_model_config, elevenlabs_model_rates,
    elevenlabs_part_name, elevenlabs_remaining_credits, elevenlabs_subscription, elevenlabs_track_parts,
    select_elevenlabs_voice,
)
from foliocase.drafting.episode_length import length_plan
from foliocase.video.media_tools import ffmpeg, media_duration
from foliocase.audio.narration_delivery import ELEVEN_FLASH, configured_elevenlabs_model
from foliocase.pipeline.render_queue import m2_input
from foliocase.audio.speech_audio import (
    ELEVENLABS_FLASH_MASTER, ELEVENLABS_VOICE_MASTER, read_voice_frames, write_joined_voice,
)
from foliocase.audio.speech_cache import (
    cached_voice_timing, join_voice_timing, restore_voice_track, save_voice_timing, save_voice_track,
)
from foliocase.audio.speech_tracks import narration_pace, performance_path, performance_rows


def build_elevenlabs_voice():
    paid_key = os.environ.get("ELEVENLABS_PAID_API_KEY", "").strip()
    noncommercial = os.environ.get("FOLIOCASE_ELEVENLABS_NONCOMMERCIAL") == "true"
    if not paid_key and not noncommercial:
        return None
    api_key = paid_key or os.environ.get("ELEVENLABS_UNFUNDED_API_KEY", "").strip()
    if not api_key:
        print("No enabled ElevenLabs key configured. Trying HF.", flush=True)
        return None
    drive = get_drive_service()
    inputs = m2_input(drive, find_folder)
    if not inputs:
        return None
    _, _, _, _, (folder_id, episode) = inputs
    receipt = episode.get("youtube_upload", {})
    if receipt.get("short_status") in {"uploaded", "failed"}:
        return None
    if receipt.get("youtube_video_id") and receipt.get("voice_provider") != "elevenlabs":
        return None

    try:
        voice_id = select_elevenlabs_voice(episode)
    except ValueError as error:
        print(f"ElevenLabs voice selection failed: {error}", flush=True)
        return None
    print(f"ElevenLabs narrator for {episode.get('category') or 'General'}: {voice_id}.", flush=True)
    subscription = elevenlabs_subscription(api_key)
    commercial = bool(paid_key) and subscription["tier"].strip().casefold() != "free"
    if not commercial and not noncommercial:
        print("The funded ElevenLabs account is on the Free plan and requires noncommercial uploads. Trying HF.",
              flush=True)
        return None
    if not paid_key and subscription["tier"].strip().casefold() != "free":
        raise ValueError("The noncommercial key must belong to a Free account.")
    include_outro = not receipt.get("youtube_video_id")
    preferred = elevenlabs_model_config(episode, commercial)
    files = list_files_in_folder(drive, folder_id)
    # An automatic run can finish from a full existing Flash cache without buying a second recording.
    flash = elevenlabs_audio_tracks(episode, voice_id, commercial=commercial, include_outro=include_outro)
    auto_model = configured_elevenlabs_model() == "auto"
    if auto_model and include_outro and flash.keys() <= files.keys():
        preferred = ELEVEN_FLASH
    tracks = flash if preferred == ELEVEN_FLASH else elevenlabs_audio_tracks(
        episode, voice_id, model=preferred, commercial=commercial, include_outro=include_outro,
    )
    with tempfile.TemporaryDirectory(prefix="foliocase_elevenlabs_") as work_dir:
        def restore_cached(names, *, raw_parts=False):
            restored = {}
            for filename in names.keys() & files.keys():
                try:
                    path = restore_voice_track(drive, files[filename], filename, work_dir)
                    if raw_parts:
                        read_voice_frames(path)
                    restored[filename] = path
                    cost.cache_hit("voice")
                except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError, wave.Error):
                    print(f"Saved voice asset is unreadable. Regenerating {filename}.", flush=True)
            return restored

        model = preferred
        paths = restore_cached(tracks)
        missing = {name: track for name, track in tracks.items() if name not in paths}
        if missing:
            model, factor, max_chars = elevenlabs_model_rates(api_key, preferred, can_switch=include_outro)
            if model != preferred:
                print(f"ElevenLabs {preferred} unavailable. Trying {model} for the full narration.", flush=True)
                tracks = elevenlabs_audio_tracks(
                    episode, voice_id, model=model, commercial=commercial, include_outro=include_outro,
                )
                paths = restore_cached(tracks)
                missing = {name: track for name, track in tracks.items() if name not in paths}
            part_payloads = {
                part: payload for track in missing.values()
                for part, payload in elevenlabs_track_parts(track, voice_id, commercial).items()
            }
            part_paths = restore_cached(part_payloads, raw_parts=True)
            requests = [payload for name, payload in part_payloads.items() if name not in part_paths]
            requests.extend(track[0][0] for track in missing.values()
                            if len(track) == 1 and "_performance" not in track[0][0])
            if isinstance(max_chars, int) and max_chars > 0 and any(len(row["text"]) > max_chars for row in requests):
                raise ValueError(f"A narration request exceeds the character limit for {model}.")
            needed = sum(math.ceil(len(payload["text"]) * factor) for payload in requests)
            remaining = elevenlabs_remaining_credits(subscription)
            cost.elevenlabs_plan(sum(len(payload["text"]) for payload in requests), needed, remaining)
            print(f"ElevenLabs {model}: {len(requests)} new requests, up to {needed} credits, {remaining} available.",
                  flush=True)
            if needed > remaining:
                print("ElevenLabs has insufficient included credits. Trying HF.", flush=True)
                return None
            master = ELEVENLABS_FLASH_MASTER if model == ELEVEN_FLASH else ELEVENLABS_VOICE_MASTER
            timed_tracks = set(list(tracks)[:len(episode["script"]["scenes"])])
            part_timings = {}
            for filename, performance in missing.items():
                wav_path = (Path(work_dir) / filename).with_suffix(".wav")
                joined = wav_path.with_name("joined.wav")
                chunks = []
                timings = []
                units = [payload.get("_performance") for payload, _ in performance]
                structured = all(units)
                timed = filename in timed_tracks or structured
                for payload, pause in performance:
                    if len(performance) == 1 and not structured:
                        raw_wav = wav_path.with_name("single.wav")
                        timing = decode_elevenlabs_part(payload, voice_id, api_key, raw_wav, timed=timed)
                    else:
                        part = elevenlabs_part_name(payload, voice_id, commercial)
                        if part not in part_paths:
                            part_wav = (Path(work_dir) / part).with_suffix(".wav")
                            part_timings[part] = decode_elevenlabs_part(payload, voice_id, api_key, part_wav, timed=timed)
                            read_voice_frames(part_wav)
                            save_voice_track(drive, folder_id, work_dir, part, part_wav)
                            save_voice_timing(drive, folder_id, part, part_timings[part])
                            part_paths[part] = part_wav
                        elif timed and part not in part_timings:
                            part_timings[part] = cached_voice_timing(drive, folder_id, files, part)
                        timing = part_timings.get(part, [])
                        raw_wav = part_paths[part]
                    chunks.append((read_voice_frames(raw_wav, report_trim=True), pause))
                    timings.append(timing)
                offsets = write_joined_voice(joined, ((frames[:3], pause) for frames, pause in chunks))
                ffmpeg("-i", str(joined), "-af", master, "-c:a", "pcm_s16le", str(wav_path))
                if structured:
                    upsert_json(drive, performance_path(filename).name,
                                performance_rows(units, chunks, offsets, "elevenlabs"), folder_id)
                save_voice_track(drive, folder_id, work_dir, filename, wav_path)
                save_voice_timing(drive, folder_id, filename,
                                  join_voice_timing([frames for frames, _ in chunks], offsets, timings))
                paths[filename] = wav_path
        if not receipt.get("youtube_video_id") and not length_plan(episode["script"]) and not authored_episode(episode):
            scene_paths = list(tracks)[:len(episode["script"]["scenes"])]
            narration_pace([media_duration(paths[name]) for name in scene_paths], episode.get("word_count", 0))
    print(f"ElevenLabs audio ready for {episode['episode_id']} on {model} with voice {voice_id}.", flush=True)
    return folder_id, voice_id, commercial, model
