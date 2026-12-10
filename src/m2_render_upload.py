import argparse
import asyncio
import base64
import hashlib
import http.client
import json
import math
import os
import random
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from array import array
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import edge_tts
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont, ImageOps
from drive_utils import (
    download_file,
    find_folder,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    list_files_in_folder,
    move_folder,
    read_json,
    upsert_bytes,
    upsert_json,
)

from m1_write_buffer import (
    DEFAULT_SHORT_CTA,
    DEVANAGARI_LETTER,
    archive_records,
    episode_matches,
    list_episode_folders,
    normalize_thumbnail_hook,
    normalize_title,
)


FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
INDIC_MODEL = "ai4bharat/indic-parler-tts"
GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
HF_VOICE_SHARDS = 8
HF_AUDIO_CACHE_VERSION = 2
NARRATOR = (
    "Rohit speaks conversational Hindi with clear pronunciation and a warm, expressive voice. "
    "His pitch lifts with curiosity, he stresses key words and slows at a revelation. Very clear audio."
)
STORYTELLING_STYLE = (
    "Speak to one listener as if sharing a story. Let connected thoughts flow at a natural pace. "
    "Give turning points a change of pace and stress the words that matter."
)
QUESTION_STYLE = "Ask each question as if you want the listener to think about the answer."
OPENING_DELIVERY_STYLES = {
    "chuckle": "A brief soft chuckle colors the opening words.",
    "tearful": "The opening words sound quietly tearful, with a catch in the voice.",
    "hmm": "The opening is thoughtful and hesitant.",
}
SCENE_DELIVERY_STYLES = {
    "curious": "Sound genuinely curious, as if noticing a clue in this moment.",
    "tense": "Sound quietly tense, with controlled energy and clear emphasis.",
    "reflective": "Sound thoughtful and intimate, giving the realization room to land.",
}
MAX_SPEECH_CHUNK_WORDS = 42
INTRO_DURATION = 3.2
OUTRO_DURATION = 4.0
FRAME_RATE = 25
PCM_RATE = 44100
UPLOAD_TITLE_LIMIT = 98
SCENE_PAD = .16
CHAPTER_FADE_FRAMES = 3
PAGE_TURN_SECONDS = .14
VOICE_MASTER = (
    "highpass=f=65,equalizer=f=145:t=o:w=1.4:g=2.5,"
    "equalizer=f=3200:t=o:w=1:g=-3,"
    "acompressor=threshold=0.125:ratio=2.2:attack=12:release=140:makeup=1.8,"
    "alimiter=limit=0.86:level=false:latency=true"
)
GTTS_PITCH_RATE = 42600
GTTS_VOICE_MASTER = (
    "highpass=f=70,afftdn=nr=6:nf=-52:gs=4,"
    # The resample lowers pitch. The reciprocal tempo change keeps the original cadence.
    f"asetrate={GTTS_PITCH_RATE},aresample={PCM_RATE},atempo={PCM_RATE / GTTS_PITCH_RATE:.6f},"
    "equalizer=f=185:t=o:w=1.3:g=2.5,equalizer=f=3200:t=o:w=1.15:g=-3.5,"
    "deesser=i=0.22:m=0.35:f=0.5,treble=f=6500:t=q:w=0.7:g=-2,"
    "acompressor=threshold=0.13:ratio=2:attack=12:release=130:makeup=1.8,"
    "alimiter=limit=0.86:level=false:latency=true"
)


class InvalidSpeechError(ValueError):
    """The provider completed synthesis but returned unusable audio."""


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


def media_duration(path):
    out = subprocess.check_output(
        ["ffprobe", "-v", "error", "-show_entries", "format=duration",
         "-of", "default=noprint_wrappers=1:nokey=1", path],
        text=True,
    )
    return float(out.strip())


def ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, check=True)


def speech_sentences(text):
    sentences = re.findall(
        r""".+?(?:(?:\.{3,}|…+|[।!?]+|\.(?=\s|[”’"')]|$))[”’"')]*|$)""",
        " ".join(text.split()),
    )
    return [sentence.strip() for sentence in sentences if any(char.isalnum() for char in sentence)]


def speech_chunks(text, max_words=MAX_SPEECH_CHUNK_WORDS):
    chunks = []
    current = []
    pause = 0
    for sentence in speech_sentences(text):
        words = sentence.split()
        if current and len(current) + len(words) > max_words:
            chunks.append((" ".join(current), pause))
            current = []
        while len(words) > max_words:
            # Give the model a clause boundary when a sentence needs to span two requests.
            cut = next((
                end for end in range(max_words, max(0, max_words - 9), -1)
                if words[end - 1].endswith((",", ":", "—", "–"))
            ), max_words)
            chunks.append((" ".join(words[:cut]), 65))
            words = words[cut:]
        current.extend(words)
        ending = sentence.rstrip("""”’"')""")
        if ending.endswith(("...", "…")):
            pause = 270
        elif re.search(r"\?[!?]*$", ending):
            pause = 210
        else:
            pause = 125
    if current:
        chunks.append((" ".join(current), 0))
    if not chunks:
        raise ValueError("Narration is empty")
    return chunks


def trim_speech_edges(data):
    samples = array("h", data)
    if sys.byteorder != "little":
        samples.byteswap()
    # Leave a cushion around the voice so quiet consonants and breaths can carry through.
    margin = PCM_RATE * 25 // 1000
    start = next((i for i, sample in enumerate(samples) if abs(sample) > 24), None)
    if start is None:
        raise InvalidSpeechError("Silent speech")
    trailing = next(i for i, sample in enumerate(reversed(samples)) if abs(sample) > 24)
    leading_trim = max(0, start - margin)
    trailing_trim = max(0, trailing - margin)
    trimmed = data[2 * leading_trim:len(data) - 2 * trailing_trim]
    return trimmed, start - leading_trim, trailing - trailing_trim


@lru_cache(maxsize=1)
def load_indic_model():
    import torch
    from parler_tts import ParlerTTSForConditionalGeneration
    from transformers import AutoTokenizer

    cpu_count = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    torch.set_num_threads(min(4, cpu_count))
    model = ParlerTTSForConditionalGeneration.from_pretrained(
        INDIC_MODEL, attn_implementation="eager", low_cpu_mem_usage=True, use_safetensors=True,
    ).eval()
    tokenizer = AutoTokenizer.from_pretrained(INDIC_MODEL)
    description_tokenizer = AutoTokenizer.from_pretrained(model.config.text_encoder._name_or_path)
    return model, tokenizer, description_tokenizer


def synthesize_indic(text, path, description):
    import soundfile
    import torch

    model, tokenizer, description_tokenizer = load_indic_model()
    description_inputs = description_tokenizer(description, return_tensors="pt")
    prompt = tokenizer(text, return_tensors="pt")
    with torch.inference_mode():
        audio = model.generate(
            input_ids=description_inputs.input_ids,
            attention_mask=description_inputs.attention_mask,
            prompt_input_ids=prompt.input_ids,
            prompt_attention_mask=prompt.attention_mask,
        )
    if audio.numel() < model.config.sampling_rate // 10:
        raise InvalidSpeechError("Indic Parler returned empty speech")
    soundfile.write(path, audio.float().cpu().numpy().reshape(-1), model.config.sampling_rate)


