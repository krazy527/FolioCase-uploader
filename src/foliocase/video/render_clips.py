"""Encode individual scene and brand clips."""

import os
from pathlib import Path
import subprocess

from PIL import Image, ImageDraw, ImageFont

from foliocase.channel.brand_copy import HINDI_TAGLINE
from foliocase.channel.channel_profile import video_colors
from foliocase.video.context_labels import write_context_ass
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER
from foliocase.video.media_tools import ffmpeg
from foliocase.video.render_settings import (
    CHAPTER_FADE_FRAMES, ENDING_CARD_SECONDS, ENDING_TITLE_AT, FONT_BOLD_PATH, FONT_HINDI_PATH, FRAME_RATE,
    INTRO_DURATION, OUTRO_DURATION, PAGE_TURN_SECONDS,
)
from foliocase.video.render_shared import opening_voice_lift, render_with_narrator, write_chapter_card
from foliocase.audio.speech_audio import PCM_RATE


def scene_motion(frames, *, shot_type="", zoom_in=True, opening=False, vertical=False):
    progress = f"min(1,on/{max(1, frames - 1)})"
    x = "iw/2-iw/zoom/2"
    y = "ih/2-ih/zoom/2"
    if shot_type == "wide":
        zoom = "1.06"
        start, delta = (.23, .54) if zoom_in else (.77, -.54)
        x = f"(iw-iw/zoom)*({start}+({delta})*{progress})"
    elif shot_type == "interaction":
        zoom = f"1.02+.055*{progress}"
    elif shot_type in {"close_up", "detail"}:
        zoom = "1.025"
    else:
        amount = .13 if opening or vertical else .105
        zoom = f"1.025+{amount}*{progress}" if zoom_in else f"1.025+{amount}*(1-{progress})"
        start, shift = (.40, .20) if zoom_in else (.60, -.20)
        x = f"(iw-iw/zoom)*({start}+({shift})*{progress})"
    return zoom, x, y


def scene_picture_filter(frames, *, shot_type="", zoom_in=True, opening=False, input_index=0, reframe=False,
                         pooled=False):
    zoom, x, y = scene_motion(
        frames, shot_type=shot_type, zoom_in=zoom_in, opening=opening,
    )
    if pooled and frames > 4 * FRAME_RATE:
        progress = f"min(1,on/{frames - 1})"
        zoom = f"1+.04*{progress}" if zoom_in else f"1.04-.04*{progress}"
    elif pooled and shot_type in ("close_up", "detail"):
        x = f"(iw-iw/zoom)*{.25 if zoom_in else .75}"
    if reframe and shot_type != "wide":
        zoom += f"+{.20 if shot_type == 'detail' else .13 if shot_type == 'close_up' else .065}"
    return (
        f"[{input_index}:v]scale=1600:900,zoompan=z='{zoom}':x='{x}':y='{y}'"
        f":d={frames}:s=1280x720:fps={FRAME_RATE},setsar=1,vignette=PI/5"
    )


def fixed_card_filter(frames, width, height, frame_rate):
    return f"zoompan=z=1:x=0:y=0:d={frames}:s={width}x{height}:fps={frame_rate},setsar=1"


def picture_moves(pictures, frames, *, zoom_in=True, opening=False, shot_type=""):
    """The camera move of each picture in a scene clip, or None for a fixed card.

    One source for both the still-image zoom filter and the 2.5D motion clips, so both make the same edit.
    """
    if len(pictures) > 1:
        moves = []
        base_asset = next((asset for shot, asset, _ in pictures if not shot.card), pictures[0][1])
        seen_pool_assets = set()
        for index, (shot, asset, framing) in enumerate(pictures):
            if shot.card:
                moves.append(None)
                continue
            direction = bool(zoom_in) if not index else not zoom_in
            pooled = bool(shot.intent and "visual_id" in shot.intent)
            if pooled:
                direction = bool(zoom_in) ^ (asset in seen_pool_assets)
                seen_pool_assets.add(asset)
            moves.append({"frames": shot.frames, "framing": framing, "zoom_in": direction,
                          "opening": opening and not index, "pooled": pooled,
                          "reframe": shot.reframe_base or (index > 0 and asset == base_asset and not pooled)})
        return moves
    if pictures and pictures[0][0].card:
        return [None]
    return [{"frames": frames, "framing": shot_type, "zoom_in": zoom_in, "opening": opening,
             "pooled": False, "reframe": False}]


def motion_filter(input_index):
    """A rendered 2.5D clip already holds the shot's frames, camera move and vignette."""
    return f"[{input_index}:v]setsar=1,fps={FRAME_RATE}"


