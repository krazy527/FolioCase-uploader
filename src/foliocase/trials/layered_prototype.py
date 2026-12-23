"""Layered 2.5D prototype: one café scene built from separate layers instead of one still per shot.

Layers, back to front: a background plate with rain and a flickering lamp, two character cutouts that breathe,
blink, change expression and lip-sync when they speak, and a foreground of drifting dust and a vignette. A camera
pushes in, leans toward whoever is speaking and moves each layer by a different amount (parallax). A story sound
("the cup is set down") gets its own pause, a small camera jolt and a reaction from both characters. The corner
label types itself in with a typewriter tap per key. Everything runs on the CPU with Pillow and FFmpeg, as on a
GitHub Actions runner, and the run reports its render speed.

    PYTHONPATH=src python -m foliocase.trials.layered_prototype output/trials/layered

The artwork is the project's own (assets/narrator_preview). The voices are the Trial's neural Edge TTS voices with the
pipeline's voice processing (Madhur for the narrator and Kabir, Swara for Aanya); without a network they fall back to
eSpeak NG, which sounds robotic. In production the plate, cutouts and voices would come from the Story Bible, approved
portraits and the episode's narrator and cast.
"""

import argparse
import asyncio
import json
import math
import random
import shutil
import subprocess
import tempfile
import time
import wave
from array import array
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw, ImageFilter

from foliocase.audio.mastering import master_cut
from foliocase.audio.scene_sfx_synth import synthesize_effect
from foliocase.audio.speech_providers import synthesize_text
from foliocase.video.context_labels import schedule_label_sounds, write_context_ass
from foliocase.video.narrator_avatar import (
    ASSETS, EXPRESSIONS, add_gesture, command, ease, interpolate, mouth_cues, mouth_pose, posed_sprite, speech_energy,
)

WIDTH, HEIGHT, FPS = 1280, 720, 25
RATE = 22050
CHARACTER_HEIGHT = 520
OVERSCAN = 1.14  # the plate is larger than the frame so the camera can move inside it
PARALLAX = {"plate": .35, "characters": 1.0, "foreground": 1.45}
HOLD_SECONDS = 1.45  # the story sound's own moment
LABEL = {"kind": "time_place", "time": "2019", "place": "मुंबई", "text": "मुंबई, 2019", "language": "hi",
         "corner": "bottom_left", "start_seconds": .45, "end_seconds": 4.2}


@dataclass(frozen=True)
class Line:
    speaker: str  # "narrator", "male" or "female"
    expression: str
    text: str
    gesture: str = ""
    hold_after: float = .35
    story_sound: str = ""


SCRIPT = (
    Line("narrator", "calm", "मुंबई, बारिश की एक शाम। कबीर और आन्या एक पुराने कैफ़े में बैठे थे।"),
    Line("male", "curious", "आन्या, मुझे लगता है हमारा आइडिया सच में चल सकता है।"),
    Line("narrator", "calm", "आन्या ने चाय का कप मेज़ पर रख दिया।", hold_after=HOLD_SECONDS, story_sound="cup_set_down"),
    Line("female", "reveal", "तो फिर देर किस बात की? कल से शुरू करते हैं!", gesture="palm"),
    Line("narrator", "reflective", "और उस रात, एक नई कहानी शुरू हुई।", hold_after=.9),
)
# Same Edge settings as voice_catalog.json: the narrator Madhur, the character Madhur and Swara.
EDGE_VOICES = {"narrator": {"voice_id": "hi-IN-MadhurNeural", "rate": "+4%", "pitch": "-2Hz"},
               "male": {"voice_id": "hi-IN-MadhurNeural", "rate": "+0%", "pitch": "+5Hz"},
               "female": {"voice_id": "hi-IN-SwaraNeural", "rate": "+0%", "pitch": "+0Hz"}}
ESPEAK_VOICES = {"narrator": "hi", "male": "hi+m3", "female": "hi+f3"}
TRIM = ("silenceremove=start_periods=1:start_threshold=-50dB,areverse,"
        "silenceremove=start_periods=1:start_threshold=-50dB,areverse")
