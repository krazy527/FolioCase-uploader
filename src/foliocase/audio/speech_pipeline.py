"""Synthesize episode narration with provider fallback and cache reuse."""

import asyncio
import http.client
import json
import os
from pathlib import Path
import subprocess
import sys
import wave

from googleapiclient.errors import HttpError

from foliocase import REPO_ROOT
from foliocase.channel.brand_copy import DEFAULT_SHORT_CTA, OUTRO_NARRATION, ending_invitation
from foliocase.drafting import cinematic
from foliocase.drafting.cinematic import short_story as validated_short_story
from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import upsert_json
from foliocase.audio.elevenlabs_voice import elevenlabs_audio_tracks
from foliocase.drafting.episode_length import length_plan
from foliocase.video.media_tools import media_duration
from foliocase.audio.narration_delivery import DELIVERY, ELEVEN_FLASH, ELEVEN_MODELS, configured_elevenlabs_model
from foliocase.publishing import production_review as review
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge
from foliocase.audio.speech_audio import VOICE_MASTER, read_voice_frames, write_joined_voice
from foliocase.audio.speech_cache import cached_narration, restore_performance_cache, restore_voice_track, save_voice_track
from foliocase.audio.speech_providers import (
    EDGE_NARRATOR, GEMINI_NARRATOR, GEMINI_TTS_MODEL, GTTS_LANGUAGE, INDIC_MODEL, log_provider_failure,
    synthesize_text,
)
from foliocase.audio.speech_tracks import (
    HF_AUDIO_CACHE_VERSION, REVIEW_VOICE_CACHE_VERSION, edge_cast_voice, held_track, hf_audio_tracks,
    indic_cast_settings, indic_narrator, indic_track_cast, narration_cache_filename, narration_pace,
    narration_holds, narration_tracks, performance_path, performance_rows, performance_tracks, provider_voice_cache_key,
    performance_units, read_performance, speech_voice_config, voice_track_slot,
)


async def synthesize_batch(narrations, voice_cfg, work_dir, provider, *, cache=None, cache_slots=None, holds=None):
    """``holds``, aligned with ``narrations`` (see ``narration_holds``), makes the narrator stop for story sounds."""
    paths = []
    for idx, (narration, cue, chapter_style, line_styles) in enumerate(narrations, start=1):
        audio_path = os.path.join(work_dir, f"voice_{idx:03d}.wav")
        track_holds = holds[idx - 1] if holds else []
        if cache:
            drive, files, folder_id = cache
            slot = cache_slots[idx - 1] if cache_slots else idx
            filename = narration_cache_filename(
                provider, voice_cfg, held_track((narration, cue, chapter_style, line_styles), track_holds), slot)
            if path := cached_narration(cache, filename, work_dir, provider):
                paths.append(path)
                continue
        await synthesize_text(
            narration, audio_path, voice_cfg, provider, cue, chapter_style=chapter_style, line_styles=line_styles,
            holds=track_holds,
        )
        if cache:
            save_voice_track(drive, folder_id, work_dir, filename, audio_path)
        paths.append(audio_path)
        print(f"{provider} TTS {idx}/{len(narrations)}", flush=True)
    return paths


