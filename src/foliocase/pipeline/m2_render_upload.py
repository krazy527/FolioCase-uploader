"""Render or release a FolioCase episode. This is the M2 CLI entry point."""

import argparse
import asyncio
import http.client
import json
import os
from pathlib import Path
import subprocess
import urllib.error
import urllib.request

from googleapiclient.errors import HttpError

from foliocase.services import cost_receipt as cost
from foliocase.audio.elevenlabs_prefetch import build_elevenlabs_voice
from foliocase.audio.elevenlabs_voice import ElevenLabsModelConfigurationError, elevenlabs_quota_exceeded
from foliocase.publishing.episode_release import review_preflight
from foliocase.pipeline.motion_jobs import MAX_SHARDS as MAX_MOTION_SHARDS, run_shard as run_motion_shard
from foliocase.pipeline.render_workflow import main
from foliocase.audio.speech_pipeline import run_indic_worker
from foliocase.audio.speech_providers import log_provider_failure
from foliocase.audio.soundtrack import MUSIC_OVERRIDE_ENV, music_override, validate_music_choice
from foliocase.audio.voice_prefetch import HF_VOICE_SHARDS, build_hf_voice_shard
from foliocase.video.media_tools import require_media_tools


def cli():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--indic-worker", type=Path, help=argparse.SUPPRESS)
    mode.add_argument("--elevenlabs-voice", action="store_true", help="Prepare the selected episode's ElevenLabs audio.")
    mode.add_argument("--hf-voice-shard", type=int, choices=range(1, HF_VOICE_SHARDS + 1))
    mode.add_argument("--review-preflight", action="store_true", help="Determine whether M2 needs to render a preview.")
    mode.add_argument("--motion-plan", action="store_true", help="Write the 2.5D shard plan for the selected episode.")
    mode.add_argument("--motion-shard", type=int, choices=range(1, MAX_MOTION_SHARDS + 1),
                      help="Render one shard of the saved 2.5D plan.")
    parser.add_argument("--approve-preview", default="", help="Schedule the exact preview matching this approval code.")
    parser.add_argument("--mode", choices=("trial", "prod", "preview"), default=os.environ.get("FOLIOCASE_M2_MODE") or "prod")
    parser.add_argument("--episode", default="", help="Target a saved buffered episode, or leave empty for the queue.")
    parser.add_argument("--background-music", help="Use horror_piano, a Drive library MP3, or auto to clear the saved choice.")
    parser.add_argument("--trial-episode", default="", help="Render an episode from the private trial folder.")
    parser.add_argument("--trial-art", choices=("reuse", "klein", "schnell", "dev", "cards"), default="reuse")
    parser.add_argument("--trial-scene", type=int, help="Render one scene privately in Long and Short formats.")
    takelab_export = parser.add_mutually_exclusive_group()
    takelab_export.add_argument("--trial-takelab", action="store_true",
                                help="Export a local TakeLab comparison bundle for the selected Trial scene.")
    takelab_export.add_argument("--trial-takelab-drive", action="store_true",
                                help="Save a TakeLab comparison bundle for the selected scene in private Drive Trials.")
    takelab_preview = parser.add_mutually_exclusive_group()
    takelab_preview.add_argument("--takelab-export-scene", type=int, help="Capture a scene on the native Drive Preview timeline.")
    takelab_preview.add_argument("--takelab-preview-delivery", type=Path, help="Use a verified Phase 5 receipt in the Drive Preview Long.")
    takelab_preview.add_argument("--takelab-export-episode", type=Path, help="Capture all Long scenes and the Short.")
    takelab_preview.add_argument("--takelab-episode-delivery", type=Path, help="Save a fully animated Drive Preview.")
    takelab_preview.add_argument("--takelab-native-preview", action="store_true", help="Restore native picture in a fresh Drive Preview.")
    parser.add_argument("--hf-voice-episode", default="", help="Generate missing HF tracks for this episode ID.")
    args = parser.parse_args()
    takelab_preview_run = (args.takelab_export_scene is not None or args.takelab_preview_delivery
                           or args.takelab_native_preview or args.takelab_export_episode or args.takelab_episode_delivery)
    if takelab_preview_run and (args.mode != "preview" or not args.episode.strip() or args.review_preflight
                                or args.motion_plan or args.motion_shard or args.indic_worker or args.elevenlabs_voice
                                or args.hf_voice_shard is not None or args.hf_voice_episode):
        parser.error("TakeLab Drive Preview requires --mode preview, --episode, and ordinary M2 rendering.")
    if args.takelab_export_scene is not None and args.takelab_export_scene < 1:
        parser.error("Use a positive scene number for TakeLab export.")
    if (args.trial_takelab or args.trial_takelab_drive) and (
            args.mode != "trial" or args.trial_scene is None or args.trial_scene < 1):
        parser.error("TakeLab export requires --mode trial and a positive --trial-scene.")
    if args.trial_takelab_drive and not args.trial_episode.strip():
        parser.error("Select a saved --trial-episode for TakeLab Drive export.")
    if args.mode == "preview" and (args.approve_preview or args.hf_voice_episode):
        parser.error("Drive Preview cannot approve a release or run a standalone HF recovery.")
    if args.episode and (args.mode == "trial" or args.indic_worker or args.hf_voice_episode):
        parser.error("Use the episode input for production, Drive Preview or preview approval.")
    if args.episode:
        os.environ["FOLIOCASE_M2_EPISODE"] = args.episode.strip()
    if args.background_music is not None:
        os.environ[MUSIC_OVERRIDE_ENV] = args.background_music.strip()
    if not args.indic_worker and music_override():
        try:
            validate_music_choice(music_override())
        except ValueError as error:
            parser.error(str(error))
        if args.approve_preview or args.hf_voice_episode:
            parser.error("Background music applies to rendering. Approval uses the soundtrack from the saved preview.")
        if args.mode != "trial" and not os.environ.get("FOLIOCASE_M2_EPISODE", "").strip():
            parser.error("Select an episode when changing its background music.")
    os.environ["FOLIOCASE_M2_MODE"] = args.mode
    if not args.indic_worker:
        cost.start("m2", args.mode)
    if args.mode == "trial":
        if args.approve_preview or args.review_preflight or args.elevenlabs_voice or args.indic_worker or \
                args.hf_voice_shard is not None or args.hf_voice_episode or args.motion_plan or \
                args.motion_shard is not None:
            parser.error("Trial rendering has its own voice and preview path.")
        from foliocase.trials.trial_pipeline import render_trial
        require_media_tools()
        options = {"takelab": True} if args.trial_takelab else {}
        if args.trial_takelab_drive:
            options["takelab_drive"] = True
        render_trial(args.trial_episode.strip(), args.trial_art, args.trial_scene, **options)
        raise SystemExit(0)
    if args.trial_episode or args.trial_art != "reuse" or args.trial_scene is not None:
        parser.error("Trial inputs require --mode trial.")
    if args.hf_voice_episode and args.hf_voice_shard is None:
        parser.error("--hf-voice-episode requires --hf-voice-shard")
    if args.approve_preview and not args.review_preflight:
        parser.error("--approve-preview requires --review-preflight")
    if args.indic_worker:
        request_path = args.indic_worker
        payload = json.loads(request_path.read_text(encoding="utf-8"))
        asyncio.run(run_indic_worker(payload, str(request_path.parent)))
    elif args.elevenlabs_voice:
        try:
            ready = build_elevenlabs_voice()
        except urllib.error.HTTPError as error:
            with error:
                if elevenlabs_quota_exceeded(error):
                    print("[Warn] ElevenLabs has insufficient credits. Trying HF.", flush=True)
                else:
                    log_provider_failure("ElevenLabs", error)
            ready = None
        except ElevenLabsModelConfigurationError as error:
            print(f"[Warn] {error} Trying HF.", flush=True)
            ready = None
        except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
            log_provider_failure("ElevenLabs", error)
            ready = None
        if ready and os.environ.get("GITHUB_OUTPUT"):
            ready_folder, ready_voice, commercial, model = ready
            with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
                print(f"folder_id={ready_folder}", file=output)
                print(f"voice_id={ready_voice}", file=output)
                print(f"commercial={'true' if commercial else 'false'}", file=output)
                print(f"model={model}", file=output)
    elif args.hf_voice_shard is not None:
        asyncio.run(build_hf_voice_shard(args.hf_voice_shard, episode_id=args.hf_voice_episode))
    elif args.review_preflight:
        review_preflight(args.approve_preview.strip())
    elif args.motion_plan:
        require_media_tools()
        main(motion_plan=True)
    elif args.motion_shard is not None:
        require_media_tools()
        run_motion_shard(args.motion_shard)
    else:
        require_media_tools()
        if takelab_preview_run:
            main(takelab_export_scene=args.takelab_export_scene, takelab_delivery_path=args.takelab_preview_delivery,
                 takelab_native=args.takelab_native_preview, takelab_export_episode=args.takelab_export_episode,
                 takelab_episode_delivery=args.takelab_episode_delivery)
        else:
            main()


