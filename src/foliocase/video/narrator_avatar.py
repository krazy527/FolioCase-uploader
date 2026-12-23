"""Render the FolioCase narrator artwork against phonetic cues from actual speech."""

import json
import math
import os
import subprocess
import sys
import tempfile
import wave
from array import array
from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw

from foliocase import REPO_ROOT


ASSETS = REPO_ROOT / "assets" / "narrator_preview"
AVATAR_EDIT_VERSION = 5
FRAME_RATE = 25
SAMPLE_RATE = 22050
AVATAR_SIZE = (320, 316)
# Facial coordinates in the original 585 × 640 portraits.
MOUTH_LANDMARKS = {"male": (291, 218, 60), "female": (296, 242, 61)}
EYES = {"male": ((247, 149, 124), (322, 149, 124)),
        "female": ((249, 167, 147), (335, 167, 148))}
# Relative lip width, jaw opening and upper teeth visibility for Rhubarb's visemes.
MOUTH_SHAPES = {
    "X": (1.00, 0.00, 0.00),
    "A": (0.92, 0.00, 0.00),
    "B": (0.96, 0.09, 0.44),
    "C": (0.87, 0.22, 0.46),
    "D": (0.94, 0.36, 0.38),
    "E": (0.71, 0.27, 0.00),
    "F": (0.52, 0.17, 0.00),
    "G": (0.89, 0.10, 0.75),
    "H": (0.83, 0.21, 0.32),
}
# Brow lifts in portrait pixels, followed by relative eye opening.
EXPRESSIONS = {
    "calm": (0, 0, 1.0),
    "curious": (5, 2, 1.05),
    "reveal": (5, 5, 1.12),
    "reflective": (0, 2, .89),
    "tense": (-3, -2, .91),
    "tender": (2, 1, .94),
}

AVATAR_NAMES = frozenset(MOUTH_LANDMARKS)
SHORT_AVATAR_SIZE = (212, 220)

@dataclass(frozen=True)
class Shot:
    end: float
    avatar: str | None
    expression: str
    speaking: bool = True


EXPRESSION_ALIASES = {"tearful": "tender", "firm": "tense", "urgent": "tense",
                      "whisper": "tense", "chuckle": "curious", "hmm": "reflective", "cold_open": "reveal",
                      "mystery": "curious", "danger": "tense", "horror": "tense", "tragedy": "tender",
                      "discovery": "reveal"}


def expression_for(tone):
    if not isinstance(tone, str):
        return "calm"
    expression = EXPRESSION_ALIASES.get(tone, tone)
    return expression if expression in EXPRESSIONS else "calm"


def command(tool, *args):
    return [os.environ.get(tool.upper().replace("-", "_"), tool), *map(str, args)]


def mouth_cues(audio, work_dir):
    cues_path = work_dir / "mouth-cues.json"
    subprocess.run(
        command("rhubarb", "--quiet", "--threads", "2", "--recognizer", "phonetic",
                "--exportFormat", "json", "--output", cues_path, audio),
        check=True, timeout=90,
    )
    cues = json.loads(cues_path.read_text(encoding="utf-8"))["mouthCues"]
    return [cue["start"] for cue in cues], [cue["value"] for cue in cues]


@lru_cache(maxsize=4)
def portrait_base(avatar, height):
    with Image.open(ASSETS / f"{avatar}.webp") as source:
        portrait = source.convert("RGBA")
    return portrait.resize((round(portrait.width * height / portrait.height), height), Image.Resampling.LANCZOS)


def ease(amount):
    amount = min(1., max(0., amount))
    return amount * amount * (3 - 2 * amount)


def interpolate(before, after, weight):
    return tuple(a + (b - a) * weight for a, b in zip(before, after, strict=True))


def speech_energy(audio, fps):
    """Measure clean speech in short windows at the video frame times."""
    with wave.open(str(audio), "rb") as source:
        if source.getnchannels() != 1 or source.getsampwidth() != 2:
            raise ValueError("Avatar audio must be mono 16-bit PCM")
        rate = source.getframerate()
        samples = array("h", source.readframes(source.getnframes()))
    if sys.byteorder != "little":
        samples.byteswap()
    levels = []
    for frame in range(math.ceil(len(samples) * fps / rate)):
        center = min(len(samples) - 1, (frame + .5) * rate / fps)
        start, end = max(0, round(center - rate * .032)), round(center + rate * .032)
        window = samples[start:end]
        levels.append(math.sqrt(sum(value * value for value in window) / len(window)))
    active = sorted(level for level in levels if level >= 120)
    reference = max(550, active[int((len(active) - 1) * .8)] if active else 550)
    return [min(1., .36 + .64 * math.sqrt(level / reference)) if level >= 105 else 0. for level in levels]


