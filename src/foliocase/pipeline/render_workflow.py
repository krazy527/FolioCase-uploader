"""Orchestrate production previews, uploads and resumed renders."""

from copy import deepcopy
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile

from foliocase.publishing.series_playlist import add_to_series_playlist, link_short_to_long, with_series_links
from foliocase.publishing.audio_similarity import audio_repeats, audio_signature, recent_signatures
from foliocase.publishing.thumbnail_styles import recent_styles
from foliocase.video.shot_locks import SHOT_PLAN_FILE, auto_lock
from foliocase.artwork.image_similarity import frame_similarity, look_consistency
from foliocase.drafting import cinematic
from foliocase.channel.channel_profile import authored_episode, needs_preview, publication_mode, upload_profile, verify_youtube_channel
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.services.drive_utils import (
    download_file, find_folder, get_drive_service, get_or_create_folder, get_youtube_service, list_file_metadata,
    list_files_in_folder, read_json, upsert_bytes, upsert_json,
)
from foliocase.pipeline import motion_jobs
from foliocase.video.video_style import STYLES, pin_video_style, releasing, video_style
from foliocase.audio.elevenlabs_voice import cinematic_cast_voices
from foliocase.drafting.episode_length import DurationNeedsReview, length_plan
from foliocase.publishing.episode_release import (
    add_long_video_details, announce_short_release, finalize_episode, pending_review, record_narration,
    upload_video,
)
from foliocase.audio.media_mix import CINEMATIC_SFX_VERSION, music_metadata
from foliocase.video.media_tools import ffmpeg, measure_mix, media_duration
from foliocase.publishing import production_review as review
from foliocase.publishing import takelab_preview
from foliocase.publishing.publish_metadata import (
    ELEVENLABS_TITLE_CREDIT, build_noir_thumbnail, episode_tags, long_upload_metadata, preview_packaging,
    short_upload_description, short_upload_title,
)
from foliocase.publishing.publishing_schedule import next_long_slot, policy, short_slot, timestamp
from foliocase.video.render_assets import prepare_render_assets, resolve_long_art
from foliocase.video.render_long import render_long_video
from foliocase.pipeline.render_queue import brand_clip_versions, duration_fingerprint, m2_input, preview_only
from foliocase.video.render_shared import drive_card_cache, narrator_avatar_allowed, select_narrator_avatar
from foliocase.video.render_short import build_vertical_short
from foliocase.audio.custom_sfx import paid_sounds_allowed
from foliocase.audio.scene_sfx import SceneSoundCache
from foliocase.audio.soundtrack import music_override, requested_music
from foliocase.audio.speech_cache import cached_voice_timing
from foliocase.audio.pronunciation import caption_words
from foliocase.audio.speech_pipeline import prepare_episode_voice, voice_run_details
from foliocase.audio.speech_tracks import episode_voice_config
from foliocase.video.visual_pacing import AUDIO_FIRST_VERSION, STORYBOARD_FILE
from foliocase.audio.voice_catalog import CATALOG_PATH
from foliocase.publishing.youtube_captions import CAPTIONS_FILE


def optional_history(drive, state_id):
    """history.json for advisory comparisons; a missing or unreadable file only means no hints."""
    try:
        return read_json(drive, "history.json", state_id)
    except Exception as error:
        print(f"[Warn] Upload history unavailable for comparisons ({type(error).__name__}).", flush=True)
        return {}


def uploaded_thumbnail_styles(drive, state_id):
    """Layouts of recent uploads, so the next thumbnail looks different."""
    return recent_styles(optional_history(drive, state_id))


def settle_video_style(drive, episode_folder, episode, brand):
    """Pin the channel's style into episode.json before the first preview (see docs/VIDEO_STYLE.md)."""
    if episode.get("video_style") in STYLES or releasing(episode):
        return
    _, preview = review.existing_preview(drive, episode_folder)
    if pin_video_style(episode, brand, has_preview=bool(preview)):
        upsert_json(drive, "episode.json", episode, episode_folder)
        print(f"Video style for this episode: {episode['video_style']} (channel default, pinned before the preview).",
              flush=True)


