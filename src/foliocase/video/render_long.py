"""Plan and render the Long episode with measured speech and scene timing."""

from contextlib import nullcontext
from dataclasses import replace
import json
import math
import os
from pathlib import Path
import subprocess

from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.mastering import master_cut
from foliocase.audio.story_sounds import story_music_windows

from PIL import Image

from foliocase.audio.background_music import episode_music_profiles
from foliocase.channel.brand_copy import ending_invitation
from foliocase.video.caption_timing import timed_captions, wrap_caption
from foliocase.drafting import cinematic
from foliocase.video.context_labels import MAX_LONG_LABELS, chapter_overlay_window, plan_context_labels, schedule_label_sounds
from foliocase.video.documentary_cards import CardCache, MAX_LONG_CARDS, qualify_card
from foliocase.video.editorial_badges import artwork_transitions, editorial_candidates, key_stat_badge, stat_pill_requested
from foliocase.drafting.episode_length import (
    DurationNeedsReview, LENGTH_PROFILES, MAX_RUNTIME_SECONDS, MIN_RUNTIME_SECONDS, flexible_pace,
    length_plan,
)
from foliocase.drafting.episode_opening import HOOK_TARGET_SECONDS, OPENING_MODES, hook_sentence_count, story_disclosure
from foliocase.audio.media_mix import (
    STORY_DUCK_CAP, assemble_long_video, long_cinematic_effect_limit, select_cinematic_effects,
)
from foliocase.video.media_tools import ffmpeg, format_chapter_time, format_srt_time, media_duration
from foliocase.video.render_clips import (
    ending_card_enabled, picture_moves, render_brand_clip, render_scene_clip, render_title_card,
)
from foliocase.video.render_opening import planned_hook, split_hook_clip, voice_brand_outro
from foliocase.video.shot_locks import SHOT_PLAN_FILE, locked_plan, plan_record
from foliocase.video.render_settings import FRAME_RATE, OPENING_STING_SECONDS, OUTRO_VOICE_DELAY, PAGE_TURN_SECONDS, SCENE_PAD
from foliocase.video.render_shared import (
    avatar_shots, dialogue_edit, episode_card_sources, is_character_turn, pool_artwork, scene_artwork, voice_pauses,
)
from foliocase.artwork.scene_direction import EMOTIONS, MUSIC_MOODS, cue_value, scene_anchor, scene_tension
from foliocase.audio.scene_sfx import CACHE_ERRORS, plan_scene_sound, replace_stock_foley, select_scene_sounds
from foliocase.audio.soundtrack import HORROR_PIANO
from foliocase.audio.speech_audio import PCM_RATE
from foliocase.audio.speech_tracks import cinematic_render_summary, measured_performance, narration_pace, performance_report
from foliocase.video.visual_pacing import (
    AUDIO_FIRST_VERSION, STORYBOARD_FILE, measure_speech, plan_visual_shots, storyboard_shots,
)
from foliocase.publishing.youtube_captions import CAPTIONS_FILE