def render_scene_clip(img_path, audio_path, clip_path, duration, zoom_in=True, chapter=None, pace=1.0, opening=False,
                      *, chapter_fade_in=False, chapter_fade_out=False, avatar_track=None, shot_type="",
                      trial=False, pictures=(), labels=(), chapter_window=None, dialogue_avatar=False, hook_seconds=0, watermark=None, watermark_label="FolioCase",
                      motion_clips=(), scene_picture=None, scene_picture_frames=None, scene_foley=None,
                      scene_picture_interpolate=False, scene_picture_required=False):
    """``motion_clips`` (aligned with ``pictures``) replaces a picture's zoom filter with its 2.5D clip."""
    frames = round(duration * FRAME_RATE)
    extra_inputs = []
    motion_clips = list(motion_clips) or [None] * max(1, len(pictures))
    if motion_clips[0] and not scene_picture_required:
        img_path = motion_clips[0]
    if scene_picture_required:
        if not scene_picture or not isinstance(scene_picture_frames, int) or scene_picture_frames <= 0:
            raise ValueError("A fully animated scene needs its verified picture and frame count.")
        img_path = scene_picture
        cadence = (f"framerate=fps={FRAME_RATE}:flags=scene_change_detect" if scene_picture_interpolate else f"fps={FRAME_RATE}")
        picture = (f"[0:v]trim=end_frame={scene_picture_frames},setpts=PTS-STARTPTS,"
                   f"{cadence},scale=1280:720,setsar=1")
    elif len(pictures) > 1:
        moves = picture_moves(pictures, frames, zoom_in=zoom_in, opening=opening, shot_type=shot_type)
        parts = []
        first_extra = 2 + chapter_fade_out
        for index, ((shot, asset, framing), move) in enumerate(zip(pictures, moves, strict=True)):
            input_index = first_extra + index - 1 if index else 0
            clip = motion_clips[index] if index < len(motion_clips) else None
            if index:
                extra_inputs.extend(("-i", str(Path(clip).resolve() if clip else asset.resolve())))
            if shot.card:
                frame_filter = f"[{input_index}:v]" + fixed_card_filter(shot.frames, 1280, 720, FRAME_RATE)
            elif clip:
                frame_filter = motion_filter(input_index)
            else:
                frame_filter = scene_picture_filter(
                    shot.frames, shot_type=framing, zoom_in=move["zoom_in"],
                    opening=move["opening"], input_index=input_index, pooled=move["pooled"],
                    reframe=move["reframe"],
                )
            parts.append(frame_filter + f",format=yuv420p,setpts=PTS-STARTPTS[p{index}]")
        chain = "".join(f"[p{index}]" for index in range(len(parts)))
        picture = ";".join(parts) + f";{chain}concat=n={len(parts)}:v=1:a=0"
    elif pictures and pictures[0][0].card:
        picture = "[0:v]" + fixed_card_filter(frames, 1280, 720, FRAME_RATE)
    elif motion_clips[0]:
        picture = motion_filter(0)
    else:
        picture = ("[0:v]scale=1280:720,setsar=1" if trial else
                   scene_picture_filter(frames, shot_type=shot_type, zoom_in=zoom_in, opening=opening))
    if scene_picture and not scene_picture_required:
        index = 2 + chapter_fade_out + len(extra_inputs) // 2
        extra_inputs.extend(("-i", str(scene_picture)))
        if not isinstance(scene_picture_frames, int) or scene_picture_frames <= 0:
            raise ValueError("A TakeLab scene replacement needs its locked frame count.")
        cards = [f"between(n,{shot.start_frame},{shot.end_frame - 1})" for shot, _, _ in pictures if shot.card]
        enabled = f":enable='not({'+'.join(cards)})'" if cards else ""
        cadence = (f"framerate=fps={FRAME_RATE}:flags=scene_change_detect" if scene_picture_interpolate else f"fps={FRAME_RATE}")
        picture += (f"[native];[{index}:v]trim=end_frame={scene_picture_frames},setpts=PTS-STARTPTS,"
                    f"{cadence},scale=1280:720,setsar=1[reviewed];"
                    f"[native][reviewed]overlay=eof_action=pass:repeatlast=0{enabled}")
    work_dir = os.path.dirname(os.path.abspath(clip_path))
    if chapter:
        write_chapter_card(os.path.join(work_dir, "chapter.ass"), chapter, chapter_window or (0, min(3.5, duration)))
        picture += ",ass=chapter.ass"
    if opening and watermark:
        left, right = watermark
        write_context_ass(Path(work_dir, "opening_brand.ass"), [{
            "kind": "watermark", "corner": "watermark", "language": "en", "text": watermark_label,
            "start_seconds": left, "end_seconds": right,
        }])
        picture += ",ass=opening_brand.ass"
    if labels:
        write_context_ass(Path(work_dir, "scene_context.ass"), labels)
        picture += ",ass=scene_context.ass"
    audio = f"[1:a]atempo={pace:.6f},aresample={PCM_RATE},aformat=channel_layouts=stereo"
    audio += opening_voice_lift(hook_seconds) + ",apad"
    if scene_picture_required:
        audio += f",atrim=duration={duration:.6f}"
    effects = ""
    if chapter_fade_in:
        effects += f",fade=t=in:n={CHAPTER_FADE_FRAMES}"
    if chapter_fade_out:
        start_frame = frames - CHAPTER_FADE_FRAMES - 1
        effects += f",fade=t=out:s={start_frame}:n={CHAPTER_FADE_FRAMES}"
    # No voice waveform badge: the picture stays clean when the narrator avatar is off.
    graph = f"{picture}[base];{audio}[voice]"
    voice_output = "[voice]"
    effect_input = ()
    if chapter_fade_out:
        effect_input = (
            "-f", "lavfi", "-i", f"anoisesrc=c=white:r={PCM_RATE}:d={PAGE_TURN_SECONDS}:seed=47",
        )
        # Use the tail already reserved after narration and keep the waveform driven by voice.
        delay_ms = round((duration - PAGE_TURN_SECONDS) * 1000)
        graph += (
            ";[2:a]highpass=f=420,lowpass=f=4200,equalizer=f=1350:t=q:w=1.1:g=5,"
            "tremolo=f=24:d=0.55,afade=t=in:d=0.025,afade=t=out:st=0.06:d=0.08,volume=0.13,"
            f"aformat=channel_layouts=stereo,adelay={delay_ms}:all=1[page];"
            "[voice][page]amix=inputs=2:duration=first:normalize=0[scene_audio]"
        )
        voice_output = "[scene_audio]"
    if scene_foley:
        index = 2 + chapter_fade_out + len(extra_inputs) // 2
        extra_inputs.extend(("-i", str(scene_foley)))
        graph += (f";[{index}:a]aresample={PCM_RATE},aformat=channel_layouts=stereo,asetpts=PTS-STARTPTS[foley];"
                  f"{voice_output}[foley]amix=inputs=2:duration=first:normalize=0[takelab_audio]")
        voice_output = "[takelab_audio]"
    single_card = bool(pictures and pictures[0][0].card)
    still = ("-loop", "1", "-framerate", str(FRAME_RATE)) \
        if trial and not scene_picture_required and not extra_inputs and not single_card and not motion_clips[0] else ()
    inputs = (*still, "-i", os.path.abspath(img_path), "-i", os.path.abspath(audio_path), *effect_input, *extra_inputs)
    outputs = (
        "-map", "[video]", "-map", voice_output, "-r", str(FRAME_RATE), "-t", f"{duration:.6f}", "-c:v", "libx264",
        "-threads:v", "2", "-bf", "0", "-preset", "ultrafast" if trial else "veryfast", "-crf", "27" if trial else "22",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", os.path.abspath(clip_path),
    )
    return render_with_narrator(
        inputs, graph, outputs, avatar_track=avatar_track, avatar_input=2 + bool(effect_input) + len(extra_inputs) // 2,
        effects=effects, cwd=work_dir, dialogue_avatar=dialogue_avatar,
    )