def mouth_pose(now, cue_times, mouth_shapes, level):
    if level <= 0 or not cue_times:
        return MOUTH_SHAPES["X"]
    cue = bisect_right(cue_times, now) - 1
    current = MOUTH_SHAPES.get(mouth_shapes[cue], MOUTH_SHAPES["X"]) if cue >= 0 else MOUTH_SHAPES["X"]
    # Anticipate the next shape briefly without extending a transient vowel.
    if cue + 1 < len(cue_times):
        upcoming = cue_times[cue + 1]
        onset = max(cue_times[cue] if cue >= 0 else 0., upcoming - .047)
        if onset < now < upcoming:
            target = MOUTH_SHAPES.get(mouth_shapes[cue + 1], MOUTH_SHAPES["X"])
            current = interpolate(current, target, ease((now - onset) / (upcoming - onset)))
    width, opening, teeth = current
    return width, opening * level, teeth * level


def warp_vertical(patch, source_rows, target_rows):
    """Move the inside of a facial patch while pinning its perimeter."""
    width, _ = patch.size
    columns = ((0, 0), (int(width * .22), 1), (int(width * .78), 1), (width, 0))
    mesh = []
    for (left, left_weight), (right, right_weight) in zip(columns, columns[1:]):
        for index, (top, bottom) in enumerate(zip(target_rows, target_rows[1:])):
            if bottom <= top or right <= left:
                continue
            source_top, source_bottom = source_rows[index:index + 2]
            mesh.append(((left, top, right, bottom), (
                left, top + (source_top - top) * left_weight,
                left, bottom + (source_bottom - bottom) * left_weight,
                right, bottom + (source_bottom - bottom) * right_weight,
                right, top + (source_top - top) * right_weight,
            )))
    return patch.transform(patch.size, Image.Transform.MESH, mesh, Image.Resampling.BICUBIC)


def pose_eyes(sprite, avatar, scale, brows, eye_open):
    for (x, eye, brow), lift in zip(EYES[avatar], brows, strict=True):
        if abs(eye_open - 1) >= .04:
            top, bottom = round((eye - 12) * scale), round((eye + 13) * scale)
            center = round(eye * scale) - top
            half = max(2, round(5.7 * scale))
            compressed = max(1, round(half * eye_open))
            box = (round((x - 24) * scale), top, round((x + 24) * scale), bottom)
            patch = warp_vertical(sprite.crop(box), (0, center - half, center + half, bottom - top),
                                  (0, center - compressed, center + compressed, bottom - top))
            sprite.paste(patch, box[:2])
        shift = round(lift * scale)
        if shift:
            top, bottom = round((brow - 14) * scale), round((brow + 11) * scale)
            center = round(brow * scale) - top
            box = (round((x - 29) * scale), top, round((x + 29) * scale), bottom)
            patch = warp_vertical(sprite.crop(box), (0, center, bottom - top), (0, center - shift, bottom - top))
            sprite.paste(patch, box[:2])


def lip_contour(x, y, half, rise, fall):
    upper = [(x + half * edge, y - rise * math.sqrt(max(0., 1 - edge * edge)))
             for edge in (step / 12 for step in range(-12, 13))]
    lower = [(x + half * edge, y + fall * math.sqrt(max(0., 1 - edge * edge)))
             for edge in (step / 12 for step in range(12, -13, -1))]
    return upper + lower