CHARACTERS = {"male": .30, "female": .71}  # horizontal centre of each character in the frame


def voice_line(line, raw, engine):
    """Speak one line: the Trial's Edge voice with the line's delivery tone, or eSpeak NG."""
    if engine == "edge":
        asyncio.run(synthesize_text(line.text, str(raw), EDGE_VOICES[line.speaker], "edge", line.expression))
    else:
        subprocess.run(command("espeak-ng", "-v", ESPEAK_VOICES[line.speaker], "-s", "140", "-w", raw, line.text),
                       check=True, timeout=30)


def synthesize_lines(work_dir, voices="edge"):
    """Voice each line and join them with their pauses. Returns the track, the timeline, its length and the voices.

    Edge needs a network; if any line fails, every line is voiced with eSpeak NG so the scene keeps one voice set.
    """
    engine = voices
    if engine == "edge":
        try:
            for index, line in enumerate(SCRIPT):
                voice_line(line, work_dir / f"line-{index}.raw.wav", "edge")
        except Exception as error:  # noqa: BLE001 - any provider failure falls back to the offline voice
            print(f"[Warn] Edge TTS unavailable ({type(error).__name__}). Using eSpeak NG placeholder voices.",
                  flush=True)
            engine = "espeak"
    timeline, frames, cursor = [], array("h"), .55
    frames.extend([0] * round(RATE * cursor))
    for index, line in enumerate(SCRIPT):
        raw, clip = work_dir / f"line-{index}.raw.wav", work_dir / f"line-{index}.wav"
        if engine == "espeak":
            voice_line(line, raw, "espeak")
        subprocess.run(command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", raw, "-ac", "1", "-ar", RATE,
                               "-af", TRIM, "-c:a", "pcm_s16le", clip), check=True, timeout=30)
        with wave.open(str(clip), "rb") as audio:
            samples = array("h", audio.readframes(audio.getnframes()))
        start = len(frames) / RATE
        frames.extend(samples)
        end = len(frames) / RATE
        timeline.append({"speaker": line.speaker, "expression": line.expression, "text": line.text,
                         "start_seconds": round(start, 3), "end_seconds": round(end, 3),
                         **({"gesture": line.gesture} if line.gesture else {}),
                         **({"story_sound": line.story_sound,
                             "sound_seconds": round(end + .45, 3)} if line.story_sound else {})})
        frames.extend([0] * round(RATE * line.hold_after))
    voice = work_dir / "voice.wav"
    with wave.open(str(voice), "wb") as audio:
        audio.setparams((1, 2, RATE, 0, "NONE", "not compressed"))
        audio.writeframes(frames.tobytes())
    return voice, timeline, len(frames) / RATE, engine