def render_brand_clip(clip_path, brand=None, *, outro=False):
    title_path = Path(clip_path).with_suffix(".png")
    brand = brand or {}
    duration = OUTRO_DURATION if outro else INTRO_DURATION
    configured = bool(brand.get("content"))
    background, accent, text = video_colors(brand if configured else {})
    subtitle = ((brand.get("tagline_hi") or brand.get("tagline") or "") if configured
                else "अगली कहानी के लिए सब्सक्राइब करें।" if outro else HINDI_TAGLINE)
    title = Image.new("RGBA", (1040, 228))
    lettering = ImageDraw.Draw(title)
    for value, y, size in (
        (brand.get("channel_name") or "FolioCase", 80, 88),
        (subtitle, 202, 24),
    ):
        font_path = FONT_HINDI_PATH if DEVANAGARI_LETTER.search(value) else FONT_BOLD_PATH
        font = ImageFont.truetype(font_path, size)
        width = lettering.textlength(value, font=font)
        if width > 1000:
            font = ImageFont.truetype(font_path, max(1, int(size * 1000 / width)))
        lettering.text((520, y), value, font=font, anchor="mm", fill=text)
    title.save(title_path)
    lower_line = f"color=c=0x{accent[1:]}:s=270x4:r={FRAME_RATE}:d={duration}"
    chime = (
        "aevalsrc=(0.18*sin(2*PI*65.4*t)+0.06*sin(2*PI*130.8*t))*exp(-1.8*t)*"
        rf"min(1\,t/0.06):s={PCM_RATE}:d={duration}"
    ) if outro else (
        "aevalsrc=0.54*sin(2*PI*(64*t-9*t*t))*exp(-2.4*t)*"
        rf"min(1\,t/0.035)*max(0\,min(1\,(1.5-t)/0.15)):s={PCM_RATE}:d={duration}"
    )
    graph = (
        "[1:v]format=rgba,fade=t=in:st=0.30:d=0.45:alpha=1[title];"
        "[0:v][title]overlay=x=(W-w)/2:y=246[card];"
        "[card][2:v]overlay=x='(W-w)/2-780*max(0,1-t/0.55)':y=418:"
        f"enable='gte(t,0.1)',fade=t=in:st=0:d=0.24,fade=t=out:st={duration - 0.5:.2f}:d=0.50,format=yuv420p[v]"
    )
    ffmpeg(
        "-f", "lavfi", "-i", f"color=c=0x{background[1:]}:s=1280x720:r={FRAME_RATE}:d={duration}",
        "-loop", "1", "-framerate", str(FRAME_RATE), "-i", str(title_path),
        "-f", "lavfi", "-i", lower_line, "-f", "lavfi", "-i", chime,
        "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[v]", "-map", "3:a",
        "-t", str(duration), "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", clip_path,
    )


