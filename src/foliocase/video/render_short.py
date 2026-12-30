"""Build and render the vertical companion Short."""

from contextlib import nullcontext
import json
import math
import os
from pathlib import Path
import subprocess

from PIL import Image, ImageFilter, ImageOps
from googleapiclient.errors import HttpError
from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.mastering import master_cut
from foliocase.audio.story_sounds import story_music_windows

from foliocase.video.caption_timing import short_cut_points, timed_captions, wrap_caption
from foliocase.drafting import cinematic
from foliocase.drafting.cinematic import short_story as validated_short_story
from foliocase.video.context_labels import MAX_SHORT_LABELS, plan_context_labels, schedule_label_sounds, write_context_ass
from foliocase.video.documentary_cards import CardCache, MAX_SHORT_CARDS, SHORT_STORYBOARD_FILE, card_window, qualify_card
from foliocase.services.drive_utils import download_file
from foliocase.video.editorial_badges import artwork_transitions, editorial_candidates, key_stat_badge, stat_pill_requested
from foliocase.drafting.episode_opening import story_disclosure
from foliocase.audio.media_mix import (
    cinematic_music_sections, ducked_mix, music_input, music_mix_graph, select_cinematic_effects,
    sound_effect_inputs,
)
from foliocase.video.media_tools import ffmpeg, format_ass_time, media_duration
from foliocase.video.narrator_avatar import Shot
from foliocase.video.render_clips import fixed_card_filter, scene_motion
from foliocase.video.render_settings import SHORT_FRAME_RATE
from foliocase.video.render_shared import (
    ass_text, dialogue_edit, episode_card_sources, is_character_turn, opening_voice_lift,
    pool_artwork, render_with_narrator, scene_artwork, voice_pauses,
)
from foliocase.artwork.scene_direction import SHOT_FRAMING, cue_value
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge
from foliocase.audio.speech_audio import PCM_RATE
from foliocase.audio.soundtrack import HORROR_PIANO
from foliocase.audio.speech_tracks import measured_performance, performance_report
from foliocase.video.visual_pacing import STORYBOARD_FILE, measure_speech


def render_vertical_silent_clip(img_path, clip_path, frames, zoom_in=True, *, shot_type="", card=False, motion=None,
                                scene=None, label=""):
    """Encode one silent Short shot. With ``motion`` (a MotionRenderer) an artwork shot uses its 2.5D clip and the
    return value is ``"depth"``; it is ``"image"`` for the zoom filter. Both encode alike so the shots concatenate."""
    move = {"frames": frames, "framing": shot_type, "zoom_in": zoom_in, "opening": False, "pooled": False,
            "reframe": False}
    source = None if card or motion is None else motion.clip(move, img_path, scene or {}, vertical=True, label=label)
    if source:
        img_path, vf = str(source), "setsar=1,format=yuv420p"
    elif card:
        vf = fixed_card_filter(frames, 720, 1280, SHORT_FRAME_RATE) + ",format=yuv420p"
    else:
        zoom, x, y = scene_motion(frames, shot_type=shot_type, zoom_in=zoom_in, vertical=True)
        vf = (
            f"scale=1080:1920,zoompan=z='{zoom}':x='{x}':y='{y}':"
            f"d={frames}:s=720x1280:fps={SHORT_FRAME_RATE},setsar=1,vignette=PI/5,format=yuv420p"
        )
    ffmpeg("-i", img_path, "-vf", vf, "-frames:v", str(frames), "-an",
           "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22", clip_path)
    return "depth" if source else "image"


