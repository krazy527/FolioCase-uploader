"""Render the FolioCase narrator artwork against phonetic cues from actual speech."""

import json
import math
import os
import subprocess
import tempfile
from bisect import bisect_right
from contextlib import contextmanager
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw


ASSETS = Path(__file__).resolve().parents[1] / "assets" / "narrator_preview"
FRAME_RATE = 25
SAMPLE_RATE = 22050
AVATAR_SIZE = (320, 316)
MOUTH_LANDMARKS = {"male": (0.500, 0.339, 0.102), "female": (0.508, 0.375, 0.104)}
# Width, opening relative to mouth width, and whether teeth show.
MOUTH_SHAPES = {
    "B": (0.90, 0.11, True),
    "C": (0.84, 0.21, True),
    "D": (0.91, 0.34, False),
    "E": (0.66, 0.28, False),
    "F": (0.46, 0.19, False),
    "G": (0.81, 0.13, True),
    "H": (0.77, 0.25, True),
}
EXPRESSION_MOTION = {
    "calm": (0.20, 1.1),
    "curious": (-1.25, 3.2),
    "reveal": (0.95, 3.7),
    "reflective": (-0.65, 1.8),
    "tense": (0.45, 1.0),
    "tender": (-0.45, 1.6),
}

AVATAR_NAMES = frozenset(MOUTH_LANDMARKS)
SHORT_AVATAR_SIZE = (212, 220)

@dataclass(frozen=True)
class Shot:
    end: float
    avatar: str
    expression: str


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
def portrait_poses(avatar, portrait_height):
    with Image.open(ASSETS / f"{avatar}.webp") as source:
        portrait = source.convert("RGBA")
    width, height = portrait.size
    x, y, mouth_width = MOUTH_LANDMARKS[avatar]
    x, y, mouth_width = x * width, y * height, mouth_width * width
    output_size = (round(width * portrait_height / height), portrait_height)
    poses = {"X": portrait.resize(output_size, Image.Resampling.LANCZOS)}
    for name, (width_ratio, opening, teeth) in MOUTH_SHAPES.items():
        sprite = portrait.copy()
        draw = ImageDraw.Draw(sprite)
        half = mouth_width * width_ratio / 2
        depth = mouth_width * opening
        draw.polygon(
            [(x - half, y), (x - half * .69, y - depth * .24), (x, y - depth * .33),
             (x + half * .69, y - depth * .24), (x + half, y), (x + half * .59, y + depth * .55),
             (x, y + depth * .77), (x - half * .59, y + depth * .55)],
            fill=(44, 17, 21, 255),
        )
        if teeth:
            draw.polygon(
                [(x - half * .69, y - depth * .12), (x, y - depth * .23), (x + half * .67, y - depth * .12),
                 (x + half * .55, y + depth * .07), (x, y + depth * .15), (x - half * .55, y + depth * .07)],
                fill=(205, 173, 155, 255),
            )
        poses[name] = sprite.resize(output_size, Image.Resampling.LANCZOS)
    return poses


@lru_cache(maxsize=128)
def posed_sprite(avatar, portrait_height, mouth, angle):
    poses = portrait_poses(avatar, portrait_height)
    sprite = poses.get(mouth, poses["X"])
    return sprite.rotate(angle, Image.Resampling.BICUBIC, expand=True) if angle else sprite


def avatar_frames(shots, cue_times, mouth_shapes, *, size=AVATAR_SIZE, fps=FRAME_RATE):
    shot_ends = [shot.end for shot in shots]
    for frame_number in range(math.ceil(shot_ends[-1] * fps)):
        now = frame_number / fps
        index = min(bisect_right(shot_ends, now), len(shots) - 1)
        shot = shots[index]
        start = shot_ends[index - 1] if index else 0
        cue = bisect_right(cue_times, now) - 1
        mouth = mouth_shapes[cue] if cue >= 0 else "X"
        tilt, lift = EXPRESSION_MOTION[shot.expression]
        pulse = max(0, math.sin(math.pi * min(1.0, (now - start) / 1.15)))
        motion = .4 * math.sin(now * 2.1)
        angle = round((motion + tilt * pulse) * 4) / 4
        sprite = posed_sprite(shot.avatar, size[1] - 10, mouth, angle)
        if index and shot.avatar != shots[index - 1].avatar and now - start < .12:
            sprite = sprite.copy()
            opacity = min(1.0, (now - start + 1 / fps) / .12)
            sprite.putalpha(sprite.getchannel("A").point(lambda value: round(value * opacity)))
        frame = Image.new("RGBA", size)
        frame.alpha_composite(sprite, ((frame.width - sprite.width) // 2,
                                       frame.height - sprite.height - round(lift * pulse + motion)))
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
    def __init__(self, name):
        self.name = name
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
                write_frames(args, avatar_frames(shots, starts, shapes, size=size, fps=fps))
            except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as error:
                self.enabled = False
                print(f"[Warn] Narrator avatar failed ({type(error).__name__}). Continuing without the overlay.",
                      flush=True)
                overlay = None
            yield overlay
