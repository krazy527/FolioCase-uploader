"""Shared artwork, cards and narrator overlays for Long and Short renders."""

import http.client
from itertools import groupby
import os
from pathlib import Path
import re
import shutil
import subprocess

from PIL import Image
from googleapiclient.errors import HttpError

from foliocase.video.caption_timing import speech_sentences
from foliocase.drafting import cinematic
from foliocase.video.documentary_cards import CardCache
from foliocase.services.drive_utils import download_file, upsert_bytes
from foliocase.editorial.editorial_review import source_excerpts
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER
from foliocase.video.media_tools import ffmpeg, format_ass_time
from foliocase.audio.narration_delivery import sentence_delivery
from foliocase.video.narrator_avatar import AVATAR_NAMES, NarratorAvatar, Shot, expression_for
from foliocase.audio.scene_sfx import CACHE_ERRORS, silence_ranges
from foliocase.audio.speech_providers import EDGE_NARRATOR, GEMINI_NARRATOR
from foliocase.audio.voice_catalog import CATALOG


NARRATOR_AVATARS_BY_VOICE = {
    **{voice["voice_ref"]: voice["gender"] for provider in CATALOG.values() for voice in provider["voices"]
       if voice.get("gender") in {"male", "female"}},
    "Rohit": "male",
    "Aman": "male",
    "Divya": "female",
    "Rani": "female",
}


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
        # The Long portrait rests on the bottom edge in every mode; the Short keeps it above captions and the
        # Shorts interface. dialogue_avatar is still accepted from callers but no longer lifts the portrait.
        x, y = ("W-w-74", "H-h-405") if short else ("W-w-22", "H-h")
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


def opening_voice_lift(seconds):
    """Lift only the opening speech, easing back to the normal mix over its final second."""
    if seconds < .05:
        return ""
    fade = min(1.2, seconds / 2)
    return (f",volume='if(isnan(t),1,1+0.58*clip(({seconds:.3f}-t)/{fade:.3f},0,1))':eval=frame"
            ",alimiter=limit=0.90:level=false:latency=true")


def voice_pauses(path, duration, *, scale=1.0):
    try:
        return [(max(0.0, start * scale), min(duration, end * scale))
                for start, end in silence_ranges(path, minimum=.12) if start * scale < duration]
    except CACHE_ERRORS as error:
        print(f"[Warn] Voice pause scan unavailable ({type(error).__name__}). Using estimated phrase timing.", flush=True)
        return []


def pool_artwork(scene, intent, work_dir):
    """Read only usable local files, falling back to the current speaker."""
    items = {item["visual_id"]: item for item in scene["visual_pool"]}
    for key in dict.fromkeys((intent["visual_id"], intent.get("speaker_visual_id"))):
        item = items.get(key)
        if not item or not item.get("image_file"):
            continue
        path = Path(work_dir, item["image_file"])
        try:
            with Image.open(path) as image:
                image.load()
        except (OSError, ValueError, SyntaxError):
            continue
        return path, item
    return None, None


def scene_artwork(scene, path, *, allow_card):
    if not allow_card:
        return path, None
    try:
        with Image.open(path) as image:
            image.load()
    except (OSError, ValueError, SyntaxError):
        from foliocase.trials.trial_pipeline import documentary_card

        reason = scene.get("art_fallback_reason") or "Scene artwork missing or unreadable"
        fallback = path.parent / f"local_scene_{scene['scene_id']:03d}.jpg"
        if not fallback.is_file():
            anchor = scene.get("visual_anchor") or next(iter(speech_sentences(scene["narration"])), "")
            fallback.write_bytes(documentary_card(scene["chapter"], anchor))
        return fallback, reason
    return path, None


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