def pose_mouth(sprite, avatar, scale, pose):
    width, opening, teeth = pose
    if opening < .023:
        return
    x, y, span = (value * scale for value in MOUTH_LANDMARKS[avatar])
    half, depth = span * width * .43, span * opening * .70
    box = (round(x - span * .70), round(y - span * .24), round(x + span * .70), round(y + span * .60))
    patch = sprite.crop(box)
    if width < .88:
        # Pull the original corners inward for an O or U so the closed mouth
        # artwork does not show as a straight line around a rounded vowel.
        middle, edge = round(x) - box[0], round(span * .47)
        narrowed = max(1, round(edge * width))
        patch = warp_vertical(patch.transpose(Image.Transpose.TRANSPOSE),
                              (0, middle - edge, middle + edge, patch.width),
                              (0, middle - narrowed, middle + narrowed, patch.width)).transpose(Image.Transpose.TRANSPOSE)
    seam = round(y) - box[1]
    patch = warp_vertical(patch, (0, seam, min(patch.height - 1, seam + 2), patch.height),
                          (0, max(1, seam - round(depth * .21)),
                           min(patch.height - 1, seam + 2 + round(depth * .65)), patch.height))
    sprite.paste(patch, box[:2])
    draw = ImageDraw.Draw(sprite)
    draw.polygon(lip_contour(x, y + depth * .08, half, max(.8, depth * .25), depth * .69), fill=(56, 28, 29, 255))
    if teeth > .16 and depth >= 2:
        draw.polygon(lip_contour(x, y, half * .70, depth * .10, depth * min(.33, teeth * .64)),
                     fill=(201, 171, 147, 255))
    if depth > span * .12 and teeth < .28:
        draw.polygon(lip_contour(x, y + depth * .62, half * .34, depth * .13, depth * .15), fill=(119, 59, 63, 255))