async def synthesize_performance(beats, cast, voice_cfg, work_dir, audio_path, provider, *, cache=None):
    units, chunks = [], []
    indic_cast = (voice_cfg.get("episode_indic_cast") or indic_cast_settings(cast, voice_cfg)) if provider == "indic" else {}
    for unit, spoken in performance_units(beats):
        speaker, tone = unit["speaker"], unit["tone"]
        saved = voice_cfg.get("episode_edge_cast", {}).get(speaker)
        cfg = (edge_cast_voice(voice_cfg, cast[speaker], tone, saved=saved)
               if provider == "edge" else speech_voice_config(voice_cfg))
        spoken_voice = cfg.get("voice_id", EDGE_NARRATOR["voice_id"]) if provider == "edge" else None
        narrator_voice = voice_cfg.get("episode_edge_cast", {}).get("narrator", {})
        narrator_ref = narrator_voice.get("voice_id", voice_cfg.get("voice_id", EDGE_NARRATOR["voice_id"]))
        delivered_speaker = speaker if provider == "edge" else "narrator"
        if indic_cast:
            preset = indic_cast.get(speaker, indic_cast["narrator"])
            if preset != indic_cast["narrator"]:
                cfg["indic_description"] = preset["description"]
                delivered_speaker = speaker
            spoken_voice = preset["voice_ref"]
        voice_unit = {**unit, "intended_speaker": speaker, "speaker": delivered_speaker,
                      "voice_id": spoken_voice}
        if provider == "edge" and speaker != "narrator" and spoken_voice == narrator_ref:
            voice_unit["fallback_reason"] = "Character performance uses the narrator's voice identity"
        name = "cinematic_part_" + review.digest(
            [cinematic.VERSION, REVIEW_VOICE_CACHE_VERSION, provider, cfg, spoken, tone, VOICE_MASTER,
             *provider_voice_cache_key(provider, cfg)]
        )[:24] + ".flac"
        raw = Path(work_dir, name).with_suffix(".wav")
        if not raw.is_file() and cache:
            cached_narration(cache, name, work_dir, provider)
        if raw.is_file():
            try:
                read_voice_frames(raw)
            except (OSError, ValueError, wave.Error):
                raw.unlink()
        if not raw.is_file():
            temp = raw.with_suffix(".tmp.wav")
            await synthesize_text(spoken, str(temp), cfg, provider, tone, chapter_style=DELIVERY[tone].hint)
            read_voice_frames(temp)
            temp.replace(raw)
            if cache:
                drive, files, folder = cache
                files[name] = save_voice_track(drive, folder, work_dir, name, raw)
        chunks.append((read_voice_frames(raw, report_trim=True), unit["pause_ms"]))
        units.append(voice_unit)
    offsets = write_joined_voice(audio_path, ((data[:3], pause) for data, pause in chunks))
    rows = performance_rows(units, chunks, offsets, provider)
    performance_path(audio_path).write_text(json.dumps(rows, ensure_ascii=False), encoding="utf-8")
    return rows


async def synthesize_cinematic_batch(script, voice_cfg, work_dir, provider, *, cache=None, include_outro=True):
    story = validated_short_story(script)
    tracks = narration_tracks(script["scenes"], include_outro=include_outro, short_story=story,
                              short_cta=short_call_to_action(validated_short_bridge(script, story), script),
                              outro=ending_invitation(script))
    holds = narration_holds(script["scenes"], include_outro=include_outro, short_story=story)
    cast = cinematic.safe_cast(script.get("cast"))
    paths = []
    for index, (track, beats) in enumerate(zip(tracks, performance_tracks(script, include_outro), strict=True), 1):
        slot = voice_track_slot(index, len(script["scenes"]), include_outro)
        if beats:
            audio = str(Path(work_dir, f"cinematic_{provider}_{slot:03d}.wav"))
            await synthesize_performance(beats, cast, voice_cfg, work_dir, audio, provider, cache=cache)
        else:
            # synthesize_batch uses voice_001.wav when its slot is uncached.
            folder = Path(work_dir, f"cinematic_{provider}_{slot:03d}")
            folder.mkdir(exist_ok=True)
            audio, = await synthesize_batch([track], voice_cfg, folder, provider, cache=cache, cache_slots=[slot],
                                            holds=[holds[index - 1]])
        paths.append(audio)
    return paths


