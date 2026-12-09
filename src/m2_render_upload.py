import asyncio
import base64
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
import urllib.request
from datetime import datetime, timedelta, timezone
import edge_tts
from googleapiclient.http import MediaFileUpload
from gtts import gTTS
from PIL import Image, ImageDraw, ImageFont
from drive_utils import (
    download_file,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    list_files_in_folder,
    list_subfolders,
    move_folder,
    read_json,
    upsert_json,
)

FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def format_srt_time(seconds):
    ms = int(round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def format_ass_time(seconds):
    cs = int(round(seconds * 100))
    hrs, rem = divmod(cs, 360_000)
    mins, rem = divmod(rem, 6_000)
    secs, centis = divmod(rem, 100)
    return f"{hrs}:{mins:02d}:{secs:02d}.{centis:02d}"


def format_chapter_time(seconds):
    total_sec = int(seconds)
    mins, secs = divmod(total_sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def get_audio_duration(media_path):
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            media_path,
        ],
        text=True,
    )
    return max(1.0, float(out.strip()))


def master_voice_mp3(raw_path, out_mp3_path, tempo=1.0):
    """Applies warm broadcast EQ + gentle compression so TTS sounds rich and cinematic."""
    filters = [
        "highpass=f=85",
        "equalizer=f=150:t=q:w=1.2:g=3.5",
        "equalizer=f=3200:t=q:w=1.5:g=1.5",
        "acompressor=threshold=-18dB:ratio=3:attack=15:release=180:makeup=2dB",
    ]
    if abs(tempo - 1.0) > 0.01:
        filters.insert(0, f"atempo={tempo:.3f}")

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            raw_path,
            "-af",
            ",".join(filters),
            "-c:a",
            "libmp3lame",
            "-q:a",
            "3",
            "-ar",
            "44100",
            "-ac",
            "2",
            out_mp3_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def try_sarvam_tts(text, raw_wav_path):
    """Optional Tier-1: Sarvam AI Bulbul native Hinglish TTS (uses free signup credits if key set)."""
    api_key = os.environ.get("SARVAM_API_KEY", "").strip()
    if not api_key:
        return False

    payload = json.dumps({
        "inputs": [text[:1450]],
        "target_language_code": "hi-IN",
        "speaker": "anand",
        "pace": 1.04,
        "speech_sample_rate": 24000,
        "enable_preprocessing": True,
        "model": "bulbul:v3",
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.sarvam.ai/text-to-speech",
        data=payload,
        headers={
            "Content-Type": "application/json",
            "api-subscription-key": api_key,
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=45) as resp:
        res = json.loads(resp.read().decode("utf-8"))

    audios = res.get("audios", [])
    if not audios:
        return False
    with open(raw_wav_path, "wb") as fh:
        fh.write(base64.b64decode(audios[0]))
    return True


async def synthesize_text(text, mp3_path, voice_cfg):
    voice_id = voice_cfg.get("voice_id", "hi-IN-MadhurNeural")
    rate = voice_cfg.get("rate", "+4%")
    pitch = voice_cfg.get("pitch", "-2Hz")
    clean_text = text.strip() or "..."
    raw_tmp = mp3_path + ".raw"

    # Tier 1: Optional Sarvam AI (native Hinglish, if SARVAM_API_KEY secret is set)
    try:
        if try_sarvam_tts(clean_text, raw_tmp + ".wav"):
            master_voice_mp3(raw_tmp + ".wav", mp3_path, tempo=1.0)
            os.remove(raw_tmp + ".wav")
            return
    except Exception as sarvam_err:
        print(f"[Info] Sarvam TTS skipped/exhausted ({type(sarvam_err).__name__}), using free Edge-TTS...")

    # Tier 2: 100% Free Microsoft Edge Neural TTS (v7.3.0+ with Sec-MS-GEC v2 support)
    try:
        comm = edge_tts.Communicate(text=clean_text, voice=voice_id, rate=rate, pitch=pitch)
        await comm.save(raw_tmp + ".mp3")
        master_voice_mp3(raw_tmp + ".mp3", mp3_path, tempo=1.0)
        os.remove(raw_tmp + ".mp3")
        return
    except Exception as edge_err:
        print(f"[Warn] edge-tts failed ({type(edge_err).__name__}), switching to gTTS fallback...")

    # Tier 3: Zero-fail Google TTS fallback
    tts = gTTS(text=clean_text, lang="hi", tld="co.in", slow=False)
    tts.save(raw_tmp + ".mp3")
    master_voice_mp3(raw_tmp + ".mp3", mp3_path, tempo=1.06)
    if os.path.exists(raw_tmp + ".mp3"):
        os.remove(raw_tmp + ".mp3")


async def synthesize_all_scenes(scenes, voice_cfg, work_dir):
    audio_paths = []
    for idx, scene in enumerate(scenes, start=1):
        mp3_path = os.path.join(work_dir, f"scene_{idx:03d}.mp3")
        await synthesize_text(scene.get("narration", ""), mp3_path, voice_cfg)
        audio_paths.append(mp3_path)
        print(f"Synthesized TTS {idx}/{len(scenes)}")
    return audio_paths


def build_noir_intro_clip(work_dir, brand):
    """Generates a 3.2s animated Recap Noir intro bumper with sub-bass hit."""
    intro_ass = os.path.join(work_dir, "intro.ass")
    channel_name = brand.get("channel_name", "FolioCase").upper()
    tagline = brand.get("tagline", "Every Book is an Investigation.").upper()

    ass_content = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: BrandTitle,DejaVu Sans,78,&H00EFF5FA,&H004444EF,&H00121212,&H00121212,-1,0,0,0,100,100,6,0,1,0,0,5,40,40,40,1
Style: Tagline,DejaVu Sans,26,&H004444EF,&H00EFF5FA,&H00121212,&H00121212,-1,0,0,0,100,100,4,0,1,0,0,5,40,40,40,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.20,0:00:03.00,BrandTitle,,0,0,0,,{{\\fad(350,350)\\pos(640,325)}}{channel_name}
Dialogue: 0,0:00:00.55,0:00:03.00,Tagline,,0,0,0,,{{\\fad(350,350)\\pos(640,405)}}{tagline}
"""
    with open(intro_ass, "w", encoding="utf-8") as fh:
        fh.write(ass_content)

    intro_mp4 = os.path.join(work_dir, "intro_bumper.mp4")
    # Dark #121212 frame + crimson #EF4444 accent bar + synthesized cinematic low sub-bass drop
    vf = (
        "drawbox=x=460:y=368:w=360:h=4:color=0xEF4444:t=fill,"
        "ass=intro.ass,vignette=PI/5,format=yuv420p"
    )
    af = (
        "aevalsrc=0.35*sin(2*PI*55*t)*exp(-1.1*t)+0.20*sin(2*PI*82.4*t)*exp(-1.4*t):"
        "s=44100:d=3.2,lowpass=f=220,afade=t=in:ss=0:d=0.08,afade=t=out:st=2.5:d=0.7"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            "color=c=0x121212:s=1280x720:d=3.2:r=24",
            "-f",
            "lavfi",
            "-i",
            af,
            "-vf",
            vf,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "20",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-ar",
            "44100",
            "-ac",
            "2",
            "intro_bumper.mp4",
        ],
        cwd=work_dir,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    return intro_mp4


def generate_ambient_noir_bgm(work_dir, category="General", episode_id="ep_001"):
    """Synthesizes a unique stereo Recap Noir ambient score tailored to book category & episode."""
    bgm_path = os.path.join(work_dir, "ambient_noir_bgm.mp3")
    cat = (category or "").lower()

    # Deterministic pitch & pulse shift per episode so same-category episodes still feel fresh
    ep_seed = sum(ord(c) for c in str(episode_id))
    semitone_shift = [-2, -1, 0, 1, 2][ep_seed % 5]
    ratio = 2 ** (semitone_shift / 12.0)

    if any(k in cat for k in ("psych", "behavior", "mind", "neuro", "habit")):
        # Hypnotic D-Minor / Phrygian tension pad (half-step suspense)
        notes = [73.42, 77.78, 110.00, 130.81]
        pulse_hz = 0.36
        pulse_depth = 0.45
        cutoff = 215
        mood_name = "Psychological Tension Pad"
    elif any(k in cat for k in ("finance", "wealth", "business", "entrepreneur", "money", "econ")):
        # Sleek E-Minor 9th late-night boardroom pulse
        notes = [82.41, 123.47, 146.83, 185.00]
        pulse_hz = 0.55
        pulse_depth = 0.40
        cutoff = 240
        mood_name = "Executive Investigation Pulse"
    elif any(k in cat for k in ("fiction", "story", "biography", "history", "classic", "thriller")):
        # Deep C-Minor cinematic cello-style emotional drone
        notes = [65.41, 77.78, 98.00, 116.54]
        pulse_hz = 0.20
        pulse_depth = 0.48
        cutoff = 195
        mood_name = "Cinematic Noir Drone"
    else:
        # Warm A-Minor 9th philosophical / productivity ambient bed
        notes = [55.00, 82.41, 98.00, 123.47]
        pulse_hz = 0.26
        pulse_depth = 0.35
        cutoff = 205
        mood_name = "Deep Reflective Ambient"

    f1, f2, f3, f4 = [round(n * ratio, 2) for n in notes]

    # Stereo left | right phase-offset synthesis for wide headphone depth
    left_expr = (
        f"0.22*sin(2*PI*{f1}*t) + 0.14*sin(2*PI*{f2}*t) + "
        f"0.10*sin(2*PI*{f3}*t) + 0.07*sin(2*PI*{f4}*t)"
    )
    right_expr = (
        f"0.22*sin(2*PI*{f1}*t+0.4) + 0.13*sin(2*PI*{f2}*t+1.1) + "
        f"0.11*sin(2*PI*{f3}*t+0.7) + 0.08*sin(2*PI*{f4}*t+1.6)"
    )

    af = (
        f"lowpass=f={cutoff},"
        f"tremolo=f={pulse_hz}:d={pulse_depth},"
        f"aecho=0.8:0.65:450:0.22,"
        f"afade=t=in:ss=0:d=2.5,"
        f"afade=t=out:st=29.5:d=2.5"
    )

    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"aevalsrc='{left_expr}|{right_expr}':s=44100:d=32",
            "-af",
            af,
            "-c:a",
            "libmp3lame",
            "-q:a",
            "4",
            "-ac",
            "2",
            bgm_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Synthesized {mood_name} (shift={semitone_shift:+d} st) for {category}")
    return bgm_path



def render_scene_clip(img_path, mp3_path, clip_path, duration, zoom_in=True, chapter_label=None):
    fps = 24
    total_frames = max(24, int(round(duration * fps)))
    zoom_expr = "min(zoom+0.0005,1.12)" if zoom_in else "max(1.12-0.0005*on,1.0)"

    work_dir = os.path.dirname(clip_path)
    ass_part = ""
    if chapter_label:
        card_ass = f"card_{os.path.basename(clip_path)}.ass"
        safe_chap = chapter_label.upper()[:34].replace("{", "(").replace("}", ")")
        ass_body = f"""[Script Info]
ScriptType: v4.00+
PlayResX: 1280
PlayResY: 720

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: ChapterCard,DejaVu Sans,28,&H00EFF5FA,&H004444EF,&H004444EF,&HD8121212,-1,0,0,0,100,100,2,0,3,12,0,1,48,48,44,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.25,0:00:03.75,ChapterCard,,0,0,0,,{{\\fad(250,350)}}|  {safe_chap}
"""
        with open(os.path.join(work_dir, card_ass), "w", encoding="utf-8") as fh:
            fh.write(ass_body)
        ass_part = f",ass={card_ass}"

    vf = (
        f"scale=1920:1080,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=1280x720:fps={fps},"
        f"vignette=PI/5{ass_part},format=yuv420p"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-t",
        f"{duration:.3f}",
        "-i",
        os.path.basename(img_path),
        "-i",
        os.path.basename(mp3_path),
        "-vf",
        vf,
        "-af",
        "apad=pad_dur=0.35",
        "-t",
        f"{duration:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        "-ac",
        "2",
        os.path.basename(clip_path),
    ]
    subprocess.run(cmd, cwd=work_dir, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def finish_long_video_with_bgm_and_wave(raw_video_path, bgm_path, final_mp4_path):
    """Mixes looped BGM with voice sidechain-ducking + subtle bottom-right live audio waveform."""
    filter_complex = (
        "[0:a]asplit=3[v_main][v_sc][v_wave];"
        "[1:a]volume=0.26[bgm_lvl];"
        "[bgm_lvl][v_sc]sidechaincompress=threshold=0.018:ratio=9:attack=35:release=420[bgm_ducked];"
        "[v_main][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[a_out];"
        "[v_wave]showwaves=s=210x42:mode=cline:rate=24:colors=0xEF4444|0xFAF5EF,"
        "format=rgba,colorchannelmixer=aa=0.38[wave];"
        "[0:v][wave]overlay=W-w-36:H-h-28:shortest=1[v_out]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            raw_video_path,
            "-stream_loop",
            "-1",
            "-i",
            bgm_path,
            "-filter_complex",
            filter_complex,
            "-map",
            "[v_out]",
            "-map",
            "[a_out]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "21",
            "-c:a",
            "aac",
            "-b:a",
            "160k",
            "-shortest",
            final_mp4_path,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def render_vertical_silent_clip(img_path, clip_path, duration, zoom_in=True):
    fps = 24
    total_frames = max(24, int(round(duration * fps)))
    zoom_expr = "min(zoom+0.0006,1.12)" if zoom_in else "max(1.12-0.0006*on,1.0)"

    vf = (
        f"scale=1080:1920,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=720x1280:fps={fps},"
        f"vignette=PI/5,format=yuv420p"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-t",
        f"{duration:.3f}",
        "-i",
        img_path,
        "-vf",
        vf,
        "-t",
        f"{duration:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-an",
        clip_path,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_short_ass_captions(segments, ass_path, book_title):
    header = """[Script Info]
ScriptType: v4.00+
PlayResX: 720
PlayResY: 1280
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: HookCaption,DejaVu Sans,48,&H00EFF5FA,&H004444EF,&H00121212,&H96121212,-1,0,0,0,100,100,0,0,1,4,2,2,48,48,340,1
Style: BrandPill,DejaVu Sans,26,&H00EFF5FA,&H00EFF5FA,&H004444EF,&HFF4444EF,-1,0,0,0,100,100,1,0,3,10,0,8,40,40,95,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []
    total_end = sum(seg["duration"] for seg in segments)
    safe_badge = f"FOLIOCASE | {book_title.upper()[:22]}".replace("{", "(").replace("}", ")")
    events.append(
        f"Dialogue: 1,0:00:00.00,{format_ass_time(total_end)},BrandPill,,0,0,0,,{safe_badge}"
    )

    cursor = 0.0
    for seg in segments:
        words = seg["text"].replace("{", "(").replace("}", ")").split()
        seg_dur = seg["duration"]
        if not words:
            cursor += seg_dur
            continue

        chunks = [" ".join(words[i : i + 3]) for i in range(0, len(words), 3)]
        total_chars = sum(max(1, len(c)) for c in chunks)

        for chunk in chunks:
            weight = max(1, len(chunk)) / total_chars
            chunk_dur = seg_dur * weight
            start_str = format_ass_time(cursor)
            end_str = format_ass_time(cursor + chunk_dur)
            events.append(
                f"Dialogue: 0,{start_str},{end_str},HookCaption,,0,0,0,,{chunk.upper()}"
            )
            cursor += chunk_dur

    with open(ass_path, "w", encoding="utf-8") as fh:
        fh.write(header + "\n".join(events) + "\n")


def build_vertical_short(episode, files_map, drive, audio_paths, voice_cfg, bgm_path, work_dir):
    scenes = episode["script"]["scenes"]
    short_cta = episode["script"].get(
        "short_cta",
        "Poora case aur asli twist samajhne ke liye neeche title ke upar wale link par tap karo.",
    )

    cta_mp3 = os.path.join(work_dir, "short_cta.mp3")
    asyncio.run(synthesize_text(short_cta, cta_mp3, voice_cfg))

    dur_1 = get_audio_duration(audio_paths[0])
    dur_cta = get_audio_duration(cta_mp3)

    segments = [{"text": scenes[0].get("narration", ""), "mp3": audio_paths[0], "duration": dur_1}]
    if len(scenes) > 1 and len(audio_paths) > 1:
        dur_2 = get_audio_duration(audio_paths[1])
        if (dur_1 + dur_2 + dur_cta) <= 57.5:
            segments.append(
                {"text": scenes[1].get("narration", ""), "mp3": audio_paths[1], "duration": dur_2}
            )

    segments.append({"text": short_cta, "mp3": cta_mp3, "duration": dur_cta})
    total_dur = sum(s["duration"] for s in segments)

    audio_list_txt = os.path.join(work_dir, "short_audio_list.txt")
    with open(audio_list_txt, "w", encoding="utf-8") as fh:
        for s in segments:
            fh.write(f"file '{s['mp3']}'\n")

    short_audio_mp3 = os.path.join(work_dir, "short_full_audio.mp3")
    subprocess.run(
        [
            "ffmpeg", "-y", "-f", "concat", "-safe", "0",
            "-i", audio_list_txt, "-c:a", "libmp3lame", "-q:a", "4", short_audio_mp3,
        ],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    if total_dur > 58.0:
        speed = min(1.25, total_dur / 57.0)
        fast_mp3 = os.path.join(work_dir, "short_fast_audio.mp3")
        subprocess.run(
            ["ffmpeg", "-y", "-i", short_audio_mp3, "-filter:a", f"atempo={speed:.3f}", fast_mp3],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        short_audio_mp3 = fast_mp3
        for s in segments:
            s["duration"] = s["duration"] / speed
        total_dur = sum(s["duration"] for s in segments)

    vertical_imgs = []
    for idx in range(1, 4):
        v_name = f"short_{idx:03d}.jpg"
        v_path = os.path.join(work_dir, v_name)
        if v_name in files_map:
            download_file(drive, files_map[v_name], v_path)
        else:
            fallback_src = os.path.join(work_dir, f"scene_{min(idx, len(scenes)):03d}.jpg")
            im = Image.open(fallback_src).convert("RGB")
            im = im.resize((720, 1280), Image.Resampling.LANCZOS)
            im.save(v_path, format="JPEG", quality=90)
        vertical_imgs.append(v_path)

    per_clip_dur = total_dur / len(vertical_imgs)
    v_clips = []
    for idx, img_p in enumerate(vertical_imgs, start=1):
        c_path = os.path.join(work_dir, f"vclip_{idx:03d}.mp4")
        render_vertical_silent_clip(img_p, c_path, per_clip_dur, zoom_in=(idx % 2 == 1))
        v_clips.append(c_path)

    v_concat_txt = os.path.join(work_dir, "v_concat.txt")
    with open(v_concat_txt, "w", encoding="utf-8") as fh:
        for vc in v_clips:
            fh.write(f"file '{vc}'\n")

    raw_vertical_mp4 = os.path.join(work_dir, "short_raw.mp4")
    subprocess.run(
        ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", v_concat_txt, "-c", "copy", raw_vertical_mp4],
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    ass_filename = "short_captions.ass"
    ass_path = os.path.join(work_dir, ass_filename)
    build_short_ass_captions(segments, ass_path, episode["book_title"])

    final_short_mp4 = os.path.join(work_dir, "final_short.mp4")
    short_filter = (
        "[1:a]asplit=3[v_main][v_sc][v_wave];"
        "[2:a]volume=0.24[bgm_lvl];"
        "[bgm_lvl][v_sc]sidechaincompress=threshold=0.018:ratio=9:attack=35:release=420[bgm_ducked];"
        "[v_main][bgm_ducked]amix=inputs=2:duration=first:dropout_transition=2[a_out];"
        f"[0:v]ass={ass_filename}[v_sub];"
        "[v_wave]showwaves=s=180x36:mode=cline:rate=24:colors=0xEF4444|0xFAF5EF,"
        "format=rgba,colorchannelmixer=aa=0.40[wave];"
        "[v_sub][wave]overlay=(W-w)/2:H-h-180:shortest=1[v_out]"
    )
    subprocess.run(
        [
            "ffmpeg",
            "-y",
            "-i",
            "short_raw.mp4",
            "-i",
            os.path.basename(short_audio_mp3),
            "-stream_loop",
            "-1",
            "-i",
            os.path.basename(bgm_path),
            "-filter_complex",
            short_filter,
            "-map",
            "[v_out]",
            "-map",
            "[a_out]",
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-crf",
            "22",
            "-c:a",
            "aac",
            "-b:a",
            "128k",
            "-shortest",
            "final_short.mp4",
        ],
        cwd=work_dir,
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    print(f"Vertical Short rendered: {total_dur:.1f}s (720x1280 with captions, BGM ducking & wave)")
    return final_short_mp4


def build_noir_thumbnail(base_path, out_path, book_title, category):
    img = Image.open(base_path).convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)

    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for y in range(280, 720):
        alpha = int(((y - 280) / 440) * 235)
        odraw.line([(0, y), (1280, y)], fill=(18, 18, 18, alpha))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(FONT_BOLD_PATH, 62)
        badge_font = ImageFont.truetype(FONT_BOLD_PATH, 26)
    except OSError:
        title_font = ImageFont.load_default()
        badge_font = ImageFont.load_default()

    draw.rectangle([64, 415, 76, 650], fill=(239, 68, 68, 255))
    draw.rectangle([96, 415, 420, 455], fill=(239, 68, 68, 255))
    draw.text((110, 421), f"FOLIOCASE | {category.upper()[:18]}", font=badge_font, fill=(250, 245, 239, 255))

    wrapped = textwrap.fill(book_title.upper(), width=24)
    lines = wrapped.split("\n")[:2]
    y_cursor = 475
    for line in lines:
        draw.text((96, y_cursor), line, font=title_font, fill=(250, 245, 239, 255))
        y_cursor += 74

    img.convert("RGB").save(out_path, format="JPEG", quality=92)


def get_or_create_playlist(youtube, title):
    res = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in res.get("items", []):
        if item["snippet"]["title"].lower() == title.lower():
            return item["id"]

    created = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title,
                "description": f"{title} — Movie-recap style Hinglish book breakdowns by FolioCase.",
            },
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    return created["id"]


def main():
    drive = get_drive_service()
    root_id = get_or_create_folder(drive, "FolioCase")
    state_id = get_or_create_folder(drive, "state", root_id)
    buffer_id = get_or_create_folder(drive, "buffer", root_id)
    archive_id = get_or_create_folder(drive, "archive", root_id)

    buffered_folders = list_subfolders(drive, buffer_id)
    if not buffered_folders:
        print("No buffered episodes found in FolioCase/buffer. Render skipped.")
        return

    target_folder = buffered_folders[0]
    ep_folder_id = target_folder["id"]
    ep_folder_name = target_folder["name"]
    print(f"Processing buffered episode: {ep_folder_name}")

    brand = read_json(drive, "brand.json", state_id)
    books_data = read_json(drive, "books.json", state_id)
    history_data = read_json(drive, "history.json", state_id)
    voice_cfg = brand.get("voice", {})

    work_dir = tempfile.mkdtemp(prefix="foliocase_")
    try:
        state_files = list_files_in_folder(drive, state_id)
        files_map = list_files_in_folder(drive, ep_folder_id)

        ep_json_path = os.path.join(work_dir, "episode.json")
        download_file(drive, files_map["episode.json"], ep_json_path)
        with open(ep_json_path, "r", encoding="utf-8") as fh:
            episode = json.load(fh)

        thumb_base_path = os.path.join(work_dir, "thumbnail_base.jpg")
        download_file(drive, files_map["thumbnail_base.jpg"], thumb_base_path)

        scenes = episode["script"]["scenes"]
        for idx, scene in enumerate(scenes, start=1):
            img_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
            download_file(drive, files_map[img_name], os.path.join(work_dir, img_name))

        # Load custom bgm.mp3 & intro.mp4 from FolioCase/state/ if uploaded, else auto-synthesize
                bgm_path = os.path.join(work_dir, "bgm.mp3")
        if "bgm.mp3" in state_files:
            download_file(drive, state_files["bgm.mp3"], bgm_path)
            print("Loaded custom bgm.mp3 from Drive state/")
        else:
            bgm_path = generate_ambient_noir_bgm(
                work_dir,
                category=episode.get("category", "General"),
                episode_id=episode.get("episode_id", "ep_001"),
            )

        intro_path = os.path.join(work_dir, "intro.mp4")
        if "intro.mp4" in state_files:
            download_file(drive, state_files["intro.mp4"], intro_path)
            print("Loaded custom intro.mp4 from Drive state/")
        else:
            intro_path = build_noir_intro_clip(work_dir, brand)
            print("Generated 3.2s animated Recap Noir intro bumper.")
        intro_dur = get_audio_duration(intro_path)

        # 1. Synthesize mastered Hinglish TTS for all scenes
        audio_paths = asyncio.run(synthesize_all_scenes(scenes, voice_cfg, work_dir))

        # 2. Render 16:9 Ken Burns clips + Lower-Third Chapter Cards + Cold-Open Intro Stitch
        clip_paths = []
        srt_blocks = []
        chapter_lines = []
        seen_chapters = set()
        cursor = 0.0

        for idx, (scene, mp3_path) in enumerate(zip(scenes, audio_paths), start=1):
            audio_dur = get_audio_duration(mp3_path)
            clip_dur = round(audio_dur + 0.30, 3)

            chap = scene.get("chapter", f"Part {idx}").strip()
            is_new_chapter = chap not in seen_chapters
            if is_new_chapter:
                seen_chapters.add(chap)
                chapter_lines.append(f"{format_chapter_time(cursor)} {chap}")

            srt_blocks.append(
                f"{idx}\n"
                f"{format_srt_time(cursor)} --> {format_srt_time(cursor + audio_dur)}\n"
                f"{scene.get('narration', '').strip()}\n"
            )

            img_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
            clip_path = os.path.join(work_dir, f"clip_{idx:03d}.mp4")
            render_scene_clip(
                os.path.join(work_dir, img_name),
                mp3_path,
                clip_path,
                duration=clip_dur,
                zoom_in=(idx % 2 == 1),
                chapter_label=chap if (is_new_chapter and idx > 1) else None,
            )
            clip_paths.append(clip_path)
            cursor += clip_dur
            print(f"Rendered clip {idx}/{len(scenes)} ({clip_dur:.1f}s)")

            # Stitch 3.2s animated intro right after Scene 1 (Cold-Open Hook)
            if idx == 1:
                clip_paths.append(intro_path)
                cursor += intro_dur

        srt_path = os.path.join(work_dir, "captions.srt")
        with open(srt_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(srt_blocks))

        concat_txt = os.path.join(work_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as fh:
            for cp in clip_paths:
                fh.write(f"file '{cp}'\n")

        raw_concat_mp4 = os.path.join(work_dir, "raw_concat.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", raw_concat_mp4],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )

        # 3. Mix BGM (auto-ducked) + subtle bottom-right live audio waveform
        final_mp4 = os.path.join(work_dir, "final_video.mp4")
        finish_long_video_with_bgm_and_wave(raw_concat_mp4, bgm_path, final_mp4)
        print(f"Final mastered long video assembled: {cursor / 60:.1f} mins")

        # 4. Build Recap Noir branded thumbnail
        final_thumb = os.path.join(work_dir, "thumbnail.jpg")
        build_noir_thumbnail(thumb_base_path, final_thumb, episode["book_title"], episode["category"])

        # 5. Upload Long Video scheduled +48h as Private
        youtube = get_youtube_service()
        now_utc = datetime.now(timezone.utc)
        publish_dt = now_utc + timedelta(hours=48)
        publish_iso = publish_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        script_meta = episode["script"]
        chapters_block = "\n".join(chapter_lines)
        full_description = (
            f"{script_meta.get('youtube_description', '')}\n\n"
            f"Chapters:\n{chapters_block}\n\n"
            f"Book: {episode['book_title']} by {episode['author']}\n"
            f"Channel: {brand['channel_name']} — {brand['tagline']}"
        ).strip()

        video_body = {
            "snippet": {
                "title": script_meta["youtube_title"][:95],
                "description": full_description[:4900],
                "tags": script_meta.get("tags", ["FolioCase", "Book Summary Hindi"])[:15],
                "categoryId": "27",
                "defaultLanguage": "hi",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_iso,
                "selfDeclaredMadeForKids": False,
            },
        }

        media = MediaFileUpload(final_mp4, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        insert_req = youtube.videos().insert(part="snippet,status", body=video_body, media_body=media)
        response = None
        while response is None:
            _, response = insert_req.next_chunk()

        video_id = response["id"]
        print(f"Uploaded Long Video! ID: {video_id} | Scheduled: {publish_iso}")

        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(final_thumb, mimetype="image/jpeg"),
            ).execute()
            print("Custom thumbnail uploaded.")
        except Exception as thumb_err:
            print(f"[Warn] Custom thumbnail skipped: {thumb_err}")

        try:
            youtube.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "language": "hi",
                        "name": "Hinglish",
                        "isDraft": False,
                    }
                },
                media_body=MediaFileUpload(srt_path, mimetype="application/octet-stream"),
            ).execute()
            print("Captions (.srt) uploaded.")
        except Exception as cap_err:
            print(f"[Warn] Captions upload skipped: {cap_err}")

        try:
            pl_id = get_or_create_playlist(youtube, f"FolioCase — {episode['category']}")
            youtube.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pl_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            print(f"Added to playlist: FolioCase — {episode['category']}")
        except Exception as pl_err:
            print(f"[Warn] Playlist insert skipped: {pl_err}")

        # 6. Render & Upload 9:16 Vertical Short scheduled +60h
        short_video_id = None
        short_publish_iso = (now_utc + timedelta(hours=60)).strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            final_short_mp4 = build_vertical_short(
                episode, files_map, drive, audio_paths, voice_cfg, bgm_path, work_dir
            )
            raw_short_title = script_meta.get("short_title") or script_meta["youtube_title"]
            short_title = f"{raw_short_title[:84]} #Shorts"
            short_desc = (
                f"{script_meta.get('short_cta', '')}\n"
                f"Full Breakdown: https://youtu.be/{video_id}\n\n"
                f"Book: {episode['book_title']} by {episode['author']}\n"
                f"#Shorts #FolioCase #BookSummaryHindi #{episode['category'].replace(' ', '')}"
            )

            short_body = {
                "snippet": {
                    "title": short_title[:98],
                    "description": short_desc[:4900],
                    "tags": (script_meta.get("tags", []) + ["Shorts", "FolioCase"])[:15],
                    "categoryId": "27",
                    "defaultLanguage": "hi",
                },
                "status": {
                    "privacyStatus": "private",
                    "publishAt": short_publish_iso,
                    "selfDeclaredMadeForKids": False,
                },
            }
            s_media = MediaFileUpload(
                final_short_mp4, mimetype="video/mp4", chunksize=4 * 1024 * 1024, resumable=True
            )
            s_req = youtube.videos().insert(part="snippet,status", body=short_body, media_body=s_media)
            s_resp = None
            while s_resp is None:
                _, s_resp = s_req.next_chunk()

            short_video_id = s_resp["id"]
            print(f"Uploaded Short! ID: {short_video_id} | Scheduled: {short_publish_iso}")
        except Exception as short_err:
            print(f"[Warn] Short render/upload failed (main video unaffected): {short_err}")

        # 7. Move buffered folder to archive/ and update state JSONs
        move_folder(drive, ep_folder_id, buffer_id, archive_id)

        for b in books_data.get("queue", []):
            if b["id"] == episode["book_id"]:
                if b.get("parts_done", 0) >= b.get("parts_total", 1):
                    b["status"] = "published"
                else:
                    b["status"] = "pending"

        history_data.setdefault("uploaded", []).append(
            {
                "episode_id": episode["episode_id"],
                "book_id": episode["book_id"],
                "book_title": episode["book_title"],
                "category": episode["category"],
                "youtube_video_id": video_id,
                "publish_at": publish_iso,
                "short_video_id": short_video_id,
                "short_publish_at": short_publish_iso if short_video_id else None,
            }
        )

        upsert_json(drive, "books.json", books_data, state_id)
        upsert_json(drive, "history.json", history_data, state_id)
        print(f"M2 Complete! {ep_folder_name} archived and state updated.")

    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()