def motion_gate(drive, inputs):
    """Why the read-only motion plan job should stop, or None."""
    state_id, _, _, brand, (episode_folder, episode) = inputs
    _, preview = review.existing_preview(drive, episode_folder)
    if reason := motion_jobs.plan_gate(episode, brand, bool(preview)):
        return reason
    if preview and preview["source_sha256"] == review.preview_source(drive, episode_folder, state_id, episode, brand):
        return "the saved preview is current"
    return None


def resolve_once(resolve):
    """The 2.5D plan pass and the render ask for the same artwork; resolve it once."""
    saved = []

    def resolver(plans):
        if saved and saved[0][0] == plans:
            return saved[0][1]
        result = resolve(plans)
        saved[:] = [(plans, result)]
        return result
    return resolver


def motion_setup(drive, episode_folder, episode, brand, work_dir):
    """A factory of MotionRenderers sharing the shard store, or None with the reason for still images."""
    if video_style(episode, brand) != "2.5d":
        return None, None
    from foliocase.video.motion.depth import engine_status
    from foliocase.video.motion.renderer import MotionRenderer

    ready, reason = engine_status()
    if not ready:
        print(f"[Warn] 2.5D engine unavailable ({reason}). Rendering still images for this episode.", flush=True)
        return None, reason
    store = motion_jobs.DriveMotionStore(drive, episode_folder)

    def renderer(**options):
        return MotionRenderer(Path(work_dir), episode_id=episode["episode_id"], store=store, **options)
    renderer.store = store
    return renderer, None


def drop_motion_clips(new_motion):
    """Delete the episode's shard clips once the Long they were made for is saved or uploaded."""
    if not new_motion:
        return
    try:
        new_motion.store.remove()
    except Exception as error:  # noqa: BLE001 - leftover clips only take Drive space
        print(f"[Warn] 2.5D shard clips were kept in Drive ({type(error).__name__}).", flush=True)