def synthesize_gemini(text, path, style=""):
    key = os.environ["GEMINI_TTS_FREE_API_KEY"].strip()
    body = json.dumps({
        "model": GEMINI_TTS_MODEL,
        "store": False,
        "input": [{"type": "user_input", "content": [{
            "type": "text",
            "text": text,
            "annotations": [{
                "type": "speech_metadata",
                "style": "Warm conversational Hindi with clear pronunciation. " + style,
            }],
        }]}],
        "response_format": {"type": "audio", "mime_type": "audio/wav"},
        "generation_config": {"speech_config": [{"voice": "Charon"}]},
    }).encode()
    request = urllib.request.Request(
        "https://generativelanguage.googleapis.com/v1beta/interactions",
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": key},
    )
    for attempt in range(2):
        try:
            with urllib.request.urlopen(request, timeout=75) as response:
                result = json.load(response)
            break
        except urllib.error.HTTPError as error:
            retry_after = error.headers.get("Retry-After", "") if error.headers else ""
            error.close()
            if attempt or error.code not in {429, 500, 502, 503, 504}:
                raise
            delay = int(retry_after) if retry_after.isdecimal() else (60 if error.code == 429 else 5)
            if delay > 60:
                raise
            print(f"[Warn] Gemini TTS returned HTTP {error.code}. Retrying in {delay}s.", flush=True)
            time.sleep(delay)

    audio = next((
        part["data"]
        for step in reversed(result.get("steps", [])) if step["type"] == "model_output"
        for part in reversed(step.get("content", [])) if part["type"] == "audio"
    ), None)
    if result.get("status") != "completed" or not audio:
        raise ValueError("Gemini TTS returned no complete audio")
    path.write_bytes(base64.b64decode(audio, validate=True))


async def synthesize_text(text, audio_path, voice_cfg, provider="indic", delivery=""):
    # Use one Gemini request per scene to conserve quota.
    chunks = [(text, 0)] if provider == "gemini" else speech_chunks(text)
    with tempfile.TemporaryDirectory(prefix="speech_", dir=Path(audio_path).parent) as scratch:
        scratch = Path(scratch)
        concurrency = asyncio.Semaphore(1 if provider == "indic" else 3)

        async def synthesize_chunk(index, spoken_text, *, opening):
            style = " ".join(filter(None, (
                STORYTELLING_STYLE,
                SCENE_DELIVERY_STYLES.get(delivery),
                OPENING_DELIVERY_STYLES.get(delivery) if opening else "",
                QUESTION_STYLE if "?" in spoken_text else "",
            )))
            raw = scratch / f"raw_{index}"
            pcm = scratch / f"chunk_{index}.pcm"
            async with concurrency:
                if provider == "indic":
                    raw = raw.with_suffix(".wav")
                    description = voice_cfg.get("indic_description") or NARRATOR
                    synthesize_indic(spoken_text, raw, f"{description} {style}")
                elif provider == "gemini":
                    raw = raw.with_suffix(".wav")
                    synthesize_gemini(spoken_text, raw, style)
                elif provider == "edge":
                    communicator = edge_tts.Communicate(
                        spoken_text,
                        voice_cfg.get("voice_id", "hi-IN-MadhurNeural"),
                        rate=voice_cfg.get("rate", "+4%"),
                        pitch=voice_cfg.get("pitch", "-2Hz"),
                        connect_timeout=10,
                        receive_timeout=20,
                    )
                    await asyncio.wait_for(communicator.save(str(raw)), timeout=35)
                else:
                    from gtts import gTTS
                    await asyncio.to_thread(gTTS(spoken_text, lang="hi", timeout=(8, 18)).save, str(raw))
                ffmpeg("-i", str(raw), "-ac", "1", "-ar", str(PCM_RATE), "-f", "s16le", str(pcm))
            data = pcm.read_bytes()
            if len(data) < PCM_RATE // 5:
                raise InvalidSpeechError(f"{provider} returned empty speech")
            return trim_speech_edges(data)

        async def synthesize_group(index, spoken_text, pause):
            opening = index == 0
            try:
                return [(await synthesize_chunk(index, spoken_text, opening=opening), pause)]
            except InvalidSpeechError:
                if provider != "indic":
                    raise
                print(f"[Warn] Indic Parler chunk {index + 1}/{len(chunks)} was empty or silent. Retrying.", flush=True)
            try:
                return [(await synthesize_chunk(index, spoken_text, opening=opening), pause)]
            except InvalidSpeechError as error:
                word_count = len(spoken_text.split())
                if word_count < 2:
                    raise InvalidSpeechError(f"Indic Parler chunk {index + 1}/{len(chunks)} still has no speech") from error

            pieces = speech_chunks(spoken_text, max_words=(word_count + 1) // 2)
            print(f"[Warn] Regenerating Indic Parler chunk {index + 1}/{len(chunks)} in {len(pieces)} shorter parts.",
                  flush=True)
            recovered = []
            for part, (phrase, part_pause) in enumerate(pieces, start=1):
                try:
                    frames = await synthesize_chunk(index, phrase, opening=opening and part == 1)
                except InvalidSpeechError as error:
                    raise InvalidSpeechError(
                        f"Indic Parler chunk {index + 1}/{len(chunks)}, part {part}/{len(pieces)} has no speech"
                    ) from error
                recovered.append((frames, pause if part == len(pieces) else part_pause))
            return recovered

        # Let pending requests finish before releasing the scratch directory on a provider failure.
        audio = await asyncio.gather(
            *(synthesize_group(index, sentence, pause) for index, (sentence, pause) in enumerate(chunks)),
            return_exceptions=True,
        )
        joined = scratch / "joined.wav"
        with wave.open(str(joined), "wb") as writer:
            writer.setparams((1, 2, PCM_RATE, 0, "NONE", "not compressed"))
            previous_pause = previous_trailing = 0
            for group in audio:
                if isinstance(group, BaseException):
                    raise group
                for (frames, leading, trailing), pause in group:
                    # The two chunks already carry some of the intended pause.
                    silence = previous_pause - previous_trailing - leading
                    if silence > 0:
                        writer.writeframes(b"\0" * (2 * silence))
                    writer.writeframes(frames)
                    previous_pause = PCM_RATE * pause // 1000
                    previous_trailing = trailing
        master = GTTS_VOICE_MASTER if provider == "gtts" else VOICE_MASTER
        ffmpeg("-i", str(joined), "-af", master, "-c:a", "pcm_s16le", audio_path)


def narration_tracks(scenes, short_cta):
    tracks = []
    used = 0
    for scene in scenes:
        cue = scene.get("delivery")
        if not isinstance(cue, str):
            cue = ""
        if cue in OPENING_DELIVERY_STYLES and used < 3:
            used += 1
        elif cue not in SCENE_DELIVERY_STYLES:
            cue = ""
        tracks.append((scene["narration"], cue))
    return tracks + [(short_cta, "")]


async def synthesize_batch(narrations, voice_cfg, work_dir, provider):
    paths = []
    for idx, (narration, cue) in enumerate(narrations, start=1):
        audio_path = os.path.join(work_dir, f"voice_{idx:03d}.wav")
        await synthesize_text(narration, audio_path, voice_cfg, provider, cue)
        paths.append(audio_path)
        print(f"{provider} TTS {idx}/{len(narrations)}", flush=True)
    return paths


def log_provider_failure(provider, error):
    reason = f"HTTP {error.code}" if isinstance(error, urllib.error.HTTPError) else type(error).__name__
    print(f"[Warn] {provider} narration failed ({reason}).", flush=True)


def narration_pace(durations, word_count, brand_clip_duration=INTRO_DURATION + OUTRO_DURATION):
    if word_count < 1800:
        return 1.0  # Leave earlier buffered scripts at their recorded pace.
    speech_seconds = sum(durations)
    overhead = len(durations) * SCENE_PAD + brand_clip_duration
    target = min(895.0, max(785.0, speech_seconds + overhead))
    if overhead >= target:
        raise ValueError("The intro and outro leave no room for narration within 15 minutes")
    pace = speech_seconds / (target - overhead)
    if not .78 <= pace <= 1.22:
        raise ValueError(f"Narration length {speech_seconds:.1f}s is outside the usable range for a 13–15 minute episode")
    return pace


def synthesize_episode(scenes, short_cta, voice_cfg, work_dir, word_count, brand_clip_duration, preference):
    # Keep the same narrator for all scenes and the Short. Retry the entire episode on provider failure.
    narrations = narration_tracks(scenes, short_cta)
    missing_actions_token = os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip()
    if preference == "edge-tts":
        print("Edge TTS selected for this run.", flush=True)
    elif preference == "hf-indic-parler" and not missing_actions_token:
        print(f"Starting local Indic Parler TTS ({INDIC_MODEL}).", flush=True)
        try:
            request_path = Path(work_dir) / "indic_request.json"
            request_path.write_text(json.dumps({"texts": narrations, "voice": voice_cfg}, ensure_ascii=False), encoding="utf-8")
            timeout = int(os.environ.get("FOLIOCASE_INDIC_TIMEOUT_SECONDS", "1200"))
            subprocess.run([sys.executable, __file__, "--indic-worker", request_path], timeout=timeout, check=True)
            paths = [os.path.join(work_dir, f"voice_{index:03d}.wav") for index in range(1, len(narrations) + 1)]
            narration_pace([media_duration(path) for path in paths[:-1]], word_count, brand_clip_duration)
            print("Voice provider used: Indic Parler TTS.", flush=True)
            return paths[:-1], paths[-1]
        except (subprocess.SubprocessError, OSError, ValueError) as error:
            log_provider_failure("Indic Parler", error)
    elif preference == "hf-indic-parler":
        print("[Warn] HF_TOKEN is missing. Trying Edge TTS first.", flush=True)

    providers = [("edge", "Edge TTS"), ("gtts", "gTTS")]
    if preference == "auto":
        if os.environ.get("GEMINI_TTS_FREE_API_KEY", "").strip():
            providers.insert(0, ("gemini", "Gemini Flash-Lite TTS"))
        else:
            print("[Warn] GEMINI_TTS_FREE_API_KEY is missing. Trying Edge TTS.", flush=True)

    for provider, name in providers:
        try:
            print(f"Trying {name} narration.", flush=True)
            paths = asyncio.run(synthesize_batch(narrations, voice_cfg, work_dir, provider))
            narration_pace([media_duration(path) for path in paths[:-1]], word_count, brand_clip_duration)
            print(f"Voice provider used: {name}.", flush=True)
            return paths[:-1], paths[-1]
        except Exception as error:
            log_provider_failure(name, error)
            last_error = error
    raise RuntimeError("No TTS provider could synthesize the episode") from last_error


def ass_text(text):
    return " ".join(text.split()).replace("\\", "／").replace("{", "(").replace("}", ")")


def write_chapter_card(path, chapter, duration):
    end = format_ass_time(min(3.5, duration))
    Path(path).write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Chapter,DejaVu Sans,32,&H00EFF5FA,&H00EFF5FA,&H20241B19,&H00000000,"
        "-1,0,0,0,100,100,0,0,3,12,0,1,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        f"Dialogue: 0,0:00:00.00,{end},Chapter,,0,0,0,,"
        r"{\move(-1200,648,76,648,0,380)\fad(0,250)}"
        + r"{\1c&H4444EF&}▌ {\1c&HEFF5FA&}" + ass_text(chapter)[:52] + "\n",
        encoding="utf-8",
    )