def ending_card_enabled(episode):
    """Fiction ends on silence and its title by default; ``ending_card: false`` in the script turns it off."""
    script = (episode or {}).get("script") or {}
    fiction = bool(script.get("story_profile") or script.get("story_bible"))
    return fiction and script.get("ending_card") is not False


def render_title_card(clip_path, title, *, duration=ENDING_CARD_SECONDS):
    """A silent black card: a held breath after the last line, then the story title fades in."""
    title_path = Path(clip_path).with_suffix(".png")
    value = " ".join(str(title or "").split()) or "समाप्त"
    picture = Image.new("RGBA", (1120, 200))
    lettering = ImageDraw.Draw(picture)
    font_path = FONT_HINDI_PATH if DEVANAGARI_LETTER.search(value) else FONT_BOLD_PATH
    font = ImageFont.truetype(font_path, 64)
    width = lettering.textlength(value, font=font)
    if width > 1060:
        font = ImageFont.truetype(font_path, max(1, int(64 * 1060 / width)))
    lettering.text((560, 100), value, font=font, anchor="mm", fill="#EDE6DA")
    picture.save(title_path)
    graph = (
        f"[1:v]format=rgba,fade=t=in:st={ENDING_TITLE_AT:.2f}:d=0.80:alpha=1,"
        f"fade=t=out:st={duration - .7:.2f}:d=0.60:alpha=1[title];"
        "[0:v][title]overlay=x=(W-w)/2:y=(H-h)/2,format=yuv420p[v]"
    )
    ffmpeg(
        "-f", "lavfi", "-i", f"color=c=black:s=1280x720:r={FRAME_RATE}:d={duration}",
        "-loop", "1", "-framerate", str(FRAME_RATE), "-i", str(title_path),
        "-f", "lavfi", "-i", f"anullsrc=r={PCM_RATE}:cl=stereo",
        "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[v]", "-map", "2:a",
        "-t", str(duration), "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", clip_path,
    )
    return duration


def media_has_audio(path):
    return bool(subprocess.check_output(
        ["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=index",
         "-of", "csv=p=0", path], text=True,
    ).strip())


def normalize_brand_clip(source, out_path):
    has_audio = media_has_audio(source)
    silent_input = () if has_audio else ("-f", "lavfi", "-i", f"anullsrc=r={PCM_RATE}:cl=stereo")
    ffmpeg(
        "-i", source, *silent_input, "-map", "0:v:0", "-map", "0:a:0" if has_audio else "1:a:0",
        "-filter_threads", "2",
        "-vf", f"scale=1280:720:force_original_aspect_ratio=decrease:force_divisible_by=2,"
        f"pad=1280:720:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={FRAME_RATE},format=yuv420p",
        "-af", "apad", "-shortest", "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", out_path,
    )