def build_short_ass_captions(segments, ass_path, book_title, *, channel_name="FolioCase"):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Hindi,Noto Sans Devanagari,54,&H00EFF5FA,&H004444EF,&H00121212,&H96121212,-1,0,0,0,100,100,0,0,1,4,2,2,60,90,322,1
Style: BrandPill,Noto Sans Devanagari,26,&H00EFF5FA,&H00EFF5FA,&H004444EF,&HFF4444EF,-1,0,0,0,100,100,1,0,3,10,0,8,40,40,95,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    total = sum(segment["duration"] for segment in segments)
    badge = ass_text(f"{channel_name.upper()} | {book_title[:24]}")
    events = [f"Dialogue: 1,0:00:00.00,{format_ass_time(total)},BrandPill,,0,0,0,,{badge}"]
    cursor = 0.0
    for segment in segments:
        for cue in segment["captions"]:
            caption = r"\N".join(ass_text(line) for line in wrap_caption(cue.text, short=True).splitlines())
            start, end = format_ass_time(cursor + cue.start), format_ass_time(cursor + cue.end)
            events.append(f"Dialogue: 0,{start},{end},Hindi,,0,0,0,,{caption}")
        cursor += segment["duration"]
    Path(ass_path).write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def vertical_art(source, target, *, detail=False):
    with Image.open(source) as image:
        image = image.convert("RGB")
        picture = ImageOps.fit(image, (720, 1280), centering=(.50, .48))
        if detail:
            picture = picture.crop((57, 105, 663, 1183)).resize((720, 1280), Image.Resampling.LANCZOS)
        elif image.width > image.height:
            # Establish the full composition before using a central detail crop on the next beat.
            foreground = ImageOps.contain(image, (720, 640))
            picture = Image.blend(picture.filter(ImageFilter.GaussianBlur(25)), Image.new("RGB", picture.size), .36)
            picture.paste(foreground, ((720 - foreground.width) // 2, (1120 - foreground.height) // 2))
        picture.save(target, format="JPEG", quality=91)


def build_vertical_short(episode, files_map, drive, audio_paths, cta_path, work_dir, bgm=None, *, narrator=None,
                         story_audio_paths=(), card_cache=None, sound_cache=None, voice_timing=None, motion=None,
                         animation_export=None, animation_delivery=None):
    """Render a standalone three-beat Short, or reuse the hook on older buffered episodes.

    ``motion`` (a MotionRenderer) turns artwork shots into 2.5D clips; a shot it cannot make keeps the zoom."""
    if animation_delivery:
        print("[TakeLab] Finishing the animated Short.", flush=True)
    script = episode["script"]
    scenes = script["scenes"]
    story = validated_short_story(script)
    standalone = bool(story and len(story_audio_paths) == len(story))
    bridge = validated_short_bridge(script, story) if standalone else None
    if standalone:
        by_id = {scene["scene_id"]: index for index, scene in enumerate(scenes)}
        segments = [{"text": beat["narration"], "audio": path, "scene_index": by_id[beat["scene_id"]]}
                    for beat, path in zip(story, story_audio_paths, strict=True)]
    else:
        segments = [{"text": scenes[0]["narration"], "audio": audio_paths[0], "scene_index": 0}]
        if len(audio_paths) > 1 and (
            media_duration(audio_paths[0]) + media_duration(audio_paths[1]) + media_duration(cta_path) <= 57.5
        ):
            segments.append({"text": scenes[1]["narration"], "audio": audio_paths[1], "scene_index": 1})
    segments.append({"text": short_call_to_action(bridge, script), "audio": cta_path, "scene_index": 0})
    work_dir = Path(work_dir)
    raw_durations = [media_duration(segment["audio"]) for segment in segments]
    raw_total = sum(raw_durations)
    audio_list = work_dir / "short_audio_list.txt"
    audio_list.write_text("".join(f"file '{segment['audio']}'\n" for segment in segments), encoding="utf-8")
    short_audio = str(work_dir / "short_full_audio.wav")
    speed = max(1.0, raw_total / 57.0)
    tempo_stages = []
    while speed > 2:
        tempo_stages.append("atempo=2")
        speed /= 2
    tempo_stages.append(f"atempo={speed:.6f}")
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(audio_list), "-af", ",".join(tempo_stages), short_audio)
    total_dur = min(57.8, media_duration(short_audio))
    scale = total_dur / raw_total
    sources = episode_card_sources(episode)
    card_cache = card_cache or CardCache(work_dir)
    card_count = 0
    for segment, raw_duration in zip(segments, raw_durations, strict=True):
        duration = raw_duration * scale
        segment["duration"] = duration
        pauses = voice_pauses(segment["audio"], duration, scale=scale)
        segment["pauses"] = pauses
        segment["captions"] = timed_captions(segment["text"], duration, pauses, short=True)

    use_legacy_art = not animation_export and (
        not animation_delivery or getattr(animation_delivery, "short_needs_legacy_art", False)
    )

    def long_art(index):
        scene = scenes[index]
        path = work_dir / scene.get("image_file", f"scene_{index + 1:03d}.jpg")
        if use_legacy_art:
            path, reason = scene_artwork(scene, path, allow_card=script.get("story_first") or scene.get("visual_pool"))
            if reason:
                short_fallbacks[path.name] = reason
        return path, cue_value(scene, "shot_type", SHOT_FRAMING), scene.get("visual_basis")

    short_files = (script.get("short_image_files") or [f"short_{index:03d}.jpg" for index in range(1, 4)]) if use_legacy_art else []
    vertical = []
    vertical_issues = []
    short_visuals = script.get("short_visuals") or []
    for index, name in enumerate(short_files):
        if name in files_map:
            path = work_dir / name
            try:
                download_file(drive, files_map[name], str(path))
                if script.get("story_first"):
                    with Image.open(path) as image:
                        image.load()
            except (HttpError, OSError, ValueError, SyntaxError) as error:
                if not script.get("story_first"):
                    raise
                vertical_issues.append({"asset": name, "reason": f"Using scene artwork ({type(error).__name__})"})
                print(f"[Warn] Short artwork {name} unavailable ({type(error).__name__}). Using scene artwork.")
                continue
            visual = short_visuals[index] if index < len(short_visuals) else {}
            vertical.append((path, cue_value(visual, "shot_type", SHOT_FRAMING), visual.get("visual_basis")))
    short_fallbacks = {}
    cta_scene_index = segments[-2]["scene_index"] if script.get("story_first") else 0
    cta_art = vertical[-1] if vertical else long_art(cta_scene_index)
    clip_paths = []
    storyboard = []
    context_labels = []
    portrait_exclusions = []
    untimed_dialogue = False
    performance_story = []
    mood_cues = []
    cinematic_sounds = []
    authored_assets = {}
    long_storyboard = work_dir / STORYBOARD_FILE
    if cinematic.enabled(script) and long_storyboard.is_file():
        saved = json.loads(long_storyboard.read_text(encoding="utf-8"))
        authored_assets = {f'{shot["scene_id"]}_{shot["intent_id"]}': shot["asset"]
                           for shot in saved.get("shots", []) if shot.get("intent_id")}
    previous_basis = previous_disclosure = None
    cursor = 0.0
    previous_frame = 0
    animation_shots = []
    for index, segment in enumerate(segments):
        duration = segment["duration"]
        is_cta = index == len(segments) - 1
        scene_index = cta_scene_index if is_cta and (animation_export or animation_delivery) else segment["scene_index"]
        if is_cta:
            art = [cta_art]
        elif standalone:
            art = [long_art(scene_index)]
            if index == 0 and scene_index == 0 and vertical:
                art.insert(0, vertical[0])
        else:
            art = vertical[:2] if index == 0 else vertical[1:3]
            art = art or [long_art(scene_index)]
        cuts = [0.0, duration] if is_cta else short_cut_points(duration, segment["captions"])
        start_frame = previous_frame
        end_segment = round((cursor + duration) * SHORT_FRAME_RATE)
        if is_cta and (animation_export or animation_delivery):
            end_segment = math.ceil(media_duration(short_audio) * SHORT_FRAME_RATE)
        frames = end_segment - start_frame
        boundaries = [min(frames, round((cursor + point) * SHORT_FRAME_RATE) - start_frame) for point in cuts]
        if is_cta:
            boundaries[-1] = frames
        scene = scenes[scene_index]
        card = qualify_card(scene, sources, narration=segment["text"]) if not is_cta else None
        card_asset, card_range = None, None
        stat_card = None
        authored = {}
        if not is_cta:
            performance = (measured_performance(segment["audio"], segment["text"], 1 / scale)
                           if cinematic.enabled(script) else [])
            beats = cinematic.scene_beats(script, scene, segment["text"])
            speech = measure_speech(segment["text"], duration, segment["pauses"], performance=performance,
                                    aligned_words=(voice_timing or {}).get(segment["audio"], ()), tempo=1 / scale)
            # A standalone beat keeps the scene's story sounds it speaks; the older hook Short reuses the Long's cues.
            cinematic_sounds.extend(authored_cues(
                episode, scene["scene_id"], speech, lambda at: round(start_frame / SHORT_FRAME_RATE + at, 6),
                **({"excerpt": segment["text"], "beat": index + 1} if standalone else {}),
            ))
            pooled = bool(scene.get("visual_pool"))
            hold = (1.8 if pooled else 1.65) * SHORT_FRAME_RATE
            if pooled:
                boundaries = [0, frames]
            for at, alignment, intent in cinematic.shot_cues(scene, speech, beats, performance):
                frame = round(at * SHORT_FRAME_RATE)
                if (alignment == "estimated_turn" and not pooled) or frames - frame < hold:
                    continue
                if frame <= .65 * SHORT_FRAME_RATE:
                    authored.setdefault(0, (alignment, intent))
                elif frame >= hold and all(
                    abs(point - frame) >= hold for point in authored
                ):
                    authored.setdefault(frame, (alignment, intent))
                    boundaries = sorted({frame, *(point for point in boundaries if point in (0, frames)
                                                   or abs(point - frame) >= hold)})
            story_holds = [(left, right) for left, right in zip(sorted(authored), sorted(authored)[1:])
                           if right - left <= 12 * SHORT_FRAME_RATE]
            boundaries = [point for point in boundaries if not any(left < point < right for left, right in story_holds)]
            if cinematic.enabled(script):
                offset = start_frame / SHORT_FRAME_RATE
                if not performance and any(beat["speaker"] != "narrator" for beat in beats):
                    untimed_dialogue = True
                    portrait_exclusions.append((offset, end_segment / SHORT_FRAME_RATE))

                def short_playback(seconds, *, ending=False):
                    return round(offset + seconds, 6)

                effects, moods = cinematic.timed_cues(beats, speech, performance, short_playback,
                                                       scene_id=scene["scene_id"], short=standalone)
                cinematic_sounds.extend(effects)
                mood_cues.extend(moods)
                performance_story.append(performance_report(scene, beats, performance, short_playback,
                                                            voice=episode.get("resolved_narration")))
                segment["captions"] = list(speech.captions(0, len(speech.sentences), 0, duration))
            if card and stat_pill_requested(scene) and key_stat_badge(card, speech.sentences):
                stat_card, card = card, None
        if card and card_count < MAX_SHORT_CARDS:
            window = card_window(card, speech.starts, frames, SHORT_FRAME_RATE, minimum_edge=1.65)
            if window and (asset := card_cache.materialize(card.data, "vertical")):
                card_asset, card_range = asset, window
                card_count += 1
                left, right = window
                boundaries = sorted({0, frames, left, right, *(point for point in boundaries
                                    if point <= left - SHORT_FRAME_RATE or point >= right + SHORT_FRAME_RATE)})
        artwork = []
        if animation_export or animation_delivery:
            from foliocase.publishing.takelab_preview import animation_shot
            from foliocase.trials.takelab_storyboard import VERSION as STORYBOARD_VERSION, story_context

            story_scene = story_context(scene, script)
            storyboard_version = animation_delivery.storyboard_version() if animation_delivery else STORYBOARD_VERSION
        for shot, (left, right) in enumerate(zip(boundaries, boundaries[1:])):
            end_frame = start_frame + right
            if end_frame <= previous_frame:
                continue
            source, shot_type, basis = art[shot % len(art)]
            detail = (shot // len(art)) % 2 == 1
            alignment, intent = authored.get(left, (None, None))
            if intent and "visual_id" in intent:
                if use_legacy_art:
                    path, item = pool_artwork(scene, intent, work_dir)
                else:
                    path = None
                    item = next((frame for frame in scene.get("visual_pool", [])
                                 if frame["visual_id"] == intent["visual_id"]), None)
                source, _, basis = long_art(scene_index)
                source = path or source
                candidate = path.name if path else None
                shot_type = item["framing"] if item else intent["shot_type"]
                detail = not path and shot_type in ("close_up", "detail")
            elif intent:
                candidate = authored_assets.get(intent["asset_key"])
                if candidate and (work_dir / candidate).is_file():
                    source = work_dir / candidate
                shot_type, detail = intent["shot_type"], intent["shot_type"] in ("close_up", "detail")
            shot_id = len(clip_paths) + 1
            if animation_export or animation_delivery:
                relevant = " ".join(cue.text for cue in segment["captions"]
                                    if cue.start < right / SHORT_FRAME_RATE and cue.end > left / SHORT_FRAME_RATE)
                animation_shots.append({
                    "number": shot_id, "start_frame": previous_frame, "end_frame": end_frame,
                    "framing": shot_type, "animation": animation_shot(story_scene, intent, relevant or segment["text"], "short",
                                                                     framing=shot_type, legacy=storyboard_version is None,
                                                                     storyboard_version=storyboard_version),
                })
            picture = str(work_dir / f"short_shot_{shot_id:03d}.jpg")
            clip = str(work_dir / f"vclip_{shot_id:03d}.mp4")
            if animation_export or animation_delivery:
                data = {"visual_type": "artwork", "picture_mode": "takelab", "asset": source.name, "visual_basis": basis}
            elif (left, right) == card_range:
                basis = None
                render_vertical_silent_clip(str(card_asset), clip, end_frame - previous_frame, card=True)
                data = {"visual_type": card.data["type"], "asset": card_asset.name, "anchor": card.data["anchor"],
                        "evidence": [row["evidence"] for row in card.data["rows"]]}
            else:
                vertical_art(source, picture, detail=detail)
                local_card = source.name in short_fallbacks
                mode = render_vertical_silent_clip(
                    picture, clip, end_frame - previous_frame, zoom_in=shot_id % 2 == 1,
                    shot_type="detail" if detail else shot_type, motion=None if local_card else motion,
                    scene=scene, label=f"short_{shot_id:03d}",
                )
                data = {"visual_type": "artwork", "asset": source.name, "visual_basis": basis,
                        **({"picture_mode": mode} if motion is not None else {})}
                if local_card:
                    data.update(visual_type="local_card", fallback_reason=short_fallbacks[source.name])
                elif intent and not (candidate and (work_dir / candidate).is_file()):
                    data["fallback_reason"] = "Planned detail artwork unavailable; reframed the available image"
                if intent:
                    if "visual_id" in intent:
                        data["visual_id"] = intent["visual_id"]
                        if item and item["visual_id"] != intent["visual_id"]:
                            data["fallback_reason"] = "Used speaker artwork"
                    data.update(intent_id=intent["asset_key"], beat_id=intent["beat_id"],
                                anchor=intent["anchor"], timing=alignment, framing=shot_type)
            artwork.append((left / SHORT_FRAME_RATE, right / SHORT_FRAME_RATE, basis))
            storyboard.append({
                "scene_id": scene["scene_id"] if not is_cta else None, "shot_id": f"short_{shot_id:03d}",
                "start_seconds": round(previous_frame / SHORT_FRAME_RATE, 6),
                "end_seconds": round(end_frame / SHORT_FRAME_RATE, 6), **data,
            })
            clip_paths.append(clip)
            previous_frame = end_frame
        if not is_cta:
            blocked = [tuple(frame / SHORT_FRAME_RATE for frame in card_range)] if card_range else []
            changes, previous_basis = artwork_transitions(artwork, previous_basis)
            disclosure = story_disclosure(scene)
            new_disclosure = disclosure if disclosure != previous_disclosure else None
            previous_disclosure = disclosure
            editorial = editorial_candidates(
                scene, speech.sentences, sources, art_changes=() if disclosure else changes, stat_card=stat_card,
            )
            offset = start_frame / SHORT_FRAME_RATE
            portrait_exclusions.extend((offset + left, offset + right) for left, right in blocked)
            labels = plan_context_labels(
                scene, speech, start=offset, previous=context_labels, limit=MAX_SHORT_LABELS,
                blocked=blocked, frame_rate=SHORT_FRAME_RATE, editorial=editorial, disclosure=new_disclosure,
            )
            context_labels.extend({**row, "start_seconds": round(offset + row["start_seconds"], 6),
                                   "end_seconds": round(offset + row["end_seconds"], 6)} for row in labels)
        cursor += duration

    if animation_export:
        animation_export.capture_short(short_audio, animation_shots, previous_frame, SHORT_FRAME_RATE)
        return
    short_picture = work_dir / "short_raw.mp4"
    if animation_delivery:
        generated = animation_delivery.short_picture(work_dir, short_audio, animation_shots, previous_frame, SHORT_FRAME_RATE)
        ffmpeg("-nostdin", "-xerror", "-i", str(generated), "-an", "-vf", "crop=608:1080,scale=720:1280,setsar=1",
               "-c:v", "libx264", "-threads", "2", "-preset", "veryfast", "-pix_fmt", "yuv420p", str(short_picture))
    else:
        concat = work_dir / "v_concat.txt"
        concat.write_text("".join(f"file '{clip}'\n" for clip in clip_paths), encoding="utf-8")
        ffmpeg("-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(short_picture))
    profile = episode.get("content_profile") or {}
    build_short_ass_captions(segments, work_dir / "short_captions.ass", episode["book_title"],
                             **({"channel_name": profile["channel_name"]} if profile else {}))
    effects = select_cinematic_effects(cinematic_sounds, sound_cache, limit=3,
                                       horror_score=bool(bgm and bgm.source == HORROR_PIANO))
    effects.extend(schedule_label_sounds(context_labels, work_dir, PCM_RATE, limit=2,
                                         occupied=[(effect[1], effect[1] + effect[2]) for effect in effects]))
    turns = [turn for scene in performance_story for turn in scene["measured_turns"]]
    shots, dialogue_labels = dialogue_edit(turns, script, narrator, total_dur, blocked=portrait_exclusions)
    if narrator and narrator.name and not untimed_dialogue and not any(is_character_turn(row) for row in turns):
        shots = [Shot(min(6, segments[0]["duration"]), narrator.name, "curious")]
    filters = "[0:v]ass=short_captions.ass"
    if context_labels or dialogue_labels:
        write_context_ass(work_dir / "short_context.ass", [*context_labels, *dialogue_labels], short=True)
        filters += ",ass=short_context.ass"
    quiet_windows = story_music_windows(cinematic_sounds)
    sections = cinematic_music_sections([(total_dur, bgm)], episode, (), mood_cues, quiet_windows, limit=1)
    music_inputs, mix, _ = music_mix_graph("[narration]", 2, sections, episode, total_dur, effects, quiet_windows,
                                          crossfade=.65)
    effect_inputs, effect_filters = sound_effect_inputs(effects, 2 + len(sections))
    short_voice = f"[1:a]aformat=channel_layouts=stereo{opening_voice_lift(min(10, segments[0]['duration']))}[narration]"
    graph = ";".join([*effect_filters, short_voice,
                      mix, f"{filters}[base]"])
    base_inputs = ("-i", "short_raw.mp4", "-i", os.path.basename(short_audio))
    inputs = (*base_inputs, *music_inputs, *effect_inputs)
    outputs = (
        "-map", "[video]", "-map", "[mix]",
        "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-t", f"{total_dur:.3f}", "final_short.mp4",
    )
    with (narrator.track(short_audio, shots, work_dir, short=True) if narrator else nullcontext()) as avatar_track:
        try:
            avatar_composited = render_with_narrator(
                inputs, graph, outputs, avatar_track=avatar_track, avatar_input=2 + len(sections) + len(effects),
                short=True, cwd=work_dir,
            )
        except subprocess.CalledProcessError:
            if not effects and not mood_cues:
                raise
            print("[Warn] Short context audio mix failed. Keeping the corner labels.", flush=True)
            for label in context_labels:
                label.pop("sound", None)
            for row in (*cinematic_sounds, *mood_cues):
                if row["status"] in {"used", "crossfade", "bed_dip"}:
                    row.update(status="skipped", reason="Short scene-aware mix failed")
            graph = (f"{short_voice};"
                     f"{ducked_mix('[narration]', '[2:a]', total_dur, bgm)};{filters}[base]")
            avatar_composited = render_with_narrator(
                (*base_inputs, *music_input(episode, bgm)), graph, outputs, avatar_track=avatar_track,
                avatar_input=3, short=True, cwd=work_dir,
            )
    final_short = str(work_dir / "final_short.mp4")
    loudness_master = master_cut(final_short)
    rendered_duration = media_duration(final_short)
    (work_dir / SHORT_STORYBOARD_FILE).write_text(
        json.dumps({"episode_id": episode["episode_id"], "frames_per_second": SHORT_FRAME_RATE,
                    "duration_seconds": rendered_duration, "shots": storyboard, "context_labels": context_labels,
                    "loudness_master": loudness_master,
                    **({"artwork_fallbacks": vertical_issues} if vertical_issues else {}),
                    **({"short_bridge": bridge} if bridge else {}),
                    **({"video_style": motion.report("2.5d")} if motion is not None else {}),
                    **({"sound_effects": cinematic_sounds} if cinematic_sounds or cinematic.enabled(script) else {}),
                    **({"performance": performance_story, "speaker_labels": dialogue_labels,
                        "avatar_composited": bool(avatar_composited),
                        "cinematic_music": mood_cues} if cinematic.enabled(script) else {})},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(f"Vertical Short rendered: {rendered_duration:.1f}s, {len(clip_paths)} shots "
          f"({'standalone story' if standalone else 'episode hook'}).", flush=True)
    return final_short