def voice_waveform(width, height, fps):
    # Render one frequency column per bar, then enlarge without smoothing its edges.
    return (
        f"[scope]aformat=channel_layouts=mono,showfreqs=s={width // 8}x{height}:"
        f"mode=bar:fscale=log:ascale=sqrt:rate={fps}:colors=0xef4444,"
        f"scale={width}:{height}:flags=neighbor,format=rgba,"
        "drawgrid=w=8:h=ih:t=1:c=black,colorkey=black:0.02:0,colorchannelmixer=aa=0.78[wave]"
    )


def render_scene_clip(img_path, audio_path, clip_path, duration, zoom_in=True, chapter=None, pace=1.0, opening=False,
                      *, chapter_fade_in=False, chapter_fade_out=False):
    frames = round(duration * FRAME_RATE)
    zoom = "min(zoom+0.0004,1.11)" if zoom_in else "max(1.11-0.0004*on,1.0)"
    if opening:
        zoom = f"if(lt(on,{frames // 2}),1.0,min(1.18+0.0002*(on-{frames // 2}),1.23))"
    picture = (
        f"[0:v]scale=1600:900,zoompan=z='{zoom}':x='iw/2-iw/zoom/2':y='ih/2-ih/zoom/2':"
        f"d={frames}:s=1280x720:fps={FRAME_RATE},setsar=1,vignette=PI/5"
    )
    work_dir = os.path.dirname(os.path.abspath(clip_path))
    if chapter:
        write_chapter_card(os.path.join(work_dir, "chapter.ass"), chapter, duration)
        picture += ",ass=chapter.ass"
    audio = f"[1:a]atempo={pace:.6f},aresample={PCM_RATE},aformat=channel_layouts=stereo"
    audio += ",apad"
    video = "[picture][wave]overlay=x=(W-w)/2:y=H-h-18:format=auto,format=yuv420p"
    if chapter_fade_in:
        video += f",fade=t=in:n={CHAPTER_FADE_FRAMES}"
    if chapter_fade_out:
        start_frame = frames - CHAPTER_FADE_FRAMES - 1
        video += f",fade=t=out:s={start_frame}:n={CHAPTER_FADE_FRAMES}"
    graph = (
        f"{picture}[picture];{audio},asplit[voice][scope];"
        f"{voice_waveform(464, 76, FRAME_RATE)};{video}[video]"
    )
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
    ffmpeg(
        "-i", os.path.abspath(img_path), "-i", os.path.abspath(audio_path), *effect_input,
        "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[video]", "-map", voice_output,
        "-t", f"{duration:.2f}", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", os.path.abspath(clip_path), cwd=work_dir,
    )