@lru_cache(maxsize=180)
def posed_sprite(avatar, portrait_height, mouth, brows, eye_open):
    height = portrait_height * 2
    base = portrait_base(avatar, height)
    sprite = base.copy()
    pose_eyes(sprite, avatar, height / 640, brows, eye_open)
    pose_mouth(sprite, avatar, height / 640, mouth)
    sprite.putalpha(base.getchannel("A"))
    return sprite.resize((sprite.width // 2, portrait_height), Image.Resampling.LANCZOS)


def gesture_schedule(shots):
    """Keep gestures occasional and tied to an expressive speaking turn."""
    gestures = []
    available = 1.5
    start = 0.
    for shot in shots:
        kind = {"curious": "palm", "reveal": "palm", "reflective": "think"}.get(shot.expression)
        at = max(start + .65, available)
        duration = 1.45 if kind == "think" else 1.15
        if shot.avatar and shot.speaking and kind and shot.end - at >= duration + .4:
            gestures.append((at, at + duration, shot.avatar, kind))
            available = at + 10.
        start = shot.end
    return gestures


@lru_cache(maxsize=8)
def gesture_sprite(avatar, kind, height):
    path = ASSETS / f"{avatar}-{kind}.webp"
    if not path.is_file():
        return None
    with Image.open(path) as source:
        return source.convert("RGBA").resize((round(source.width * height / source.height), height),
                                              Image.Resampling.LANCZOS)


def add_gesture(sprite, avatar, kind, progress):
    height_ratio = .47 if kind == "think" else .34
    arm = gesture_sprite(avatar, kind, round(sprite.height * height_ratio))
    if arm is None:
        return sprite
    reach = ease(progress / .36) * ease((1 - progress) / .32)
    if reach <= 0:
        return sprite
    width, height = sprite.size
    if kind == "think":
        anchor_x, anchor_y = width * .17, height * (1.01 - .33 * reach)
        touch = min(1., max(0., (progress - .36) / .32))
        angle = -33 + 50 * reach + 1.7 * math.sin(math.tau * touch) * math.sin(math.pi * touch)
    else:
        anchor_x, anchor_y = width * .14, height * (1.08 - .17 * reach)
        angle = -38 + 45 * reach
    theta = math.radians(angle)
    cos, sin = math.cos(theta), math.sin(theta)
    # Rotate the cutout around the elbow so the sleeve stays attached to the body.
    offset_x = arm.width * .23 - cos * anchor_x + sin * anchor_y
    offset_y = arm.height * .88 - sin * anchor_x - cos * anchor_y
    overlay = arm.transform(sprite.size, Image.Transform.AFFINE, (cos, -sin, offset_x, sin, cos, offset_y),
                            Image.Resampling.BICUBIC)
    if reach < .45:
        overlay.putalpha(overlay.getchannel("A").point(lambda pixel: round(pixel * (reach / .45))))
    result = sprite.copy()
    result.alpha_composite(overlay)
    return result


def avatar_frames(shots, cue_times, mouth_shapes, *, size=AVATAR_SIZE, fps=FRAME_RATE, energy=None):
    if not shots:
        return
    shot_ends = [shot.end for shot in shots]
    gestures = gesture_schedule(shots)
    gesture_index = 0
    for frame_number in range(math.ceil(shot_ends[-1] * fps)):
        now = frame_number / fps
        index = min(bisect_right(shot_ends, now), len(shots) - 1)
        shot = shots[index]
        frame = Image.new("RGBA", size)
        if shot.avatar is None:
            yield frame.tobytes()
            continue
        start = shot_ends[index - 1] if index else 0
        level = 1. if energy is None else energy[frame_number] if frame_number < len(energy) else 0.
        pose = mouth_pose(now + .5 / fps, cue_times, mouth_shapes, level if shot.speaking else 0.)
        mouth = tuple(round(value * 30) / 30 for value in pose)
        before = shots[index - 1].expression if index and shots[index - 1].avatar == shot.avatar else "calm"
        left, right, eye = interpolate(EXPRESSIONS[expression_for(before)], EXPRESSIONS[expression_for(shot.expression)],
                                       ease((now - start) / .24))
        blink = max(0., 1 - abs((now % 10.3) - 2.35) / .105, 1 - abs((now % 10.3) - 7.7) / .105)
        eye *= 1 - .90 * ease(blink)
        sprite = posed_sprite(shot.avatar, size[1] - 10, mouth, (round(left), round(right)), round(eye * 16) / 16)
        while gesture_index < len(gestures) and now >= gestures[gesture_index][1]:
            gesture_index += 1
        if gesture_index < len(gestures):
            at, end, avatar, kind = gestures[gesture_index]
            if at <= now < end and avatar == shot.avatar:
                sprite = add_gesture(sprite, avatar, kind, (now - at) / (end - at))
        if index and shot.avatar != shots[index - 1].avatar and now - start < .12:
            sprite = sprite.copy()
            opacity = min(1.0, (now - start + 1 / fps) / .12)
            sprite.putalpha(sprite.getchannel("A").point(lambda value: round(value * opacity)))
        frame.alpha_composite(sprite, ((frame.width - sprite.width) // 2, frame.height - sprite.height))
        yield frame.tobytes()


def write_frames(args, frames):
    with subprocess.Popen(args, stdin=subprocess.PIPE) as encoder:
        try:
            for frame in frames:
                encoder.stdin.write(frame)
            encoder.stdin.close()
        except BrokenPipeError:
            pass
        if encoder.wait() != 0:
            raise subprocess.CalledProcessError(encoder.returncode, args)


class NarratorAvatar:
    def __init__(self, name, voice_avatars=None):
        self.name = name
        self.voice_avatars = voice_avatars or {}
        self.enabled = True

    @contextmanager
    def track(self, audio_path, shots, work_dir, *, pace=1.0, short=False):
        if not self.enabled or not shots:
            yield None
            return
        with tempfile.TemporaryDirectory(prefix="avatar_", dir=work_dir) as temp:
            directory = Path(temp)
            audio = directory / "voice.wav"
            overlay = directory / "overlay.mov"
            size, fps = (SHORT_AVATAR_SIZE, 24) if short else (AVATAR_SIZE, FRAME_RATE)
            tempo = () if short else ("-af", f"atempo={pace:.6f}")
            try:
                subprocess.run(
                    command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", audio_path,
                            "-vn", *tempo, "-ac", "1", "-ar", SAMPLE_RATE, audio),
                    check=True, timeout=30,
                )
                starts, shapes = mouth_cues(audio, directory)
                args = command(
                    "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo",
                    "-pixel_format", "rgba", "-video_size", f"{size[0]}x{size[1]}",
                    "-framerate", fps, "-i", "pipe:0", "-c:v", "qtrle", "-threads", "1",
                    "-pix_fmt", "argb", overlay,
                )
                write_frames(args, avatar_frames(shots, starts, shapes, size=size, fps=fps,
                                                 energy=speech_energy(audio, fps)))
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
                self.enabled = False
                print(f"[Warn] Narrator avatar failed ({type(error).__name__}). Continuing without the overlay.",
                      flush=True)
                overlay = None
            yield overlay