def lip_cues(voice, work_dir, energy):
    """Rhubarb's mouth shapes when it is installed; otherwise shapes that follow the speech level."""
    if shutil.which(command("rhubarb")[0]):
        try:
            return mouth_cues(voice, work_dir)
        except (OSError, subprocess.SubprocessError, ValueError, KeyError):
            pass
    shapes, times = [], []
    cycle = "BCDCEBDC"
    for frame, level in enumerate(energy):
        if frame % 3 == 0:
            times.append(frame / FPS)
            shapes.append(cycle[(frame // 3) % len(cycle)] if level > 0 else "X")
    return times, shapes


def plate():
    """The background: the right side of the café still, softened a little as if out of focus."""
    with Image.open(ASSETS / "scene.webp") as source:
        scene = source.convert("RGB")
    box = (640, 20, 1439, 20 + round(799 * 9 / 16))
    size = (round(WIDTH * OVERSCAN), round(HEIGHT * OVERSCAN))
    return scene.crop(box).resize(size, Image.Resampling.LANCZOS).filter(ImageFilter.GaussianBlur(1.3))


def vignette():
    mask = Image.new("L", (WIDTH // 4, HEIGHT // 4), 0)
    draw = ImageDraw.Draw(mask)
    for step in range(40):
        shade = round(150 * (1 - step / 40) ** 2)
        inset = step * 2
        draw.rectangle((inset, inset, WIDTH // 4 - inset, HEIGHT // 4 - inset), outline=shade)
    mask = mask.filter(ImageFilter.GaussianBlur(8)).resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR)
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (8, 6, 10, 0))
    layer.putalpha(mask)
    return layer


def glow(radius, color):
    size = radius * 2
    mask = Image.new("L", (size, size), 0)
    ImageDraw.Draw(mask).ellipse((radius * .35, radius * .35, size - radius * .35, size - radius * .35), fill=120)
    layer = Image.new("RGBA", (size, size), color)
    layer.putalpha(mask.filter(ImageFilter.GaussianBlur(radius * .32)))
    return layer


GRADE = (236, 206, 182)  # the café's warm, dim light on the cutouts


def scene_grade(sprite):
    """Light a cutout like its plate: warmer, a little darker, so it sits in the room instead of on it."""
    rgb = ImageChops.multiply(sprite.convert("RGB"), Image.new("RGB", sprite.size, GRADE))
    rgb.putalpha(sprite.getchannel("A"))
    return rgb


@lru_cache(maxsize=240)
def graded(name, height, mouth, brows, eye):
    return scene_grade(posed_sprite(name, height, mouth, brows, eye))


def turn_at(timeline, now):
    return next((row for row in timeline if row["start_seconds"] <= now < row["end_seconds"]), None)


def camera(now, duration, timeline):
    """Push in over the scene, lean toward the speaker, jolt at the story sound."""
    push = 1 + .055 * ease(now / duration)
    turn = turn_at(timeline, now)
    target = {"male": -26, "female": 26}.get(turn["speaker"] if turn else "", 0)
    previous = next((row for row in reversed(timeline) if row["end_seconds"] <= now and row["speaker"] != "narrator"), None)
    resting = {"male": -12, "female": 12}.get(previous["speaker"] if previous else "", 0)
    lean = target if turn and turn["speaker"] != "narrator" else resting
    shake_x = shake_y = 0.
    for row in timeline:
        if "sound_seconds" in row and 0 <= now - row["sound_seconds"] < .4:
            fade = 1 - (now - row["sound_seconds"]) / .4
            shake_x = 5 * fade * math.sin(now * 95)
            shake_y = 3 * fade * math.cos(now * 77)
    return push, lean, shake_x, shake_y


def character_state(name, now, timeline, energy_level, cues):
    """Mouth, brows, eye opening and gesture for one character at ``now``."""
    turn = turn_at(timeline, now)
    speaking = bool(turn and turn["speaker"] == name)
    own = [row for row in timeline if row["speaker"] == name and row["start_seconds"] <= now]
    expression = own[-1]["expression"] if own and now - own[-1]["end_seconds"] < 1.2 else "calm"
    # Both react to the story sound for a moment.
    if any("sound_seconds" in row and 0 <= now - row["sound_seconds"] < 1.1 for row in timeline):
        expression = "reveal"
    left, right, eye = EXPRESSIONS[expression]
    phase = 1.7 if name == "female" else 0.
    blink = max(0., 1 - abs(((now + phase) % 4.6) - 2.1) / .1)
    eye *= 1 - .9 * ease(blink)
    pose = mouth_pose(now, cues[0], cues[1], energy_level if speaking else 0.)
    mouth = tuple(round(value * 30) / 30 for value in pose)
    gesture = None
    if speaking and turn.get("gesture"):
        progress = (now - turn["start_seconds"] - .3) / 1.15
        if 0 <= progress < 1:
            gesture = (turn["gesture"], progress)
    return mouth, (round(left), round(right)), round(eye * 16) / 16, speaking, gesture


def rain_layer(now, rng_seed=7):
    layer = Image.new("RGBA", (420, 470), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    rng = random.Random(rng_seed)
    for _ in range(70):
        x0, speed, length = rng.uniform(0, 420), rng.uniform(380, 620), rng.uniform(14, 30)
        y = (rng.uniform(0, 470) + now * speed) % 470
        draw.line((x0, y, x0 - 3, y + length), fill=(190, 205, 225, 70), width=1)
    return layer


def dust(now):
    layer = Image.new("RGBA", (WIDTH, HEIGHT), (0, 0, 0, 0))
    draw = ImageDraw.Draw(layer)
    rng = random.Random(3)
    for _ in range(26):
        x = (rng.uniform(0, WIDTH) + now * rng.uniform(6, 18)) % WIDTH
        y = (rng.uniform(0, HEIGHT) - now * rng.uniform(3, 9)) % HEIGHT
        r = rng.uniform(1.2, 2.6)
        draw.ellipse((x - r, y - r, x + r, y + r), fill=(255, 226, 180, round(rng.uniform(35, 80))))
    return layer


def render_frames(timeline, duration, energy, cues, background):
    base_vignette = vignette()
    lamp = [glow(150, (255, 178, 90, 0))]
    for frame_number in range(math.ceil(duration * FPS)):
        now = frame_number / FPS
        push, lean, shake_x, shake_y = camera(now, duration, timeline)
        # Plate: zoom and move slowly (far away).
        # The plate is OVERSCAN times the frame; at push 1 the camera sees a frame-sized window of it.
        view_w, view_h = WIDTH / push, HEIGHT / push
        cx = background.width / 2 + (lean + shake_x) * PARALLAX["plate"]
        cy = background.height / 2 + shake_y * PARALLAX["plate"]
        cx = min(background.width - view_w / 2, max(view_w / 2, cx))
        cy = min(background.height - view_h / 2, max(view_h / 2, cy))
        box = (cx - view_w / 2, cy - view_h / 2, cx + view_w / 2, cy + view_h / 2)
        frame = background.resize((WIDTH, HEIGHT), Image.Resampling.BILINEAR, box=box).convert("RGBA")
        frame.alpha_composite(rain_layer(now), (40, 0))
        flicker = .82 + .18 * math.sin(now * 7.3) * math.sin(now * 2.1 + 1)
        light = lamp[0].copy()
        light.putalpha(light.getchannel("A").point(lambda value: round(value * flicker)))
        frame.alpha_composite(light, (-20 + round(lean * .35), 470))
        # Characters: full parallax, each with its own state.
        level = energy[frame_number] if frame_number < len(energy) else 0.
        for name, centre in CHARACTERS.items():
            mouth, brows, eye, speaking, gesture = character_state(name, now, timeline, level, cues)
            sprite = graded(name, CHARACTER_HEIGHT, mouth, brows, eye)
            if gesture:
                sprite = scene_grade(add_gesture(posed_sprite(name, CHARACTER_HEIGHT, mouth, brows, eye), name, *gesture))
            breathe = 2.2 * math.sin(math.tau * (now / 3.8 + (.4 if name == "female" else 0)))
            x = round(WIDTH * centre - sprite.width / 2 - lean * PARALLAX["characters"] * .6 + shake_x)
            y = round(HEIGHT - sprite.height + 34 + breathe + shake_y + (0 if speaking else 6))
            frame.alpha_composite(sprite, (x, y))
        # Foreground: dust and the vignette move most.
        frame.alpha_composite(dust(now + lean * .01), (0, 0))
        frame.alpha_composite(base_vignette)
        yield frame.convert("RGB").tobytes()


def mix_audio(work_dir, voice, timeline, duration):
    """Voice, the story sound in its pause, typewriter taps for the label and a quiet rain bed."""
    cup = work_dir / "cup.wav"
    synthesize_effect("cup_set_down", cup)
    label = dict(LABEL)
    (taps, tap_start, _), = schedule_label_sounds([label], work_dir, 44100, limit=1)
    sound_at = next(row["sound_seconds"] for row in timeline if "sound_seconds" in row)
    mixed = work_dir / "mix.wav"
    subprocess.run(command(
        "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", voice, "-i", cup, "-i", taps,
        "-f", "lavfi", "-i", f"anoisesrc=color=brown:amplitude=.5:duration={duration:.2f}",
        "-filter_complex",
        "[0:a]aresample=44100,aformat=channel_layouts=stereo[v];"
        f"[1:a]aresample=44100,aformat=channel_layouts=stereo,volume=3.2,adelay={round(sound_at * 1000)}:all=1[c];"
        f"[2:a]aresample=44100,aformat=channel_layouts=stereo,volume=3.0,adelay={round(tap_start * 1000)}:all=1[t];"
        "[3:a]aresample=44100,aformat=channel_layouts=stereo,highpass=f=300,lowpass=f=2400,volume=.06[r];"
        "[v][c][t][r]amix=inputs=4:duration=first:normalize=0,alimiter=limit=.9:level=false[mix]",
        "-map", "[mix]", "-c:a", "pcm_s16le", mixed), check=True, timeout=60)
    return mixed, label


def render(output_dir, voices="edge"):
    output_dir = Path(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="foliocase-layered-") as temp:
        work_dir = Path(temp)
        voice, timeline, duration, engine = synthesize_lines(work_dir, voices)
        energy = speech_energy(voice, FPS)
        cues = lip_cues(voice, work_dir, energy)
        audio, label = mix_audio(work_dir, voice, timeline, duration)
        write_context_ass(work_dir / "label.ass", [label])
        video = output_dir / "layered-prototype.mp4"
        encoder = command(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgb24",
            "-video_size", f"{WIDTH}x{HEIGHT}", "-framerate", FPS, "-i", "pipe:0", "-i", audio,
            "-vf", "ass=label.ass,format=yuv420p", "-map", "0:v", "-map", "1:a", "-c:v", "libx264", "-preset", "veryfast",
            "-crf", "20", "-c:a", "aac", "-b:a", "160k", "-shortest", video.resolve(),
        )
        background = plate()
        started = time.monotonic()
        frames = 0
        with subprocess.Popen(encoder, stdin=subprocess.PIPE, cwd=work_dir) as process:
            for frame in render_frames(timeline, duration, energy, cues, background):
                process.stdin.write(frame)
                frames += 1
            process.stdin.close()
            if process.wait() != 0:
                raise subprocess.CalledProcessError(process.returncode, encoder)
        seconds = time.monotonic() - started
        loudness = master_cut(video)
    stills = []
    speaking = [row for row in timeline if row["speaker"] != "narrator"]
    sound = next((row["sound_seconds"] for row in timeline if "sound_seconds" in row), duration / 2)
    moments = (1.2, speaking[0]["start_seconds"] + .8 if speaking else duration / 3, sound + .15,
               speaking[-1]["start_seconds"] + .9 if speaking else duration * .8)
    for at in (min(duration - .1, moment) for moment in moments):
        still = output_dir / f"frame-{at:05.2f}.png"
        subprocess.run(command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-ss", f"{at:.2f}", "-i", video,
                               "-frames:v", "1", still), check=True, timeout=30)
        stills.append(still.name)
    per_frame = seconds / max(1, frames)
    report = {
        "video": video.name, "duration_seconds": round(duration, 2), "frames": frames,
        "render_seconds": round(seconds, 1), "seconds_per_frame": round(per_frame, 4),
        "estimated_minutes_for_12_minute_episode": round(per_frame * 12 * 60 * FPS / 60, 1),
        "lip_sync": "rhubarb" if shutil.which(command("rhubarb")[0]) else "speech level",
        "voices": "Edge TTS (Madhur, Swara)" if engine == "edge" else "eSpeak NG placeholder",
        "timeline": timeline, "label": {key: label[key] for key in ("text", "start_seconds", "end_seconds")},
        "loudness": loudness, "stills": stills,
    }
    (output_dir / "layered-prototype.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                                        encoding="utf-8")
    print(f"Layered prototype: {frames} frames in {seconds:.1f}s ({per_frame * 1000:.0f} ms per frame); "
          f"a 12-minute episode at this speed renders in about {report['estimated_minutes_for_12_minute_episode']} min.",
          flush=True)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("output", type=Path, nargs="?", default=Path("output/trials/layered"))
    parser.add_argument("--voices", choices=("edge", "espeak"), default="edge",
                        help="Neural Edge TTS voices (needs a network) or offline eSpeak NG placeholders.")
    args = parser.parse_args()
    render(args.output, args.voices)


if __name__ == "__main__":
    main()