def render_brand_clip(clip_path, brand=None, *, outro=False):
    title_path = Path(clip_path).with_suffix(".png")
    brand = brand or {}
    duration = OUTRO_DURATION if outro else INTRO_DURATION
    subtitle = "Subscribe for the next case." if outro else brand.get("tagline") or "Every Book is an Investigation."
    title = Image.new("RGBA", (1040, 228))
    lettering = ImageDraw.Draw(title)
    for value, y, size in (
        (brand.get("channel_name") or "FolioCase", 80, 88),
        (subtitle, 202, 24),
    ):
        font = ImageFont.truetype(FONT_BOLD_PATH, size)
        width = lettering.textlength(value, font=font)
        if width > 1000:
            font = ImageFont.truetype(FONT_BOLD_PATH, max(1, int(size * 1000 / width)))
        lettering.text((520, y), value, font=font, anchor="mm", fill="#faf5ef")
    title.save(title_path)
    lower_line = f"color=c=0xef4444:s=270x4:r={FRAME_RATE}:d={duration}"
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
        "-f", "lavfi", "-i", f"color=c=0x111016:s=1280x720:r={FRAME_RATE}:d={duration}",
        "-loop", "1", "-framerate", str(FRAME_RATE), "-i", str(title_path),
        "-f", "lavfi", "-i", lower_line, "-f", "lavfi", "-i", chime,
        "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[v]", "-map", "3:a",
        "-t", str(duration), "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", clip_path,
    )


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
        "-af", "apad", "-shortest", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", out_path,
    )


def ambient_source(category, episode_id):
    category = category.casefold()
    if any(word in category for word in ("fiction", "novel", "literature", "biography", "history", "thriller")):
        root, intervals, motion = 51.91, (0, 3, 7, 12, 19), .051
    elif any(word in category for word in ("business", "finance", "entrepreneur", "invest", "econom", "wealth", "money")):
        root, intervals, motion = 65.41, (0, 7, 14, 19, 24), .084
    elif any(word in category for word in ("psychology", "thinking", "behavior", "behaviour", "self-help", "mind", "habit")):
        root, intervals, motion = 55.0, (0, 7, 10, 15, 22), .037
    else:
        root, intervals, motion = 58.27, (0, 5, 12, 17, 24), .063
    rng = random.Random(f"FolioCase:{episode_id}")
    pitch = rng.randint(-3, 3)
    tones = [root * 2**((pitch+interval)/12) for interval in intervals]
    phases = [rng.uniform(0, math.tau) for _ in tones]
    channels = []
    for side in (-1, 1):
        waves = [
            f"{gain}*sin(2*PI*{freq*(1+side*.0017):.4f}*t+{phases[index]:.4f})"
            f"*(0.54+0.46*sin(2*PI*{motion*(1+index*.28):.5f}*t+{side*.37:.3f}))"
            for index, (gain, freq) in enumerate(zip((.042, .019, .012, .008, .004), tones))
        ]
        channels.append("+".join(waves))
    return f"aevalsrc={'|'.join(channels)}:s={PCM_RATE}:c=stereo"


def music_input(episode, bgm_path):
    if bgm_path:
        return "-stream_loop", "-1", "-i", bgm_path
    return "-f", "lavfi", "-i", ambient_source(episode["category"], episode["episode_id"])


def ducked_mix(voice_input, music_label, duration, custom_music):
    volume = .24 if custom_music else .82
    return (
        f"{voice_input}asplit=2[voice][key];"
        f"{music_label}aresample={PCM_RATE},aformat=channel_layouts=stereo,"
        f"highpass=f=45,lowpass=f=9000,acompressor=threshold=0.16:ratio=2:attack=20:release=280:makeup=1,"
        f"volume={volume},"
        f"afade=t=in:d=1.25,afade=t=out:st={max(0, duration-2):.3f}:d=2[bed];"
        "[bed][key]sidechaincompress=threshold=0.035:ratio=8:attack=20:release=420:detection=rms[ducked];"
        "[voice][ducked]amix=inputs=2:duration=first:normalize=0,"
        "alimiter=limit=0.95:level=false:latency=true[mix]"
    )


def assemble_long_video(clip_paths, episode, duration, out_path, bgm_path=None):
    filelist = os.path.join(os.path.dirname(out_path), "long_concat.txt")
    Path(filelist).write_text("".join(f"file '{path}'\n" for path in clip_paths), encoding="utf-8")
    ffmpeg(
        "-f", "concat", "-safe", "0", "-i", filelist, *music_input(episode, bgm_path),
        "-filter_complex", ducked_mix("[0:a]", "[1:a]", duration, bool(bgm_path)),
        "-map", "0:v", "-map", "[mix]", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", out_path,
    )