# Compatibility imports for callers of the original runner.
from foliocase.artwork.artwork_assets import upload_visuals
from foliocase.audio.background_music import episode_music_profiles
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.services.drive_utils import (
    download_file, get_drive_service, get_youtube_service, list_files_in_folder, read_json, upsert_bytes,
    upsert_json,
)
from foliocase.audio.elevenlabs_voice import (
    ELEVENLABS_CATEGORY_DELIVERY, ELEVENLABS_CATEGORY_KEYWORDS, ELEVENLABS_SCENE_DELIVERY,
    ELEVENLABS_VOICES_BY_CATEGORY, cinematic_cast_voices, decode_elevenlabs_part, elevenlabs_audio_tracks,
    elevenlabs_category_profile, elevenlabs_model_config, elevenlabs_model_rates, elevenlabs_part_name,
    elevenlabs_remaining_credits, elevenlabs_request, elevenlabs_subscription, elevenlabs_track_parts,
    elevenlabs_voice_request, select_elevenlabs_voice, synthesize_elevenlabs,
)
from foliocase.drafting.episode_opening import OPENING_MODES
from foliocase.channel.episode_queue import archive_records, list_episode_folders
from foliocase.publishing.episode_release import (
    add_long_video_details, announce_short_release, finalize_episode, pending_review, record_narration,
    release_preview, upload_video,
)
from foliocase.audio.media_mix import (
    BackgroundMusic, ambient_source, assemble_long_video, cinematic_music_sections, ducked_mix,
    ducked_music, music_filter, music_input, music_metadata, music_mix_graph, music_playlist,
    music_sections, select_cinematic_effects, sound_effect_inputs,
)
from foliocase.video.media_tools import (
    ffmpeg, format_ass_time, format_chapter_time, format_srt_time, measure_mix, media_duration,
)
from foliocase.audio.narration_delivery import (
    COLD_OPEN_TONE, DELIVERY, ELEVEN_FLASH, ELEVEN_MULTILINGUAL, ELEVEN_V3, elevenlabs_performance,
    multilingual_settings, sentence_delivery,
)
from foliocase.publishing import production_review as review
from foliocase.publishing.publish_metadata import (
    ELEVENLABS_TITLE_CREDIT, UPLOAD_TITLE_LIMIT, build_noir_thumbnail, description_opening,
    english_metadata, fit_thumbnail_text, get_or_create_playlist, hindi_metadata, long_title_suffix,
    long_upload_metadata, preview_packaging, short_upload_title,
)
from foliocase.video.render_assets import (
    BGM_READ_ERRORS, load_background_music, load_music_credit, prepare_background_music, prepare_brand_clip,
    prepare_render_assets, resolve_long_art, select_library_music,
)
from foliocase.video.render_clips import (
    fixed_card_filter, media_has_audio, normalize_brand_clip, render_brand_clip, render_scene_clip,
    scene_motion, scene_picture_filter,
)
from foliocase.video.render_long import chapter_page_turns, render_long_video
from foliocase.video.render_opening import (
    legacy_cold_open_break, phrase_break, planned_hook, split_hook_clip, voice_brand_outro,
)
from foliocase.pipeline.render_queue import brand_clip_versions, duration_fingerprint, m2_input, select_buffered_episode
from foliocase.video.render_settings import (
    CHAPTER_FADE_FRAMES, FONT_BOLD_PATH, FONT_HINDI_PATH, FRAME_RATE, INTRO_DURATION, OPENING_STING_SECONDS,
    OUTRO_ACTION_HOLD, OUTRO_DURATION, OUTRO_VOICE_DELAY, PAGE_TURN_SECONDS, SCENE_PAD, SHORT_FRAME_RATE,
)
from foliocase.video.render_shared import (
    NARRATOR_AVATARS_BY_VOICE, ass_text, avatar_shots, dialogue_edit, drive_card_cache,
    episode_card_sources, is_character_turn, opening_voice_lift, render_with_narrator, scene_artwork,
    select_narrator_avatar, voice_pauses, write_chapter_card,
)
from foliocase.video.render_short import (
    build_short_ass_captions, build_vertical_short, render_vertical_silent_clip, vertical_art,
)
from foliocase.audio.scene_sfx import SceneSoundCache
from foliocase.audio.speech_audio import (
    ELEVENLABS_FLASH_MASTER, ELEVENLABS_VOICE_MASTER, GTTS_PITCH_RATE, GTTS_VOICE_MASTER,
    InvalidSpeechError, PCM_RATE, VOICE_LEVELER, VOICE_MASTER, read_voice_frames, trim_speech_edges,
    write_joined_voice,
)
from foliocase.audio.speech_cache import (
    cached_narration, cached_voice_timing, join_voice_timing, restore_performance_cache,
    restore_voice_track, save_voice_timing, save_voice_track,
)
from foliocase.audio.speech_pipeline import (
    combine_voice_tracks, local_indic_episode, prepare_episode_voice, synthesize_batch,
    synthesize_cinematic_batch, synthesize_episode, synthesize_performance, voice_run_details,
)
from foliocase.audio.speech_providers import (
    EDGE_DELIVERY_ADJUSTMENTS, EDGE_HINT_TONES, EDGE_NARRATOR, GEMINI_NARRATOR, GEMINI_TTS_MODEL,
    GTTS_LANGUAGE, INDIC_CHAPTER_CONTINUITY, INDIC_CHAPTER_STYLES, INDIC_LINE_STYLES, INDIC_MODEL,
    MAX_SPEECH_CHUNK_WORDS, NARRATOR, OPENING_DELIVERY_STYLES, QUESTION_STYLE, SCENE_DELIVERY_STYLES,
    STORYTELLING_STYLE, edge_delivery_voice_settings, indic_line_styles, load_indic_model, speech_chunks,
    synthesize_gemini, synthesize_indic, synthesize_text,
)
from foliocase.audio.speech_tracks import (
    HF_AUDIO_CACHE_VERSION, REVIEW_VOICE_CACHE_VERSION, cinematic_render_summary, edge_cast_settings,
    edge_cast_voice, episode_voice_config, hf_audio_tracks, indic_cast_settings, indic_narrator,
    indic_track_cast, measured_performance, narration_cache_filename, narration_pace, narration_tracks,
    performance_path, performance_report, performance_rows, performance_tracks, provider_voice_cache_key,
    read_performance, speech_voice_config, voice_track_slot,
)
from foliocase.audio.voice_catalog import CATALOG, character_voice
from foliocase.audio.voice_prefetch import find_episode_for_hf_audio, hf_voice_batches


if __name__ == "__main__":
    cli()