def main(*, motion_plan=False, takelab_export_scene=None, takelab_delivery_path=None, takelab_native=False,
         takelab_export_episode=None, takelab_episode_delivery=None):
    """Render, preview or release the selected episode. ``motion_plan`` writes the 2.5D shard plan instead: it never
    pins, releases or synthesizes, and besides the plan it writes only the artwork and cards the render would make
    (and then reuses) and the job's cost receipt."""
    takelab_run = (takelab_export_scene is not None or takelab_delivery_path is not None or takelab_native
                   or takelab_export_episode is not None or takelab_episode_delivery is not None)
    if takelab_run and (motion_plan or not preview_only()):
        raise ValueError("TakeLab scene inputs are only available in Drive Preview mode.")
    drive = get_drive_service()
    inputs = m2_input(drive, find_folder if motion_plan else get_or_create_folder)
    if not inputs:
        print("No eligible buffered episode. Render skipped.")
        if motion_plan:
            motion_jobs.skip("no eligible episode")
        return

    state_id, buffer_id, archive_id, brand, (ep_folder_id, episode) = inputs
    take_lab_export, take_lab_delivery = None, None
    if takelab_run:
        if os.environ.get("TAKELAB_DAILY_EPISODE") and video_style(episode) != "video":
            raise ValueError("The buffered episode's Video (TakeLab) style changed after M2 preflight.")
        if takelab_export_scene is not None:
            take_lab_export = takelab_preview.SceneExport(episode, takelab_export_scene)
        if takelab_delivery_path is not None:
            take_lab_delivery = takelab_preview.SceneDelivery(episode, takelab_delivery_path)
        if takelab_export_episode is not None:
            take_lab_export = takelab_preview.EpisodeExport(episode, takelab_export_episode)
        if takelab_episode_delivery is not None:
            take_lab_delivery = takelab_preview.EpisodeDelivery(episode, takelab_episode_delivery)
    receipt = episode.setdefault("youtube_upload", {})
    source = None
    authored = authored_episode(episode)
    profile = episode.get("content_profile") or {}
    forced_preview = preview_only()
    private = forced_preview or publication_mode(brand) == "private"
    continuing = receipt.get("youtube_video_id") and not receipt.get("approved_preview_sha256")
    review_enabled = (not continuing or private) and (forced_preview or video_style(episode) == "video" or episode.get(review.TAKELAB_SELECTION)
                                                      or review.review_required() or needs_preview(brand, episode))
    fallback_review = not continuing and review.review_voice_fallback()
    if motion_plan:
        if reason := motion_gate(drive, inputs):
            motion_jobs.skip(reason)
            return
    reviewing = review_enabled or fallback_review or receipt.get("approved_preview_sha256")
    if not (motion_plan or reviewing):
        # pending_review pins the style on review runs; a direct release pins it here.
        settle_video_style(drive, ep_folder_id, episode, brand)
    if not motion_plan and reviewing:
        variant_options = {"takelab_variant": take_lab_delivery.provenance if take_lab_delivery else None,
                           "takelab_export": bool(take_lab_export), "takelab_native": takelab_native} if takelab_run else {}
        render, source = pending_review(drive, inputs, **variant_options)
        if not render:
            return
        if not (review_enabled or fallback_review):
            source = None
    if not motion_plan and video_style(episode) == "video" and not continuing and not (take_lab_export or take_lab_delivery):
        raise ValueError("Use the hosted TakeLab workflow to create a Video preview.")
    print(f"Processing {episode['episode_id']}.")
    if receipt.get("short_status") in {"uploaded", "failed"}:
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)
        return

    script = episode["script"]
    upload_settings = upload_profile(episode)
    voice_cfg = episode_voice_config(episode, brand.get("voice", {}))
    with tempfile.TemporaryDirectory(prefix="foliocase_") as work_dir:
        files_map = list_files_in_folder(drive, ep_folder_id)
        card_cache = drive_card_cache(drive, ep_folder_id, files_map, work_dir)
        scenes = script["scenes"]
        render_episode = {**episode, "script": deepcopy(script)}

        video_id = receipt.get("youtube_video_id")
        intro_path, outro_path, tracks = prepare_render_assets(
            drive, state_id, work_dir, brand, needs_brand_clips=not video_id, episode=episode,
        )
        choice = requested_music(episode)
        if not motion_plan and music_override() and choice != episode.get("background_music_choice", ""):
            if choice:
                episode["background_music_choice"] = choice
            else:
                episode.pop("background_music_choice", None)
            upsert_json(drive, "episode.json", episode, ep_folder_id)
        bgm = tracks[0] if tracks else None
        primary_music = music_metadata(bgm)
        music_credit = bgm.credit if bgm else ""
        brand_clip_duration = sum(media_duration(path) for path in (intro_path, outro_path) if path)
        voice_paths, voice_provider, elevenlabs_voice_id = prepare_episode_voice(
            drive, files_map, episode, voice_cfg, work_dir,
            word_count=episode.get("word_count", 0) if not video_id and not authored else 0,
            brand_clip_duration=brand_clip_duration,
            episode_folder_id=ep_folder_id, include_outro=not video_id, allow_synthesis=not motion_plan,
        )
        if voice_paths is None:
            motion_jobs.skip("the voices are made in the render job")
            return
        voice_details = voice_run_details(voice_provider, voice_cfg, elevenlabs_voice_id, receipt)
        cast_voices = None
        if cinematic.enabled(script):
            cast = cinematic.safe_cast(script.get("cast"))
            if voice_provider == "elevenlabs":
                cast_voices = cinematic_cast_voices(episode, elevenlabs_voice_id)
                delivered = cast_voices
            elif voice_provider == "edge":
                voice_details["edge_cast"] = voice_cfg["episode_edge_cast"]
                delivered = {speaker: preset["voice_id"] for speaker, preset in voice_details["edge_cast"].items()}
            elif voice_provider == "indic":
                voice_details["indic_cast"] = voice_cfg["episode_indic_cast"]
                voice_details["narrator_settings"] = {"indic_description": voice_details["indic_cast"]["narrator"]["description"]}
                delivered = {speaker: preset["voice_ref"] for speaker, preset in voice_details["indic_cast"].items()}
            else:
                delivered = dict.fromkeys(cast, voice_details["voice"])
                voice_details["narrator_settings"] = {
                    "gemini": {"gemini_voice": voice_details["voice"]},
                    "gtts": {"gtts_language": voice_details["voice"]},
                }[voice_provider]
            voice_details["cast"] = {
                speaker: {"role": actor.get("voice_role", "narrator"), "voice_ref": delivered.get(speaker),
                          **({"fallback_reason": "narrator-only provider"}
                             if speaker != "narrator" and voice_provider in {"gemini", "gtts"}
                             else {"fallback_reason": "uses episode narrator"}
                             if speaker != "narrator" and (
                                 voice_provider in {"elevenlabs", "indic", "edge"} and delivered[speaker] == voice_details["voice"]
                             ) else {})}
                for speaker, actor in cast.items()
            }
        render_episode["resolved_narration"] = voice_details
        if fallback_review and voice_details["fallback"]:
            print(f"Narration switched to {voice_details['model']}. Saving a preview for approval.", flush=True)
        elif not review_enabled:
            source = None
        print(f"Narration for this render: {voice_details}.", flush=True)
        audio_paths = voice_paths[:len(scenes)]
        cta_path = voice_paths[len(scenes)]
        outro_voice = voice_paths[len(scenes) + 1] if not video_id else None
        short_story_audio = voice_paths[len(scenes) + 1 + (not video_id):]
        narrator = select_narrator_avatar(voice_provider, elevenlabs_voice_id, voice_cfg,
                                          cast_enabled=cinematic.enabled(script)) \
            if narrator_avatar_allowed(episode, brand) else None
        if narrator and narrator.name:
            print(f"Narrator avatar selected: {narrator.name} ({voice_provider}).", flush=True)
        elevenlabs_commercial = os.environ.get("FOLIOCASE_ELEVENLABS_COMMERCIAL") == "true"
        title_credit = ELEVENLABS_TITLE_CREDIT if elevenlabs_voice_id and not elevenlabs_commercial else ""
        youtube = None
        preview_media, preview_metadata, qa = {}, {}, {}
        music_mix = {}
        voice_mix, levels = {}, {}
        sound_effects = []
        voice_timing = {
            path: cached_voice_timing(drive, ep_folder_id, files_map, Path(path).name)
            for path in (*audio_paths, *short_story_audio)
        } if voice_provider == "elevenlabs" else None
        if voice_timing:
            for scene, path in zip(scenes, audio_paths, strict=True):
                voice_timing[path] = caption_words(scene, voice_timing[path])
            if short_story_audio:
                for beat, path in zip(cinematic.short_story(script), short_story_audio, strict=True):
                    voice_timing[path] = caption_words(beat, voice_timing[path])
        resolve_visuals = resolve_once(lambda plans: resolve_long_art(
            drive, ep_folder_id, render_episode, brand, work_dir, files_map, plans,
        ))
        picture_plan = {"outro_path": outro_path, "outro_voice": outro_voice, "voice_timing": voice_timing,
                        "card_cache": card_cache, "resolve_visuals": resolve_visuals}
        if motion_plan:
            from foliocase.video.motion.renderer import MotionRenderer

            planner = MotionRenderer(Path(work_dir), episode_id=episode["episode_id"], plan_only=True)
            render_long_video(render_episode, audio_paths, work_dir, intro_path, tracks, motion=planner, **picture_plan)
            motion_jobs.publish_plan(drive, ep_folder_id, episode["episode_id"], planner,
                                     list_file_metadata(drive, ep_folder_id))
            return
        new_motion, motion_fallback = motion_setup(drive, ep_folder_id, episode, brand, work_dir)
        style_report = {"style": video_style(episode, brand),
                        **({"fallback": motion_fallback} if motion_fallback else {})}
        if not video_id:
            brand_ranges = [] if source else None
            music_mix["long"] = []
            runtime = {}
            long_motion = None
            try:
                if new_motion:
                    # Plan the 2.5D clips with the render's own timing, take the shards' clips, make the rest here.
                    planner = new_motion(plan_only=True)
                    render_long_video(render_episode, audio_paths, work_dir, intro_path, tracks, motion=planner,
                                      **picture_plan)
                    made, failed = planner.prerender()
                    print(f"2.5D clips: {planner.from_store} from shards, {made} rendered here, "
                          f"{len(failed)} failed.", flush=True)
                    long_motion = new_motion()
                    long_motion.from_store = planner.from_store  # clips taken from shards, for the report
                scene_options = {"take_lab_export": take_lab_export, "take_lab_delivery": take_lab_delivery} if takelab_run else {}
                try:
                    final_mp4, srt_path, chapter_lines, long_music_credit = render_long_video(
                        render_episode, audio_paths, work_dir, intro_path, tracks, narrator=narrator,
                        sound_cache=SceneSoundCache(drive, state_id, work_dir, allow_paid=paid_sounds_allowed()),
                        brand_ranges=brand_ranges, music_report=music_mix["long"], sfx_report=sound_effects,
                        duration_report=runtime, motion=long_motion, **picture_plan, **scene_options,
                    )
                except takelab_preview.ExportedScene as error:
                    if not take_lab_export:
                        raise
                    print(f"TakeLab Drive Preview source bundle: {error.args[0]}", flush=True)
                    return
                if (take_lab_export and not takelab_export_episode) or (take_lab_delivery and not take_lab_delivery.used):
                    raise ValueError("The selected TakeLab scene was not reached in the Long render.")
            except DurationNeedsReview as error:
                plan = length_plan(script) or {}
                episode["duration_review"] = {
                    **error.details, "profile": plan.get("profile", profile.get("preset")),
                    "target_minutes": plan.get("target_minutes"),
                    "scene_count": len(scenes),
                    "input_sha256": duration_fingerprint(episode, brand, brand_clip_versions(drive, state_id)),
                }
                upsert_json(drive, "episode.json", episode, ep_folder_id)
                print(f"Runtime needs review for {episode['episode_id']}: {episode['duration_review']}", flush=True)
                if os.environ.get("GITHUB_STEP_SUMMARY"):
                    measured = error.details.get("duration_seconds", error.details.get("natural_seconds"))
                    with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
                        print(f"### Runtime review for {episode['episode_id']}\n\n{error} "
                              f"Measured {measured / 60:.2f} minutes. See the saved draft for details.", file=summary)
                return
            if long_motion is not None:
                style_report["long"] = long_motion.report("2.5d")
            if takelab_export_episode:
                build_vertical_short(render_episode, files_map, drive, audio_paths, cta_path, work_dir, bgm,
                                     story_audio_paths=short_story_audio, card_cache=card_cache,
                                     voice_timing=voice_timing, animation_export=take_lab_export)
                return
            storyboard_path = Path(work_dir, STORYBOARD_FILE)
            upsert_bytes(drive, STORYBOARD_FILE, storyboard_path.read_bytes(), "application/json", ep_folder_id)
            plan_path = Path(work_dir, SHOT_PLAN_FILE)
            if plan_path.is_file():
                # The portal locks scenes from this file; M2 reuses locked plans on later renders.
                upsert_bytes(drive, SHOT_PLAN_FILE, plan_path.read_bytes(), "application/json", ep_folder_id)
                if source and not episode.get("shot_locks") and \
                        (brand.get("content") or {}).get("lock_shots_after_preview") is True:
                    episode["shot_locks"] = auto_lock(episode, json.loads(plan_path.read_text(encoding="utf-8")))
                    print(f"Locked the shots of {len(episode['shot_locks'])} scenes after the first preview.", flush=True)
                    upsert_json(drive, "episode.json", episode, ep_folder_id)
            if episode.pop("duration_review", None):
                upsert_json(drive, "episode.json", episode, ep_folder_id)
            levels["long"] = measure_mix(final_mp4)
            voice_mix["long"] = voice_details
            thumbnail_name = script.get("thumbnail_image_file") or "thumbnail_base.jpg"
            thumbnail_base = os.path.join(work_dir, thumbnail_name)
            if takelab_episode_delivery and thumbnail_name not in files_map:
                first_shot = json.loads(storyboard_path.read_text(encoding="utf-8"))["shots"][0]
                thumbnail_base = str(Path(work_dir) / first_shot["asset"])
            else:
                download_file(drive, files_map[thumbnail_name], thumbnail_base)
            thumbnail = os.path.join(work_dir, "thumbnail.jpg")
            thumbnail_style = build_noir_thumbnail(
                thumbnail_base, thumbnail, episode["book_title"], episode["category"], script.get("thumbnail_hook"),
                brand=brand, episode=episode, recent=uploaded_thumbnail_styles(drive, state_id))
            title, description = long_upload_metadata(episode, brand, chapter_lines, title_credit=title_credit)
            long_metadata = {"title": title, "description": description,
                             "tags": episode_tags(episode), "music_credit": long_music_credit, **upload_settings}
            if source:
                qa["episode.mp4"] = review.check_media(
                    final_mp4, brand_ranges=brand_ranges,
                    mastering=json.loads(storyboard_path.read_text(encoding="utf-8")).get("loudness_master"),
                    **({"min_long_seconds": profile["min_long_seconds"]} if authored else {}),
                )
                if script.get("story_bible"):
                    # Story previews also report caption coverage and every heard asset's licence for review.
                    qa["captions.srt"] = review.caption_alignment(srt_path, script["scenes"],
                                                                  qa["episode.mp4"]["duration_seconds"])
                    preview_metadata["asset_rights"] = review.asset_rights(primary_music, sound_effects)
                preview_media.update({"episode.mp4": final_mp4, CAPTIONS_FILE: srt_path, "thumbnail.jpg": thumbnail,
                                      review.MOBILE_THUMBNAIL: review.build_mobile_thumbnail(thumbnail, work_dir),
                                      STORYBOARD_FILE: str(storyboard_path)})
                preview_metadata["long"] = long_metadata
                preview_metadata["packaging"] = preview_packaging(drive, ep_folder_id, episode, brand, title, title_credit)
                preview_metadata["thumbnail_style"] = thumbnail_style
                preview_metadata["audio_signature"] = audio_signature(music_mix["long"], sound_effects)
                preview_metadata["audio_repeats"] = audio_repeats(
                    preview_metadata["audio_signature"],
                    recent_signatures(optional_history(drive, state_id), episode["episode_id"]))
                preview_metadata["sound_effects"] = sound_effects
                preview_metadata["cinematic_sfx_version"] = CINEMATIC_SFX_VERSION
                preview_metadata["video_style"] = style_report
                if runtime:
                    preview_metadata["duration"] = runtime
            else:
                now = datetime.now(timezone.utc)
                publish_at = timestamp(next_long_slot(brand, read_json(drive, "history.json", state_id), now))
                upsert_bytes(drive, CAPTIONS_FILE, Path(srt_path).read_bytes(), "application/x-subrip", ep_folder_id)
                youtube = get_youtube_service()
                pinned = verify_youtube_channel(youtube, brand, receipt.get("youtube_channel_id"))
                if pinned:
                    receipt["youtube_channel_id"] = pinned
                video_id = upload_video(youtube, final_mp4, publish_at=publish_at,
                                        **with_series_links(long_metadata, drive, profile, receipt, "long"))
                receipt.update(youtube_video_id=video_id, publish_at=publish_at, captions={"status": "pending"},
                           short_delay_hours=policy(brand)[2].total_seconds() / 3600)
                receipt["packaging"] = {
                    "title": title, "title_id": "default", "thumbnail_md5": review.file_digest(thumbnail),
                    "thumbnail_style": thumbnail_style,
                    "thumbnail_status": "pending",
                }
                if runtime:
                    receipt["duration"] = runtime
                receipt["background_music"] = primary_music
                receipt["video_style"] = style_report
                receipt.setdefault("background_music_mix", {})["long"] = music_mix["long"]
                receipt["sound_effects"] = sound_effects
                receipt["audio_signature"] = audio_signature(music_mix["long"], sound_effects)
                record_narration(receipt, "long", voice_details, levels["long"])
                if cast_voices:
                    receipt["cinematic_cast_voices"] = cast_voices
                upsert_json(drive, "episode.json", episode, ep_folder_id)
                print(f"Uploaded long video {video_id}. Scheduled for {publish_at}.")
                add_long_video_details(youtube, receipt, thumbnail, srt_path, episode["category"],
                                       **({"profile": profile} if profile else {}))
                add_to_series_playlist(youtube, drive, receipt, profile, episode["episode_id"])
                upsert_json(drive, "episode.json", episode, ep_folder_id)
                drop_motion_clips(new_motion)

        else:
            resolve_long_art(drive, ep_folder_id, render_episode, brand, work_dir, files_map)
        if youtube is None and not source:
            youtube = get_youtube_service()
            verify_youtube_channel(youtube, brand, receipt.get("youtube_channel_id"))
        try:
            short_motion = new_motion() if new_motion else None
            final_short = build_vertical_short(
                render_episode, files_map, drive, audio_paths, cta_path, work_dir, bgm, narrator=narrator,
                story_audio_paths=short_story_audio, card_cache=card_cache, motion=short_motion,
                **({"animation_delivery": take_lab_delivery} if takelab_episode_delivery else {}),
                **({"sound_cache": SceneSoundCache(drive, state_id, work_dir, allow_paid=paid_sounds_allowed()), "voice_timing": voice_timing}
                   if cinematic.enabled(script) or render_episode.get("production_plan") else {}),
            )
            if short_motion is not None:
                style_report["short"] = short_motion.report("2.5d")
            short_storyboard = Path(work_dir, SHORT_STORYBOARD_FILE)
            storyboard_bytes = short_storyboard.read_bytes()
            upsert_bytes(drive, SHORT_STORYBOARD_FILE, storyboard_bytes, "application/json", ep_folder_id)
            short_bridge = json.loads(storyboard_bytes).get("short_bridge")
            levels["short"] = measure_mix(final_short)
            voice_mix["short"] = voice_details
            music_mix["short"] = primary_music
            label = bgm.filename or "saved track" if bgm else "FFmpeg ambient synth"
            print(f"BGM Short: {primary_music['source']} ({label}).", flush=True)
            short_title = short_upload_title(episode, title_credit, standalone=bool(short_story_audio))
            short_description = short_upload_description(episode, brand, short_bridge)
            short_metadata = {"title": short_title, "description": short_description,
                              "tags": episode_tags(episode, short=True), "music_credit": music_credit, **upload_settings}
            if source:
                sample = str(Path(work_dir) / "voice_sample.mp3")
                ffmpeg("-i", audio_paths[0], "-t", "25", "-codec:a", "libmp3lame", sample)
                qa["short.mp4"] = review.check_media(final_short, short=True,
                                                     mastering=json.loads(storyboard_bytes).get("loudness_master"))
                preview_media.update({"short.mp4": final_short, "voice_sample.mp3": sample,
                                      SHORT_STORYBOARD_FILE: str(short_storyboard),
                                      "storyboard.jpg": review.build_storyboard(render_episode["script"]["scenes"], work_dir)})
                preview_metadata.update(
                    short=short_metadata, voice_provider=voice_provider, elevenlabs_voice_id=elevenlabs_voice_id,
                    background_music=primary_music, background_music_mix=music_mix,
                    narration=voice_mix, audio_mix=levels, voice_request=review.requested_voice(),
                    requested_avatar=os.environ.get("FOLIOCASE_NARRATOR_AVATAR") or "auto",
                )
                if short_bridge:
                    preview_metadata["short_bridge"] = short_bridge
                if cast_voices:
                    preview_metadata["cinematic_cast_voices"] = cast_voices
                preview_metadata["voice_catalog_checksum"] = review.file_digest(CATALOG_PATH)
                if script.get("story_first"):
                    long_board = json.loads(Path(work_dir, STORYBOARD_FILE).read_text(encoding="utf-8"))
                    short_board = json.loads(Path(work_dir, SHORT_STORYBOARD_FILE).read_text(encoding="utf-8"))
                    preview_metadata["story_scorecard"] = review.story_scorecard(script, long_board, short_board)
                    if script.get("story_bible"):
                        # Reviewer signal for repeated-looking frames; never blocks the preview.
                        preview_metadata["visual_similarity"] = {
                            **frame_similarity(work_dir, long_board.get("shots", [])),
                            "look": look_consistency(work_dir, long_board.get("shots", []), script["scenes"]),
                        }
                if episode.get("audio_first_visuals") == AUDIO_FIRST_VERSION:
                    # The render may have added referenced base artwork to Drive.
                    source = review.preview_source(drive, ep_folder_id, state_id, episode, brand)
                if take_lab_delivery:
                    takelab_preview.verify_final_preview(qa)
                    preview_metadata[review.TAKELAB_METADATA] = take_lab_delivery.provenance
                    takelab_preview.save_selection(drive, ep_folder_id, episode, take_lab_delivery.provenance)
                elif takelab_native:
                    takelab_preview.check_selection(drive, ep_folder_id, episode)
                review.save_preview(drive, ep_folder_id, episode, source, preview_media, preview_metadata, qa)
                drop_motion_clips(new_motion)
                if takelab_native and episode.get(review.TAKELAB_SELECTION):
                    takelab_preview.save_selection(drive, ep_folder_id, episode, None)
                return
            short_publish_at = timestamp(short_slot(brand, receipt["publish_at"], datetime.now(timezone.utc),
                                                 delay_hours=receipt.get("short_delay_hours")))
            short_id = upload_video(youtube, final_short, publish_at=short_publish_at,
                                    **with_series_links(short_metadata, drive, profile, receipt, "short",
                                                        link_short=link_short_to_long(brand)))
        except Exception as error:
            if source:
                raise
            print(f"[Warn] Short render/upload failed: {error}")
            receipt.update(short_video_id=None, short_publish_at=None, short_status="failed")
        else:
            receipt.update(short_video_id=short_id, short_publish_at=short_publish_at, short_status="uploaded")
            if short_motion is not None:
                receipt.setdefault("video_style", style_report)["short"] = style_report["short"]
            add_to_series_playlist(youtube, drive, receipt, profile, episode["episode_id"], cut="short")
            receipt.setdefault("background_music_mix", {})["short"] = music_mix["short"]
            record_narration(receipt, "short", voice_details, levels["short"])
        episode["status"] = "uploaded"
        upsert_json(drive, "episode.json", episode, ep_folder_id)
        if receipt.get("short_status") == "uploaded":
            announce_short_release(receipt)
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)