def render_vertical_silent_clip(img_path, clip_path, duration, zoom_in=True):
    fps = 24
    total_frames = max(24, int(round(duration * fps)))
    zoom_expr = "min(zoom+0.0006,1.12)" if zoom_in else "max(1.12-0.0006*on,1.0)"

    vf = (
        f"scale=1080:1920,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=720x1280:fps={fps},"
        "vignette=PI/5,format=yuv420p"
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
    """Generates short phrase captions in ASS format for 720x1280."""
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
    safe_badge = ass_text(f"FOLIOCASE | {book_title.upper()[:22]}")
    events.append(
        f"Dialogue: 1,0:00:00.00,{format_ass_time(total_end)},BrandPill,,0,0,0,,{safe_badge}"
    )

    cursor = 0.0
    for seg in segments:
        words = ass_text(seg["text"]).split()
        seg_dur = seg["duration"]
        if not words:
            cursor += seg_dur
            continue

        chunks = []
        phrase = []
        for index, word in enumerate(words):
            phrase.append(word)
            remaining = len(words) - index - 1
            punctuation = r"[।.!?,;:…]$"
            near_pause = remaining and re.search(punctuation, words[index + 1])
            at_limit = len(phrase) >= 4 and remaining > 1 and not near_pause
            if re.search(punctuation, word) or at_limit or not remaining:
                chunks.append(" ".join(phrase))
                phrase = []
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


def build_vertical_short(episode, files_map, drive, audio_paths, cta_path, work_dir, bgm_path=None):
    """Builds a <=58s 720x1280 vertical Short with burned-in captions from the episode hook."""
    script = episode["script"]
    scenes = script["scenes"]
    short_cta = script.get("short_cta") or DEFAULT_SHORT_CTA
    dur_1 = media_duration(audio_paths[0])
    dur_cta = media_duration(cta_path)

    segments = [{"text": scenes[0]["narration"], "audio": audio_paths[0], "duration": dur_1}]
    if len(scenes) > 1 and len(audio_paths) > 1:
        dur_2 = media_duration(audio_paths[1])
        if dur_1 + dur_2 + dur_cta <= 57.5:
            segments.append({"text": scenes[1]["narration"], "audio": audio_paths[1], "duration": dur_2})
    segments.append({"text": short_cta, "audio": cta_path, "duration": dur_cta})
    total_dur = sum(s["duration"] for s in segments)

    audio_list = os.path.join(work_dir, "short_audio_list.txt")
    Path(audio_list).write_text("".join(f"file '{seg['audio']}'\n" for seg in segments), encoding="utf-8")
    short_audio = os.path.join(work_dir, "short_full_audio.wav")
    speed = max(1.0, total_dur / 57.0)
    tempo_stages = []
    remaining_speed = speed
    while remaining_speed > 2:
        tempo_stages.append("atempo=2")
        remaining_speed /= 2
    tempo_stages.append(f"atempo={remaining_speed:.6f}")
    ffmpeg("-f", "concat", "-safe", "0", "-i", audio_list, "-af", ",".join(tempo_stages), short_audio)
    for segment in segments:
        segment["duration"] /= speed
    total_dur = sum(segment["duration"] for segment in segments)

    # Download or prepare 3 vertical 720x1280 images
    vertical_imgs = []
    short_image_files = script.get("short_image_files") or [f"short_{idx:03d}.jpg" for idx in range(1, 4)]
    for idx, v_name in enumerate(short_image_files, start=1):
        v_path = os.path.join(work_dir, v_name)
        if v_name in files_map:
            download_file(drive, files_map[v_name], v_path)
        else:
            # Backward compatibility if buffer predates vertical images
            scene_number = min(idx, len(scenes))
            scene_name = scenes[scene_number - 1].get("image_file", f"scene_{scene_number:03d}.jpg")
            fallback_src = os.path.join(work_dir, scene_name)
            with Image.open(fallback_src) as image:
                ImageOps.fit(image.convert("RGB"), (720, 1280)).save(v_path, format="JPEG", quality=90)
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
    graph = (
        "[1:a]aformat=channel_layouts=stereo,asplit[narration][scope];"
        f"{ducked_mix('[narration]', '[2:a]', total_dur, bool(bgm_path))};"
        f"{voice_waveform(336, 66, 24)};"
        f"[0:v]ass={ass_filename}[captions];"
        "[captions][wave]overlay=x=(W-w)/2:y=H-h-180:format=auto,format=yuv420p[video]"
    )
    ffmpeg(
        "-i", "short_raw.mp4", "-i", os.path.basename(short_audio),
        *music_input(episode, os.path.abspath(bgm_path) if bgm_path else None),
        "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[video]", "-map", "[mix]",
        "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "128k", "-shortest", "-t", f"{min(57.8, total_dur):.3f}",
        "final_short.mp4", cwd=work_dir,
    )
    print(f"Vertical Short rendered: {media_duration(final_short_mp4):.1f}s (captions, BGM and waveform)")
    return final_short_mp4


def fit_thumbnail_text(draw, text, width, max_lines, max_size, min_size):
    font_paths = [FONT_BOLD_PATH]
    if DEVANAGARI_LETTER.search(text):
        font_paths.insert(0, "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf")
    font_path = next((path for path in font_paths if os.path.isfile(path)), None)
    words = text.split()

    for size in range(max_size, min_size - 1, -2):
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size=size)
        lines = [""]
        for word in words:
            candidate = f"{lines[-1]} {word}".strip()
            if lines[-1] and draw.textlength(candidate, font=font) > width:
                lines.append(word)
            else:
                lines[-1] = candidate
        if len(lines) <= max_lines and all(draw.textlength(line, font=font) <= width for line in lines):
            return "\n".join(lines), font

    trimmed = lines[:max_lines]
    for index, line in enumerate(trimmed):
        if draw.textlength(line, font=font) > width or (index == max_lines - 1 and len(lines) > max_lines):
            while line and draw.textlength(line + "…", font=font) > width:
                line = line[:-1].rstrip()
            trimmed[index] = line + "…"
    return "\n".join(trimmed), font


def build_noir_thumbnail(base_path, out_path, book_title, category, thumbnail_hook=None):
    with Image.open(base_path) as source:
        img = ImageOps.fit(source.convert("RGB"), (1280, 720), Image.Resampling.LANCZOS)

    # Darken the headline area and fade into the focal subject on the right.
    shade = Image.new("L", (img.width, 1))
    shade.putdata([round(228 * (1 - min(1, max(0, (x - 330) / 550))) ** 1.5) for x in range(img.width)])
    img = Image.composite(Image.new("RGB", img.size, (8, 9, 14)), img, shade.resize(img.size))
    draw = ImageDraw.Draw(img)

    cream = "#faf5ef"
    crimson = "#a31d37"
    label = "FOLIOCASE" if thumbnail_hook or not category else f"FOLIOCASE  /  {category.upper()}"
    label, label_font = fit_thumbnail_text(draw, label, 475, max_lines=1, max_size=28, min_size=20)
    draw.rectangle((80, 150, 117, 155), fill="#ec4c58")
    draw.text((132, 154), label, font=label_font, fill=cream, anchor="lm")

    hook = normalize_thumbnail_hook(thumbnail_hook)
    hook, hook_font = fit_thumbnail_text(draw, hook, 490, max_lines=2, max_size=86, min_size=48)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), hook, font=hook_font, spacing=3)
    x, y = 80, 219
    padding_x, padding_y = 25, 20
    badge_width = right - left + 2 * padding_x
    badge_height = bottom - top + 2 * padding_y
    draw.rounded_rectangle((x, y, x + badge_width, y + badge_height), radius=10, fill=crimson)
    draw.multiline_text((x + padding_x - left, y + padding_y - top), hook, font=hook_font, fill=cream, spacing=3)

    title, title_font = fit_thumbnail_text(draw, book_title, 470, max_lines=3, max_size=48, min_size=26)
    _, title_top, _, _ = draw.multiline_textbbox((0, 0), title, font=title_font, spacing=6)
    draw.multiline_text((x, y + badge_height + 32 - title_top), title, font=title_font, fill=cream, spacing=6)
    img.save(out_path, format="JPEG", quality=91, optimize=True)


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


def select_buffered_episode(drive, buffer_id, archive_id, books_data, history_data):
    queue = books_data.get("queue", [])
    uploaded = history_data.get("uploaded", [])
    archived = archive_records(drive, archive_id, queue)
    published = [book for book in queue if book.get("status") == "published"]
    for folder in list_episode_folders(drive, buffer_id):
        try:
            episode = read_json(drive, "episode.json", folder["id"])
        except FileNotFoundError:
            print(f"Skipping incomplete buffer {folder['name']}.")
            continue
        if episode.get("status") == "awaiting_visuals":
            print(f"Skipping {folder['name']} while its visuals are pending.")
            continue
        title = episode["book_title"]
        book_id = episode["book_id"]
        part = episode.get("part", 1)
        duplicate = any(episode_matches(record, book_id, title, part) for record in [*uploaded, *archived])
        duplicate |= any(book["id"] == book_id or normalize_title(book["title"]) == normalize_title(title)
                         for book in published)
        if episode.get("youtube_upload", {}).get("youtube_video_id"):
            # Resume this upload even if the final state write succeeded before the archive move failed.
            if not any(episode_matches(record, book_id, title, part) for record in archived):
                return folder["id"], episode
        if duplicate:
            print(f"Skipping previously published buffer {folder['name']}.")
            continue
        return folder["id"], episode
    return None


