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
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import wave
from array import array
from contextlib import nullcontext
from copy import deepcopy
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from itertools import groupby
from pathlib import Path

import edge_tts
import cinematic
from categories import category_key, category_label, known_category
from publishing_schedule import next_long_slot, policy, scheduled_slot_due, short_slot, timestamp
import cost_receipt as cost
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFilter, ImageFont, ImageOps

from background_music import MusicProfile, CatalogTrack, catalog_matches, chapter_profiles, files_with_suffix, match_filename, music_rank
from brand_copy import DEFAULT_SHORT_CTA, HINDI_TAGLINE, OUTRO_NARRATION, ending_invitation
from caption_timing import short_cut_points, speech_sentences, timed_captions, wrap_caption
from claim_trace import current_claim_trace
from context_labels import (
    MAX_LONG_LABELS, MAX_SHORT_LABELS, chapter_overlay_window, plan_context_labels, schedule_label_sounds,
    write_context_ass,
)
from editorial_badges import artwork_transitions, editorial_candidates, key_stat_badge, stat_pill_requested
from documentary_cards import (
    CardCache, MAX_LONG_CARDS, MAX_SHORT_CARDS, SHORT_STORYBOARD_FILE, card_window, qualify_card,
)
from editorial_review import source_excerpts
from episode_packaging import TITLE_PACKAGING_FILE, current_title_variants, title_key, title_review_input
from drive_utils import (
    download_file,
    find_folder,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    iter_file_metadata,
    list_file_metadata,
    list_files_in_folder,
    move_folder,
    read_json,
    upsert_bytes,
    upsert_json,
)
from episode_opening import (
    DEVANAGARI_LETTER, HOOK_TARGET_SECONDS, OPENING_MODES, hook_sentence_count, story_disclosure,
)
from episode_length import (
    DurationNeedsReview, LENGTH_PROFILES, MAX_RUNTIME_SECONDS, MIN_RUNTIME_SECONDS, flexible_pace, length_plan,
)

from m1_write_buffer import (
    archive_records,
    episode_matches,
    list_episode_folders,
    normalize_thumbnail_hook,
    normalize_title,
    upload_visuals,
)
from narration_delivery import (
    COLD_OPEN_TONE, DELIVERY, ELEVEN_FLASH, ELEVEN_MODELS, ELEVEN_MULTILINGUAL, ELEVEN_V3,
    elevenlabs_performance, multilingual_settings, scene_delivery, sentence_delivery, sentence_pause,
)
from narrator_avatar import AVATAR_NAMES, NarratorAvatar, Shot, expression_for
import production_review as review
from scene_direction import EMOTIONS, MUSIC_MOODS, SHOT_FRAMING, cue_value, emotion_delivery, scene_anchor, scene_tension
from scene_sfx import AMBIENCE, CACHE_ERRORS, SceneSoundCache, plan_scene_sound, select_scene_sounds, silence_ranges
from youtube_captions import CAPTIONS_FILE, attach_hinglish
from cinematic import short_story as validated_short_story
from short_story import short_call_to_action, validated_short_bridge
from voice_catalog import CATALOG, CATALOG_PATH, character_voice, default_narrator, edge_settings, registered_voice
from visual_pacing import (
    AUDIO_FIRST_VERSION, STORYBOARD_FILE, additional_art, card_only_scenes, measure_speech, plan_visual_shots, provider_words,
    storyboard_shots, timing_filename,
)


FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"
FONT_HINDI_PATH = "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf"
INDIC_MODEL = "ai4bharat/indic-parler-tts"
GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
ELEVENLABS_TITLE_CREDIT = " | 11.ai"
ELEVENLABS_VOICES_BY_CATEGORY = {
    "general": "viraj",
    "entrepreneurship": "niraj",
    "productivity": "niraj",
    "critical thinking": "niraj",
    "personal finance": "niraj",
    "psychology": "niraj",
    "philosophy": "niraj",
    "philosophical fiction": "viraj",
    "fiction": "viraj",
    "romance": "viraj",
    "poetry": "viraj",
}
ELEVENLABS_CATEGORY_KEYWORDS = {
    "romance": {"romance", "romantic"},
    "poetry": {"poetry", "poem", "poems"},
    "fiction": {"fiction", "novel", "thriller", "mystery", "suspense", "crime"},
    "philosophy": {"philosophy", "philosophical"},
    "personal finance": {"finance", "investing", "investment", "wealth", "economics"},
    "entrepreneurship": {"entrepreneurship", "business", "startup", "startups"},
    "critical thinking": {"logic", "reasoning", "thinking"},
    "psychology": {"psychology", "behavior", "behaviour", "mindset"},
    "productivity": {"productivity", "habits", "habit"},
}
NARRATOR_AVATARS_BY_VOICE = {
    **{voice["voice_ref"]: voice["gender"] for provider in CATALOG.values() for voice in provider["voices"]
       if voice.get("gender") in {"male", "female"}},
    "Rohit": "male",
    "Aman": "male",
    "Divya": "female",
    "Rani": "female",
}

HF_VOICE_SHARDS = 8
HF_AUDIO_CACHE_VERSION = 4
NARRATOR = default_narrator("indic")["description"]
EDGE_NARRATOR = edge_settings(default_narrator("edge"))
GEMINI_NARRATOR = default_narrator("gemini")["voice_ref"]
GTTS_LANGUAGE = default_narrator("gtts")["voice_ref"]
STORYTELLING_STYLE = (
    "Speak to one listener as if sharing a story. Let connected thoughts flow at a natural pace. "
    "Make emotional turns clearly audible through pace, emphasis and energy; let ordinary lines settle back."
)
QUESTION_STYLE = "Ask each question as if you want the listener to think about the answer."
OPENING_DELIVERY_STYLES = {
    "chuckle": "A brief soft chuckle colors the opening words.",
    "tearful": "The opening words sound quietly tearful, with a catch in the voice.",
    "hmm": "The opening is thoughtful and hesitant.",
}
SCENE_DELIVERY_STYLES = {
    "curious": "Sound distinctly curious; lift the question and stress the clue that draws attention.",
    "tense": "Make the tension clearly audible through controlled energy and sharper emphasis.",
    "reflective": "Sound thoughtful and intimate, giving the realization room to land.",
    **{tone: DELIVERY[tone].hint for tone in ("reveal", "tender", "firm", "urgent", "whisper")},
}
INDIC_CHAPTER_STYLES = {
    "calm": "The chapter has an easy, conversational tone, like explaining an idea to a friend.",
    "curious": "The chapter has a quietly inquisitive tone, like following a clue.",
    "tense": "The chapter carries restrained tension at a steady, natural pace.",
    "reflective": "The chapter has a warm, thoughtful tone with space for the ideas to land.",
}
INDIC_CHAPTER_CONTINUITY = (
    "Keep the narrator's identity and natural speaking range consistent through the chapter. "
    "Let questions and turning points stand out clearly, then settle naturally into the next thought."
)
INDIC_LINE_STYLES = {
    "curious": "Make the curiosity clearly audible; lift the question and emphasize the clue.",
    "reveal": "Pause deliberately and give the detail that changes the story stronger emphasis.",
    "tense": "Make the tension perceptible through firmer emphasis and controlled energy.",
    "reflective": "Soften the emphasis and let the thought settle.",
    "tender": "Let this thought sound gentle and warm at the same volume.",
}
EDGE_DELIVERY_ADJUSTMENTS = {
    COLD_OPEN_TONE: (10, 6), "curious": (2, 4), "reveal": (-4, 4), "tense": (-3, -3),
    "reflective": (-8, 0), "tender": (-6, 1), "tearful": (-4, -2), "firm": (-3, -3),
    "urgent": (10, 3), "chuckle": (4, 2), "hmm": (-3, 0), "whisper": (-8, -3),
}
EDGE_HINT_TONES = {
    **{setting.hint: tone for tone, setting in DELIVERY.items()},
    **{hint: tone for tone, hint in INDIC_LINE_STYLES.items()},
}
MAX_SPEECH_CHUNK_WORDS = 42
INTRO_DURATION = 3.2
OUTRO_DURATION = 11.0
OUTRO_VOICE_DELAY = .22
OUTRO_ACTION_HOLD = 3.5
FRAME_RATE = 25
SHORT_FRAME_RATE = 24
REVIEW_VOICE_CACHE_VERSION = 3
PCM_RATE = 44100
UPLOAD_TITLE_LIMIT = 98
SCENE_PAD = .16
OPENING_STING_SECONDS = .90
CHAPTER_FADE_FRAMES = 3
PAGE_TURN_SECONDS = .14
VOICE_LEVELER = (
    "acompressor=threshold=0.125:ratio=2.2:attack=12:release=140:makeup=1.8,"
    "alimiter=limit=0.86:level=false:latency=true"
)
VOICE_MASTER = "highpass=f=65,equalizer=f=145:t=o:w=1.4:g=2.5,equalizer=f=3200:t=o:w=1:g=-3," + VOICE_LEVELER
ELEVENLABS_FLASH_MASTER = (
    "highpass=f=75,equalizer=f=155:t=o:w=1.3:g=-2,equalizer=f=3200:t=o:w=1:g=-2," + VOICE_LEVELER
)
ELEVENLABS_VOICE_MASTER = (
    "highpass=f=75,equalizer=f=155:t=o:w=1.3:g=-1.5,equalizer=f=3200:t=o:w=1:g=-2,"
    "acompressor=threshold=0.17:ratio=1.55:attack=18:release=180:makeup=1.20,"
    "alimiter=limit=0.86:level=false:latency=true"
)
ELEVENLABS_CATEGORY_DELIVERY = {
    "philosophical fiction": (0.48, 0.96),
    "fiction": (0.48, 0.96),
    "entrepreneurship": (0.54, 1.0),
    "productivity": (0.52, 0.97),
    "critical thinking": (0.54, 0.98),
    "personal finance": (0.57, 0.98),
}
ELEVENLABS_SCENE_DELIVERY = {
    "curious": (-0.07, 0.01),
    "tense": (-0.10, -0.02),
    "reflective": (-0.04, -0.04),
    "chuckle": (-0.08, 0.0),
    "tearful": (-0.08, -0.04),
    "hmm": (-0.04, -0.03),
}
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


def measure_mix(path):
    try:
        result = subprocess.run(
            ["ffmpeg", "-hide_banner", "-nostdin", "-v", "info", "-i", str(path),
             "-map", "0:a:0", "-af", "loudnorm=print_format=json", "-f", "null", "-"],
            capture_output=True, text=True, check=True, timeout=60,
        )
        report = re.search(r'\{\s*"input_i".*?\}', result.stderr, re.DOTALL)
        if report is None:
            raise ValueError("No loudness report")
        values = json.loads(report.group(0))
        measured = {}
        for label, key in (("integrated_lufs", "input_i"), ("true_peak_dbtp", "input_tp"),
                           ("loudness_range_lu", "input_lra")):
            value = float(values[key])
            measured[label] = round(value, 2) if math.isfinite(value) else None
        print(f"Audio mix {Path(path).name}: {measured}.", flush=True)
        return measured
    except (KeyError, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"[Warn] Audio mix measurement unavailable ({type(error).__name__}).", flush=True)
        return {"status": "unavailable"}


def ffmpeg(*args, cwd=None):
    subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", *args], cwd=cwd, check=True)


def indic_line_styles(narration, cues):
    if not isinstance(cues, list) or not cues:
        return []
    sentences = [sentence.split() for sentence in speech_sentences(narration)]
    styles = [""] * len(sentences)
    accepted = 0
    for cue in cues:
        if not isinstance(cue, dict):
            continue
        start, tone, length = cue.get("start"), cue.get("tone"), cue.get("sentences", 1)
        if not isinstance(start, str) or not isinstance(tone, str) or tone not in INDIC_LINE_STYLES:
            continue
        anchor = start.split()
        if not anchor or type(length) is not int or not 1 <= length <= 3:
            continue
        matches = [index for index, words in enumerate(sentences) if words[:len(anchor)] == anchor]
        if len(matches) != 1:
            continue
        first = matches[0]
        end = first + length
        if end > len(styles) or any(styles[first:end]):
            continue
        styles[first:end] = [INDIC_LINE_STYLES[tone]] * length
        accepted += 1
        if accepted == 2:
            break
    return styles if accepted else []


def speech_chunks(text, max_words=MAX_SPEECH_CHUNK_WORDS, *, sentence_styles=()):
    chunks = []
    current = []
    current_style = ""
    pause = 0
    for index, sentence in enumerate(speech_sentences(text)):
        words = sentence.split()
        style = sentence_styles[index] if sentence_styles else ""
        if current and (style != current_style or len(current) + len(words) > max_words):
            chunks.append((" ".join(current), pause, current_style))
            current = []
        current_style = style
        while len(words) > max_words:
            # Give the model a clause boundary when a sentence needs to span two requests.
            cut = next((
                end for end in range(max_words, max(0, max_words - 9), -1)
                if words[end - 1].endswith((",", ":", "—", "-"))
            ), max_words)
            chunks.append((" ".join(words[:cut]), 65, current_style))
            words = words[cut:]
        current.extend(words)
        pause = sentence_pause(sentence)
    if current:
        chunks.append((" ".join(current), 0, current_style))
    if not chunks:
        raise ValueError("Narration is empty")
    return chunks


def trim_speech_edges(data, *, report_trim=False):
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
    edges = (trimmed, start - leading_trim, trailing - trailing_trim)
    return (*edges, leading_trim) if report_trim else edges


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


def synthesize_gemini(text, path, style="", *, voice=GEMINI_NARRATOR):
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
        "generation_config": {"speech_config": [{"voice": voice}]},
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


def elevenlabs_request(api_key, path, payload=None):
    request = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload else None,
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=75)


def elevenlabs_subscription(api_key):
    with elevenlabs_request(api_key, "user/subscription") as response:
        subscription = json.load(response)
    tier = subscription.get("tier") if isinstance(subscription, dict) else None
    if not isinstance(tier, str) or not tier.strip():
        raise ValueError("ElevenLabs did not report a subscription tier.")
    return subscription


def elevenlabs_remaining_credits(subscription):
    used, limit = subscription.get("character_count"), subscription.get("character_limit")
    if type(used) is not int or type(limit) is not int or used < 0 or limit < 0:
        raise ValueError("ElevenLabs did not report a usable quota.")
    return max(0, limit - used)


def synthesize_elevenlabs(payload, path, voice_id, *, api_key, timed=False):
    endpoint = f"text-to-speech/{voice_id}"
    fmt = "?output_format=mp3_44100_128"
    if timed:
        try:
            cost.media_attempt("elevenlabs", characters=len(payload["text"]))
            with elevenlabs_request(api_key, f"{endpoint}/with-timestamps{fmt}", payload) as response:
                result = json.load(response)
            path.write_bytes(base64.b64decode(result["audio_base64"], validate=True))
            return provider_words(result.get("alignment")) or provider_words(result.get("normalized_alignment"))
        except urllib.error.HTTPError as error:
            if error.code not in (400, 404, 405, 422, 501):
                raise
            error.close()
            print("[Warn] ElevenLabs timing endpoint unavailable. Using measured speech pauses.", flush=True)
    cost.media_attempt("elevenlabs", characters=len(payload["text"]), retry=timed)
    with elevenlabs_request(api_key, f"{endpoint}{fmt}", payload) as response:
        path.write_bytes(response.read())
    return []


def elevenlabs_quota_exceeded(error):
    if error.code == 402:
        return True
    try:
        payload = json.load(error)
    except (http.client.HTTPException, OSError, ValueError):
        return False
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, dict):
        return False
    return (detail.get("code") or detail.get("status")) in ("insufficient_credits", "quota_exceeded")