def local_indic_episode(narrations, voice_cfg, work_dir, slots, cache, script=None, *, include_outro=True, holds=None):
    enabled = script and cinematic.enabled(script)
    beats = performance_tracks(script, include_outro) if enabled else [[] for _ in narrations]
    # Performance tracks hold inside their beats; narrator-only tracks carry their holds separately.
    holds = [[] if directions else track_holds
             for directions, track_holds in zip(beats, holds or [[] for _ in narrations], strict=True)]
    cast = cinematic.safe_cast(script.get("cast")) if enabled else {}
    resolved = voice_cfg.get("episode_indic_cast") or indic_cast_settings(cast, voice_cfg)
    names = [narration_cache_filename("indic", voice_cfg, (
        *track, INDIC_MODEL, HF_AUDIO_CACHE_VERSION, *([cinematic.VERSION, directions] if directions else []),
        *([selection] if (selection := indic_track_cast(resolved, directions)) else []),
        *([{"story_holds": track_holds}] if track_holds else []),
    ), slot) for track, slot, directions, track_holds in zip(narrations, slots, beats, holds, strict=True)]
    paths = [cached_narration(cache, name, work_dir, "Indic Parler") if cache else None for name in names]
    if cache:
        for path, directions in zip(paths, beats, strict=True):
            if path and directions:
                restore_performance_cache(cache[0], cache[1], path)
    missing = [index for index, path in enumerate(paths) if path is None]
    if missing:
        request_path = Path(work_dir) / "indic_request.json"
        payload = {"texts": [narrations[index] for index in missing],
                   "voice": {**voice_cfg, "episode_indic_cast": resolved}}
        if any(beats[index] for index in missing):
            payload.update(performances=[beats[index] for index in missing], cast=script.get("cast"))
        if any(holds[index] for index in missing):
            payload["holds"] = [holds[index] for index in missing]
        request_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        timeout = int(os.environ.get("FOLIOCASE_INDIC_TIMEOUT_SECONDS", "1200"))
        subprocess.run([sys.executable, REPO_ROOT / "src" / "m2_render_upload.py", "--indic-worker", request_path],
                       timeout=timeout, check=True)
        for worker_index, index in enumerate(missing, start=1):
            path = os.path.join(work_dir, f"voice_{worker_index:03d}.wav")
            if cache:
                drive, _, folder_id = cache
                if beats[index]:
                    upsert_json(drive, performance_path(names[index]).name, read_performance(path), folder_id)
                save_voice_track(drive, folder_id, work_dir, names[index], path)
            paths[index] = path
    return paths


async def run_indic_worker(payload, work_dir):
    holds = payload.get("holds") or [[] for _ in payload["texts"]]
    if "performances" not in payload:
        await synthesize_batch(payload["texts"], payload["voice"], work_dir, "indic", holds=holds)
        return
    cast = cinematic.safe_cast(payload.get("cast"))
    for index, (track, beats) in enumerate(zip(payload["texts"], payload["performances"], strict=True), 1):
        target = Path(work_dir, f"voice_{index:03d}.wav")
        if beats:
            await synthesize_performance(beats, cast, payload["voice"], work_dir, target, "indic")
        else:
            narration, tone, chapter, lines = track
            await synthesize_text(narration, str(target), payload["voice"], "indic", tone,
                                  chapter_style=chapter, line_styles=lines, holds=holds[index - 1])
        print(f"indic TTS {index}/{len(payload['texts'])}", flush=True)