def m2_input(drive, get_folder):
    root_id = get_folder(drive, "FolioCase")
    if not root_id:
        return None
    state_id = get_folder(drive, "state", root_id)
    buffer_id = get_folder(drive, "buffer", root_id)
    archive_id = get_folder(drive, "archive", root_id)
    if not (state_id and buffer_id and archive_id):
        return None
    brand = read_json(drive, "brand.json", state_id)
    books = read_json(drive, "books.json", state_id)
    history = read_json(drive, "history.json", state_id)
    target = select_buffered_episode(drive, buffer_id, archive_id, books, history)
    if target:
        return state_id, buffer_id, archive_id, brand, target
    return None


def find_episode_for_hf_audio(drive, episode_id):
    episode_id = episode_id.strip()
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode_id):
        raise ValueError("Enter a FolioCase episode ID such as ep_book_002_p1.")
    root_id = find_folder(drive, "FolioCase")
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
            brand = read_json(drive, "brand.json", state_id)
            return brand, (folder_id, episode)
    raise FileNotFoundError(f"{episode_id} was not found in FolioCase buffer or archive.")


def hf_audio_tracks(script, voice_cfg):
    description = voice_cfg.get("indic_description") or NARRATOR
    narrations = narration_tracks(script["scenes"], script.get("short_cta") or DEFAULT_SHORT_CTA)
    tracks = {}
    for index, (narration, cue) in enumerate(narrations, start=1):
        inputs = [HF_AUDIO_CACHE_VERSION, INDIC_MODEL, PCM_RATE, VOICE_MASTER, description, narration, cue]
        digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()[:20]
        tracks[f"hf_voice_{index:03d}_{digest}.flac"] = (narration, cue)
    return tracks


def hf_voice_batches(tracks):
    batches = [[] for _ in range(HF_VOICE_SHARDS)]
    load = [0] * HF_VOICE_SHARDS
    for filename in sorted(tracks, key=lambda name: len(tracks[name][0]), reverse=True):
        shard = min(range(HF_VOICE_SHARDS), key=load.__getitem__)
        batches[shard].append(filename)
        load[shard] += len(tracks[filename][0])
    return batches


def restore_hf_track(drive, file_id, filename, work_dir):
    flac_path = Path(work_dir) / filename
    wav_path = flac_path.with_suffix(".wav")
    download_file(drive, file_id, str(flac_path))
    ffmpeg("-xerror", "-i", str(flac_path), "-c:a", "pcm_s16le", str(wav_path))
    if media_duration(str(wav_path)) <= 0:
        raise ValueError(f"HF audio has no duration: {filename}")
    return str(wav_path)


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

    voice_cfg = brand.get("voice", {})
    tracks = hf_audio_tracks(episode["script"], voice_cfg)
    batch = sorted(hf_voice_batches(tracks)[shard - 1])
    files = list_files_in_folder(drive, folder_id)
    print(f"HF voice job {shard}/{HF_VOICE_SHARDS}: {episode['episode_id']}, {len(batch)} tracks.", flush=True)
    with tempfile.TemporaryDirectory(prefix="foliocase_hf_") as work_dir:
        for filename in batch:
            if filename in files:
                try:
                    restore_hf_track(drive, files[filename], filename, work_dir)
                except (subprocess.CalledProcessError, ValueError):
                    print(f"Saved track is unreadable. Regenerating {filename}.", flush=True)
                else:
                    print(f"Reused {filename}.", flush=True)
                    continue
            if os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip():
                raise RuntimeError("HF parallel synthesis requires the HF_TOKEN GitHub Actions secret.")
            flac_path = Path(work_dir) / filename
            wav_path = flac_path.with_suffix(".wav")
            narration, cue = tracks[filename]
            print(f"Generating {filename}.", flush=True)
            await synthesize_text(narration, str(wav_path), voice_cfg, "indic", cue)
            ffmpeg("-i", str(wav_path), "-c:a", "flac", str(flac_path))
            upsert_bytes(drive, filename, flac_path.read_bytes(), "audio/flac", folder_id)
            print(f"Saved {filename} to Drive.", flush=True)


def combine_hf_voice(drive, files, script, voice_cfg, work_dir, word_count, brand_clip_duration):
    tracks = hf_audio_tracks(script, voice_cfg)
    missing = [name for name in tracks if name not in files]
    if missing:
        raise ValueError(f"{len(missing)} HF tracks are missing for this episode.")
    paths = [restore_hf_track(drive, files[name], name, work_dir) for name in tracks]
    narration_pace([media_duration(path) for path in paths[:-1]], word_count, brand_clip_duration)
    print(f"Voice provider used: Indic Parler TTS, {len(paths)} tracks assembled from Drive.", flush=True)
    return paths[:-1], paths[-1]


def prepare_episode_voice(drive, files, script, voice_cfg, work_dir, word_count, brand_clip_duration):
    preference = os.environ.get("FOLIOCASE_TTS_PROVIDER", "auto")
    hf_result = os.environ.get("FOLIOCASE_HF_VOICE_RESULT")
    if preference in {"auto", "hf-parallel"}:
        if preference == "auto" and hf_result not in (None, "success"):
            print(f"[Warn] Parallel Indic Parler jobs finished with status {hf_result}.", flush=True)
        else:
            try:
                return combine_hf_voice(drive, files, script, voice_cfg, work_dir, word_count, brand_clip_duration)
            except (HttpError, http.client.HTTPException, OSError, subprocess.SubprocessError, ValueError) as error:
                if preference == "hf-parallel":
                    raise
                print(f"[Warn] Could not use parallel Indic Parler tracks: {error}", flush=True)

    return synthesize_episode(
        script["scenes"], script.get("short_cta") or DEFAULT_SHORT_CTA,
        voice_cfg, work_dir, word_count, brand_clip_duration, preference,
    )


