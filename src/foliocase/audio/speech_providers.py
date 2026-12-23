"""Local and direct speech providers and PCM preparation."""

import asyncio
import base64
from functools import lru_cache
import json
import os
from pathlib import Path
import tempfile
import time
import urllib.error
import urllib.request

import edge_tts

from foliocase.video.caption_timing import speech_sentences
from foliocase.video.media_tools import ffmpeg
from foliocase.audio.narration_delivery import COLD_OPEN_TONE, DELIVERY, STORY_TONES, sentence_pause
from foliocase.audio.story_sounds import hold_pieces, sentence_holds, split_sentence
from foliocase.audio.speech_audio import (
    GTTS_VOICE_MASTER, InvalidSpeechError, PCM_RATE, VOICE_MASTER, trim_speech_edges, write_joined_voice,
)
from foliocase.audio.voice_catalog import default_narrator, edge_settings


INDIC_MODEL = "ai4bharat/indic-parler-tts"
GEMINI_TTS_MODEL = "gemini-3.8-flash-lite-tts"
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
    **{tone: DELIVERY[tone].hint for tone in ("reveal", "tender", "firm", "urgent", "whisper",
                                               "mystery", "danger", "horror", "tragedy", "discovery")},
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
    "mystery": (-6, -2), "danger": (6, -2), "horror": (-10, -4), "tragedy": (-10, -3), "discovery": (2, 4),
}
EDGE_HINT_TONES = {
    **{setting.hint: tone for tone, setting in DELIVERY.items()},
    **{hint: tone for tone, hint in INDIC_LINE_STYLES.items()},
}
MAX_SPEECH_CHUNK_WORDS = 42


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


def speech_chunks(text, max_words=MAX_SPEECH_CHUNK_WORDS, *, sentence_styles=(), tone=None, holds=(),
                  min_hold_words=1):
    """Provider requests as (text, pause after in ms, line style). A story-sound hold ends a request after its
    anchor and becomes the pause before the next one, unless that request would have fewer than
    ``min_hold_words`` words (Indic Parler cannot voice a single word reliably); that hold is then skipped and
    the sound falls back to an overlay."""
    chunks = []
    current = []
    current_style = ""
    pause = 0
    sentences = speech_sentences(text)
    cuts = sentence_holds(sentences, holds) if holds else {}
    for index, sentence in enumerate(sentences):
        style = sentence_styles[index] if sentence_styles else ""
        for part, hold in split_sentence(sentence, cuts[index]) if index in cuts else ((sentence, 0),):
            words = part.split()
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
            if hold and len(current) < min_hold_words:
                print(f"[Warn] Story-sound hold after “{part}” skipped: too short for one request.", flush=True)
                hold = 0
            if hold:
                chunks.append((" ".join(current), hold, current_style))
                current, pause = [], 0
                continue
            # Only the story tones slow Edge and Indic pauses; book scenes keep their existing chunks.
            pause = sentence_pause(part, tone if tone in STORY_TONES else None)
    if current:
        chunks.append((" ".join(current), 0, current_style))
    if not chunks:
        raise ValueError("Narration is empty")
    return chunks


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


async def synthesize_text(text, audio_path, voice_cfg, provider="indic", delivery="", *,
                          chapter_style="", line_styles=(), holds=()):
    # Gemini takes one request per scene and receives its line instructions separately; a story-sound hold
    # splits it, and each piece then keeps only the scene style.
    hook_hint = DELIVERY[COLD_OPEN_TONE].hint
    use_line_styles = provider == "indic" or (provider == "edge" and any(line_styles))
    if provider == "gemini":
        chunks = [(piece, ms, "") for piece, ms in hold_pieces(text, holds)] if holds else [(text, 0, "")]
        if len(chunks) > 1:
            line_styles = ()
    else:
        chunks = speech_chunks(text, sentence_styles=line_styles if use_line_styles else (), tone=delivery,
                               holds=holds, min_hold_words=2 if provider == "indic" else 1)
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


def edge_delivery_voice_settings(rate, pitch, tone):
    speed, frequency = EDGE_DELIVERY_ADJUSTMENTS.get(tone, (0, 0))
    return f"{int(rate[:-1]) + speed:+d}%", f"{int(pitch[:-2]) + frequency:+d}Hz"


def log_provider_failure(provider, error):
    reason = f"HTTP {error.code}" if isinstance(error, urllib.error.HTTPError) else type(error).__name__
    print(f"[Warn] {provider} narration failed ({reason}).", flush=True)