def synthesize_episode(scenes, voice_cfg, work_dir, word_count, brand_clip_duration, preference,
                       *, try_local_indic=False, include_outro=True, cache=None, short_story=(), cinematic_script=None,
                       short_cta=DEFAULT_SHORT_CTA, outro=(OUTRO_NARRATION, "")):
    # Keep the same narrator for all scenes and the Short. Retry the entire episode on provider failure.
    narrations = narration_tracks(scenes, include_outro=include_outro, short_story=short_story, short_cta=short_cta,
                                  outro=ending_invitation(cinematic_script) if cinematic_script else outro)
    holds = narration_holds(scenes, include_outro=include_outro, short_story=short_story)
    scene_count = len(scenes)
    slots = [voice_track_slot(index, scene_count, include_outro) for index in range(1, len(narrations) + 1)]
    missing_actions_token = os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip()
    if preference == "edge-tts":
        print("Edge TTS selected for this run.", flush=True)
    elif (preference == "hf-indic-parler" or try_local_indic) and not missing_actions_token:
        print(f"Starting local Indic Parler TTS ({INDIC_MODEL}).", flush=True)
        try:
            paths = local_indic_episode(narrations, voice_cfg, work_dir, slots, cache, holds=holds,
                                        **({"script": cinematic_script, "include_outro": include_outro}
                                           if cinematic_script else {}))
            narration_pace([media_duration(path) for path in paths[:scene_count]], word_count, brand_clip_duration)
            print("Voice provider used: Indic Parler TTS.", flush=True)
            return paths, "indic"
        except (HttpError, http.client.HTTPException, subprocess.SubprocessError, OSError, ValueError) as error:
            log_provider_failure("Indic Parler", error)
    elif preference == "hf-indic-parler":
        print("[Warn] HF_TOKEN is missing. Trying Edge TTS first.", flush=True)

    providers = [("edge", "Edge TTS"), ("gtts", "gTTS")]
    if preference == "gtts":
        providers.reverse()
    if preference in {"auto", "gemini"}:
        if os.environ.get("GEMINI_TTS_FREE_API_KEY", "").strip():
            providers.insert(0, ("gemini", "Gemini Flash-Lite TTS"))
        else:
            print("[Warn] GEMINI_TTS_FREE_API_KEY is missing. Trying Edge TTS.", flush=True)

    for provider, name in providers:
        try:
            print(f"Trying {name} narration.", flush=True)
            if cinematic_script and cinematic.enabled(cinematic_script):
                paths = asyncio.run(synthesize_cinematic_batch(cinematic_script, voice_cfg, work_dir, provider,
                                                               cache=cache, include_outro=include_outro))
            else:
                paths = asyncio.run(synthesize_batch(narrations, voice_cfg, work_dir, provider,
                                                     cache=cache, cache_slots=slots, holds=holds))
            narration_pace([media_duration(path) for path in paths[:scene_count]], word_count, brand_clip_duration)
            print(f"Voice provider used: {name}.", flush=True)
            return paths, provider
        except Exception as error:
            log_provider_failure(name, error)
            last_error = error
    raise RuntimeError("No TTS provider could synthesize the episode") from last_error


def combine_voice_tracks(drive, files, tracks, work_dir, word_count, brand_clip_duration, provider_name,
                         scene_count, *, performance_folder=None):
    missing = [name for name in tracks if name not in files]
    if missing:
        raise ValueError(f"{len(missing)} {provider_name} tracks are missing for this episode.")
    paths = [restore_voice_track(drive, files[name], name, work_dir) for name in tracks]
    cost.cache_hit("voice", len(paths))
    if performance_folder:
        for path in paths:
            restore_performance_cache(drive, files, path)
    narration_pace([media_duration(path) for path in paths[:scene_count]], word_count, brand_clip_duration)
    print(f"Voice provider used: {provider_name}, {len(paths)} tracks assembled from Drive.", flush=True)
    return paths