def chapter_page_turns(chapters):
    # Scene 2 already follows the intro. Spread the effects over later chapter boundaries.
    boundaries = [
        index for index, (before, after) in enumerate(zip(chapters, chapters[1:]), start=2)
        if index > 2 and before != after
    ]
    count = min(len(boundaries), 3 if len(boundaries) >= 6 else 2)
    return {boundaries[step * len(boundaries) // (count + 1)] for step in range(1, count + 1)}


def render_long_video(episode, audio_paths, work_dir, intro_path=None, bgm_path=None, *, outro_path=None):
    scenes = episode["script"]["scenes"]
    chapters = [scene.get("chapter", f"Part {idx}").strip() for idx, scene in enumerate(scenes, start=1)]
    page_turns = chapter_page_turns(chapters)
    clip_paths = []
    srt_blocks = []
    chapter_lines = []
    previous_chapter = None
    cursor = 0.0
    durations = [media_duration(path) for path in audio_paths]
    if intro_path is None:
        intro_path = os.path.join(work_dir, "intro.mp4")
        render_brand_clip(intro_path)
    if outro_path is None:
        outro_path = os.path.join(work_dir, "outro.mp4")
        render_brand_clip(outro_path, outro=True)
    intro_duration = media_duration(intro_path)
    outro_duration = media_duration(outro_path)
    pace = narration_pace(durations, episode.get("word_count", 0), intro_duration + outro_duration)

    for idx, (scene, chapter, audio_path, raw_duration) in enumerate(zip(scenes, chapters, audio_paths, durations), start=1):
        audio_duration = raw_duration / pace
        frames = math.ceil((audio_duration + SCENE_PAD) * FRAME_RATE)
        clip_duration = frames / FRAME_RATE
        new_chapter = chapter != previous_chapter
        if new_chapter:
            chapter_lines.append(f"{format_chapter_time(cursor)} {chapter}")
            previous_chapter = chapter
        srt_blocks.append(
            f"{idx}\n{format_srt_time(cursor)} --> {format_srt_time(cursor + audio_duration)}\n"
            f"{scene['narration'].strip()}\n"
        )

        image_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
        clip_path = os.path.join(work_dir, f"clip_{idx:03d}.mp4")
        render_scene_clip(
            os.path.join(work_dir, image_name), audio_path, clip_path, clip_duration,
            zoom_in=idx % 2 == 1, chapter=chapter if new_chapter else None, pace=pace, opening=idx == 1,
            chapter_fade_in=idx in page_turns, chapter_fade_out=idx + 1 in page_turns,
        )
        clip_paths.append(clip_path)
        cursor += media_duration(clip_path)
        print(f"Rendered scene {idx}/{len(scenes)}.")

        if idx == 1:
            clip_paths.append(intro_path)
            cursor += intro_duration

    clip_paths.append(outro_path)
    cursor += outro_duration
    srt_path = os.path.join(work_dir, "captions.srt")
    Path(srt_path).write_text("\n".join(srt_blocks), encoding="utf-8")
    final_mp4 = os.path.join(work_dir, "final_video.mp4")
    assemble_long_video(clip_paths, episode, cursor, final_mp4, bgm_path)
    final_duration = media_duration(final_mp4)
    if episode.get("word_count", 0) >= 1800 and not 780 <= final_duration <= 900:
        raise RuntimeError(f"Rendered video is {final_duration / 60:.1f} minutes. Expected 13–15 minutes.")
    print(f"Final long video assembled ({final_duration / 60:.1f} mins).")
    return final_mp4, srt_path, chapter_lines


def long_upload_metadata(episode, brand, chapter_lines):
    script = episode["script"]
    channel_name = brand["channel_name"]
    channel_suffix = f" | {channel_name}"
    title_room = UPLOAD_TITLE_LIMIT - len(channel_suffix)
    base_title = " ".join((script.get("youtube_title") or episode["book_title"]).split())
    base_title = re.sub(rf"(?:\s*\|\s*{re.escape(channel_name)})+$", "", base_title, flags=re.IGNORECASE).strip()
    base_title = base_title or episode["book_title"]
    raw_hook = script.get("youtube_title_hindi_hook")
    hook = " ".join(raw_hook.split()) if isinstance(raw_hook, str) else ""
    if not DEVANAGARI_LETTER.search(hook) or len(hook) > 30 or any(char in hook for char in "|()"):
        hook = "" if DEVANAGARI_LETTER.search(base_title[:title_room]) else "हिंदी में"
    hindi_suffix = f" ({hook})" if hook else ""
    if hindi_suffix and base_title.endswith(hindi_suffix):
        base_title = base_title[:-len(hindi_suffix)].rstrip()
    title = base_title[:title_room - len(hindi_suffix)].rstrip(" :–—|-") + hindi_suffix + channel_suffix

    intro = (script.get("youtube_description") or "").strip()
    if not DEVANAGARI_LETTER.search(intro.split("\n\n", 1)[0]):
        cold_open = script["scenes"][0]["narration"] if script.get("scenes") else ""
        hindi_intro = next((text for text in speech_sentences(cold_open) if DEVANAGARI_LETTER.search(text)), "")
        hindi_intro = hindi_intro or f"{episode['author']} की {episode['book_title']} का Hinglish breakdown।"
        intro = f"{hindi_intro}\n\n{intro}".strip()
    description = (
        f"{intro}\n\nChapters:\n"
        + "\n".join(chapter_lines)
        + f"\n\nBook: {episode['book_title']} by {episode['author']}\n"
        f"Channel: {channel_name} — {brand['tagline']}"
    )
    return title, description


def upload_video(youtube, path, title, description, tags, publish_at):
    body = {
        "snippet": {
            "title": title[:UPLOAD_TITLE_LIMIT], "description": description[:4900], "tags": tags[:15],
            "categoryId": "27", "defaultLanguage": "hi",
        },
        "status": {
            "privacyStatus": "private", "publishAt": publish_at, "selfDeclaredMadeForKids": False,
            "containsSyntheticMedia": True,
        },
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=3)
    return response["id"]


def add_long_video_details(youtube, video_id, thumbnail, srt, category):
    try:
        youtube.thumbnails().set(
            videoId=video_id, media_body=MediaFileUpload(thumbnail, mimetype="image/jpeg"),
        ).execute()
    except Exception as error:
        print(f"[Warn] Custom thumbnail skipped: {error}")
    try:
        youtube.captions().insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": "hi", "name": "Hinglish", "isDraft": False}},
            media_body=MediaFileUpload(srt, mimetype="application/octet-stream"),
        ).execute()
    except Exception as error:
        print(f"[Warn] Captions upload skipped: {error}")
    try:
        playlist = get_or_create_playlist(youtube, f"FolioCase — {category}")
        youtube.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
    except Exception as error:
        print(f"[Warn] Playlist insert skipped: {error}")


def finalize_episode(drive, state_id, episode, folder_id, buffer_id, archive_id):
    history_data = read_json(drive, "history.json", state_id)
    uploaded = history_data.setdefault("uploaded", [])
    if not any(record.get("episode_id") == episode["episode_id"] for record in uploaded):
        uploaded.append({
            "episode_id": episode["episode_id"], "book_id": episode["book_id"], "book_title": episode["book_title"],
            "part": episode.get("part", 1), "category": episode["category"], **episode["youtube_upload"],
        })
        upsert_json(drive, "history.json", history_data, state_id)

    books_data = read_json(drive, "books.json", state_id)
    for book in books_data.get("queue", []):
        if book["id"] == episode["book_id"]:
            parts_total = book.get("parts_total", 1)
            book["parts_done"] = max(book.get("parts_done", 0), episode.get("part", 1))
            if book.get("status") != "published":
                uploaded_all = all(
                    any(episode_matches(record, book["id"], book["title"], part) for record in uploaded)
                    for part in range(1, parts_total + 1)
                )
                if uploaded_all:
                    book["status"] = "published"
                else:
                    book["status"] = "buffered" if book["parts_done"] >= parts_total else "pending"
            upsert_json(drive, "books.json", books_data, state_id)
            break
    move_folder(drive, folder_id, buffer_id, archive_id)
    print(f"Archived {episode['episode_id']} and updated Drive state.")


def prepare_brand_clip(drive, state_files, work_dir, brand, kind):
    filename = f"{kind}.mp4"
    clip_path = os.path.join(work_dir, filename)
    if filename in state_files:
        source = os.path.join(work_dir, f"drive_{filename}")
        try:
            download_file(drive, state_files[filename], source)
            normalize_brand_clip(source, clip_path)
            if media_duration(clip_path) <= 0:
                raise ValueError("Empty video clip")
        except (HttpError, http.client.HTTPException, OSError, subprocess.CalledProcessError, ValueError):
            print(f"[Warn] Custom {kind} is unreadable. Using generated {kind}.")
        else:
            print(f"Loaded custom {filename} from Drive state/.")
            return clip_path
    render_brand_clip(clip_path, brand, outro=kind == "outro")
    print(f"Rendered generated {kind}.")
    return clip_path


def prepare_render_assets(drive, state_id, work_dir, brand, needs_brand_clips):
    state_files = list_files_in_folder(drive, state_id)
    bgm_path = None
    if "bgm.mp3" in state_files:
        candidate = os.path.join(work_dir, "bgm.mp3")
        download_file(drive, state_files["bgm.mp3"], candidate)
        try:
            if media_has_audio(candidate):
                bgm_path = candidate
                print("Loaded custom bgm.mp3 from Drive state/.")
        except subprocess.CalledProcessError:
            pass
        if bgm_path is None:
            print("[Warn] Custom BGM is unreadable. Using generated music.")

    intro_path = outro_path = None
    if needs_brand_clips:
        intro_path = prepare_brand_clip(drive, state_files, work_dir, brand, "intro")
        outro_path = prepare_brand_clip(drive, state_files, work_dir, brand, "outro")
    return intro_path, outro_path, bgm_path


def main():
    drive = get_drive_service()
    inputs = m2_input(drive, get_or_create_folder)
    if not inputs:
        print("No eligible buffered episode. Render skipped.")
        return

    state_id, buffer_id, archive_id, brand, (ep_folder_id, episode) = inputs
    receipt = episode.setdefault("youtube_upload", {})
    print(f"Processing {episode['episode_id']}.")
    if receipt.get("short_status") in {"uploaded", "failed"}:
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)
        return

    voice_cfg = brand.get("voice", {})
    script = episode["script"]
    short_cta = script.get("short_cta") or DEFAULT_SHORT_CTA
    with tempfile.TemporaryDirectory(prefix="foliocase_") as work_dir:
        files_map = list_files_in_folder(drive, ep_folder_id)
        scenes = script["scenes"]
        for idx, scene in enumerate(scenes, start=1):
            image_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
            download_file(drive, files_map[image_name], os.path.join(work_dir, image_name))

        video_id = receipt.get("youtube_video_id")
        intro_path, outro_path, bgm_path = prepare_render_assets(
            drive, state_id, work_dir, brand, needs_brand_clips=not video_id,
        )
        brand_clip_duration = sum(media_duration(path) for path in (intro_path, outro_path) if path)
        audio_paths, cta_path = prepare_episode_voice(
            drive, files_map, script, voice_cfg, work_dir,
            word_count=episode.get("word_count", 0) if not video_id else 0,
            brand_clip_duration=brand_clip_duration,
        )
        youtube = get_youtube_service()
        if not video_id:
            final_mp4, srt_path, chapter_lines = render_long_video(
                episode, audio_paths, work_dir, intro_path, bgm_path, outro_path=outro_path,
            )
            thumbnail_name = script.get("thumbnail_image_file") or "thumbnail_base.jpg"
            thumbnail_base = os.path.join(work_dir, thumbnail_name)
            download_file(drive, files_map[thumbnail_name], thumbnail_base)
            thumbnail = os.path.join(work_dir, "thumbnail.jpg")
            build_noir_thumbnail(thumbnail_base, thumbnail, episode["book_title"], episode["category"],
                                 script.get("thumbnail_hook"))
            title, description = long_upload_metadata(episode, brand, chapter_lines)
            now = datetime.now(timezone.utc)
            publish_at = (now + timedelta(hours=48)).strftime("%Y-%m-%dT%H:%M:%SZ")
            video_id = upload_video(youtube, final_mp4, title, description,
                                    script.get("tags", ["FolioCase", "Book Summary Hindi"]), publish_at)
            receipt.update(youtube_video_id=video_id, publish_at=publish_at)
            upsert_json(drive, "episode.json", episode, ep_folder_id)
            print(f"Uploaded long video {video_id}. Scheduled for {publish_at}.")
            add_long_video_details(youtube, video_id, thumbnail, srt_path, episode["category"])

        long_date = datetime.fromisoformat(receipt["publish_at"].replace("Z", "+00:00"))
        short_date = max(long_date + timedelta(hours=12), datetime.now(timezone.utc) + timedelta(minutes=10))
        short_publish_at = short_date.strftime("%Y-%m-%dT%H:%M:%SZ")
        try:
            final_short = build_vertical_short(episode, files_map, drive, audio_paths, cta_path, work_dir, bgm_path)
            short_title = f"{(script.get('short_title') or script['youtube_title'])[:84]} #Shorts"
            short_description = (
                f"{short_cta}\nFull Breakdown: https://youtu.be/{video_id}\n\n"
                f"Book: {episode['book_title']} by {episode['author']}\n"
                f"#Shorts #FolioCase #BookSummaryHindi #{episode['category'].replace(' ', '')}"
            )
            short_id = upload_video(youtube, final_short, short_title, short_description,
                                    script.get("tags", []) + ["Shorts", "FolioCase"], short_publish_at)
        except Exception as error:
            print(f"[Warn] Short render/upload failed: {error}")
            receipt.update(short_video_id=None, short_publish_at=None, short_status="failed")
        else:
            receipt.update(short_video_id=short_id, short_publish_at=short_publish_at, short_status="uploaded")
            print(f"Uploaded Short {short_id}. Scheduled for {short_publish_at}.")
        episode["status"] = "uploaded"
        upsert_json(drive, "episode.json", episode, ep_folder_id)
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--indic-worker", type=Path, help=argparse.SUPPRESS)
    mode.add_argument("--hf-voice-shard", type=int, choices=range(1, HF_VOICE_SHARDS + 1))
    parser.add_argument("--hf-voice-episode", default="", help="Generate missing HF tracks for this episode ID.")
    args = parser.parse_args()
    if args.hf_voice_episode and args.hf_voice_shard is None:
        parser.error("--hf-voice-episode requires --hf-voice-shard")
    if args.indic_worker:
        request_path = args.indic_worker
        payload = json.loads(request_path.read_text(encoding="utf-8"))
        asyncio.run(synthesize_batch(payload["texts"], payload["voice"], str(request_path.parent), "indic"))
    elif args.hf_voice_shard is not None:
        asyncio.run(build_hf_voice_shard(args.hf_voice_shard, episode_id=args.hf_voice_episode))
    else:
        main()