def chapter_page_turns(chapters):
    # Scene 2 already follows the intro. Spread the effects over later chapter boundaries.
    boundaries = [
        index for index, (before, after) in enumerate(zip(chapters, chapters[1:]), start=2)
        if index > 2 and before != after
    ]
    count = min(len(boundaries), 3 if len(boundaries) >= 6 else 2)
    return {boundaries[step * len(boundaries) // (count + 1)] for step in range(1, count + 1)}


def render_long_video(episode, audio_paths, work_dir, intro_path=None, tracks=(), *, outro_path=None, narrator=None,
                      sound_cache=None, outro_voice=None, brand_ranges=None, music_report=None, sfx_report=None,
                      duration_report=None, trial=False, resolve_visuals=None, voice_timing=None, card_cache=None,
                      motion=None, on_scene_rendered=None, take_lab_export=None, take_lab_delivery=None):
    """Render the Long. ``motion`` (a MotionRenderer) gives 2.5D shots their clips; in its plan-only mode this
    stops after the picture plan, collects the clips to render and returns None."""
    scenes = episode["script"]["scenes"]
    plan = length_plan(episode["script"])
    if len(audio_paths) != len(scenes):
        raise ValueError(f"Expected {len(scenes)} narration tracks for the long video, got {len(audio_paths)}")
    story_first = episode["script"].get("story_first")
    full_animation = any(getattr(part, "full_animation", False) for part in (take_lab_delivery, take_lab_export))
    opening_mode = episode["script"].get("opening_mode")
    planned_opening = isinstance(opening_mode, str) and opening_mode in OPENING_MODES
    chapters = [scene.get("chapter", f"Part {idx}").strip() for idx, scene in enumerate(scenes, start=1)]
    page_turns = chapter_page_turns(chapters)
    clip_paths = []
    srt_blocks = []
    chapter_lines = []
    chapter_starts = []
    chapter_events = []
    brand_events = []
    timed_shots = []
    timed_sentences = []
    timed_words = {}
    timed_performance = []
    speaker_labels = []
    avatar_scene_ids = []
    mood_cues = []
    cinematic_sounds = []
    cinematic_profile = cinematic.enabled(episode["script"])
    profiles = episode_music_profiles(episode)
    chapter_music = []
    sound_plan = []
    context_labels = []
    previous_basis = previous_disclosure = None
    quiet_windows = []
    previous_chapter = None
    cursor = 0.0
    durations = [media_duration(path) for path in audio_paths]
    if full_animation and take_lab_delivery:
        print(f"[TakeLab] Preparing final Long with {len(scenes)} animated scenes.", flush=True)
    if intro_path is None and not story_first:
        intro_path = os.path.join(work_dir, "intro.mp4")
        render_brand_clip(intro_path)
    if outro_path is None:
        outro_path = os.path.join(work_dir, "outro.mp4")
        render_brand_clip(outro_path, outro=True)
    if outro_voice:
        outro_path = voice_brand_outro(outro_path, outro_voice, work_dir)
    intro_duration = 0.0 if story_first else media_duration(intro_path)
    outro_duration = media_duration(outro_path)
    if trial or story_first:
        pace = 1.0
        natural_seconds = sum(durations) + intro_duration + outro_duration + len(scenes) * SCENE_PAD
    elif plan:
        pace, natural_seconds = flexible_pace(durations, intro_duration + outro_duration, SCENE_PAD, FRAME_RATE)
        print(f"{plan['profile']} planned at {plan['target_minutes']} min. Natural runtime "
              f"{natural_seconds / 60:.2f} min, narration tempo {pace:.3f}×.", flush=True)
    else:
        pace = narration_pace(durations, episode.get("word_count", 0), intro_duration + outro_duration)
    reveal_chapters = set()
    beats_by_scene = [cinematic.scene_beats(episode["script"], scene) for scene in scenes]
    performances = [measured_performance(path, scene["narration"], pace) if cinematic_profile else []
                    for scene, path in zip(scenes, audio_paths, strict=True)]
    timings = [measure_speech(scene["narration"], raw / pace, voice_pauses(path, raw / pace, scale=1 / pace),
                              aligned_words=(voice_timing or {}).get(path, ()), tempo=pace, performance=performance)
               for scene, raw, path, performance in zip(scenes, durations, audio_paths, performances, strict=True)]
    frames = [math.ceil((timing.duration + SCENE_PAD) * FRAME_RATE) for timing in timings]
    opening_boundary = planned_hook(scenes[0], timings[0], planned=planned_opening, flexible=bool(story_first))
    bumper = None if story_first else opening_boundary
    sting = None
    watermark = None
    if story_first and opening_boundary:
        seconds = opening_boundary[0] / FRAME_RATE
        watermark = (seconds, min(seconds + 2.5, timings[0].duration))
        if seconds + OPENING_STING_SECONDS < timings[0].duration:
            sting_path = Path(work_dir, "opening_sting.wav")
            envelope = r"min(1\,t/0.035)*min(1\,(0.9-t)/0.19)*exp(-2.7*t)"
            try:
                ffmpeg("-f", "lavfi", "-i",
                       f"aevalsrc=0.16*(sin(2*PI*196*t)+0.35*sin(2*PI*293.66*t))*{envelope}:"
                       f"s={PCM_RATE}:d={OPENING_STING_SECONDS}", str(sting_path))
                sting = (str(sting_path), seconds, OPENING_STING_SECONDS)
            except subprocess.CalledProcessError:
                print("[Warn] Opening sting unavailable. Keeping the continuous opening.", flush=True)
    sources = episode_card_sources(episode)
    card_cache = card_cache or CardCache(work_dir)
    card_assets = {}
    stat_cards = {}
    shot_plans = []
    plan_records, lock_report = {}, {}
    for index, (scene, timing, count) in enumerate(zip(scenes, timings, frames, strict=True)):
        options = {"opening": index == 0, "bumper_cut": bumper[0] if index == 0 and bumper else None}
        if beats_by_scene[index] or scene.get("visual_pool"):
            options["cinematic_cuts"] = cinematic.shot_cues(scene, timing, beats_by_scene[index], performances[index])
        card = qualify_card(scene, sources) if len(card_assets) < MAX_LONG_CARDS or stat_pill_requested(scene) else None
        if card and stat_pill_requested(scene) and key_stat_badge(card, timing.sentences):
            stat_cards[scene["scene_id"]] = card
            card = None
        if len(card_assets) >= MAX_LONG_CARDS:
            card = None
        locked, lock_status = locked_plan(episode, scene["scene_id"], count)
        if lock_status:
            lock_report[str(scene["scene_id"])] = lock_status
        if locked:
            shot_plans.append(locked)
            plan_records[str(scene["scene_id"])] = plan_record(scene["scene_id"], count, locked)
            if card and any(shot.card for shot in locked):
                asset = card_cache.materialize(card.data, "wide")
                if asset:
                    card_assets[scene["scene_id"]] = asset
            continue
        shot_plan = plan_visual_shots(scene, timing, count, FRAME_RATE, card=card, **options)
        if card and any(shot.card for shot in shot_plan):
            asset = card_cache.materialize(card.data, "wide")
            if asset:
                card_assets[scene["scene_id"]] = asset
            else:
                shot_plan = plan_visual_shots(scene, timing, count, FRAME_RATE, **options)
        shot_plans.append(shot_plan)
        plan_records[str(scene["scene_id"])] = plan_record(scene["scene_id"], count, shot_plan)
    Path(work_dir, SHOT_PLAN_FILE).write_text(json.dumps(plan_records, ensure_ascii=False, indent=2), encoding="utf-8")
    if full_animation:
        from foliocase.publishing.takelab_preview import animated_storyboard_frames, long_animation_plan

        if take_lab_export:
            print(f"[TakeLab] Capturing narration and shot timing for {len(scenes)} Long scenes.", flush=True)
            for scene, voice, speech in zip(scenes, audio_paths, timings, strict=True):
                scene_id = scene["scene_id"]
                delivery_plan = long_animation_plan(scene, plan_records[str(scene_id)], speech, FRAME_RATE,
                                                    script=episode["script"])
                take_lab_export.capture_scene(work_dir, scene_id, voice, delivery_plan, FRAME_RATE, pace)
            return None, None, None, None
    use_legacy_art = not full_animation or getattr(take_lab_delivery, "short_needs_legacy_art", False)
    alternate_assets = resolve_visuals(shot_plans) if resolve_visuals and use_legacy_art else {}
    base_assets = {}
    art_fallbacks = {}

    def add_captions(cues, start, source_start=0):
        for cue in cues:
            srt_blocks.append(
                f"{len(srt_blocks) + 1}\n{format_srt_time(start + cue.start - source_start)} --> "
                f"{format_srt_time(start + cue.end - source_start)}\n{wrap_caption(cue.text)}\n"
            )

    def add_brand(kind, path, start, duration):
        if brand_ranges is not None:
            brand_ranges.append((start, start + duration))
        brand_events.append({"type": kind, "asset": Path(path).name,
                             "start_seconds": round(start, 6), "end_seconds": round(start + duration, 6)})

    rows = zip(scenes, chapters, audio_paths, timings, shot_plans, frames, strict=True)
    for idx, (scene, chapter, audio_path, speech, visual_shots, count) in enumerate(rows, start=1):
        audio_duration = speech.duration
        scene_id = scene["scene_id"]
        beats, performance = beats_by_scene[idx - 1], performances[idx - 1]
        emotion = cue_value(scene, "emotion", EMOTIONS)
        mood = cue_value(scene, "music_mood", MUSIC_MOODS)
        clip_duration = count / FRAME_RATE
        new_chapter = chapter != previous_chapter
        if new_chapter:
            chapter_lines.append(f"{format_chapter_time(cursor)} {chapter}")
            chapter_starts.append(cursor)
            chapter_events.append({"scene_id": scene_id, "chapter": chapter, "start_seconds": round(cursor, 6),
                                   "page_turn": idx in page_turns,
                                   **({"page_turn_start_seconds": round(cursor - PAGE_TURN_SECONDS, 6)}
                                      if idx in page_turns else {})})
            chapter_music.append((cursor, profiles[idx - 1]))
            previous_chapter = chapter
        lower_music = (mood == "quiet" or (emotion == "reveal" and scene_tension(scene) >= 4)) and len(quiet_windows) < 6
        beat = speech.anchor_time(scene) if lower_music else None
        if lower_music and beat is None and mood == "quiet" and not scene_anchor(scene):
            beat = 0.0
        image_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
        if Path(work_dir, image_name).is_file():
            base_assets[str(scene_id)] = image_name
        pictures = []
        picture_fallbacks = {}
        base_path = Path(work_dir, image_name)
        if not full_animation and any(not shot.card for shot in visual_shots):
            base_path, reason = scene_artwork(scene, base_path, allow_card=story_first or scene.get("visual_pool"))
            if reason:
                picture_fallbacks[base_path.name] = reason
        for shot in visual_shots:
            if full_animation:
                pictures.append((shot, base_path, shot.framing))
                continue
            if shot.intent and "visual_id" in shot.intent:
                path, item = pool_artwork(scene, shot.intent, work_dir)
                if not item or item["visual_id"] != shot.intent["visual_id"]:
                    picture_fallbacks[shot.number] = ("Used speaker artwork" if item else "Reframed scene base")
                if not item:
                    shot = replace(shot, reframe_base=True)
                pictures.append((shot, path or base_path, item["framing"] if item else shot.framing))
                continue
            alternate = alternate_assets.get(shot.intent.get("asset_key", scene_id)) if shot.intent else None
            if alternate and story_first:
                try:
                    with Image.open(Path(work_dir, alternate)) as image:
                        image.load()
                except (OSError, ValueError, SyntaxError):
                    alternate = None
            framing = shot.intent["shot_type"] if alternate else shot.framing
            asset = card_assets[scene_id] if shot.card else Path(work_dir, alternate) if alternate else base_path
            if shot.intent and not alternate and asset.name not in picture_fallbacks and "asset_key" in shot.intent:
                picture_fallbacks[shot.number] = "Planned detail artwork unavailable; reframed the scene image"
            pictures.append((shot, asset, framing))
        art_fallbacks[scene_id] = picture_fallbacks
        motion_clips = ()
        if motion is not None:
            moves = picture_moves(pictures, round(clip_duration * FRAME_RATE), zoom_in=idx % 2 == 1,
                                  opening=idx == 1, shot_type=pictures[0][2])
            motion_clips = motion.scene_clips(scene, pictures, moves, skip={
                asset.name for _, asset, _ in pictures if asset.name in picture_fallbacks})
            if motion.plan_only:
                continue
        clip_path = os.path.join(work_dir, f"clip_{idx:03d}.mp4")
        line_cues = scene.get("line_delivery")
        reveal = emotion == "reveal" or (isinstance(line_cues, list) and any(
            isinstance(cue, dict) and cue.get("tone") == "reveal" for cue in line_cues
        ))
        dialogue = any(is_character_turn(row) for row in (performance or beats))
        show_avatar = narrator and (idx in {1, len(scenes)}
                                    or ((reveal or dialogue) and chapter not in reveal_chapters and len(reveal_chapters) < 2))
        planned_cut = bumper[0] / FRAME_RATE if idx == 1 and bumper else None
        hook_seconds = 0
        if idx == 1:
            count = hook_sentence_count(scene, speech.sentences, flexible=bool(story_first))
            hook_boundary = speech.starts.get(count or 1, 10)
            hook_seconds = min(HOOK_TARGET_SECONDS, planned_cut or hook_boundary, speech.duration)
        blocked = [(shot.start_frame / FRAME_RATE, shot.end_frame / FRAME_RATE) for shot in visual_shots if shot.card]
        shots, dialogue_labels = dialogue_edit(performance, episode["script"], narrator if show_avatar else None,
                                               clip_duration, blocked=blocked)
        if not dialogue and show_avatar and narrator.name:
            shots = avatar_shots(scene, clip_duration, narrator.name)
        if shots and idx not in {1, len(scenes)}:
            reveal_chapters.add(chapter)
        artwork = [(shot.start_frame / FRAME_RATE, shot.end_frame / FRAME_RATE,
                    None if shot.card else scene.get("visual_basis")) for shot in visual_shots]
        changes, previous_basis = artwork_transitions(artwork, previous_basis, cut=planned_cut)
        disclosure = story_disclosure(scene)
        new_disclosure = disclosure if disclosure != previous_disclosure else None
        previous_disclosure = disclosure
        editorial = editorial_candidates(scene, speech.sentences, sources, art_changes=() if disclosure else changes,
                                          stat_card=stat_cards.get(scene_id))
        labels = plan_context_labels(
            scene, speech, start=cursor, previous=context_labels, limit=MAX_LONG_LABELS,
            blocked=blocked, cut=planned_cut, frame_rate=FRAME_RATE, editorial=editorial, disclosure=new_disclosure,
        )
        chapter_window = chapter_overlay_window(clip_duration, labels, blocked=blocked, cut=planned_cut) if new_chapter else None
        delivery_plan = plan_records[str(scene_id)]
        if full_animation:
            print(f"[TakeLab] Finishing Long scene {scene_id}.", flush=True)
            storyboard_version = take_lab_delivery.storyboard_version(scene_id)
            delivery_plan = long_animation_plan(scene, delivery_plan, speech, FRAME_RATE, script=episode["script"],
                                                legacy=storyboard_version is None, storyboard_version=storyboard_version)
        scene_media = take_lab_delivery.scene_media(work_dir, scene_id, audio_path, delivery_plan,
                                                     FRAME_RATE, pace) if take_lab_delivery else {}
        if full_animation:
            stills = animated_storyboard_frames(work_dir, scene_media["scene_picture"], delivery_plan, FRAME_RATE)
            pictures = [(shot, still, framing) for (shot, _, framing), still in zip(pictures, stills, strict=True)]
            base_assets[str(scene_id)] = stills[0].name
        foley_windows = getattr(take_lab_delivery, "foley_windows", ()) if "scene_foley" in scene_media else ()
        with (narrator.track(audio_path, shots, work_dir, pace=pace) if narrator else nullcontext()) as avatar_track:
            avatar_composited = render_scene_clip(
                str(pictures[0][1]), audio_path, clip_path, clip_duration,
                zoom_in=idx % 2 == 1, chapter=chapter if chapter_window else None, pace=pace, opening=idx == 1,
                chapter_fade_in=idx in page_turns, chapter_fade_out=idx + 1 in page_turns, avatar_track=avatar_track,
                shot_type=pictures[0][2], trial=trial and len(scenes) == 1, pictures=pictures, labels=[*labels, *dialogue_labels],
                chapter_window=chapter_window, dialogue_avatar=dialogue, hook_seconds=hook_seconds,
                motion_clips=motion_clips,
                **({"watermark": watermark} if idx == 1 and watermark else {}),
                **({"watermark_label": episode["content_profile"]["channel_name"]}
                   if idx == 1 and watermark and episode.get("content_profile") else {}),
                **scene_media,
            )
        if avatar_composited:
            avatar_scene_ids.append(scene_id)
        rendered_duration = media_duration(clip_path)
        if on_scene_rendered is not None:
            on_scene_rendered(scene_id, audio_path, clip_path, plan_records[str(scene_id)], FRAME_RATE)
        if take_lab_export:
            take_lab_export.capture(work_dir, scene_id, audio_path, clip_path, delivery_plan, FRAME_RATE, pace)
        hook_break = bumper if idx == 1 else None
        if idx == 1:
            try:
                if hook_break:
                    cut = hook_break[0] / FRAME_RATE
                    before, after = split_hook_clip(clip_path, cut, rendered_duration, work_dir)
            except CACHE_ERRORS as error:
                print(f"[Warn] Early intro unavailable ({type(error).__name__}). Using the completed hook.", flush=True)
                hook_break = None
            if planned_opening and not story_first:
                if hook_break:
                    print(f"Cold open cut at {cut:.2f}s before the bumper.", flush=True)
                else:
                    print("[Warn] No reliable pause at the marked hook boundary. Placing the bumper after Scene 1.",
                          flush=True)
        resumed = None
        if hook_break:
            before_duration = media_duration(before)
            after_duration = media_duration(after)
            resumed = cursor + before_duration + intro_duration
        def playback_time(seconds, *, ending=False):
            after_bumper = hook_break and (seconds > cut or seconds == cut and not ending)
            return round(resumed + seconds - cut if after_bumper else cursor + seconds, 6)

        if sound_cache is not None and (not story_first or scene.get("sfx")) and not any(
            beat["sfx_triggers"] for beat in beats
        ):
            cue = plan_scene_sound(
                scene, audio_duration, speech.pauses, cursor=cursor, chapter_open=new_chapter,
                page_turn=idx in page_turns, page_turn_end=idx + 1 in page_turns,
                hook_cut=cut if hook_break else None, resumed=resumed, sentence_starts=speech.starts,
            )
            if cue is not None:
                replace_stock_foley(cue, foley_windows, playback_time)
                sound_plan.append(cue)

        cinematic_sounds.extend(authored_cues(episode, scene_id, speech, playback_time))
        if cinematic_profile:
            limits = (cut,) if hook_break else ()
            effects, moods = cinematic.timed_cues(beats, speech, performance, playback_time, scene_id=scene_id, limits=limits)
            for effect in effects:
                replace_stock_foley(effect, foley_windows, playback_time)
            cinematic_sounds.extend(effects)
            mood_cues.extend(moods)
            if scene.get("emotion_phase"):
                chapter_events[-1].setdefault("emotion_curve", []).append({
                    "scene_id": scene_id, "phase": scene["emotion_phase"], "start_seconds": playback_time(0),
                })
            timed_performance.append(performance_report(scene, beats, performance, playback_time, cut=limits,
                                                        voice=episode.get("resolved_narration")))
            for label in dialogue_labels:
                start, end = label["start_seconds"], label["end_seconds"]
                edges = [start, *(edge for edge in limits if start < edge < end), end]
                speaker_labels.extend({**label, "scene_id": scene_id, "start_seconds": playback_time(left),
                                       "end_seconds": playback_time(right, ending=True)}
                                      for left, right in zip(edges, edges[1:]))
        if chapter_window:
            chapter_events[-1]["lower_third"] = {
                "corner": "bottom_left", "start_seconds": playback_time(chapter_window[0]),
                "end_seconds": playback_time(chapter_window[1], ending=True),
            }
        context_labels.extend({**label, "start_seconds": playback_time(label["start_seconds"]),
                               "end_seconds": playback_time(label["end_seconds"], ending=True)} for label in labels)
        timed_sentences.extend({
            "scene_id": scene_id, "sentence": number + 1, "scene_start_seconds": round(seconds, 6),
            "start_seconds": playback_time(seconds),
            "timing": "provider" if number in speech.provider_sentences else
                      "measured_pause" if number or seconds else "scene_start",
        } for number, seconds in speech.starts.items())
        if speech.words:
            timed_words[str(scene_id)] = [
                [word, playback_time(start), playback_time(end, ending=True)]
                for word, start, end in speech.words
                if not hook_break or not start < cut < end
            ]
        if hook_break:
            if lower_music and beat is not None:
                if beat < cut:
                    quiet_windows.append((cursor + beat, min(4, cut - beat), .48))
                else:
                    quiet_windows.append((resumed + beat - cut, min(4, audio_duration - beat), .48))
            boundary = hook_break[1]
            add_captions(speech.captions(0, boundary, 0, min(cut, before_duration)), cursor)
            add_captions(speech.captions(boundary, len(speech.sentences), cut,
                                         min(cut + after_duration, audio_duration)), resumed, cut)
            timed_shots.extend(storyboard_shots(scene_id, pictures, FRAME_RATE, source_start=0, source_end=cut,
                                                start=cursor, duration=before_duration))
            timed_shots.extend(storyboard_shots(scene_id, pictures, FRAME_RATE, source_start=cut,
                                                source_end=clip_duration, start=resumed, duration=after_duration,
                                                resumed=True))
            clip_paths.extend((before, intro_path, after))
            add_brand("intro", intro_path, resumed - intro_duration, intro_duration)
            cursor = resumed + after_duration
        else:
            if lower_music and beat is not None:
                quiet_windows.append((cursor + beat, min(4, audio_duration - beat), .48))
            add_captions(speech.captions(0, len(speech.sentences), 0, min(audio_duration, rendered_duration)), cursor)
            timed_shots.extend(storyboard_shots(scene_id, pictures, FRAME_RATE, source_start=0,
                                                source_end=clip_duration, start=cursor, duration=rendered_duration))
            clip_paths.append(clip_path)
            cursor += rendered_duration
            if idx == 1 and not story_first:
                clip_paths.append(intro_path)
                add_brand("intro", intro_path, cursor, intro_duration)
                cursor += intro_duration
        print(f"Rendered scene {idx}/{len(scenes)} with {len(visual_shots)} visual shot(s).")

    if motion is not None and motion.plan_only:
        return None
    if story_first:
        if watermark:
            brand_events.append({
                "type": "opening_watermark", "start_seconds": watermark[0], "end_seconds": watermark[1],
            })
        brand_events.append({
            "type": "opening_sting", "status": "used" if sting else "skipped",
            **({"asset": Path(sting[0]).name, "start_seconds": sting[1],
                "end_seconds": round(sting[1] + sting[2], 6)} if sting else {
                "reason": "No reliable hook boundary" if watermark is None else "Sting unavailable within the opening",
            }),
        })
    if ending_card_enabled(episode) and not full_animation:
        card_path = os.path.join(work_dir, "ending_card.mp4")
        try:
            card_duration = render_title_card(card_path, episode.get("book_title"))
        except (OSError, subprocess.SubprocessError) as error:
            print(f"[Warn] Ending card skipped ({type(error).__name__}).", flush=True)
            brand_events.append({"type": "ending_card", "status": "skipped", "reason": "card render failed"})
        else:
            clip_paths.append(card_path)
            add_brand("ending_card", card_path, cursor, card_duration)
            brand_events[-1]["status"] = "used"
            # Let the last line land in near silence; the bed returns under the outro.
            quiet_windows.append((cursor, card_duration, STORY_DUCK_CAP))
            cursor += card_duration
    if outro_voice:
        spoken_duration = min(media_duration(outro_voice), outro_duration - OUTRO_VOICE_DELAY)
        add_captions(timed_captions(ending_invitation(episode["script"])[0], spoken_duration, voice_pauses(outro_voice, spoken_duration)),
                     cursor + OUTRO_VOICE_DELAY)
    clip_paths.append(outro_path)
    add_brand("outro", outro_path, cursor, outro_duration)
    if outro_voice:
        brand_events[-1].update(narration_start_seconds=round(cursor + OUTRO_VOICE_DELAY, 6),
                                narration_end_seconds=round(cursor + OUTRO_VOICE_DELAY + spoken_duration, 6))
    cursor += outro_duration
    srt_path = os.path.join(work_dir, CAPTIONS_FILE)
    Path(srt_path).write_text("\n".join(srt_blocks), encoding="utf-8")
    final_mp4 = os.path.join(work_dir, "final_video.mp4")
    scene_effects = select_scene_sounds(sound_plan, sound_cache)
    occupied = [(start, start + length) for _, start, length in scene_effects]
    occupied.extend((event["start_seconds"], event["end_seconds"]) for event in brand_events
                    if event["type"] in ("intro", "outro") or event.get("status") == "used")
    occupied.extend((event["page_turn_start_seconds"], event["start_seconds"])
                    for event in chapter_events if event.get("page_turn"))
    cinematic_effect_limit = long_cinematic_effect_limit(cursor)
    story_effects = select_cinematic_effects(cinematic_sounds, sound_cache, limit=cinematic_effect_limit,
                                            occupied=occupied, horror_score=bool(tracks and tracks[0].source == HORROR_PIANO))
    scene_effects.extend(story_effects)
    quiet_windows.extend(story_music_windows(cinematic_sounds))
    if sting:
        scene_effects.append(sting)
    occupied.extend((effect[1], effect[1] + effect[2]) for effect in story_effects)
    sound_plan.extend(cinematic_sounds)
    scene_effects.extend(schedule_label_sounds(context_labels, work_dir, PCM_RATE, limit=6, occupied=occupied))
    scene_effects.sort(key=lambda effect: effect[1])
    if music_report is None:
        music_report = []
    picture_options = {"normalize_picture": True} if take_lab_delivery else {}
    try:
        music_credit = assemble_long_video(clip_paths, episode, cursor, final_mp4, tracks, chapter_starts, scene_effects,
                                           chapter_music=chapter_music, quiet_windows=quiet_windows,
                                           music_report=music_report, **({"mood_cues": mood_cues} if mood_cues else {}),
                                           **picture_options)
    except subprocess.CalledProcessError:
        if not (scene_effects or quiet_windows or mood_cues or len(tracks) > 1):
            raise
        print("[Warn] Scene-aware mix failed. Reassembling with the primary background track.", flush=True)
        quiet_windows.clear()
        music_report.clear()
        music_credit = assemble_long_video(clip_paths, episode, cursor, final_mp4, tracks[:1], music_report=music_report,
                                           **picture_options)
        if sting:
            next(row for row in brand_events if row["type"] == "opening_sting").update(
                status="skipped", reason="Scene-aware mix failed",
            )
        for cue in sound_plan:
            if cue["status"] == "used":
                cue.update(status="skipped", reason="scene-effects mix failed")
        for label in context_labels:
            label.pop("sound", None)
        for row in mood_cues:
            row.update(status="skipped", reason="scene-aware mix failed")
    # One fixed gain and a true-peak limiter bring the finished cut to streaming loudness.
    loudness_master = master_cut(final_mp4)
    if cinematic_profile:
        mixed = sum(cue["status"] == "used" for cue in cinematic_sounds)
        print(f"Long cinematic SFX: {mixed} of {len(cinematic_sounds)} cues mixed "
              f"(limit {cinematic_effect_limit} for {cursor / 60:.1f} min).", flush=True)
    for cue in sound_plan:
        label = f"Scene {cue['scene_id']} SFX {cue.get('kind') or 'cue'}"
        if cue["status"] == "used":
            print(f"{label} at {cue['start_seconds']:.2f}s for {cue['duration_seconds']:.2f}s.", flush=True)
        else:
            print(f"{label} skipped. {cue['reason']}.", flush=True)
    if sfx_report is not None:
        sfx_report.extend(sound_plan)
    final_duration = media_duration(final_mp4)
    for shot in timed_shots:
        fallbacks = art_fallbacks.get(shot["scene_id"], {})
        if reason := fallbacks.get(shot["asset"]):
            shot.update(visual_type="local_card", fallback_reason=reason)
        elif reason := fallbacks.get(int(shot["shot_id"].rsplit("sh", 1)[-1])):
            shot["fallback_reason"] = reason
        if motion is not None and shot["shot_id"] in motion.shot_modes:
            shot["picture_mode"] = motion.shot_modes[shot["shot_id"]]
        if take_lab_delivery and (getattr(take_lab_delivery, "full_animation", False)
                                  or shot["scene_id"] == take_lab_delivery.scene_id and "evidence" not in shot):
            shot["picture_mode"] = "takelab"
    visual_changes = sum(map(len, shot_plans)) - 1
    changes_per_minute = round(visual_changes * 60 / max(.01, cursor - intro_duration - outro_duration), 2)
    storyboard = {
        "version": AUDIO_FIRST_VERSION, "episode_id": episode["episode_id"], "frames_per_second": FRAME_RATE,
        "narration_tempo": round(pace, 6), "alignment": "provider_and_measured_silence" if timed_words else "measured_silence",
        "duration_seconds": final_duration,
        "visual_changes_per_story_minute": changes_per_minute, "base_assets": base_assets, "shots": timed_shots,
        "sentences": timed_sentences, "words": timed_words, "chapters": chapter_events,
        "brand": brand_events, "captions_file": CAPTIONS_FILE,
        "music": music_report, "quiet_music": quiet_windows, "sound_effects": sound_plan, "context_labels": context_labels,
        "loudness_master": loudness_master,
        **({"shot_locks": lock_report} if lock_report else {}),
        **({"video_style": motion.report("2.5d")} if motion is not None else {}),
        **({"performance_schema_version": cinematic.VERSION, "performance": timed_performance,
            "speaker_labels": speaker_labels, "avatar_scene_ids": avatar_scene_ids,
            "cinematic_summary": cinematic_render_summary(timed_performance, timed_shots),
            "cinematic_music": mood_cues} if cinematic_profile else {}),
    }
    Path(work_dir, STORYBOARD_FILE).write_text(json.dumps(storyboard, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    print(f"Visual edit: {visual_changes} changes, {changes_per_minute:.2f} per story minute, "
          f"{len(set(alternate_assets.values()) - set(base_assets.values()))} additional images.", flush=True)
    if trial:
        if duration_report is not None:
            duration_report.update(profile=(plan or {}).get("profile"), target_minutes=(plan or {}).get("target_minutes"),
                                   duration_seconds=round(final_duration, 2), natural_seconds=round(natural_seconds, 2), pace=pace,
                                   within_delivery_window=MIN_RUNTIME_SECONDS <= final_duration <= MAX_RUNTIME_SECONDS,
                                   **({"status": "ready" if MIN_RUNTIME_SECONDS <= final_duration <= MAX_RUNTIME_SECONDS
                                       else "needs_review"} if story_first else {}))
    elif plan:
        measurements = {"natural_seconds": round(natural_seconds, 2), "duration_seconds": round(final_duration, 2),
                        "pace": round(pace, 4)}
        if not MIN_RUNTIME_SECONDS <= final_duration <= MAX_RUNTIME_SECONDS:
            raise DurationNeedsReview("Encoded video is outside the 8-15 minute delivery window.",
                                      stage="encoded", **measurements)
        (low, high), _, _ = LENGTH_PROFILES[plan["profile"]]
        within_profile = low * 60 <= final_duration <= high * 60
        if not within_profile:
            print(f"Natural delivery finished at {final_duration / 60:.2f} min, outside the {plan['profile']} "
                  "target band and within the 8-15 min delivery window.", flush=True)
        if duration_report is not None:
            duration_report.update(status="ready", profile=plan["profile"], target_minutes=plan["target_minutes"],
                                   scene_count=len(scenes), within_profile=within_profile, **measurements)
            if story_first and not within_profile:
                duration_report["editorial_flag"] = "Measured runtime differs from the planning profile"
    elif minimum := (episode.get("content_profile") or {}).get("min_long_seconds"):
        measurements = {"natural_seconds": round(sum(durations) + outro_duration, 2),
                        "duration_seconds": round(final_duration, 2), "pace": round(pace, 4)}
        if not minimum <= final_duration <= 1200:
            raise DurationNeedsReview(f"Encoded video is outside the {minimum}-1200 second delivery window.",
                                      stage="encoded", **measurements)
        if duration_report is not None:
            duration_report.update(status="ready", profile=episode["content_profile"]["preset"],
                                   min_seconds=minimum, **measurements)
    elif episode.get("word_count", 0) >= 1800 and not 780 <= final_duration <= 900:
        raise RuntimeError(f"Rendered video is {final_duration / 60:.1f} minutes. Expected 13-15 minutes.")
    print(f"Final long video assembled ({final_duration / 60:.1f} mins).")
    return final_mp4, srt_path, chapter_lines, music_credit