def prepare_episode_voice(drive, files, episode, voice_cfg, work_dir, word_count, brand_clip_duration,
                          *, episode_folder_id, include_outro=True, allow_synthesis=True):
    """Voice tracks for the render. With ``allow_synthesis=False`` only tracks made earlier in this run (the
    ElevenLabs or HF jobs) are used and ``(None, None, None)`` means none were ready; nothing is synthesized."""
    script = episode["script"]
    adaptive_length = length_plan(script)
    if adaptive_length:
        # Runtime is a render decision after actual brand clips and narration are measured.
        word_count = 0
    scene_count = len(script["scenes"])
    preference = os.environ.get("FOLIOCASE_TTS_PROVIDER", "auto")
    receipt = episode.get("youtube_upload") or {}
    saved_provider = receipt.get("voice_provider") if receipt.get("youtube_video_id") else None
    if preference == "auto" and saved_provider in {"edge", "gtts", "gemini"}:
        preference = {"edge": "edge-tts", "gtts": "gtts", "gemini": "gemini"}[saved_provider]
    hf_result = os.environ.get("FOLIOCASE_HF_VOICE_RESULT")
    elevenlabs_folder = os.environ.get("FOLIOCASE_ELEVENLABS_READY_FOLDER")
    voice_id = os.environ.get("FOLIOCASE_ELEVENLABS_READY_VOICE", "")
    if preference == "auto" and elevenlabs_folder == episode_folder_id and voice_id:
        try:
            commercial = os.environ.get("FOLIOCASE_ELEVENLABS_COMMERCIAL") == "true"
            model = os.environ.get("FOLIOCASE_ELEVENLABS_READY_MODEL") or ELEVEN_FLASH
            tracks = elevenlabs_audio_tracks(
                episode, voice_id, model=model, commercial=commercial, include_outro=include_outro,
            )
            paths = combine_voice_tracks(
                drive, files, tracks, work_dir, word_count, brand_clip_duration, "ElevenLabs", scene_count,
                **({"performance_folder": episode_folder_id} if cinematic.enabled(script) else {}),
            )
            return paths, "elevenlabs", voice_id
        except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
            log_provider_failure("ElevenLabs cache", error)
    if preference in {"auto", "hf-parallel"}:
        if preference == "auto" and hf_result not in (None, "success"):
            print(f"[Warn] Parallel Indic Parler jobs finished with status {hf_result}.", flush=True)
        else:
            try:
                tracks = hf_audio_tracks(script, voice_cfg, include_outro=include_outro)
                paths = combine_voice_tracks(
                    drive, files, tracks, work_dir, word_count, brand_clip_duration, "Indic Parler TTS", scene_count,
                    **({"performance_folder": episode_folder_id} if cinematic.enabled(script) else {}),
                )
                return paths, "indic", None
            except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
                if preference == "hf-parallel":
                    raise
                print(f"[Warn] Could not use parallel Indic Parler tracks: {error}", flush=True)

    if not allow_synthesis:
        return None, None, None
    story = validated_short_story(script)
    paths, provider = synthesize_episode(
        script["scenes"], voice_cfg, work_dir, word_count, brand_clip_duration, preference,
        try_local_indic=preference == "auto" and bool(elevenlabs_folder), include_outro=include_outro,
        cache=(drive, files, episode_folder_id),
        short_story=story, short_cta=short_call_to_action(validated_short_bridge(script, story), script),
        **({"outro": ending_invitation(script)} if script.get("ending_invitation") or script.get("channel_copy") else {}),
        **({"cinematic_script": script} if cinematic.enabled(script) else {}),
    )
    return paths, provider, None


def voice_run_details(provider, voice_cfg, elevenlabs_voice_id, receipt=None):
    preference = os.environ.get("FOLIOCASE_TTS_PROVIDER", "auto")
    if preference == "auto":
        eleven_enabled = os.environ.get("FOLIOCASE_ELEVENLABS_CONFIGURED") == "true" or elevenlabs_voice_id
        preferred = "elevenlabs" if eleven_enabled else "indic"
        if receipt and receipt.get("youtube_video_id"):
            preferred = receipt.get("voice_provider") or preferred
    else:
        preferred = {"hf-parallel": "indic", "hf-indic-parler": "indic", "edge-tts": "edge"}.get(preference, preference)
    if provider == "elevenlabs":
        model = os.environ.get("FOLIOCASE_ELEVENLABS_READY_MODEL") or ELEVEN_FLASH
        voice = elevenlabs_voice_id
    elif provider == "indic":
        model = INDIC_MODEL
        voice = indic_narrator(voice_cfg)["voice_ref"]
    elif provider == "gemini":
        model, voice = GEMINI_TTS_MODEL, voice_cfg.get("gemini_voice", GEMINI_NARRATOR)
    elif provider == "edge":
        model, voice = "edge-tts", voice_cfg.get("voice_id", EDGE_NARRATOR["voice_id"])
    else:
        model, voice = "gTTS", voice_cfg.get("gtts_language", GTTS_LANGUAGE)
    requested_model = configured_elevenlabs_model()
    model_fallback = provider == "elevenlabs" and requested_model in ELEVEN_MODELS and requested_model != model
    return {
        "provider": provider, "model": model, "voice": voice,
        "preferred_provider": preferred, "fallback": provider != preferred or model_fallback,
        **({"requested_model": requested_model} if model_fallback else {}),
    }