def write_joined_voice(path, chunks):
    offsets = []
    position = 0
    with wave.open(str(path), "wb") as writer:
        writer.setparams((1, 2, PCM_RATE, 0, "NONE", "not compressed"))
        previous_pause = previous_trailing = 0
        for (frames, leading, trailing), pause in chunks:
            # Retained voice edges already cover part of the gap.
            silence = previous_pause - previous_trailing - leading
            if silence > 0:
                writer.writeframes(b"\0" * (2 * silence))
                position += silence
            offsets.append(position)
            # Fade the retained edge cushion without changing sample counts or caption offsets.
            fade_in = min(leading, PCM_RATE * 8 // 1000)
            fade_out = min(trailing, PCM_RATE * 8 // 1000)
            if fade_in or fade_out:
                samples = array("h", frames)
                if sys.byteorder != "little":
                    samples.byteswap()
                for index in range(fade_in):
                    samples[index] = round(samples[index] * index / fade_in)
                for index in range(fade_out):
                    samples[-1 - index] = round(samples[-1 - index] * index / fade_out)
                if sys.byteorder != "little":
                    samples.byteswap()
                frames = samples.tobytes()
            writer.writeframes(frames)
            position += len(frames) // 2
            previous_pause = PCM_RATE * pause // 1000
            previous_trailing = trailing
    return offsets


async def synthesize_text(text, audio_path, voice_cfg, provider="indic", delivery="", *,
                          chapter_style="", line_styles=()):
    # Gemini takes one request per scene and receives its line instructions separately.
    hook_hint = DELIVERY[COLD_OPEN_TONE].hint
    use_line_styles = provider == "indic" or (provider == "edge" and any(line_styles))
    chunks = [(text, 0, "")] if provider == "gemini" else speech_chunks(
        text, sentence_styles=line_styles if use_line_styles else (),
    )
    with tempfile.TemporaryDirectory(prefix="speech_", dir=Path(audio_path).parent) as scratch:
        scratch = Path(scratch)
        concurrency = asyncio.Semaphore(1 if provider == "indic" else 3)

        async def synthesize_chunk(index, spoken_text, line_style, *, opening):
            style = " ".join(filter(None, (
                STORYTELLING_STYLE,
                line_style or SCENE_DELIVERY_STYLES.get(delivery),
                OPENING_DELIVERY_STYLES.get(delivery) if opening else "",
                QUESTION_STYLE if "?" in spoken_text else "",
            )))
            raw = scratch / f"raw_{index}"
            pcm = scratch / f"chunk_{index}.pcm"
            async with concurrency:
                if provider == "indic":
                    raw = raw.with_suffix(".wav")
                    description = voice_cfg.get("indic_description") or NARRATOR
                    style = " ".join(filter(None, (description, chapter_style, style)))
                    synthesize_indic(spoken_text, raw, style)
                elif provider == "gemini":
                    raw = raw.with_suffix(".wav")
                    beats = " ".join(
                        f"Sentence {number}. {hint}" for number, hint in enumerate(line_styles, 1) if hint
                    )
                    synthesize_gemini(spoken_text, raw, " ".join(filter(None, (chapter_style, style, beats))),
                                      voice=voice_cfg.get("gemini_voice", GEMINI_NARRATOR))
                elif provider == "edge":
                    rate = voice_cfg.get("rate", EDGE_NARRATOR["rate"])
                    pitch = voice_cfg.get("pitch", EDGE_NARRATOR["pitch"])
                    tone = EDGE_HINT_TONES.get(line_style, delivery)
                    rate, pitch = edge_delivery_voice_settings(rate, pitch, tone)
                    communicator = edge_tts.Communicate(
                        spoken_text,
                        voice_cfg.get("voice_id", EDGE_NARRATOR["voice_id"]),
                        rate=rate, pitch=pitch,
                        connect_timeout=10,
                        receive_timeout=20,
                    )
                    await asyncio.wait_for(communicator.save(str(raw)), timeout=35)
                else:
                    from gtts import gTTS
                    language = voice_cfg.get("gtts_language", GTTS_LANGUAGE)
                    await asyncio.to_thread(gTTS(spoken_text, lang=language, timeout=(8, 18)).save, str(raw))
                ffmpeg("-i", str(raw), "-ac", "1", "-ar", str(PCM_RATE), "-f", "s16le", str(pcm))
            data = pcm.read_bytes()
            if len(data) < PCM_RATE // 5:
                raise InvalidSpeechError(f"{provider} returned empty speech")
            return trim_speech_edges(data)

        async def synthesize_group(index, spoken_text, pause, line_style):
            opening = index == 0
            try:
                return [(await synthesize_chunk(index, spoken_text, line_style, opening=opening), pause)]
            except InvalidSpeechError:
                if provider != "indic":
                    raise
                print(f"[Warn] Indic Parler chunk {index + 1}/{len(chunks)} was empty or silent. Retrying.", flush=True)
            try:
                return [(await synthesize_chunk(index, spoken_text, line_style, opening=opening), pause)]
            except InvalidSpeechError as error:
                word_count = len(spoken_text.split())
                if word_count < 2:
                    raise InvalidSpeechError(f"Indic Parler chunk {index + 1}/{len(chunks)} still has no speech") from error

            pieces = speech_chunks(spoken_text, max_words=(word_count + 1) // 2)
            print(f"[Warn] Regenerating Indic Parler chunk {index + 1}/{len(chunks)} in {len(pieces)} shorter parts.",
                  flush=True)
            recovered = []
            for part, (phrase, part_pause, _) in enumerate(pieces, start=1):
                try:
                    frames = await synthesize_chunk(index, phrase, line_style, opening=opening and part == 1)
                except InvalidSpeechError as error:
                    raise InvalidSpeechError(
                        f"Indic Parler chunk {index + 1}/{len(chunks)}, part {part}/{len(pieces)} has no speech"
                    ) from error
                recovered.append((frames, pause if part == len(pieces) else part_pause))
            return recovered

        # Let pending requests finish before releasing the scratch directory on a provider failure.
        audio = await asyncio.gather(
            *(synthesize_group(index, *chunk) for index, chunk in enumerate(chunks)),
            return_exceptions=True,
        )
        joined = scratch / "joined.wav"
        for group in audio:
            if isinstance(group, BaseException):
                raise group
        write_joined_voice(joined, (chunk for group in audio for chunk in group))
        master = GTTS_VOICE_MASTER if provider == "gtts" else VOICE_MASTER
        ffmpeg("-i", str(joined), "-af", master, "-c:a", "pcm_s16le", audio_path)


def narration_tracks(scenes, *, include_outro=True, short_story=(), adaptive=True, short_cta=DEFAULT_SHORT_CTA,
                     outro=(OUTRO_NARRATION, "")):
    tracks = []
    used = 0
    for _, chapter in groupby(scenes, key=lambda scene: scene.get("chapter")):
        chapter_scenes = list(chapter)
        implicit_delivery_used = False
        chapter_cues = (scene.get("chapter_delivery") for scene in chapter_scenes)
        chapter_style = next((
            INDIC_CHAPTER_STYLES[cue] for cue in chapter_cues
            if isinstance(cue, str) and cue in INDIC_CHAPTER_STYLES
        ), "")
        if chapter_style:
            chapter_style = f"{chapter_style} {INDIC_CHAPTER_CONTINUITY}"
        for scene in chapter_scenes:
            cue = scene.get("delivery")
            if not isinstance(cue, str):
                cue = ""
            if cue in OPENING_DELIVERY_STYLES and used < 3:
                used += 1
            elif cue not in SCENE_DELIVERY_STYLES or (not adaptive and cue not in {"curious", "tense", "reflective"}):
                cue = ""
            if not cue and not implicit_delivery_used:
                cue = emotion_delivery(scene)
                if adaptive and not cue:
                    candidate = scene_delivery(scene)
                    cue = candidate if candidate in SCENE_DELIVERY_STYLES else ""
                implicit_delivery_used = bool(cue)
            elif adaptive and not cue and scene_tension(scene) >= 4:
                candidate = scene_delivery(scene)
                cue = candidate if candidate in SCENE_DELIVERY_STYLES else ""
            narration = scene["narration"]
            line_styles = indic_line_styles(narration, scene.get("line_delivery"))
            if adaptive or not tracks:
                _, lines = sentence_delivery(narration, scene, opening=not tracks)
                hints = [INDIC_LINE_STYLES.get(tone, DELIVERY[tone].hint) if tone else "" for _, tone in lines]
                if any(hints):
                    line_styles = hints
            tracks.append((narration, cue, chapter_style, line_styles))
    tracks.append((short_cta, "", "", []))
    if include_outro:
        tracks.append((*outro, "", []))
    by_id = {scene.get("scene_id"): scene for scene in scenes}
    for index, beat in enumerate(short_story):
        text = beat["narration"]
        scene = by_id.get(beat["scene_id"], {"chapter_delivery": "curious"})
        base, lines = sentence_delivery(text, scene, excerpt=True, opening=index == 0)
        hints = [DELIVERY[tone].hint if tone else "" for _, tone in lines]
        tracks.append((text, base, DELIVERY[base].hint, hints if any(hints) else []))
    return tracks


def voice_track_slot(index, scene_count, include_outro):
    # The optional outro reserves its original slot so Shorts keep their cached names on upload retries.
    return index + (not include_outro and index > scene_count + 1)


def speech_voice_config(voice_cfg):
    return {key: value for key, value in voice_cfg.items() if key not in {"episode_edge_cast", "episode_indic_cast"}}


def provider_voice_cache_key(provider, config):
    if provider == "edge":
        return [[key, value] for key, value in EDGE_NARRATOR.items() if key not in config]
    if provider == "indic" and not config.get("indic_description"):
        return [NARRATOR]
    if provider == "gemini":
        return [config.get("gemini_voice", GEMINI_NARRATOR)]
    if provider == "gtts":
        return [config.get("gtts_language", GTTS_LANGUAGE)]
    return []


def narration_cache_filename(provider, voice_cfg, track, slot):
    config = speech_voice_config(voice_cfg)
    digest = review.digest([
        REVIEW_VOICE_CACHE_VERSION, provider, config, VOICE_MASTER, *provider_voice_cache_key(provider, config), *track,
    ])[:20]
    return f"review_{provider}_{slot:03d}_{digest}.flac"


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


async def synthesize_batch(narrations, voice_cfg, work_dir, provider, *, cache=None, cache_slots=None):
    paths = []
    for idx, (narration, cue, chapter_style, line_styles) in enumerate(narrations, start=1):
        audio_path = os.path.join(work_dir, f"voice_{idx:03d}.wav")
        if cache:
            drive, files, folder_id = cache
            slot = cache_slots[idx - 1] if cache_slots else idx
            filename = narration_cache_filename(provider, voice_cfg, (narration, cue, chapter_style, line_styles), slot)
            if path := cached_narration(cache, filename, work_dir, provider):
                paths.append(path)
                continue
        await synthesize_text(
            narration, audio_path, voice_cfg, provider, cue, chapter_style=chapter_style, line_styles=line_styles,
        )
        if cache:
            save_voice_track(drive, folder_id, work_dir, filename, audio_path)
        paths.append(audio_path)
        print(f"{provider} TTS {idx}/{len(narrations)}", flush=True)
    return paths


def performance_tracks(script, include_outro=True):
    scenes = script["scenes"]
    def track(scene, excerpt=None, *, opening):
        beats = cinematic.scene_beats(script, scene, excerpt)
        if opening and beats and beats[0]["speaker"] == "narrator" and beats[0]["purpose"] == "story":
            if not script.get("story_first") or not beats[0]["performance_tags"]:
                beats[0]["cold_open"] = True
        if opening and excerpt is None and script.get("story_first") and beats:
            sentences = speech_sentences(scene["narration"])
            count = hook_sentence_count(scene, sentences, flexible=True)
            if count:
                prefix = " ".join(sentences[:count])
                position = 0
                for beat in beats:
                    end = position + len(beat["text"])
                    if position < len(prefix) <= end:
                        if end == len(prefix):
                            beat["pause_after_ms"] = max(beat["pause_after_ms"], 210)
                        else:
                            anchor = beat["text"][:len(prefix) - position].rstrip()
                            beat["inline_cues"] = [*beat["inline_cues"], {"after": anchor, "duration_ms": 210}]
                        break
                    position = end + 1
        return beats

    tracks = [track(scene, opening=index == 0) for index, scene in enumerate(scenes)]
    tracks.extend([[]] * (1 + include_outro))
    by_id = {scene["scene_id"]: scene for scene in scenes}
    tracks.extend(track(by_id[beat["scene_id"]], beat["narration"], opening=index == 0)
                  for index, beat in enumerate(validated_short_story(script)))
    return tracks


def performance_path(path):
    return Path(path).with_suffix(".performance.json")


def performance_rows(units, chunks, offsets, provider):
    return [
        {**unit, "provider": provider, "start_seconds": (offset + leading) / PCM_RATE,
         "end_seconds": (offset + len(data) // 2 - trailing) / PCM_RATE}
        for unit, ((data, leading, trailing, *_), _), offset in zip(units, chunks, offsets, strict=True)
    ]


def read_performance(path, pace=1):
    try:
        rows = json.loads(performance_path(path).read_text(encoding="utf-8"))
        return [{**row, "start_seconds": row["start_seconds"] / pace, "end_seconds": row["end_seconds"] / pace}
                for row in rows]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def measured_performance(path, narration, pace):
    rows = read_performance(path, pace)
    if not rows or any(not isinstance(row.get("text"), str) or not isinstance(row.get("speaker"), str)
                       for row in rows):
        return []
    if " ".join(row["text"] for row in rows) != cinematic.text(narration):
        return []
    if any(not 0 <= row["start_seconds"] < row["end_seconds"] < math.inf
           or not row.get("beat_id") for row in rows):
        return []
    return rows


def performance_report(scene, beats, performance, playback_time, *, cut=(), voice=None):
    actual = []
    for row in performance:
        start, end = row["start_seconds"], row["end_seconds"]
        edges = [start, *(edge for edge in cut if start < edge < end), end]
        actual.extend({**row, "start_seconds": playback_time(left),
                       "end_seconds": playback_time(right, ending=True), "timing": "measured_turn"}
                      for left, right in zip(edges, edges[1:]))
    teaching = {beat["beat_id"] for beat in beats if beat["purpose"] == "teaching"}
    hook = scene.get("micro_hook")
    return {
        "scene_id": scene["scene_id"], "micro_hook": hook if isinstance(hook, dict) else None,
        "timing_status": "measured_turns" if actual else "narration_alignment_only",
        "planned_turns": [{"beat_id": beat["beat_id"], "speaker": beat["speaker"], "purpose": beat["purpose"]}
                          for beat in beats],
        "voice": voice, "measured_turns": actual,
        "voice_fallbacks": [
            {"beat_id": row["beat_id"], "intended_speaker": row["intended_speaker"],
             "start_seconds": row["start_seconds"],
             "reason": row.get("fallback_reason", "Character turn used the narrator voice")}
            for row in actual if row.get("fallback_reason") or row.get("intended_speaker", row["speaker"]) != row["speaker"]
        ],
        "measured_teaching_seconds": round(sum(row["end_seconds"] - row["start_seconds"] for row in actual
                                          if row["beat_id"] in teaching), 6) if actual else None,
    }


def cinematic_render_summary(performance, shots):
    measured = [turn for scene in performance for turn in scene["measured_turns"]]
    seconds = sum(row["end_seconds"] - row["start_seconds"] for row in measured)
    teaching = sum(scene["measured_teaching_seconds"] or 0 for scene in performance)
    return {
        "measured_scenes": sum(bool(scene["measured_turns"]) for scene in performance),
        "total_scenes": len(performance), "teaching_share_of_measured_speech": round(teaching / seconds, 4) if seconds else None,
        "hooks_to_review": [scene["scene_id"] for scene in performance
                           if (scene["micro_hook"] or {}).get("status") == "needs_editorial_review"
                           or not scene["micro_hook"]],
        "long_artwork_holds": [
            {"scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
             "seconds": round(shot["end_seconds"] - shot["start_seconds"], 2)}
            for shot in shots if shot["visual_type"] == "artwork" and shot["end_seconds"] - shot["start_seconds"] > 15
        ],
    }


def edge_cast_settings(voice_cfg, actor):
    preset = character_voice("edge", actor)
    if preset:
        return edge_settings(preset)
    return {key: voice_cfg.get(key, default) for key, default in EDGE_NARRATOR.items()}


def indic_narrator(voice_cfg):
    description = voice_cfg.get("indic_description") or NARRATOR
    speakers = [voice["voice_ref"] for voice in CATALOG["indic"]["voices"]] + ["Bikram"]
    voice_ref = next((name for name in speakers if re.match(rf"\s*{re.escape(name)}\b", description, re.I)), None)
    return {"voice_ref": voice_ref, "description": description}


def indic_cast_settings(cast, voice_cfg, *, narrator_only=False):
    narrator = indic_narrator(voice_cfg)
    resolved = {"narrator": narrator}
    for speaker, actor in cast.items():
        if speaker == "narrator":
            continue
        preset = None if narrator_only else character_voice("indic", actor, avoid_voice_ref=narrator["voice_ref"])
        resolved[speaker] = {"voice_ref": preset["voice_ref"], "description": preset["description"]} if (
            preset and preset["voice_ref"] != narrator["voice_ref"]
        ) else narrator
    return resolved


def indic_track_cast(resolved, beats):
    """Only rekey tracks that actually use a different speaker description."""
    narrator = resolved["narrator"]
    return {speaker: resolved[speaker] for speaker in sorted({beat["speaker"] for beat in beats})
            if speaker in resolved and resolved[speaker] != narrator}


def episode_voice_config(episode, voice_cfg):
    if not cinematic.enabled(episode["script"]):
        return voice_cfg
    receipt = episode.get("youtube_upload") or {}
    saved = receipt.get("narration", {}).get("long", {}) if receipt.get("youtube_video_id") else {}
    voice_cfg = {**voice_cfg, **saved.get("narrator_settings", {})}
    cast = cinematic.safe_cast(episode["script"].get("cast"))
    edge_cast = saved.get("edge_cast")
    if edge_cast:
        voice_cfg.update(edge_cast["narrator"])
    else:
        edge_cast = {speaker: edge_cast_settings(voice_cfg, actor) for speaker, actor in cast.items()}
    legacy_indic = bool(receipt.get("youtube_video_id") and receipt.get("voice_provider") == "indic")
    indic_cast = saved.get("indic_cast")
    if indic_cast:
        voice_cfg["indic_description"] = indic_cast["narrator"]["description"]
    else:
        indic_cast = indic_cast_settings(cast, voice_cfg, narrator_only=legacy_indic)
    return {**voice_cfg, "episode_edge_cast": edge_cast, "episode_indic_cast": indic_cast}


def edge_cast_voice(voice_cfg, actor, tone, *, saved=None):
    settings = saved or edge_cast_settings(voice_cfg, actor)
    voice, rate, pitch = (settings[key] for key in ("voice_id", "rate", "pitch"))
    rate, pitch = edge_delivery_voice_settings(rate, pitch, tone)
    return {**speech_voice_config(voice_cfg), "voice_id": voice, "rate": rate, "pitch": pitch}


def edge_delivery_voice_settings(rate, pitch, tone):
    speed, frequency = EDGE_DELIVERY_ADJUSTMENTS.get(tone, (0, 0))
    return f"{int(rate[:-1]) + speed:+d}%", f"{int(pitch[:-2]) + frequency:+d}Hz"


async def synthesize_performance(beats, cast, voice_cfg, work_dir, audio_path, provider, *, cache=None):
    units, chunks = [], []
    indic_cast = (voice_cfg.get("episode_indic_cast") or indic_cast_settings(cast, voice_cfg)) if provider == "indic" else {}
    for unit in cinematic.units(beats):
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
            [cinematic.VERSION, REVIEW_VOICE_CACHE_VERSION, provider, cfg, unit["text"], tone, VOICE_MASTER,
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
            await synthesize_text(unit["text"], str(temp), cfg, provider, tone, chapter_style=DELIVERY[tone].hint)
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
            audio, = await synthesize_batch([track], voice_cfg, folder, provider, cache=cache, cache_slots=[slot])
        paths.append(audio)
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
        raise ValueError(f"Narration length {speech_seconds:.1f}s is outside the usable range for a 13-15 minute episode")
    return pace


def local_indic_episode(narrations, voice_cfg, work_dir, slots, cache, script=None, *, include_outro=True):
    enabled = script and cinematic.enabled(script)
    beats = performance_tracks(script, include_outro) if enabled else [[] for _ in narrations]
    cast = cinematic.safe_cast(script.get("cast")) if enabled else {}
    resolved = voice_cfg.get("episode_indic_cast") or indic_cast_settings(cast, voice_cfg)
    names = [narration_cache_filename("indic", voice_cfg, (
        *track, INDIC_MODEL, HF_AUDIO_CACHE_VERSION, *([cinematic.VERSION, directions] if directions else []),
        *([selection] if (selection := indic_track_cast(resolved, directions)) else []),
    ), slot) for track, slot, directions in zip(narrations, slots, beats, strict=True)]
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
        request_path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        timeout = int(os.environ.get("FOLIOCASE_INDIC_TIMEOUT_SECONDS", "1200"))
        subprocess.run([sys.executable, __file__, "--indic-worker", request_path], timeout=timeout, check=True)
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
    if "performances" not in payload:
        await synthesize_batch(payload["texts"], payload["voice"], work_dir, "indic")
        return
    cast = cinematic.safe_cast(payload.get("cast"))
    for index, (track, beats) in enumerate(zip(payload["texts"], payload["performances"], strict=True), 1):
        target = Path(work_dir, f"voice_{index:03d}.wav")
        if beats:
            await synthesize_performance(beats, cast, payload["voice"], work_dir, target, "indic")
        else:
            narration, tone, chapter, lines = track
            await synthesize_text(narration, str(target), payload["voice"], "indic", tone,
                                  chapter_style=chapter, line_styles=lines)
        print(f"indic TTS {index}/{len(payload['texts'])}", flush=True)


def synthesize_episode(scenes, voice_cfg, work_dir, word_count, brand_clip_duration, preference,
                       *, try_local_indic=False, include_outro=True, cache=None, short_story=(), cinematic_script=None,
                       short_cta=DEFAULT_SHORT_CTA, outro=(OUTRO_NARRATION, "")):
    # Keep the same narrator for all scenes and the Short. Retry the entire episode on provider failure.
    narrations = narration_tracks(scenes, include_outro=include_outro, short_story=short_story, short_cta=short_cta,
                                  outro=ending_invitation(cinematic_script) if cinematic_script else outro)
    scene_count = len(scenes)
    slots = [voice_track_slot(index, scene_count, include_outro) for index in range(1, len(narrations) + 1)]
    missing_actions_token = os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip()
    if preference == "edge-tts":
        print("Edge TTS selected for this run.", flush=True)
    elif (preference == "hf-indic-parler" or try_local_indic) and not missing_actions_token:
        print(f"Starting local Indic Parler TTS ({INDIC_MODEL}).", flush=True)
        try:
            paths = local_indic_episode(narrations, voice_cfg, work_dir, slots, cache,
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
                                                     cache=cache, cache_slots=slots))
            narration_pace([media_duration(path) for path in paths[:scene_count]], word_count, brand_clip_duration)
            print(f"Voice provider used: {name}.", flush=True)
            return paths, provider
        except Exception as error:
            log_provider_failure(name, error)
            last_error = error
    raise RuntimeError("No TTS provider could synthesize the episode") from last_error


def ass_text(text):
    return " ".join(text.split()).replace("\\", "／").replace("{", "(").replace("}", ")")


def write_chapter_card(path, chapter, window):
    start, end = (format_ass_time(seconds) for seconds in window)
    Path(path).write_text(
        "[Script Info]\nScriptType: v4.00+\nPlayResX: 1280\nPlayResY: 720\nWrapStyle: 2\n\n"
        "[V4+ Styles]\n"
        "Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, "
        "Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, "
        "Shadow, Alignment, MarginL, MarginR, MarginV, Encoding\n"
        "Style: Chapter,DejaVu Sans,32,&H00EFF5FA,&H00EFF5FA,&H20241B19,&H00000000,"
        "-1,0,0,0,100,100,0,0,3,12,0,1,0,0,0,1\n\n"
        "[Events]\nFormat: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text\n"
        f"Dialogue: 0,{start},{end},Chapter,,0,0,0,,"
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


def render_with_narrator(inputs, graph, outputs, *, avatar_track=None, avatar_input, short=False, effects="", cwd,
                         dialogue_avatar=False):
    if avatar_track:
        x, y = ("W-w-74", "H-h-405") if short else ("W-w-22", "H-h")
        if dialogue_avatar and not short:
            y = "H-h-108"
        with_avatar = (
            f"{graph};[base][{avatar_input}:v]overlay=x={x}:y={y}:format=auto:eof_action=pass,"
            f"format=yuv420p{effects}[video]"
        )
        try:
            ffmpeg(*inputs, "-i", str(avatar_track), "-filter_complex_threads", "2",
                   "-filter_complex", with_avatar, *outputs, cwd=cwd)
            return True
        except (OSError, subprocess.SubprocessError) as error:
            print(f"[Warn] Narrator overlay could not be composited ({type(error).__name__}). Retrying video render.",
                  flush=True)
    ffmpeg(*inputs, "-filter_complex_threads", "2", "-filter_complex",
           f"{graph};[base]format=yuv420p{effects}[video]", *outputs, cwd=cwd)
    return False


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


def scene_picture_filter(frames, *, shot_type="", zoom_in=True, opening=False, input_index=0, reframe=False):
    zoom, x, y = scene_motion(
        frames, shot_type=shot_type, zoom_in=zoom_in, opening=opening,
    )
    if reframe and shot_type != "wide":
        zoom += f"+{.20 if shot_type == 'detail' else .13 if shot_type == 'close_up' else .065}"
    return (
        f"[{input_index}:v]scale=1600:900,zoompan=z='{zoom}':x='{x}':y='{y}'"
        f":d={frames}:s=1280x720:fps={FRAME_RATE},setsar=1,vignette=PI/5"
    )


def fixed_card_filter(frames, width, height, frame_rate):
    return f"zoompan=z=1:x=0:y=0:d={frames}:s={width}x{height}:fps={frame_rate},setsar=1"


def opening_voice_lift(seconds):
    """Lift only the opening speech, easing back to the normal mix over its final second."""
    if seconds < .05:
        return ""
    fade = min(1.2, seconds / 2)
    return (f",volume='if(isnan(t),1,1+0.58*clip(({seconds:.3f}-t)/{fade:.3f},0,1))':eval=frame"
            ",alimiter=limit=0.90:level=false:latency=true")


def render_scene_clip(img_path, audio_path, clip_path, duration, zoom_in=True, chapter=None, pace=1.0, opening=False,
                      *, chapter_fade_in=False, chapter_fade_out=False, avatar_track=None, shot_type="",
                      trial=False, pictures=(), labels=(), chapter_window=None, dialogue_avatar=False, hook_seconds=0, watermark=None):
    frames = round(duration * FRAME_RATE)
    extra_inputs = []
    if len(pictures) > 1:
        parts = []
        base_asset = next((asset for shot, asset, _ in pictures if not shot.card), pictures[0][1])
        first_extra = 2 + chapter_fade_out
        for index, (shot, asset, framing) in enumerate(pictures):
            input_index = first_extra + index - 1 if index else 0
            if index:
                extra_inputs.extend(("-i", str(asset.resolve())))
            if shot.card:
                frame_filter = f"[{input_index}:v]" + fixed_card_filter(shot.frames, 1280, 720, FRAME_RATE)
            else:
                frame_filter = scene_picture_filter(
                    shot.frames, shot_type=framing, zoom_in=bool(zoom_in) if not index else not zoom_in,
                    opening=opening and not index, input_index=input_index, reframe=index > 0 and asset == base_asset,
                )
            parts.append(frame_filter + f",format=yuv420p,setpts=PTS-STARTPTS[p{index}]")
        chain = "".join(f"[p{index}]" for index in range(len(parts)))
        picture = ";".join(parts) + f";{chain}concat=n={len(parts)}:v=1:a=0"
    elif pictures and pictures[0][0].card:
        picture = "[0:v]" + fixed_card_filter(frames, 1280, 720, FRAME_RATE)
    else:
        picture = ("[0:v]scale=1280:720,setsar=1" if trial else
                   scene_picture_filter(frames, shot_type=shot_type, zoom_in=zoom_in, opening=opening))
    work_dir = os.path.dirname(os.path.abspath(clip_path))
    if chapter:
        write_chapter_card(os.path.join(work_dir, "chapter.ass"), chapter, chapter_window or (0, min(3.5, duration)))
        picture += ",ass=chapter.ass"
    if opening and watermark:
        left, right = watermark
        write_context_ass(Path(work_dir, "opening_brand.ass"), [{
            "kind": "watermark", "corner": "watermark", "language": "en", "text": "FolioCase",
            "start_seconds": left, "end_seconds": right,
        }])
        picture += ",ass=opening_brand.ass"
    if labels:
        write_context_ass(Path(work_dir, "scene_context.ass"), labels)
        picture += ",ass=scene_context.ass"
    audio = f"[1:a]atempo={pace:.6f},aresample={PCM_RATE},aformat=channel_layouts=stereo"
    audio += opening_voice_lift(hook_seconds) + ",apad"
    effects = ""
    if chapter_fade_in:
        effects += f",fade=t=in:n={CHAPTER_FADE_FRAMES}"
    if chapter_fade_out:
        start_frame = frames - CHAPTER_FADE_FRAMES - 1
        effects += f",fade=t=out:s={start_frame}:n={CHAPTER_FADE_FRAMES}"
    if avatar_track or trial:
        graph = f"{picture}[base];{audio}[voice]"
    else:
        graph = (
            f"{picture}[picture];{audio},asplit[voice][scope];"
            f"{voice_waveform(256, 42, FRAME_RATE)};"
            "[picture][wave]overlay=x=W-w-24:y=H-h-18:format=auto[base]"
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
    single_card = bool(pictures and pictures[0][0].card)
    still = ("-loop", "1", "-framerate", str(FRAME_RATE)) if trial and not extra_inputs and not single_card else ()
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
    subtitle = "अगली कहानी के लिए सब्सक्राइब करें।" if outro else HINDI_TAGLINE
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
        "-t", str(duration), "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast",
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
        "-af", "apad", "-shortest", "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast",
        "-crf", "22", "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", out_path,
    )


def ambient_source(category, episode_id, mood="steady"):
    category = category.casefold()
    if any(word in category for word in ("fiction", "novel", "literature", "thriller", "mystery", "crime")):
        root, progression, minor, pad_gain = 55.0, (0, -4, -2, -5), True, .025
        bar = 7.2
    elif any(word in category for word in ("business", "finance", "entrepreneur", "invest", "econom", "wealth", "money")):
        root, progression, minor, pad_gain = 65.41, (0, 5, -3, -5), False, .018
        bar = 6.6
    else:
        root, progression, minor, pad_gain = 58.27, (0, -5, -3, -7), False, .016
        bar = 8.4
    if mood in {"tension", "investigative"}:
        progression, minor, bar = (0, -1, -4, -2), True, 5.8
    elif mood == "reflective":
        progression, bar, pad_gain = (0, 5, -2, -5), 10.0, .014
    elif mood == "momentum":
        progression, bar = (0, 5, 3, -2), 5.1
    rng = random.Random(f"FolioCase:{episode_id}")
    tuning = root * 2 ** (rng.randint(-2, 2) / 12)
    roots = [tuning * 2 ** (interval / 12) for interval in progression]
    step = bar / 3
    # Voice the four bass notes with a sparse root, fifth and third piano motif.
    chord = f"mod(floor(t/{bar}),4)"
    chord_freq = "+".join(f"{freq:.5f}*eq({chord},{idx})" for idx, freq in enumerate(roots))
    third = 2 ** ((3 if minor else 4) / 12)
    channels = []
    for side in (-1, 1):
        # Subtle stereo motion in the pad and a soft strike with fast-decaying piano overtones.
        channels.append(
            f"st(0,mod(t,{bar}));st(1,{chord_freq});"
            f"st(2,max(0,mod(ld(0),{step})-0.32));"
            f"st(3,ld(1)*4*if(lt(ld(0),{step}),1,if(lt(ld(0),{2 * step}),1.4983,{third:.5f})));"
            "st(4,2*PI*ld(3)*ld(2));"
            f"{.047 + side * .003:.3f}*min(1,ld(2)/0.025)*exp(-2.2*ld(2))"
            f"*min(1,({step}-mod(ld(0),{step}))/0.09)"
            "*(sin(ld(4))+0.28*exp(-2*ld(2))*sin(2.001*ld(4))+0.11*exp(-5*ld(2))*sin(3.015*ld(4)))"
            f"+{pad_gain}*sin(PI*ld(0)/{bar})^2*(0.8+0.2*sin(2*PI*0.09*t+{side * .6}))"
            f"*(sin(2*PI*ld(1)*ld(0))+0.42*sin(2*PI*ld(1)*{1.4983 + side * .003:.4f}*ld(0)))"
        )
    return f"aevalsrc='{'|'.join(channels)}':s={PCM_RATE}:c=stereo"


@dataclass(frozen=True)
class BackgroundMusic:
    path: str
    file_id: str
    volume: float
    credit: str = ""
    source: str = "library"
    filename: str = ""
    catalog: CatalogTrack | None = None


def music_metadata(track):
    if not track:
        return {"source": "synth"}
    return {"source": track.source, "filename": track.filename, "file_id": track.file_id,
            "volume": track.volume, "credit": track.credit}


def music_input(episode, bgm):
    if bgm and bgm.source == "cinematic_synth":
        return "-f", "lavfi", "-i", bgm.path
    if bgm:
        return "-stream_loop", "-1", "-i", bgm.path
    return "-f", "lavfi", "-i", ambient_source(category_key(episode["category"]), episode["episode_id"])


def ducked_mix(voice_input, music_label, duration, bgm, effects=(), quiet_windows=()):
    volume = bgm.volume if bgm else .82
    return (f"{music_filter(music_label, volume)}[music];"
            + ducked_music(voice_input, "[music]", duration, effects, quiet_windows))


def music_filter(label, volume):
    return (
        f"{label}aresample={PCM_RATE},aformat=channel_layouts=stereo,"
        "highpass=f=45,lowpass=f=9000,equalizer=f=2500:t=q:w=1.5:g=-3.5,"
        "acompressor=threshold=0.16:ratio=2:attack=20:release=280:makeup=1,"
        f"volume={volume}"
    )


def ducked_music(voice_input, music_label, duration, effects=(), quiet_windows=()):
    # Reduce the bed around effects and quiet reveals without changing the narration gain.
    extra_duck = ""
    reductions = [(start, length, .30) for _, start, length in effects] + list(quiet_windows)
    if reductions:
        envelopes = [
            f"{depth:.2f}*min(1,min(max(0,(t-({start - .22:.3f}))/.22),"
            f"max(0,({start + length + .35:.3f}-t)/.35)))"
            for start, length, depth in reductions
        ]
        extra_duck = f",volume='if(isnan(t),1,1-min(.70,{'+'.join(envelopes)}))':eval=frame"
    voice_branches = "[voice][key]"
    audio_inputs = "[voice][ducked]"
    sfx_bus = ""
    if effects:
        voice_branches += "[effect_key]"
        stems = "".join(f"[sfx{idx}]" for idx in range(len(effects)))
        sfx_bus = (
            f"{stems}amix=inputs={len(effects)}:duration=longest:normalize=0[effect_bus];"
            "[effect_bus][effect_key]sidechaincompress=threshold=0.055:ratio=3:"
            "attack=9:release=200:detection=rms[effects_under_voice];"
        )
        audio_inputs += "[effects_under_voice]"
    return (
        f"{voice_input}asplit={3 if effects else 2}{voice_branches};"
        f"{music_label}afade=t=in:d=1.25,afade=t=out:st={max(0, duration-2):.3f}:d=2[bed];"
        f"[bed][key]sidechaincompress=threshold=0.035:ratio=8:attack=20:release=650:detection=rms{extra_duck}[ducked];"
        f"{sfx_bus}{audio_inputs}amix=inputs={3 if effects else 2}:duration=first:normalize=0,"
        "alimiter=limit=0.95:level=false:latency=true[mix]"
    )


def music_sections(duration, chapter_starts):
    start = 0.0
    for end in chapter_starts:
        if end - start < 60 or duration - end < 30:
            continue
        yield end - start
        start = end
    yield duration - start


def music_playlist(duration, tracks, chapter_starts, chapter_music, *, category=""):
    if len(tracks) < 2:
        return [(duration, tracks[0] if tracks else None)]
    if not chapter_music or len(set(profile for _, profile in chapter_music)) == 1:
        return [(length, tracks[index % len(tracks)])
                for index, length in enumerate(music_sections(duration, chapter_starts))]
    current = tracks[0]
    start = 0.0
    playlist = []
    for boundary, profile in chapter_music:
        if boundary - start < 60 or duration - boundary < 30:
            continue
        target = min(
            (track for track in tracks if track.catalog),
            key=lambda track: (music_rank(track.catalog, profile, category), track != current),
            default=current,
        )
        if target == current:
            continue
        playlist.append((boundary - start, current))
        start, current = boundary, target
    return [*playlist, (duration - start, current)]


def cinematic_music_sections(sections, episode, tracks, cues, quiet_windows, *, limit=4):
    """Switch or lower the bed on measured beats, preserving catalog credits."""
    cue_count = 0
    profiles = {"tension": ("tension", 4), "investigative": ("investigative", 3),
                "reflective": ("reflective", 2), "momentum": ("momentum", 3)}
    category = episode.get("category", "")
    output, start = [], 0.0
    for length, current in sections:
        boundary, cursor = start + length, start
        candidates = [cue for cue in cues if cue["status"] == "planned" and start <= cue["start_seconds"] < boundary]
        for index, cue in enumerate(candidates):
            at, mood = cue["start_seconds"], cue["mood"]
            next_at = candidates[index + 1]["start_seconds"] if index + 1 < len(candidates) else boundary
            end = min(boundary, cue["end_seconds"], next_at, at + 12)
            if cue_count >= limit or end - at < 1.5 or at < cursor:
                cue.update(status="skipped", reason="music cue is crowded or beyond the episode budget")
                continue
            if mood == "quiet" or end - at < 4:
                quiet_windows.append((at, end - at, .48 if mood == "quiet" else .24))
                cue.update(status="bed_dip", end_seconds=round(end, 6))
                cue_count += 1
                continue
            if .01 < at - cursor < 1.1 or .01 < boundary - end < 1.1:
                cue.update(status="skipped", reason="music cue overlaps a section crossfade")
                continue
            profile = MusicProfile(*profiles[mood])
            pool = [track for track in tracks if track.catalog and profile.mood in track.catalog.moods]
            target = min(pool, key=lambda track: music_rank(track.catalog, profile, category), default=None)
            if not target:
                target = BackgroundMusic(ambient_source(category, episode["episode_id"], mood), "", .72,
                                         source="cinematic_synth", filename=mood)
            if target == current:
                cue.update(status="current_bed_matches", end_seconds=round(end, 6), asset=music_metadata(target))
                continue
            if at > cursor:
                output.append((at - cursor, current))
            output.append((end - at, target))
            cue.update(status="crossfade", end_seconds=round(end, 6), asset=music_metadata(target))
            cue_count += 1
            cursor = end
        if boundary > cursor:
            output.append((boundary - cursor, current))
        start = boundary
    return output


def select_cinematic_effects(rows, cache, *, limit=12, occupied=()):
    effects, used = [], []
    groups = {**dict.fromkeys(AMBIENCE, "ambience"), **dict.fromkeys(cinematic.ACCENTS, "impact")}
    ranks = {"reveal": 0, "action": 1, "ambience": 2}
    for row in sorted((row for row in rows if row["status"] == "planned"),
                      key=lambda row: (ranks[row["priority"]], row["start_seconds"])):
        start = row["start_seconds"]
        end = start + row["duration_seconds"]
        group = groups.get(row["kind"], "foley")
        reason = None
        if len(effects) >= limit:
            reason = "episode effect budget reached"
        elif any(start < b and end > a for a, b in occupied):
            reason = "brand or chapter-transition audio occupies this beat"
        elif sum(start < b and end > a for a, b, _ in used) >= 3 or any(
            kind == group and start < b + .35 and end > a - .35 for a, b, kind in used
        ):
            reason = "another effect already occupies this layer"
        loaded = cache.get(row["kind"]) if cache and reason is None else None
        if not loaded:
            row.update(status="skipped", reason=reason or "sound asset unavailable")
            continue
        path, available = loaded
        length = min(available, row["duration_seconds"])
        effects.append((path, start, length))
        used.append((start, start + length, group))
        row.update(status="used", asset=Path(path).name, duration_seconds=round(length, 6),
                   end_seconds=round(start + length, 6), provenance=getattr(cache, "provenance", {}).get(row["kind"], {}))
    return effects


def sound_effect_inputs(effects, first_input):
    inputs, filters = [], []
    for idx, (path, start, length) in enumerate(effects):
        inputs.extend(("-i", path))
        fade = min(.45, length / 3)
        filters.append(
            f"[{first_input + idx}:a]aresample={PCM_RATE},aformat=channel_layouts=stereo,"
            "highpass=f=55,lowpass=f=5500,volume=0.60,"
            f"atrim=duration={length:.3f},afade=t=in:d=0.025,"
            f"afade=t=out:st={length - fade:.3f}:d={fade:.3f},adelay={round(start * 1000)}:all=1[sfx{idx}]"
        )
    return inputs, filters


def music_mix_graph(voice, first, sections, episode, duration, effects, quiet_windows, *, crossfade=1.5):
    if len(sections) == 1:
        _, bgm = sections[0]
        inputs = music_input(episode, bgm)
        graph = ducked_mix(voice, f"[{first}:a]", duration, bgm, effects, quiet_windows)
        credits = bgm.credit if bgm else ""
    else:
        inputs = []
        filters = []
        used_credits = {}
        for idx, (length, track) in enumerate(sections):
            if track and track.credit:
                used_credits[track.credit] = None
            inputs.extend(music_input(episode, track))
            length += crossfade if idx < len(sections) - 1 else 0
            filters.append(
                f"{music_filter(f'[{idx + first}:a]', track.volume if track else .82)},"
                f"atrim=duration={length:.6f},asetpts=PTS-STARTPTS[section{idx}]"
            )
            if idx > 0:
                previous = "section0" if idx == 1 else f"blend{idx - 1}"
                filters.append(f"[{previous}][section{idx}]acrossfade=d={crossfade}[blend{idx}]")
        filters.append(f"[blend{len(sections) - 1}]apad[music]")
        filters.append(ducked_music(voice, "[music]", duration, effects, quiet_windows))
        graph = ";".join(filters)
        credits = "\n\n".join(used_credits)
    return inputs, graph, credits


def assemble_long_video(clip_paths, episode, duration, out_path, tracks=(), chapter_starts=(), effects=(),
                        *, chapter_music=None, quiet_windows=(), music_report=None, mood_cues=()):
    filelist = os.path.join(os.path.dirname(out_path), "long_concat.txt")
    Path(filelist).write_text("".join(f"file '{path}'\n" for path in clip_paths), encoding="utf-8")
    category = category_key(episode.get("category"))
    sections = music_playlist(duration, tracks, chapter_starts, chapter_music, category=category)
    quiet_windows = list(quiet_windows)
    if mood_cues:
        sections = cinematic_music_sections(sections, episode, tracks, mood_cues, quiet_windows)
    inputs, graph, credits = music_mix_graph("[0:a]", 1, sections, episode, duration, effects, quiet_windows,
                                              crossfade=.65 if mood_cues else 1.5)
    effect_inputs, effect_filters = sound_effect_inputs(effects, len(sections) + 1)
    if effects:
        graph = ";".join([*effect_filters, graph])
    video_encoding = ("-c:v", "copy")
    if episode["script"].get("story_first"):
        # Re-encode the concatenated picture so a seek always has one consistent H.264 configuration.
        video_encoding = ("-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22",
                          "-fps_mode", "passthrough")
    ffmpeg(
        "-f", "concat", "-safe", "0", "-i", filelist, *inputs, *effect_inputs,
        "-filter_complex", graph,
        "-map", "0:v", "-map", "[mix]", *video_encoding, "-c:a", "aac", "-b:a", "160k",
        "-movflags", "+faststart", out_path,
    )
    start = 0.0
    for length, track in sections:
        details = music_metadata(track)
        print(f"BGM long at {start:.1f}s: {details['source']} ({details.get('filename') or 'FFmpeg ambient synth'}).",
              flush=True)
        if music_report is not None:
            music_report.append({**details, "start_seconds": round(start, 3), "duration_seconds": round(length, 3)})
        start += length
    return credits


def render_vertical_silent_clip(img_path, clip_path, frames, zoom_in=True, *, shot_type="", card=False):
    if card:
        vf = fixed_card_filter(frames, 720, 1280, SHORT_FRAME_RATE) + ",format=yuv420p"
    else:
        zoom, x, y = scene_motion(frames, shot_type=shot_type, zoom_in=zoom_in, vertical=True)
        vf = (
            f"scale=1080:1920,zoompan=z='{zoom}':x='{x}':y='{y}':"
            f"d={frames}:s=720x1280:fps={SHORT_FRAME_RATE},setsar=1,vignette=PI/5,format=yuv420p"
        )
    ffmpeg("-i", img_path, "-vf", vf, "-frames:v", str(frames), "-an",
           "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast", "-crf", "22", clip_path)


def voice_pauses(path, duration, *, scale=1.0):
    try:
        return [(max(0.0, start * scale), min(duration, end * scale))
                for start, end in silence_ranges(path, minimum=.12) if start * scale < duration]
    except CACHE_ERRORS as error:
        print(f"[Warn] Voice pause scan unavailable ({type(error).__name__}). Using estimated phrase timing.", flush=True)
        return []


def build_short_ass_captions(segments, ass_path, book_title):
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
    badge = ass_text(f"FOLIOCASE | {book_title[:24]}")
    events = [f"Dialogue: 1,0:00:00.00,{format_ass_time(total)},BrandPill,,0,0,0,,{badge}"]
    cursor = 0.0
    for segment in segments:
        for cue in segment["captions"]:
            caption = r"\N".join(ass_text(line) for line in wrap_caption(cue.text, short=True).splitlines())
            start, end = format_ass_time(cursor + cue.start), format_ass_time(cursor + cue.end)
            events.append(f"Dialogue: 0,{start},{end},Hindi,,0,0,0,,{caption}")
        cursor += segment["duration"]
    Path(ass_path).write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def scene_artwork(scene, path, *, allow_card):
    if not allow_card:
        return path, None
    try:
        with Image.open(path) as image:
            image.load()
    except (OSError, ValueError, SyntaxError):
        from trial_pipeline import documentary_card

        reason = scene.get("art_fallback_reason") or "Scene artwork missing or unreadable"
        fallback = path.parent / f"local_scene_{scene['scene_id']:03d}.jpg"
        if not fallback.is_file():
            anchor = scene.get("visual_anchor") or next(iter(speech_sentences(scene["narration"])), "")
            fallback.write_bytes(documentary_card(scene["chapter"], anchor))
        return fallback, reason
    return path, None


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


def episode_card_sources(episode):
    sources = episode.get("documentary_sources")
    if isinstance(sources, list):
        return sources
    return source_excerpts({"title": episode.get("book_title"), "author": episode.get("author")})


def drive_card_cache(drive, folder, files, work_dir):
    def restore(name, path):
        if name in files:
            try:
                download_file(drive, files[name], str(path))
            except (HttpError, OSError, http.client.HTTPException) as error:
                print(f"[Warn] Card cache could not be restored ({type(error).__name__}).", flush=True)
                path.unlink(missing_ok=True)

    def save(name, path):
        try:
            files[name] = upsert_bytes(drive, name, path.read_bytes(), "image/png", folder)
        except (HttpError, OSError, http.client.HTTPException) as error:
            print(f"[Warn] Card stays local for this render ({type(error).__name__}).", flush=True)

    return CardCache(work_dir, restore=restore, save=save)


def build_vertical_short(episode, files_map, drive, audio_paths, cta_path, work_dir, bgm=None, *, narrator=None,
                         story_audio_paths=(), card_cache=None, sound_cache=None, voice_timing=None):
    """Render a standalone three-beat Short, or reuse the hook on older buffered episodes."""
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

    def long_art(index):
        scene = scenes[index]
        path = work_dir / scene.get("image_file", f"scene_{index + 1:03d}.jpg")
        path, reason = scene_artwork(scene, path, allow_card=script.get("story_first"))
        if reason:
            short_fallbacks[path.name] = reason
        return path, cue_value(scene, "shot_type", SHOT_FRAMING), scene.get("visual_basis")

    short_files = script.get("short_image_files") or [f"short_{index:03d}.jpg" for index in range(1, 4)]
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
    for index, segment in enumerate(segments):
        duration = segment["duration"]
        is_cta = index == len(segments) - 1
        scene_index = segment["scene_index"]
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
        frames = end_segment - start_frame
        boundaries = [min(frames, round((cursor + point) * SHORT_FRAME_RATE) - start_frame) for point in cuts]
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
            for at, alignment, intent in cinematic.shot_cues(scene, speech, beats, performance):
                frame = round(at * SHORT_FRAME_RATE)
                if alignment == "estimated_turn" or frames - frame < 1.65 * SHORT_FRAME_RATE:
                    continue
                if frame <= .65 * SHORT_FRAME_RATE:
                    authored.setdefault(0, (alignment, intent))
                elif frame >= 1.65 * SHORT_FRAME_RATE and all(
                    abs(point - frame) >= 1.65 * SHORT_FRAME_RATE for point in authored
                ):
                    authored.setdefault(frame, (alignment, intent))
                    boundaries = sorted({frame, *(point for point in boundaries if point in (0, frames)
                                                   or abs(point - frame) >= 1.65 * SHORT_FRAME_RATE)})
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
                                                       scene_id=scene["scene_id"])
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
        for shot, (left, right) in enumerate(zip(boundaries, boundaries[1:])):
            end_frame = start_frame + right
            if end_frame <= previous_frame:
                continue
            source, shot_type, basis = art[shot % len(art)]
            detail = (shot // len(art)) % 2 == 1
            alignment, intent = authored.get(left, (None, None))
            if intent:
                candidate = authored_assets.get(intent["asset_key"])
                if candidate and (work_dir / candidate).is_file():
                    source = work_dir / candidate
                shot_type, detail = intent["shot_type"], intent["shot_type"] in ("close_up", "detail")
            shot_id = len(clip_paths) + 1
            picture = str(work_dir / f"short_shot_{shot_id:03d}.jpg")
            clip = str(work_dir / f"vclip_{shot_id:03d}.mp4")
            if (left, right) == card_range:
                basis = None
                render_vertical_silent_clip(str(card_asset), clip, end_frame - previous_frame, card=True)
                data = {"visual_type": card.data["type"], "asset": card_asset.name, "anchor": card.data["anchor"],
                        "evidence": [row["evidence"] for row in card.data["rows"]]}
            else:
                vertical_art(source, picture, detail=detail)
                render_vertical_silent_clip(picture, clip, end_frame - previous_frame, zoom_in=shot_id % 2 == 1,
                                            shot_type="detail" if detail else shot_type)
                data = {"visual_type": "artwork", "asset": source.name, "visual_basis": basis}
                if source.name in short_fallbacks:
                    data.update(visual_type="local_card", fallback_reason=short_fallbacks[source.name])
                elif intent and not (candidate and (work_dir / candidate).is_file()):
                    data["fallback_reason"] = "Planned detail artwork unavailable; reframed the available image"
                if intent:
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
            disclosure = story_disclosure(scene) if script.get("story_first") else None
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

    concat = work_dir / "v_concat.txt"
    concat.write_text("".join(f"file '{clip}'\n" for clip in clip_paths), encoding="utf-8")
    ffmpeg("-f", "concat", "-safe", "0", "-i", str(concat), "-c", "copy", str(work_dir / "short_raw.mp4"))
    build_short_ass_captions(segments, work_dir / "short_captions.ass", episode["book_title"])
    effects = select_cinematic_effects(cinematic_sounds, sound_cache, limit=3)
    effects.extend(schedule_label_sounds(context_labels, work_dir, PCM_RATE, limit=2,
                                         occupied=[(start, start + length) for _, start, length in effects]))
    turns = [turn for scene in performance_story for turn in scene["measured_turns"]]
    shots, dialogue_labels = dialogue_edit(turns, script, narrator, total_dur, blocked=portrait_exclusions)
    if narrator and narrator.name and not untimed_dialogue and not any(is_character_turn(row) for row in turns):
        shots = [Shot(min(6, segments[0]["duration"]), narrator.name, "curious")]
    filters = "[0:v]ass=short_captions.ass"
    if context_labels or dialogue_labels:
        write_context_ass(work_dir / "short_context.ass", [*context_labels, *dialogue_labels], short=True)
        filters += ",ass=short_context.ass"
    quiet_windows = []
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
    rendered_duration = media_duration(final_short)
    (work_dir / SHORT_STORYBOARD_FILE).write_text(
        json.dumps({"episode_id": episode["episode_id"], "frames_per_second": SHORT_FRAME_RATE,
                    "duration_seconds": rendered_duration, "shots": storyboard, "context_labels": context_labels,
                    **({"artwork_fallbacks": vertical_issues} if vertical_issues else {}),
                    **({"short_bridge": bridge} if bridge else {}),
                    **({"performance": performance_story, "speaker_labels": dialogue_labels, "sound_effects": cinematic_sounds,
                        "avatar_composited": bool(avatar_composited),
                        "cinematic_music": mood_cues} if cinematic.enabled(script) else {})},
                   ensure_ascii=False, indent=2) + "\n", encoding="utf-8",
    )
    print(f"Vertical Short rendered: {rendered_duration:.1f}s, {len(clip_paths)} shots "
          f"({'standalone story' if standalone else 'episode hook'}).", flush=True)
    return final_short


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
    prefix = "FolioCase — "
    aliases = []
    page_token = None
    while True:
        options = {"pageToken": page_token} if page_token else {}
        page = youtube.playlists().list(part="snippet", mine=True, maxResults=50, **options).execute()
        for item in page.get("items", []):
            name = item["snippet"]["title"]
            if name.casefold() == title.casefold():
                return item["id"]
            if (title.startswith(prefix) and name.startswith(prefix)
                    and category_key(title.removeprefix(prefix)) == known_category(name.removeprefix(prefix))):
                aliases.append((name.casefold(), item["id"]))
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    if aliases:
        return min(aliases)[1]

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


def brand_clip_versions(drive, state_id):
    if not state_id:
        return {}
    return {name: [file["id"], file.get("md5Checksum") or file.get("version")]
            for name, file in list_file_metadata(drive, state_id).items() if name in {"intro.mp4", "outro.mp4"}}


def duration_fingerprint(episode, brand, clips):
    script = episode["script"]
    return review.digest([length_plan(script), narration_tracks(script["scenes"], outro=ending_invitation(script)), brand.get("voice", {}),
                          *([OPENING_STING_SECONDS] if script.get("story_first") else []),
                          review.requested_voice(), clips, INTRO_DURATION, OUTRO_DURATION, SCENE_PAD, FRAME_RATE])


def select_buffered_episode(drive, buffer_id, archive_id, books_data, history_data, *, brand=None, state_id=None):
    queue = books_data.get("queue", [])
    uploaded = history_data.get("uploaded", [])
    archived = archive_records(drive, archive_id, queue)
    published = [book for book in queue if book.get("status") == "published"]
    candidate = None
    for folder in list_episode_folders(drive, buffer_id):
        try:
            episode = read_json(drive, "episode.json", folder["id"])
        except FileNotFoundError:
            print(f"Skipping incomplete buffer {folder['name']}.")
            continue
        if episode.get("status") == "awaiting_visuals":
            print(f"Skipping {folder['name']} while its visuals are pending.")
            continue
        if episode.get("generation_mode") == "trial":
            print(f"Skipping trial draft {folder['name']} in the production buffer.", flush=True)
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
        if candidate:
            continue
        if duplicate:
            print(f"Skipping previously published buffer {folder['name']}.")
            continue
        if (episode.get("editorial_review") or {}).get("claim_hold") or not current_claim_trace(episode):
            print(f"Skipping {folder['name']} while its claim review needs attention. "
                  "Use M1 review_episode to review the saved draft.", flush=True)
            continue
        held = episode.get("duration_review") or {}
        if held.get("status") == "needs_review" and held.get("input_sha256") == duration_fingerprint(
            episode, brand or {}, brand_clip_versions(drive, state_id),
        ):
            print(f"Skipping {folder['name']} while its measured runtime needs review: {held['reason']}", flush=True)
            continue
        candidate = (folder["id"], episode)
    return candidate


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
    target = select_buffered_episode(drive, buffer_id, archive_id, books, history, brand=brand, state_id=state_id)
    if target:
        folder, episode = target
        if (not (episode.get("youtube_upload") or {}).get("youtube_video_id")
                and not scheduled_slot_due(brand, history, datetime.now(timezone.utc))):
            print("The next Long slot is outside the current scheduled run window.", flush=True)
            return None
        cost.bind(episode.get("episode_id"), drive, folder)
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
            cost.bind(episode_id, drive, folder_id)
            brand = read_json(drive, "brand.json", state_id)
            return brand, (folder_id, episode)
    raise FileNotFoundError(f"{episode_id} was not found in FolioCase buffer or archive.")


def hf_audio_tracks(script, voice_cfg, *, include_outro=True):
    description = voice_cfg.get("indic_description") or NARRATOR
    scenes = script["scenes"]
    story = validated_short_story(script)
    narrations = narration_tracks(scenes, include_outro=include_outro, short_story=story,
                                 short_cta=short_call_to_action(validated_short_bridge(script, story), script),
                              outro=ending_invitation(script))
    beats = performance_tracks(script, include_outro)
    resolved = voice_cfg.get("episode_indic_cast") or indic_cast_settings(cinematic.safe_cast(script.get("cast")), voice_cfg)
    tracks = {}
    for index, (narration, cue, chapter_style, line_styles) in enumerate(narrations, start=1):
        inputs = [HF_AUDIO_CACHE_VERSION, INDIC_MODEL, PCM_RATE, VOICE_MASTER, description, narration, cue]
        if chapter_style:
            inputs.append(chapter_style)
        if line_styles:
            inputs.append(line_styles)
        if beats[index - 1]:
            inputs.extend([cinematic.VERSION, beats[index - 1]])
            if selection := indic_track_cast(resolved, beats[index - 1]):
                inputs.append(selection)
        digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()[:20]
        slot = voice_track_slot(index, len(scenes), include_outro)
        tracks[f"hf_voice_{slot:03d}_{digest}.flac"] = (
            narration, cue, chapter_style, line_styles, *([beats[index - 1]] if beats[index - 1] else []),
        )
    return tracks


def elevenlabs_category_profile(category):
    category = " ".join((category or "").casefold().split())
    if category in ELEVENLABS_VOICES_BY_CATEGORY:
        return category
    words = set(re.findall(r"[a-z]+", category))
    return next((profile for profile, keywords in ELEVENLABS_CATEGORY_KEYWORDS.items() if keywords & words), "")


def select_elevenlabs_voice(episode):
    receipt = episode.get("youtube_upload", {})
    if receipt.get("voice_provider") == "elevenlabs" and receipt.get("elevenlabs_voice_id"):
        voice_id = receipt["elevenlabs_voice_id"]
    else:
        configured = json.loads(os.environ.get("ELEVENLABS_VOICE_IDS", "").strip() or "{}")
        if not isinstance(configured, dict):
            raise ValueError("ELEVENLABS_VOICE_IDS must be a JSON object.")
        voices = {" ".join(key.casefold().split()): value for key, value in configured.items()}
        book_id = (episode.get("book_id") or "").strip().casefold()
        category = " ".join((episode.get("category") or "").casefold().split())
        profile = elevenlabs_category_profile(category)
        preset = registered_voice("elevenlabs", ELEVENLABS_VOICES_BY_CATEGORY.get(profile))
        voice_id = (
            voices.get(book_id)
            or voices.get(category)
            or voices.get(profile)
            or (preset or {}).get("voice_ref")
            or os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
            or default_narrator("elevenlabs")["voice_ref"]
        )
    if not isinstance(voice_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", voice_id.strip()):
        raise ValueError("Add a saved ElevenLabs voice ID to the M2 voice mapping or set ELEVENLABS_VOICE_ID.")
    return voice_id.strip()


def elevenlabs_audio_tracks(episode, voice_id, *, model=ELEVEN_FLASH, commercial=False, include_outro=True):
    script = episode["script"]
    category = elevenlabs_category_profile(episode.get("category"))
    stability, speed = ELEVENLABS_CATEGORY_DELIVERY.get(category, (0.52, 0.98))
    scenes = script["scenes"]
    short_beats = validated_short_story(script)
    narrations = narration_tracks(scenes, include_outro=include_outro, adaptive=model != ELEVEN_FLASH,
                                 short_cta=short_call_to_action(validated_short_bridge(script, short_beats), script),
                                 outro=ending_invitation(script))
    narrations.extend((beat["narration"], "curious" if index == 0 else "", "", [])
                      for index, beat in enumerate(short_beats))
    short_count = len(short_beats)
    by_id = {scene.get("scene_id"): scene for scene in scenes}
    beat_tracks = performance_tracks(script, include_outro)
    cast_voices = cinematic_cast_voices(episode, voice_id) if cinematic.enabled(script) else {}
    tracks = {}
    for index, (narration, delivery, _, _) in enumerate(narrations, start=1):
        long_opening = index == 1
        short_opening = bool(short_count and index == len(narrations) - short_count + 1)
        opening = long_opening or short_opening
        if beat_tracks[index - 1]:
            performance = []
            for unit in cinematic.units(beat_tracks[index - 1]):
                speaker, tone = unit["speaker"], unit["tone"]
                selected = cast_voices.get(speaker, voice_id)
                if model == ELEVEN_FLASH:
                    setting = DELIVERY[tone]
                    payload = {"text": unit["text"], "voice_settings": {
                        "stability": setting.stability, "speed": setting.speed, "similarity_boost": .75,
                    }}
                elif model == ELEVEN_V3:
                    tag = DELIVERY[tone].tag
                    payload = {"text": f"{tag} {unit['text']}" if tag else unit["text"],
                               "voice_settings": {"stability": DELIVERY[tone].stability, "similarity_boost": .75}}
                else:
                    payload = {"text": unit["text"], "voice_settings": multilingual_settings(tone, tone)}
                performance.append(({**payload, "_voice_id": selected, "_performance": {
                    **unit, "voice_id": selected, "intended_speaker": speaker,
                    "speaker": "narrator" if selected == voice_id else speaker,
                }}, unit["pause_ms"]))
            inputs = [model, PCM_RATE, ELEVENLABS_VOICE_MASTER, REVIEW_VOICE_CACHE_VERSION, cinematic.VERSION, performance]
        elif model == ELEVEN_FLASH and not opening:
            if not delivery and "?" in narration:
                delivery = "curious"
            change_stability, change_speed = ELEVENLABS_SCENE_DELIVERY.get(delivery, (0.0, 0.0))
            settings = {
                "stability": round(stability + change_stability, 2),
                "speed": round(speed + change_speed, 2),
                "similarity_boost": 0.75,
            }
            performance = [({"text": narration, "voice_settings": settings}, 0)]
            # Keep previously paid Flash tracks addressable by their original fingerprints.
            inputs = [model, voice_id, PCM_RATE, ELEVENLABS_FLASH_MASTER, narration, settings]
        else:
            excerpt = index > len(narrations) - short_count
            before = after = ""
            if index <= len(scenes):
                scene = scenes[index - 1]
                chapter = scene.get("chapter")
                if index > 1 and scenes[index - 2].get("chapter") == chapter:
                    before = scenes[index - 2]["narration"]
                if index < len(scenes) and scenes[index].get("chapter") == chapter:
                    after = scenes[index]["narration"]
            elif excerpt:
                beat = short_beats[index - (len(narrations) - short_count) - 1]
                scene = by_id.get(beat["scene_id"], {"chapter_delivery": "curious"})
            else:
                scene = {"chapter_delivery": "tender"}
            performance = elevenlabs_performance(narration, scene, model, excerpt=excerpt, before=before, after=after,
                                                 opening=opening)
            master = ELEVENLABS_FLASH_MASTER if model == ELEVEN_FLASH else ELEVENLABS_VOICE_MASTER
            inputs = [model, voice_id, PCM_RATE, master, performance]
        if commercial:
            # Audio generated on a Free subscription is for noncommercial uploads.
            inputs.append("commercial")
        digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()[:20]
        slot = voice_track_slot(index, len(scenes), include_outro)
        tracks[f"eleven_voice_{slot:03d}_{digest}.flac"] = [
            ({**payload, "model_id": model}, pause) for payload, pause in performance
        ]
    return tracks


def cinematic_cast_voices(episode, narrator_id):
    receipt = episode.get("youtube_upload") or {}
    if receipt.get("youtube_video_id") and isinstance(receipt.get("cinematic_cast_voices"), dict):
        configured = receipt["cinematic_cast_voices"]
    elif receipt.get("youtube_video_id"):
        configured = {}
    else:
        try:
            configured = json.loads(os.environ.get("ELEVENLABS_CAST_VOICE_IDS") or "{}")
        except ValueError:
            print("[Warn] ELEVENLABS_CAST_VOICE_IDS is invalid JSON. Using the configured narrator.", flush=True)
            configured = {}
    configured = configured if isinstance(configured, dict) else {}
    cast = cinematic.safe_cast(episode["script"].get("cast"))
    voices = {"narrator": narrator_id}
    for speaker, actor in cast.items():
        if speaker == "narrator":
            continue
        preset = character_voice("elevenlabs", actor) if not receipt.get("youtube_video_id") else None
        value = configured.get(speaker, configured.get(actor["voice_role"], (preset or {}).get("voice_ref")))
        voices[speaker] = value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]{20}", value) else narrator_id
    return voices


def hf_voice_batches(tracks):
    batches = [[] for _ in range(HF_VOICE_SHARDS)]
    load = [0] * HF_VOICE_SHARDS
    for filename in sorted(tracks, key=lambda name: len(tracks[name][0]), reverse=True):
        shard = min(range(HF_VOICE_SHARDS), key=load.__getitem__)
        batches[shard].append(filename)
        load[shard] += len(tracks[filename][0])
    return batches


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


def elevenlabs_model_config(episode, commercial):
    receipt = episode.get("youtube_upload") or {}
    if receipt.get("youtube_video_id") and receipt.get("voice_provider") == "elevenlabs":
        return receipt.get("elevenlabs_model") or ELEVEN_FLASH
    model = os.environ.get("FOLIOCASE_ELEVENLABS_MODEL", "").strip()
    if not model or model == "auto":
        return ELEVEN_MULTILINGUAL if commercial else ELEVEN_FLASH
    if model not in ELEVEN_MODELS:
        raise ValueError("Set FOLIOCASE_ELEVENLABS_MODEL to auto, eleven_multilingual_v2, eleven_v3 or eleven_flash_v2_5.")
    return model


def elevenlabs_model_rates(api_key, preferred, *, can_switch):
    with elevenlabs_request(api_key, "models") as response:
        rows = json.load(response)
    if not isinstance(rows, list):
        raise ValueError("ElevenLabs did not return a model list.")
    models = {row.get("model_id"): row for row in rows
              if isinstance(row, dict) and isinstance(row.get("model_id"), str) and row.get("can_do_text_to_speech")}
    choices = (preferred, ELEVEN_MULTILINGUAL) if preferred == ELEVEN_V3 and can_switch else (preferred,)
    for model in choices:
        row = models.get(model)
        if not row:
            continue
        rates = row.get("model_rates")
        rates = rates if isinstance(rates, dict) else {}
        factor = rates.get("character_cost_multiplier")
        if factor is None:
            factor = row.get("token_cost_factor")
        if type(factor) not in (float, int) or not math.isfinite(factor) or factor <= 0:
            print(f"[Warn] ElevenLabs did not report a usable credit rate for {model}.", flush=True)
            continue
        # Use the undiscounted rate as the preflight ceiling.
        return model, factor, row.get("maximum_text_length_per_request")
    raise ValueError(f"ElevenLabs model {preferred} is unavailable for this account.")


def elevenlabs_part_name(payload, voice_id, commercial):
    request, actor_voice = elevenlabs_voice_request(payload, voice_id)
    digest = review.digest([actor_voice, commercial, PCM_RATE, request])[:24]
    return f"eleven_part_{digest}.flac"


def elevenlabs_track_parts(track, voice_id, commercial):
    if len(track) < 2 and "_performance" not in track[0][0]:
        return {}
    return {elevenlabs_part_name(payload, voice_id, commercial): payload for payload, _ in track}


def elevenlabs_voice_request(payload, voice_id):
    return ({key: value for key, value in payload.items() if not key.startswith("_")},
            payload.get("_voice_id", voice_id))


def decode_elevenlabs_part(payload, voice_id, api_key, wav, *, timed=False):
    raw = wav.with_suffix(".mp3")
    payload, voice_id = elevenlabs_voice_request(payload, voice_id)
    words = synthesize_elevenlabs(payload, raw, voice_id, api_key=api_key, timed=timed)
    ffmpeg("-xerror", "-i", str(raw), "-ac", "1", "-ar", str(PCM_RATE), "-c:a", "pcm_s16le", str(wav))
    return words


def read_voice_frames(wav, *, report_trim=False):
    with wave.open(str(wav), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (1, 2, PCM_RATE):
            raise InvalidSpeechError("Unexpected ElevenLabs PCM format")
        data = audio.readframes(audio.getnframes())
    if len(data) < PCM_RATE // 5:
        raise InvalidSpeechError("ElevenLabs returned empty speech")
    return trim_speech_edges(data, report_trim=report_trim)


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
    auto_model = os.environ.get("FOLIOCASE_ELEVENLABS_MODEL", "").strip() in {"", "auto"}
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
        if not receipt.get("youtube_video_id") and not length_plan(episode["script"]):
            scene_paths = list(tracks)[:len(episode["script"]["scenes"])]
            narration_pace([media_duration(paths[name]) for name in scene_paths], episode.get("word_count", 0))
    print(f"ElevenLabs audio ready for {episode['episode_id']} on {model} with voice {voice_id}.", flush=True)
    return folder_id, voice_id, commercial, model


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

    voice_cfg = episode_voice_config(episode, brand.get("voice", {}))
    tracks = hf_audio_tracks(
        episode["script"], voice_cfg,
        include_outro=bool(episode_id) or not episode.get("youtube_upload", {}).get("youtube_video_id"),
    )
    batch = sorted(hf_voice_batches(tracks)[shard - 1])
    files = list_files_in_folder(drive, folder_id)
    print(f"HF voice job {shard}/{HF_VOICE_SHARDS}: {episode['episode_id']}, {len(batch)} tracks.", flush=True)
    with tempfile.TemporaryDirectory(prefix="foliocase_hf_") as work_dir:
        for filename in batch:
            if filename in files:
                try:
                    restore_voice_track(drive, files[filename], filename, work_dir)
                except (subprocess.CalledProcessError, ValueError):
                    print(f"Saved track is unreadable. Regenerating {filename}.", flush=True)
                else:
                    cost.cache_hit("voice")
                    print(f"Reused {filename}.", flush=True)
                    continue
            if os.environ.get("GITHUB_ACTIONS") == "true" and not os.environ.get("HF_TOKEN", "").strip():
                raise RuntimeError("HF parallel synthesis requires the HF_TOKEN GitHub Actions secret.")
            wav_path = (Path(work_dir) / filename).with_suffix(".wav")
            narration, cue, chapter_style, line_styles, *beats = tracks[filename]
            print(f"Generating {filename}.", flush=True)
            if beats:
                rows = await synthesize_performance(beats[0], cinematic.safe_cast(episode["script"].get("cast")),
                                                    voice_cfg, work_dir, wav_path, "indic",
                                                    cache=(drive, files, folder_id))
                upsert_json(drive, performance_path(filename).name, rows, folder_id)
            else:
                await synthesize_text(
                    narration, str(wav_path), voice_cfg, "indic", cue, chapter_style=chapter_style, line_styles=line_styles,
                )
            save_voice_track(drive, folder_id, work_dir, filename, wav_path)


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


def restore_performance_cache(drive, files, path):
    sidecar = performance_path(path)
    if sidecar.name in files:
        try:
            download_file(drive, files[sidecar.name], str(sidecar))
        except CACHE_ERRORS as error:
            print(f"[Warn] Performance timing unavailable ({type(error).__name__}).", flush=True)


def prepare_episode_voice(drive, files, episode, voice_cfg, work_dir, word_count, brand_clip_duration,
                          *, episode_folder_id, include_outro=True):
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

    story = validated_short_story(script)
    paths, provider = synthesize_episode(
        script["scenes"], voice_cfg, work_dir, word_count, brand_clip_duration, preference,
        try_local_indic=preference == "auto" and bool(elevenlabs_folder), include_outro=include_outro,
        cache=(drive, files, episode_folder_id),
        short_story=story, short_cta=short_call_to_action(validated_short_bridge(script, story), script),
        **({"outro": ending_invitation(script)} if script.get("ending_invitation") else {}),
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
    requested_model = os.environ.get("FOLIOCASE_ELEVENLABS_MODEL")
    model_fallback = provider == "elevenlabs" and requested_model in ELEVEN_MODELS and requested_model != model
    return {
        "provider": provider, "model": model, "voice": voice,
        "preferred_provider": preferred, "fallback": provider != preferred or model_fallback,
        **({"requested_model": requested_model} if model_fallback else {}),
    }


def record_narration(receipt, output, voice, levels):
    receipt.setdefault("narration", {})[output] = voice
    if levels is not None:
        receipt.setdefault("audio_mix", {})[output] = levels
    if output == "long":
        receipt["voice_provider"] = voice["provider"]
        if voice["provider"] == "elevenlabs":
            receipt["elevenlabs_voice_id"] = voice["voice"]
            receipt["elevenlabs_model"] = voice["model"]


def select_narrator_avatar(provider, voice_id, voice_cfg, *, cast_enabled=False):
    mode = os.environ.get("FOLIOCASE_NARRATOR_AVATAR", "auto")
    if mode == "off":
        return None
    if not shutil.which(os.environ.get("RHUBARB", "rhubarb")):
        print("[Warn] Rhubarb Lip Sync is unavailable. Continuing without the narrator avatar.", flush=True)
        return None

    explicit = voice_cfg.get("narrator_avatars", {})
    explicit = explicit if isinstance(explicit, dict) else {}
    matches = {**explicit, **NARRATOR_AVATARS_BY_VOICE}
    if provider == "indic":
        description = voice_cfg.get("indic_description")
        description = description.strip() if isinstance(description, str) else ""
        speaker = re.match(r"\s*(Rohit|Aman|Divya|Rani)\b", description, re.IGNORECASE)
        voice_id = speaker.group(1).capitalize() if speaker else description or "Rohit"
    elif provider == "edge":
        voice_id = voice_cfg.get("voice_id", EDGE_NARRATOR["voice_id"])
    elif provider == "gemini":
        voice_id = voice_cfg.get("gemini_voice", GEMINI_NARRATOR)

    # Match the voice that produced the audio. A provider-wide guess can be wrong after a voice change.
    voice_id = voice_id if isinstance(voice_id, str) else None
    avatar = matches.get(voice_id)
    if provider == "gtts":
        # gTTS reports no speaker ID. Use a mapping only when the Hindi voice has been auditioned.
        avatar = explicit.get("gtts")
    if isinstance(avatar, str) and avatar in AVATAR_NAMES:
        if mode in AVATAR_NAMES and mode != avatar:
            print(f"[Warn] Requested {mode} avatar differs from the {avatar} voice. Using the matching avatar.",
                  flush=True)
        return NarratorAvatar(avatar, matches)
    if cast_enabled:
        return NarratorAvatar(None, matches)
    print(f"[Warn] No confirmed narrator avatar for {provider}. Continuing without the avatar.",
          flush=True)
    return None


def avatar_shots(scene, duration, avatar, *, start=0.0):
    base, lines = sentence_delivery(scene["narration"], scene)
    if not lines:
        return [Shot(start + duration, avatar, "calm")]
    expressions = [(expression_for(tone or base), len(sentence.split())) for sentence, tone in lines]
    total_words = sum(weights for _, weights in expressions)
    elapsed_words = 0
    shots = []
    for expression, group in groupby(expressions, key=lambda pair: pair[0]):
        elapsed_words += sum(weight for _, weight in group)
        shots.append(Shot(start + duration * elapsed_words / total_words, avatar, expression))
    return shots


def is_character_turn(row):
    # A character line remains dialogue when its voice falls back to the narrator.
    return row["speaker"] != "narrator" or (row.get("intended_speaker") or "narrator") != "narrator"


def dialogue_edit(performance, script, narrator, duration, *, blocked=()):
    """Show the narrator inset during measured narrator turns in a dialogue scene."""
    if not any(is_character_turn(row) for row in performance):
        return [], []
    narrator_name = cinematic.safe_cast(script.get("cast"))["narrator"]["name"]
    if narrator_name == "Narrator":
        narrator_name = "सूत्रधार"
    portrait = getattr(narrator, "name", None)
    if portrait not in AVATAR_NAMES:
        portrait = None
    shots, labels = [], []
    narrator_labeled = False
    cursor = 0.0
    for row in performance:
        start, stop = max(cursor, row["start_seconds"]), min(duration, row["end_seconds"])
        if start >= stop:
            continue
        is_narrator = not is_character_turn(row)
        avatar = portrait if is_narrator else None
        if not is_narrator:
            narrator_labeled = False
        # Keep both the portrait and tag off full-screen documentary cards.
        edges = sorted({start, stop, *(edge for interval in blocked for edge in interval if start < edge < stop)})
        if start > cursor:
            keep_portrait = (shots and avatar and shots[-1].avatar == avatar
                             and start - cursor <= .70 and not any(a < start and b > cursor for a, b in blocked))
            shots.append(Shot(start, avatar if keep_portrait else None, "calm", speaking=False))
        for left, right in zip(edges, edges[1:]):
            visible = not any(a < right and b > left for a, b in blocked)
            shots.append(Shot(right, avatar if visible else None, expression_for(row.get("tone"))))
            if visible and is_narrator and not narrator_labeled and right - left >= .35:
                voice_id = row.get("voice_id")
                labels.append({"kind": "dialogue_speaker", "corner": "speaker_right", "text": narrator_name,
                               "language": "hi" if DEVANAGARI_LETTER.search(narrator_name) else "en",
                               "speaker": "narrator", "voice_id": voice_id if isinstance(voice_id, str) else None,
                               "start_seconds": round(left, 6), "end_seconds": round(min(right, left + 2.4), 6)})
                narrator_labeled = True
        cursor = stop
    return (shots if any(shot.avatar for shot in shots) else []), labels


def chapter_page_turns(chapters):
    # Scene 2 already follows the intro. Spread the effects over later chapter boundaries.
    boundaries = [
        index for index, (before, after) in enumerate(zip(chapters, chapters[1:]), start=2)
        if index > 2 and before != after
    ]
    count = min(len(boundaries), 3 if len(boundaries) >= 6 else 2)
    return {boundaries[step * len(boundaries) // (count + 1)] for step in range(1, count + 1)}


def phrase_break(text, duration, pauses, *, earliest, latest, target, first_only=False, sentence_boundary=None):
    sentences = speech_sentences(text)
    weights = [len(sentence.split()) for sentence in sentences]
    total = sum(weights)
    elapsed = 0
    candidates = []
    for boundary, weight in enumerate(weights[:-1], start=1):
        elapsed += weight
        if sentence_boundary is not None and boundary != sentence_boundary:
            continue
        estimate = duration * elapsed / total
        for start, end in pauses:
            midpoint = (start + end) / 2
            tolerance = min(.95 if first_only else 2.0, estimate * .24)
            if earliest <= midpoint <= latest and abs(estimate - midpoint) <= tolerance:
                penalty = abs(midpoint - target) * .45 if target is not None else 0
                candidates.append((abs(midpoint - estimate) + penalty, midpoint, boundary))
        if first_only:
            break
    if not candidates or (first_only and len(candidates) > 1):
        return None
    _, seconds, boundary = min(candidates)
    return seconds, " ".join(sentences[:boundary]), " ".join(sentences[boundary:])


def legacy_cold_open_break(scene, duration, pauses):
    count = scene.get("hook_sentence_count")
    marked_boundary = count if type(count) is int and count in (1, 2) else None
    return phrase_break(scene["narration"], duration, pauses, earliest=8, latest=12,
                        target=10, sentence_boundary=marked_boundary) if duration > 14 else None


def split_hook_clip(clip_path, seconds, duration, work_dir):
    before = os.path.join(work_dir, "hook_before_intro.mp4")
    after = os.path.join(work_dir, "hook_after_intro.mp4")
    # Cut on decoded frames and avoid reorder delay when the bumper is concatenated.
    encoding = ("-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast", "-crf", "21",
                "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2")
    ffmpeg("-i", clip_path, "-t", f"{seconds:.6f}", *encoding, before)
    ffmpeg("-ss", f"{seconds:.6f}", "-i", clip_path, "-t", f"{duration - seconds:.6f}", *encoding, after)
    return before, after


def voice_brand_outro(clip_path, voice_path, work_dir):
    voice_duration = media_duration(voice_path)
    clip_duration = media_duration(clip_path)
    duration = max(OUTRO_DURATION, clip_duration, OUTRO_VOICE_DELAY + voice_duration + OUTRO_ACTION_HOLD)
    target = os.path.join(work_dir, "outro_voiced.mp4")
    ffmpeg(
        "-i", clip_path, "-i", voice_path, "-filter_complex",
        f"[0:v]setpts={duration / clip_duration:.6f}*PTS,fps={FRAME_RATE},tpad=stop_mode=clone:stop_duration=0.5[v];"
        "[0:a]aformat=channel_layouts=stereo,volume=0.15,apad[brand];"
        f"[1:a]aformat=channel_layouts=stereo,adelay={round(OUTRO_VOICE_DELAY * 1000)}:all=1[voice];"
        "[brand][voice]amix=inputs=2:duration=first:normalize=0[a]",
        "-map", "[v]", "-map", "[a]", "-t", f"{duration:.6f}",
        "-c:v", "libx264", "-threads:v", "2", "-bf", "0", "-preset", "veryfast", "-crf", "22",
        "-c:a", "aac", "-b:a", "160k", "-ar", str(PCM_RATE), "-ac", "2", target,
    )
    return target


def planned_hook(scene, speech, *, planned, flexible=False):
    if not planned:
        result = legacy_cold_open_break(scene, speech.duration, speech.pauses)
        return (round(result[0] * FRAME_RATE), len(speech_sentences(result[1]))) if result else None
    index = hook_sentence_count(scene, speech.sentences, flexible=flexible)
    if index not in speech.starts:
        return None
    boundary = speech.starts[index]
    candidates = [(start, stop) for start, stop in speech.pauses if abs(stop - boundary) <= .10]
    start, end = min(candidates, key=lambda pair: abs(pair[1] - boundary), default=(boundary, boundary))
    if end - start < .12:
        return None
    seconds = (start + end) / 2
    earliest = 1.85 if flexible and story_disclosure(scene) else 0
    latest = speech.duration - .35
    if not flexible:
        earliest, latest = 3.5, min(HOOK_TARGET_SECONDS + 3, speech.duration - 1.5)
    if earliest <= seconds <= latest:
        frame = round(seconds * FRAME_RATE)
        if not any(left < frame / FRAME_RATE < right for _, left, right in speech.words):
            return frame, index
    return None


def render_long_video(episode, audio_paths, work_dir, intro_path=None, tracks=(), *, outro_path=None, narrator=None,
                      sound_cache=None, outro_voice=None, brand_ranges=None, music_report=None, sfx_report=None,
                      duration_report=None, trial=False, resolve_visuals=None, voice_timing=None, card_cache=None):
    scenes = episode["script"]["scenes"]
    plan = length_plan(episode["script"])
    if len(audio_paths) != len(scenes):
        raise ValueError(f"Expected {len(scenes)} narration tracks for the long video, got {len(audio_paths)}")
    story_first = episode["script"].get("story_first")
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
    for index, (scene, timing, count) in enumerate(zip(scenes, timings, frames, strict=True)):
        options = {"opening": index == 0, "bumper_cut": bumper[0] if index == 0 and bumper else None}
        if beats_by_scene[index]:
            options["cinematic_cuts"] = cinematic.shot_cues(scene, timing, beats_by_scene[index], performances[index])
        card = qualify_card(scene, sources) if len(card_assets) < MAX_LONG_CARDS or stat_pill_requested(scene) else None
        if card and stat_pill_requested(scene) and key_stat_badge(card, timing.sentences):
            stat_cards[scene["scene_id"]] = card
            card = None
        if len(card_assets) >= MAX_LONG_CARDS:
            card = None
        shot_plan = plan_visual_shots(scene, timing, count, FRAME_RATE, card=card, **options)
        if card and any(shot.card for shot in shot_plan):
            asset = card_cache.materialize(card.data, "wide")
            if asset:
                card_assets[scene["scene_id"]] = asset
            else:
                shot_plan = plan_visual_shots(scene, timing, count, FRAME_RATE, **options)
        shot_plans.append(shot_plan)
    alternate_assets = resolve_visuals(shot_plans) if resolve_visuals else {}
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
        if any(not shot.card for shot in visual_shots):
            base_path, reason = scene_artwork(scene, base_path, allow_card=story_first)
            if reason:
                picture_fallbacks[base_path.name] = reason
        for shot in visual_shots:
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
        disclosure = story_disclosure(scene) if story_first else None
        new_disclosure = disclosure if disclosure != previous_disclosure else None
        previous_disclosure = disclosure
        editorial = editorial_candidates(scene, speech.sentences, sources, art_changes=() if disclosure else changes,
                                          stat_card=stat_cards.get(scene_id))
        labels = plan_context_labels(
            scene, speech, start=cursor, previous=context_labels, limit=MAX_LONG_LABELS,
            blocked=blocked, cut=planned_cut, frame_rate=FRAME_RATE, editorial=editorial, disclosure=new_disclosure,
        )
        chapter_window = chapter_overlay_window(clip_duration, labels, blocked=blocked, cut=planned_cut) if new_chapter else None
        with (narrator.track(audio_path, shots, work_dir, pace=pace) if narrator else nullcontext()) as avatar_track:
            avatar_composited = render_scene_clip(
                str(pictures[0][1]), audio_path, clip_path, clip_duration,
                zoom_in=idx % 2 == 1, chapter=chapter if chapter_window else None, pace=pace, opening=idx == 1,
                chapter_fade_in=idx in page_turns, chapter_fade_out=idx + 1 in page_turns, avatar_track=avatar_track,
                shot_type=pictures[0][2], trial=trial, pictures=pictures, labels=[*labels, *dialogue_labels],
                chapter_window=chapter_window, dialogue_avatar=dialogue, hook_seconds=hook_seconds,
                **({"watermark": watermark} if idx == 1 and watermark else {}),
            )
        if avatar_composited:
            avatar_scene_ids.append(scene_id)
        rendered_duration = media_duration(clip_path)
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
        if sound_cache is not None and (not story_first or scene.get("sfx")) and not any(
            beat["sfx_triggers"] for beat in beats
        ):
            cue = plan_scene_sound(
                scene, audio_duration, speech.pauses, cursor=cursor, chapter_open=new_chapter,
                page_turn=idx in page_turns, page_turn_end=idx + 1 in page_turns,
                hook_cut=cut if hook_break else None, resumed=resumed, sentence_starts=speech.starts,
            )
            if cue is not None:
                sound_plan.append(cue)
        def playback_time(seconds, *, ending=False):
            after_bumper = hook_break and (seconds > cut or seconds == cut and not ending)
            return round(resumed + seconds - cut if after_bumper else cursor + seconds, 6)

        if cinematic_profile:
            limits = (cut,) if hook_break else ()
            effects, moods = cinematic.timed_cues(beats, speech, performance, playback_time, scene_id=scene_id, limits=limits)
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
    story_effects = select_cinematic_effects(cinematic_sounds, sound_cache, occupied=occupied)
    scene_effects.extend(story_effects)
    if sting:
        scene_effects.append(sting)
    occupied.extend((start, start + length) for _, start, length in story_effects)
    sound_plan.extend(cinematic_sounds)
    scene_effects.extend(schedule_label_sounds(context_labels, work_dir, PCM_RATE, limit=6, occupied=occupied))
    scene_effects.sort(key=lambda effect: effect[1])
    if music_report is None:
        music_report = []
    try:
        music_credit = assemble_long_video(clip_paths, episode, cursor, final_mp4, tracks, chapter_starts, scene_effects,
                                           chapter_music=chapter_music, quiet_windows=quiet_windows,
                                           music_report=music_report, **({"mood_cues": mood_cues} if mood_cues else {}))
    except subprocess.CalledProcessError:
        if not (scene_effects or quiet_windows or mood_cues or len(tracks) > 1):
            raise
        print("[Warn] Scene-aware mix failed. Reassembling with the primary background track.", flush=True)
        quiet_windows.clear()
        music_report.clear()
        music_credit = assemble_long_video(clip_paths, episode, cursor, final_mp4, tracks[:1], music_report=music_report)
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
        **({"performance_schema_version": cinematic.VERSION, "performance": timed_performance,
            "speaker_labels": speaker_labels, "avatar_scene_ids": avatar_scene_ids,
            "cinematic_summary": cinematic_render_summary(timed_performance, timed_shots),
            "cinematic_music": mood_cues} if cinematic_profile else {}),
    }
    Path(work_dir, STORYBOARD_FILE).write_text(json.dumps(storyboard, ensure_ascii=False, indent=2) + "\n",
                                             encoding="utf-8")
    print(f"Visual edit: {visual_changes} changes, {changes_per_minute:.2f} per story minute, "
          f"{len(alternate_assets)} additional images.", flush=True)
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
    elif episode.get("word_count", 0) >= 1800 and not 780 <= final_duration <= 900:
        raise RuntimeError(f"Rendered video is {final_duration / 60:.1f} minutes. Expected 13-15 minutes.")
    print(f"Final long video assembled ({final_duration / 60:.1f} mins).")
    return final_mp4, srt_path, chapter_lines, music_credit


def english_metadata(text):
    if not isinstance(text, str) or not re.search(r"[A-Za-z]", text):
        return ""
    if any(char.isalpha() and not char.isascii() for char in text):
        return ""
    return text.strip()


def hindi_metadata(text):
    if not isinstance(text, str) or not DEVANAGARI_LETTER.search(text):
        return ""
    if any(char.isalpha() and not "\u0900" <= char <= "\u097f" for char in text):
        return ""
    return text.strip()


def description_opening(episode):
    script = episode["script"]
    legacy = script.get("youtube_description")
    hindi = hindi_metadata(script.get("youtube_description_hi")) or hindi_metadata(legacy)
    english = english_metadata(script.get("youtube_description_en"))
    if not hindi:
        hindi = (
            "इस कड़ी में हम किताब के एक अहम मोड़ को समझेंगे।\n"
            "देखेंगे कि उस मोड़ से हमें क्या सीख मिलती है।"
        )
    if not english:
        book = english_metadata(episode["book_title"])
        subject = f"in {book}" if book else "in the book"
        english = (
            f"We explore a turning point {subject}.\n"
            "See what that moment reveals and what we can learn from it."
        )

    def opening_lines(text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) == 1:
            lines = speech_sentences(lines[0]) or lines
        return "\n".join(lines[:2])

    return f"{opening_lines(hindi)}\n\n{opening_lines(english)}"


def short_upload_title(episode, title_credit="", *, standalone=False):
    script = episode["script"]
    base = english_metadata(script.get("short_story_title_en")) if standalone else ""
    base = base or english_metadata(script.get("short_title_en"))
    base = " ".join(re.sub(r"(?i)(?:^|\s)#shorts\b", "", base).split())
    if not base:
        book = english_metadata(episode["book_title"])
        base = f"What {book} Reveals" if book else "The Moment That Changes Everything"
    return f"{base[:84 - len(title_credit)].rstrip()} #Shorts{title_credit}"


def long_title_suffix(brand, title_credit):
    return f" | {brand['channel_name']}{title_credit}"


def long_upload_metadata(episode, brand, chapter_lines, *, title_credit=""):
    script = episode["script"]
    channel_name = brand["channel_name"]
    channel_suffix = f" | {channel_name}"
    suffix = long_title_suffix(brand, title_credit)
    title_room = UPLOAD_TITLE_LIMIT - len(suffix)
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
    title = base_title[:title_room - len(hindi_suffix)].rstrip(" :-—|-") + hindi_suffix + suffix

    description = (
        f"{description_opening(episode)}\n\nChapters:\n"
        + "\n".join(chapter_lines)
        + f"\n\nBook: {episode['book_title']} by {episode['author']}\n"
        f"Channel: {channel_name} — {brand['tagline']}"
    )
    return title, description


def preview_packaging(drive, episode_folder, episode, brand, default_title, title_credit):
    try:
        saved = read_json(drive, TITLE_PACKAGING_FILE, episode_folder)
    except (FileNotFoundError, json.JSONDecodeError):
        saved = None
    variants = current_title_variants(saved, title_review_input(episode, brand["channel_name"])) if saved else []
    suffix = long_title_suffix(brand, title_credit)
    options = []
    for row in variants:
        title = row["headline"] + suffix
        if len(title) <= UPLOAD_TITLE_LIMIT and title_key(title) != title_key(default_title):
            options.append({
                "id": row["id"], "title": title,
                "hook_excerpt": row["hook_excerpt"],
                "payoff_scene_id": row["payoff_scene_id"], "payoff_excerpt": row["payoff_excerpt"],
            })
    return {"selected_title_id": "default", "title_options": options}


def upload_video(youtube, path, title, description, tags, publish_at, *, music_credit=""):
    if music_credit:
        credit_block = f"\n\nMusic credits\n{music_credit}"
        description = description[:4900 - len(credit_block)].rstrip() + credit_block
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


def add_long_video_details(youtube, receipt, thumbnail, srt, category):
    video_id = receipt["youtube_video_id"]
    try:
        youtube.thumbnails().set(
            videoId=video_id, media_body=MediaFileUpload(thumbnail, mimetype="image/jpeg"),
        ).execute()
    except Exception as error:
        print(f"[Warn] Custom thumbnail skipped: {error}")
        thumbnail_status = "failed"
    else:
        thumbnail_status = "set"
    if "packaging" in receipt:
        receipt["packaging"]["thumbnail_status"] = thumbnail_status
    try:
        attach_hinglish(youtube, receipt, srt)
    except Exception as error:
        print(f"[Warn] Captions upload skipped: {error}")
    else:
        if receipt.get("captions", {}).get("status") == "attached":
            print(f"Hinglish captions attached to saved video {video_id}.", flush=True)
    try:
        playlist = get_or_create_playlist(youtube, f"FolioCase — {category_label(category)}")
        youtube.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
    except Exception as error:
        print(f"[Warn] Playlist insert skipped: {error}")


def announce_short_release(receipt):
    long_id, short_id = receipt["youtube_video_id"], receipt["short_video_id"]
    print(f"Short {short_id} scheduled for {receipt['short_publish_at']}; related long video {long_id}.", flush=True)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    try:
        with open(summary_path, "a", encoding="utf-8") as summary:
            print("\n### Shorts Related Video\n", file=summary)
            print(f"- Long target [`{long_id}`](https://www.youtube.com/watch?v={long_id}) · "
                  f"scheduled {receipt['publish_at']}", file=summary)
            print(f"- Short [`{short_id}`](https://studio.youtube.com/video/{short_id}/edit) · "
                  f"scheduled {receipt['short_publish_at']}", file=summary)
            print("\nOnce the long video is public or unlisted, add it as the Short’s Related Video in Studio. "
                  "Verify the target before the Short goes public. After verifying, you can add "
                  "“पूरा एपिसोड इस शॉर्ट के Related Video में देखिए।” to the Short description.", file=summary)
    except OSError as error:
        print(f"[Warn] Could not write the Shorts release summary ({type(error).__name__}).", flush=True)


def finalize_episode(drive, state_id, episode, folder_id, buffer_id, archive_id):
    history_data = read_json(drive, "history.json", state_id)
    uploaded = history_data.setdefault("uploaded", [])
    if not any(record.get("episode_id") == episode["episode_id"] for record in uploaded):
        uploaded.append({
            "episode_id": episode["episode_id"], "book_id": episode["book_id"], "book_title": episode["book_title"],
            "part": episode.get("part", 1), "category": episode["category"],
            "selection_theme": (episode.get("selection") or {}).get("theme"), **episode["youtube_upload"],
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


BGM_READ_ERRORS = (HttpError, http.client.HTTPException, OSError, ValueError, subprocess.SubprocessError)


def episode_music_profiles(episode):
    script = episode["script"]
    scenes = script["scenes"]
    chapters = [scene.get("chapter", f"Part {idx}").strip() for idx, scene in enumerate(scenes, 1)]
    category = category_key(episode.get("category"))
    return chapter_profiles(scenes, chapters, category, script.get("bgm_mood"))


def load_background_music(drive, file_id, work_dir, volume, credit="", *, source="library", filename="", catalog=None):
    candidate = str(Path(work_dir, f"bgm_{file_id}.mp3").resolve())
    label = filename or "saved track"
    try:
        download_file(drive, file_id, candidate)
        ffmpeg("-xerror", "-i", candidate, "-map", "0:a:0", "-f", "null", "-")
    except BGM_READ_ERRORS as error:
        print(f"[Warn] BGM {label!r} is unusable ({type(error).__name__}).", flush=True)
        return None
    gain = f"{20 * math.log10(volume):.1f} dB" if volume > 0 else "muted"
    print(f"BGM loaded {source}: {label!r} ({gain}).", flush=True)
    return BackgroundMusic(candidate, file_id, volume, credit, source, filename, catalog)


def load_music_credit(drive, sidecars, filename, work_dir, *, required=False):
    candidates = match_filename(sidecars, filename.rsplit(".", 1)[0], ".txt")
    if not candidates:
        if required:
            print(f"[Warn] BGM {filename!r} needs an attribution sidecar with the same filename stem.", flush=True)
            return None
        return ""
    if len(candidates) > 1:
        print(f"[Warn] BGM {filename!r} has ambiguous attribution sidecars. Skipping.", flush=True)
        return None

    credit_path = Path(work_dir, "music_credit.txt")
    name, file_id = candidates[0]
    try:
        download_file(drive, file_id, str(credit_path))
        credit = credit_path.read_text(encoding="utf-8-sig").strip()
    except BGM_READ_ERRORS as error:
        print(f"[Warn] Could not read BGM attribution {name!r} ({type(error).__name__}).", flush=True)
        return None
    if not credit or len(credit) > 4800 or "<" in credit or ">" in credit:
        print(f"[Warn] BGM attribution {name!r} is invalid. Skipping {filename!r}.", flush=True)
        return None
    return credit


def select_library_music(drive, files, episode, work_dir, *, needs_long):
    audio = files_with_suffix(files, ".mp3")
    sidecars = files_with_suffix(files, ".txt")
    book_id = episode.get("book_id")
    if book_id:
        matches = match_filename(audio, book_id, ".mp3")
        if len(matches) > 1:
            print(f"[Warn] Ambiguous BGM override for {book_id}. Trying the catalog.", flush=True)
        elif matches:
            name, file_id = matches[0]
            credit = load_music_credit(drive, sidecars, name, work_dir)
            if credit is not None:
                track = load_background_music(
                    drive, file_id, work_dir, 10 ** (-22 / 20), credit, source="book_override", filename=name,
                )
                if track:
                    return (track,)

    available, unmatched = [], []
    ambiguous = 0
    for track, matches in catalog_matches(audio):
        if len(matches) == 1:
            name, file_id = matches[0]
            available.append((track, name, file_id))
        elif matches:
            ambiguous += 1
            print(f"[Warn] Ambiguous BGM match for {track.stem!r}: {[name for name, _ in matches]!r}. Skipping.",
                  flush=True)
        else:
            unmatched.append(track.stem)

    print(f"BGM library: {len(available)} matched, {len(unmatched)} missing, {ambiguous} ambiguous catalog entries "
          f"across {len(audio)} Drive MP3s.", flush=True)
    if unmatched:
        examples = ", ".join(repr(name) for name in unmatched[:6])
        print(f"BGM unmatched catalog examples: {examples}.", flush=True)
    if not available:
        return ()

    profiles = list(dict.fromkeys(episode_music_profiles(episode).values()))
    limit = 3 if needs_long else 1
    category = category_key(episode.get("category"))
    random.Random(episode["episode_id"]).shuffle(available)
    selected, skipped, credits = {}, set(), set()
    for profile in profiles if needs_long else profiles[:1]:
        for track, name, file_id in sorted(available, key=lambda item: music_rank(item[0], profile, category)):
            if file_id in selected:
                if len(profiles) == 1:
                    continue
                break
            if file_id in skipped:
                continue
            credit = load_music_credit(drive, sidecars, name, work_dir, required=track.needs_credit)
            if credit is None:
                skipped.add(file_id)
                continue
            if credit and len("\n\n".join(credits | {credit})) > 4800:
                print(f"[Warn] BGM credits would exceed the description space. Skipping {name!r}.", flush=True)
                skipped.add(file_id)
                continue
            gain_db = max(-25, min(-22, track.gain_db - 2.5))
            bgm = load_background_music(drive, file_id, work_dir, 10 ** (gain_db / 20), credit,
                                        filename=name, catalog=track)
            if not bgm:
                skipped.add(file_id)
                continue
            selected[file_id] = bgm
            if credit:
                credits.add(credit)
            print(f"BGM matched {profile.mood} at intensity {profile.intensity:g}: {name!r}.", flush=True)
            if len(selected) == limit or len(profiles) > 1:
                break
        if len(selected) == limit:
            break
    return tuple(selected.values())


def prepare_background_music(drive, state_id, state_files, episode, work_dir, *, needs_long):
    receipt = episode.get("youtube_upload") or {}
    saved = receipt.get("background_music")
    uploaded = receipt.get("youtube_video_id") or receipt.get("short_video_id")
    if "background_music" in receipt and uploaded:
        if saved and saved.get("file_id"):
            bgm = load_background_music(
                drive, saved["file_id"], work_dir, min(saved["volume"], 10 ** (-22 / 20)), saved.get("credit", ""),
                source=saved.get("source", "saved_track"), filename=saved.get("filename", ""),
            )
            if bgm:
                return (bgm,)
        reason = "saved track unavailable" if saved and saved.get("file_id") else "saved upload used synth"
        print(f"BGM source: synth ({reason}).", flush=True)
        return ()

    try:
        library_id = find_folder(drive, "bgm_library", state_id)
        if library_id:
            files = tuple(iter_file_metadata(drive, library_id))
            tracks = select_library_music(drive, files, episode, work_dir, needs_long=needs_long)
            if tracks:
                return tracks
        else:
            print("[Warn] BGM folder FolioCase/state/bgm_library is missing.", flush=True)
    except BGM_READ_ERRORS as error:
        print(f"[Warn] BGM library could not be loaded ({type(error).__name__}).", flush=True)

    if "bgm.mp3" in state_files:
        bgm = load_background_music(
            drive, state_files["bgm.mp3"], work_dir, 10 ** (-23 / 20), source="custom", filename="bgm.mp3",
        )
        if bgm:
            return (bgm,)
    print("BGM source: synth (no playable library track or state/bgm.mp3).", flush=True)
    return ()


def prepare_render_assets(drive, state_id, work_dir, brand, needs_brand_clips, *, episode):
    state_files = list_files_in_folder(drive, state_id)
    tracks = prepare_background_music(
        drive, state_id, state_files, episode, work_dir, needs_long=needs_brand_clips,
    )

    intro_path = outro_path = None
    if needs_brand_clips:
        if not episode.get("script", {}).get("story_first"):
            intro_path = prepare_brand_clip(drive, state_files, work_dir, brand, "intro")
        outro_path = prepare_brand_clip(drive, state_files, work_dir, brand, "outro")
    return intro_path, outro_path, tracks


def release_preview(drive, inputs, preview, *, review_folder=None):
    state_id, buffer_id, archive_id, brand, (episode_folder, episode) = inputs
    cost.cache_hit("preview")
    receipt = episode.setdefault("youtube_upload", {})
    music_mix = preview["metadata"].get("background_music_mix") or {}
    voice = preview["metadata"].get("narration") or {}
    levels = preview["metadata"].get("audio_mix") or {}
    with tempfile.TemporaryDirectory(prefix="foliocase_release_") as directory:
        paths = {
            name: review.download_preview_asset(drive, preview, name, directory)
            for name in ("episode.mp4", "thumbnail.jpg", "captions.srt", "short.mp4")
            if name in preview["assets"] and (name == "short.mp4" or not receipt.get("youtube_video_id"))
        }
        youtube = get_youtube_service()
        # Persist the approval before uploading so a later run can retry the same package.
        if review_folder and receipt.get("approved_preview_sha256") != preview["preview_sha256"]:
            upsert_json(drive, review.APPROVED_MANIFEST_FILE, preview, review_folder)
        receipt["approved_preview_sha256"] = preview["preview_sha256"]
        if not receipt.get("youtube_video_id"):
            receipt["packaging"] = {
                "title": preview["metadata"]["long"]["title"],
                "title_id": preview["metadata"].get("packaging", {}).get("selected_title_id", "default"),
                "thumbnail_md5": preview["assets"]["thumbnail.jpg"]["md5Checksum"],
                "thumbnail_drive_id": preview["assets"]["thumbnail.jpg"]["id"],
                "thumbnail_status": "pending",
            }
            receipt["background_music"] = preview["metadata"].get("background_music")
            if "sound_effects" in preview["metadata"]:
                receipt["sound_effects"] = preview["metadata"]["sound_effects"]
            if "duration" in preview["metadata"]:
                receipt["duration"] = preview["metadata"]["duration"]
            if "long" in music_mix:
                receipt.setdefault("background_music_mix", {})["long"] = music_mix["long"]
            receipt["voice_provider"] = preview["metadata"]["voice_provider"]
            if preview["metadata"].get("elevenlabs_voice_id"):
                receipt["elevenlabs_voice_id"] = preview["metadata"]["elevenlabs_voice_id"]
            if preview["metadata"].get("cinematic_cast_voices"):
                receipt["cinematic_cast_voices"] = preview["metadata"]["cinematic_cast_voices"]
            if "long" in voice:
                record_narration(receipt, "long", voice["long"], levels.get("long"))
        upsert_json(drive, "episode.json", episode, episode_folder)
        now = datetime.now(timezone.utc)
        if not receipt.get("youtube_video_id"):
            publish_at = timestamp(next_long_slot(brand, read_json(drive, "history.json", state_id), now))
            upsert_bytes(drive, CAPTIONS_FILE, Path(paths[CAPTIONS_FILE]).read_bytes(), "application/x-subrip", episode_folder)
            video_id = upload_video(youtube, paths["episode.mp4"], publish_at=publish_at, **preview["metadata"]["long"])
            receipt.update(youtube_video_id=video_id, publish_at=publish_at, captions={"status": "pending"},
                           short_delay_hours=policy(brand)[2].total_seconds() / 3600)
            upsert_json(drive, "episode.json", episode, episode_folder)
            print(f"Uploaded approved long video {video_id}. Scheduled for {publish_at}.", flush=True)
            add_long_video_details(youtube, receipt, paths["thumbnail.jpg"], paths[CAPTIONS_FILE], episode["category"])
            upsert_json(drive, "episode.json", episode, episode_folder)

        short_publish_at = timestamp(short_slot(brand, receipt["publish_at"], datetime.now(timezone.utc),
                                                 delay_hours=receipt.get("short_delay_hours")))
        short_id = upload_video(youtube, paths["short.mp4"], publish_at=short_publish_at, **preview["metadata"]["short"])
        if "short" in music_mix:
            receipt.setdefault("background_music_mix", {})["short"] = music_mix["short"]
        if "short" in voice:
            record_narration(receipt, "short", voice["short"], levels.get("short"))
        receipt.update(short_video_id=short_id, short_publish_at=short_publish_at, short_status="uploaded")
        episode["status"] = "uploaded"
        upsert_json(drive, "episode.json", episode, episode_folder)
        announce_short_release(receipt)
        finalize_episode(drive, state_id, episode, episode_folder, buffer_id, archive_id)


def pending_review(drive, inputs, approval_code=""):
    state_id, buffer_id, archive_id, brand, (episode_folder, episode) = inputs
    receipt = episode.get("youtube_upload", {})
    if receipt.get("short_status") in {"uploaded", "failed"}:
        if approval_code:
            raise ValueError("This episode has already finished uploading.")
        finalize_episode(drive, state_id, episode, episode_folder, buffer_id, archive_id)
        return False, None

    folder, preview = review.existing_preview(drive, episode_folder)
    approved = receipt.get("approved_preview_sha256")
    voice_request = preview["metadata"].get("voice_request") if preview and (approval_code or approved) else None
    source = review.preview_source(drive, episode_folder, state_id, episode, brand, voice_request=voice_request)
    current = preview and preview["source_sha256"] == source
    if current and not (approval_code or approved):
        catalog_checksum = preview["metadata"].get("voice_catalog_checksum")
        if catalog_checksum:
            current = catalog_checksum == review.file_digest(CATALOG_PATH)
    if approved:
        uploaded_long = receipt.get("youtube_video_id")
        approved_preview = review.preview_for_approval(preview, approved)
        if approved_preview and (current or uploaded_long):
            if approval_code and approval_code != approved:
                raise ValueError("Approval code differs from this episode's saved approval.")
            release_preview(drive, inputs, approved_preview, review_folder=folder)
            return False, None
        if uploaded_long:
            raise ValueError("The approved Short changed after the long upload. Restore the reviewed files to resume.")
        if approval_code:
            raise ValueError("The approved preview changed. Run M2 with a blank approval code to rebuild it.")
        del receipt["approved_preview_sha256"]
        upsert_json(drive, "episode.json", episode, episode_folder)

    approved_preview = review.preview_for_approval(preview, approval_code) if current else None
    if approval_code and not approved_preview:
        raise ValueError("Approval code is stale or belongs to another episode. Run M2 with a blank approval code.")
    if current and "thumbnail.jpg" in preview["assets"] and approved_preview is not preview:
        default_title = preview["metadata"]["long"]["title"]
        credit_suffix = long_title_suffix(brand, ELEVENLABS_TITLE_CREDIT)
        title_credit = ELEVENLABS_TITLE_CREDIT if default_title.endswith(credit_suffix) else ""
        packaging = preview_packaging(drive, episode_folder, episode, brand, default_title, title_credit)
        if approved_preview:
            if preview["metadata"]["packaging"] != packaging:
                raise ValueError("Title options changed. Run M2 with a blank approval code for fresh codes.")
        else:
            preview = review.refresh_preview_packaging(drive, folder, preview, packaging)
    if approved_preview:
        release_preview(drive, inputs, approved_preview, review_folder=folder)
        return False, None
    if current:
        cost.cache_hit("preview")
        review.announce_preview(folder, preview)
        return False, None
    return True, source


def review_preflight(approval_code):
    if approval_code and not (review.review_required() or review.review_voice_fallback()):
        raise ValueError("Enable production review or review on voice fallback to approve a preview.")
    drive = get_drive_service()
    inputs = m2_input(drive, find_folder)
    if not inputs and approval_code:
        raise ValueError("No eligible buffered episode for this approval code.")
    render = pending_review(drive, inputs, approval_code)[0] if inputs else False
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"render={'true' if render else 'false'}", file=output)


def resolve_long_art(drive, folder, episode, brand, work_dir, files, shot_plans=None):
    """Materialize the render's art without changing the reviewable script in Drive."""
    script = episode["script"]
    scenes = script["scenes"]
    audio_first = episode.get("audio_first_visuals") == AUDIO_FIRST_VERSION
    alternate = {}
    # Keep bases that the independent Short edit may need, even when the long
    # edit uses a card for an entire scene.
    short_scenes = {scene["scene_id"] for scene in scenes[:2]}
    short_scenes.update(beat["scene_id"] for beat in validated_short_story(script))
    skipped = card_only_scenes(scenes, shot_plans) - short_scenes if shot_plans is not None else set()
    if audio_first and shot_plans is not None:
        base_intents = {scene["scene_id"]: shots[0].intent for scene, shots in zip(scenes, shot_plans, strict=True)
                        if shots and shots[0].intent and "asset_key" in shots[0].intent}
        alternate = upload_visuals(
            drive, folder, script, brand, episode["episode_id"], category=episode.get("category", ""),
            resume=True, include_short=False, long_only=True, extra_art=additional_art(scenes, shot_plans),
            skip_scene_ids=skipped, **({"base_intents": base_intents} if base_intents else {}),
        )
        files.update(list_files_in_folder(drive, folder))
    if audio_first and shot_plans is None:
        # On a Short-only resume, recover the actual base frames from the successful long render.
        # The Short may use its vertical art first, so a missing audit file is tolerable here.
        if STORYBOARD_FILE in files:
            saved = read_json(drive, STORYBOARD_FILE, folder)
            if saved.get("episode_id") == episode["episode_id"]:
                if cinematic.enabled(script):
                    Path(work_dir, STORYBOARD_FILE).write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
                    alternate = {f'{shot["scene_id"]}_{shot["intent_id"]}': shot["asset"]
                                 for shot in saved.get("shots", [])
                                 if shot.get("intent_id") and shot.get("asset") in files
                                 and Path(shot["asset"]).name == shot["asset"]}
                for scene in scenes:
                    name = saved.get("base_assets", {}).get(str(scene["scene_id"]))
                    if name in files:
                        scene["image_file"] = name
    names = {scene.get("image_file", f"scene_{index:03d}.jpg") for index, scene in enumerate(scenes, 1)
             if scene["scene_id"] not in skipped}
    for name in sorted(names | set(alternate.values())):
        if name not in files:
            if script.get("story_first") or audio_first and shot_plans is None:
                continue
            raise FileNotFoundError(f"Visual asset {name} is missing for {episode['episode_id']}.")
        try:
            download_file(drive, files[name], str(Path(work_dir, name)))
        except (HttpError, OSError, ValueError):
            if not script.get("story_first"):
                raise
            Path(work_dir, name).unlink(missing_ok=True)
    return alternate


def main():
    drive = get_drive_service()
    inputs = m2_input(drive, get_or_create_folder)
    if not inputs:
        print("No eligible buffered episode. Render skipped.")
        return

    state_id, buffer_id, archive_id, brand, (ep_folder_id, episode) = inputs
    receipt = episode.setdefault("youtube_upload", {})
    source = None
    review_enabled = review.review_required()
    fallback_review = review.review_voice_fallback()
    if review_enabled or fallback_review or receipt.get("approved_preview_sha256"):
        render, source = pending_review(drive, inputs)
        if not render:
            return
        if not (review_enabled or fallback_review):
            source = None
    print(f"Processing {episode['episode_id']}.")
    if receipt.get("short_status") in {"uploaded", "failed"}:
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)
        return

    script = episode["script"]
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
        bgm = tracks[0] if tracks else None
        primary_music = music_metadata(bgm)
        music_credit = bgm.credit if bgm else ""
        brand_clip_duration = sum(media_duration(path) for path in (intro_path, outro_path) if path)
        voice_paths, voice_provider, elevenlabs_voice_id = prepare_episode_voice(
            drive, files_map, episode, voice_cfg, work_dir,
            word_count=episode.get("word_count", 0) if not video_id else 0,
            brand_clip_duration=brand_clip_duration,
            episode_folder_id=ep_folder_id, include_outro=not video_id,
        )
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
                                          cast_enabled=cinematic.enabled(script))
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
        if not video_id:
            brand_ranges = [] if source else None
            music_mix["long"] = []
            runtime = {}
            try:
                final_mp4, srt_path, chapter_lines, long_music_credit = render_long_video(
                    render_episode, audio_paths, work_dir, intro_path, tracks, outro_path=outro_path, narrator=narrator,
                    sound_cache=SceneSoundCache(drive, state_id, work_dir), outro_voice=outro_voice, brand_ranges=brand_ranges,
                    music_report=music_mix["long"], sfx_report=sound_effects, duration_report=runtime,
                    voice_timing=voice_timing, card_cache=card_cache,
                    resolve_visuals=lambda plans: resolve_long_art(
                        drive, ep_folder_id, render_episode, brand, work_dir, files_map, plans,
                    ),
                )
            except DurationNeedsReview as error:
                plan = length_plan(script)
                episode["duration_review"] = {
                    **error.details, "profile": plan["profile"], "target_minutes": plan["target_minutes"],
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
            storyboard_path = Path(work_dir, STORYBOARD_FILE)
            upsert_bytes(drive, STORYBOARD_FILE, storyboard_path.read_bytes(), "application/json", ep_folder_id)
            if episode.pop("duration_review", None):
                upsert_json(drive, "episode.json", episode, ep_folder_id)
            levels["long"] = measure_mix(final_mp4)
            voice_mix["long"] = voice_details
            thumbnail_name = script.get("thumbnail_image_file") or "thumbnail_base.jpg"
            thumbnail_base = os.path.join(work_dir, thumbnail_name)
            download_file(drive, files_map[thumbnail_name], thumbnail_base)
            thumbnail = os.path.join(work_dir, "thumbnail.jpg")
            build_noir_thumbnail(thumbnail_base, thumbnail, episode["book_title"], episode["category"],
                                 script.get("thumbnail_hook"))
            title, description = long_upload_metadata(episode, brand, chapter_lines, title_credit=title_credit)
            long_metadata = {"title": title, "description": description,
                             "tags": script.get("tags", ["FolioCase", "Book Summary Hindi"]),
                             "music_credit": long_music_credit}
            if source:
                qa["episode.mp4"] = review.check_media(final_mp4, brand_ranges=brand_ranges)
                preview_media.update({"episode.mp4": final_mp4, CAPTIONS_FILE: srt_path, "thumbnail.jpg": thumbnail,
                                      review.MOBILE_THUMBNAIL: review.build_mobile_thumbnail(thumbnail, work_dir),
                                      STORYBOARD_FILE: str(storyboard_path)})
                preview_metadata["long"] = long_metadata
                preview_metadata["packaging"] = preview_packaging(drive, ep_folder_id, episode, brand, title, title_credit)
                preview_metadata["sound_effects"] = sound_effects
                if runtime:
                    preview_metadata["duration"] = runtime
            else:
                now = datetime.now(timezone.utc)
                publish_at = timestamp(next_long_slot(brand, read_json(drive, "history.json", state_id), now))
                upsert_bytes(drive, CAPTIONS_FILE, Path(srt_path).read_bytes(), "application/x-subrip", ep_folder_id)
                youtube = get_youtube_service()
                video_id = upload_video(youtube, final_mp4, publish_at=publish_at, **long_metadata)
                receipt.update(youtube_video_id=video_id, publish_at=publish_at, captions={"status": "pending"},
                           short_delay_hours=policy(brand)[2].total_seconds() / 3600)
                receipt["packaging"] = {
                    "title": title, "title_id": "default", "thumbnail_md5": review.file_digest(thumbnail),
                    "thumbnail_status": "pending",
                }
                if runtime:
                    receipt["duration"] = runtime
                receipt["background_music"] = primary_music
                receipt.setdefault("background_music_mix", {})["long"] = music_mix["long"]
                receipt["sound_effects"] = sound_effects
                record_narration(receipt, "long", voice_details, levels["long"])
                if cast_voices:
                    receipt["cinematic_cast_voices"] = cast_voices
                upsert_json(drive, "episode.json", episode, ep_folder_id)
                print(f"Uploaded long video {video_id}. Scheduled for {publish_at}.")
                add_long_video_details(youtube, receipt, thumbnail, srt_path, episode["category"])
                upsert_json(drive, "episode.json", episode, ep_folder_id)

        else:
            resolve_long_art(drive, ep_folder_id, render_episode, brand, work_dir, files_map)
        if youtube is None and not source:
            youtube = get_youtube_service()
        try:
            final_short = build_vertical_short(
                render_episode, files_map, drive, audio_paths, cta_path, work_dir, bgm, narrator=narrator,
                story_audio_paths=short_story_audio, card_cache=card_cache,
                **({"sound_cache": SceneSoundCache(drive, state_id, work_dir), "voice_timing": voice_timing}
                   if cinematic.enabled(script) else {}),
            )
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
            short_description = (
                f"{short_call_to_action(short_bridge, script)}\n\n"
                f"Book: {episode['book_title']} by {episode['author']}\n"
                f"#Shorts #FolioCase #BookSummaryHindi #{episode['category'].replace(' ', '')}"
            )
            short_metadata = {"title": short_title, "description": short_description,
                              "tags": script.get("tags", []) + ["Shorts", "FolioCase"], "music_credit": music_credit}
            if source:
                sample = str(Path(work_dir) / "voice_sample.mp3")
                ffmpeg("-i", audio_paths[0], "-t", "25", "-codec:a", "libmp3lame", sample)
                qa["short.mp4"] = review.check_media(final_short, short=True)
                preview_media.update({"short.mp4": final_short, "voice_sample.mp3": sample,
                                      SHORT_STORYBOARD_FILE: str(short_storyboard),
                                      "storyboard.jpg": review.build_storyboard(render_episode["script"]["scenes"], work_dir)})
                preview_metadata.update(
                    short=short_metadata, voice_provider=voice_provider, elevenlabs_voice_id=elevenlabs_voice_id,
                    background_music=primary_music, background_music_mix=music_mix,
                    narration=voice_mix, audio_mix=levels, voice_request=review.requested_voice(),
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
                review.save_preview(drive, ep_folder_id, episode, source, preview_media, preview_metadata, qa)
                return
            short_publish_at = timestamp(short_slot(brand, receipt["publish_at"], datetime.now(timezone.utc),
                                                 delay_hours=receipt.get("short_delay_hours")))
            short_id = upload_video(youtube, final_short, publish_at=short_publish_at, **short_metadata)
        except Exception as error:
            if source:
                raise
            print(f"[Warn] Short render/upload failed: {error}")
            receipt.update(short_video_id=None, short_publish_at=None, short_status="failed")
        else:
            receipt.update(short_video_id=short_id, short_publish_at=short_publish_at, short_status="uploaded")
            receipt.setdefault("background_music_mix", {})["short"] = music_mix["short"]
            record_narration(receipt, "short", voice_details, levels["short"])
        episode["status"] = "uploaded"
        upsert_json(drive, "episode.json", episode, ep_folder_id)
        if receipt.get("short_status") == "uploaded":
            announce_short_release(receipt)
        finalize_episode(drive, state_id, episode, ep_folder_id, buffer_id, archive_id)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--indic-worker", type=Path, help=argparse.SUPPRESS)
    mode.add_argument("--elevenlabs-voice", action="store_true", help="Prepare the selected episode's ElevenLabs audio.")
    mode.add_argument("--hf-voice-shard", type=int, choices=range(1, HF_VOICE_SHARDS + 1))
    mode.add_argument("--review-preflight", action="store_true", help="Determine whether M2 needs to render a preview.")
    parser.add_argument("--approve-preview", default="", help="Schedule the exact preview matching this approval code.")
    parser.add_argument("--mode", choices=("trial", "prod"), default="prod")
    parser.add_argument("--trial-episode", default="", help="Render an episode from the private trial folder.")
    parser.add_argument("--trial-art", choices=("reuse", "klein", "schnell", "dev", "cards"), default="reuse")
    parser.add_argument("--trial-scene", type=int, help="Render one scene privately in Long and Short formats.")
    parser.add_argument("--hf-voice-episode", default="", help="Generate missing HF tracks for this episode ID.")
    args = parser.parse_args()
    if not args.indic_worker:
        cost.start("m2", args.mode)
    if args.mode == "trial":
        if args.approve_preview or args.review_preflight or args.elevenlabs_voice or args.indic_worker or \
                args.hf_voice_shard is not None or args.hf_voice_episode:
            parser.error("Trial rendering has its own voice and preview path.")
        from trial_pipeline import render_trial
        render_trial(args.trial_episode.strip(), args.trial_art, args.trial_scene)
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
    else:
        main()
