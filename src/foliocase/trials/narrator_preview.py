"""Render a short FolioCase avatar preview from voice audio."""

import argparse
import math
import subprocess
import tempfile
import wave
from dataclasses import dataclass
from pathlib import Path

from foliocase.video.narrator_avatar import (
    ASSETS, AVATAR_SIZE, EXPRESSIONS, FRAME_RATE, SAMPLE_RATE,
    Shot, avatar_frames, command, mouth_cues, speech_energy, write_frames,
)


MAX_SECONDS = 30
DEMO_LINES = (
    ("male", "calm", "सोचिए, आपने एक ऐप बनाया। दोस्त ने कहा, आइडिया अच्छा है।"),
    ("male", "curious", "लेकिन क्या वह इसे सच में खरीदेगा? यह पता कैसे चलेगा?"),
    ("female", "reveal", "असली टेस्ट तब शुरू होता है, जब आप उसकी पुरानी आदतों के बारे में पूछते हैं।"),
    ("female", "reflective", "उसकी कहानी सुनिए। जवाब उसके किए हुए काम में मिलेगा।"),
)


@dataclass(frozen=True)
class Clip:
    audio: Path
    avatar: str
    expression: str = "calm"


def demo_clips(work_dir, avatar):
    clips = []
    for index, (speaker, expression, text) in enumerate(DEMO_LINES):
        speaker = speaker if avatar == "both" else avatar
        audio = work_dir / f"demo-{index}.wav"
        voice = "hi+f3" if speaker == "female" else "hi+m3"
        subprocess.run(command("espeak-ng", "-v", voice, "-s", "139", "-w", audio, text), check=True, timeout=30)
        clips.append(Clip(audio, speaker, expression))
    return clips


def combine_audio(clips, output, work_dir):
    shots = []
    elapsed = 0
    with wave.open(str(output), "wb") as joined:
        joined.setparams((1, 2, SAMPLE_RATE, 0, "NONE", "not compressed"))
        for index, clip in enumerate(clips):
            remaining = MAX_SECONDS * SAMPLE_RATE - elapsed
            if remaining <= 0:
                break
            segment = work_dir / f"segment-{index}.wav"
            subprocess.run(
                command("ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", clip.audio, "-vn",
                        "-t", f"{remaining / SAMPLE_RATE:.6f}", "-ac", "1", "-ar", SAMPLE_RATE,
                        "-c:a", "pcm_s16le", segment),
                check=True, timeout=40,
            )
            with wave.open(str(segment), "rb") as reader:
                frames = reader.readframes(remaining)
            if not frames:
                continue
            joined.writeframes(frames)
            elapsed += len(frames) // 2
            shots.append(Shot(elapsed / SAMPLE_RATE, clip.avatar, clip.expression))
    if not shots:
        raise ValueError("The preview needs a playable voice track.")
    return shots


def render_preview(clips, output, side="right"):
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="foliocase-narrator-") as temp:
        work_dir = Path(temp)
        audio = work_dir / "voice.wav"
        shots = combine_audio(clips, audio, work_dir)
        cue_times, shapes = mouth_cues(audio, work_dir)
        x = "W-w-22" if side == "right" else "22"
        graph = (
            "[1:v]scale=1280:720:force_original_aspect_ratio=increase,crop=1280:720,setsar=1[scene];"
            "[2:a]showfreqs=s=58x58:mode=bar:fscale=log:ascale=sqrt:rate=25:colors=0xef4444,"
            "scale=464:58:flags=neighbor,format=rgba,drawgrid=w=8:h=ih:t=1:c=black,"
            "colorkey=black:0.02:0,colorchannelmixer=aa=0.78[wave];"
            "[scene][wave]overlay=x=(W-w)/2:y=H-h-18[with_wave];"
            f"[with_wave][0:v]overlay=x={x}:y=H-h:format=auto,format=yuv420p[video]"
        )
        args = command(
            "ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "rawvideo", "-pixel_format", "rgba",
            "-video_size", f"{AVATAR_SIZE[0]}x{AVATAR_SIZE[1]}", "-framerate", FRAME_RATE, "-i", "pipe:0",
            "-loop", "1", "-framerate", FRAME_RATE, "-i", ASSETS / "scene.webp", "-i", audio,
            "-filter_complex_threads", "2", "-filter_complex", graph, "-map", "[video]", "-map", "2:a",
            "-t", f"{shots[-1].end:.6f}", "-c:v", "libx264", "-threads:v", "2", "-preset", "veryfast",
            "-crf", "21", "-c:a", "aac", "-b:a", "96k", "-movflags", "+faststart", output,
        )
        write_frames(args, avatar_frames(shots, cue_times, shapes, energy=speech_energy(audio, FRAME_RATE)))
        print(f"{output} ({shots[-1].end:.1f}s, {len(shapes)} mouth cues)")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    source = parser.add_mutually_exclusive_group()
    source.add_argument("--audio", type=Path, help="Existing speech audio from any voice provider.")
    source.add_argument("--drive-audio-id", help="File ID of an existing Google Drive voice track.")
    parser.add_argument("--avatar", choices=("male", "female", "both"), default="both")
    parser.add_argument("--side", choices=("left", "right"), default="right")
    parser.add_argument("--expression", choices=tuple(EXPRESSIONS), default="calm")
    parser.add_argument("--output", type=Path, default=Path("output/narrator-preview.mp4"))
    args = parser.parse_args()
    if (args.audio or args.drive_audio_id) and args.avatar == "both":
        parser.error("Choose male or female for a single existing audio track.")

    with tempfile.TemporaryDirectory(prefix="foliocase-preview-input-") as temp:
        work_dir = Path(temp)
        audio = args.audio
        if args.drive_audio_id:
            from foliocase.services.drive_utils import download_file, get_drive_service

            audio = work_dir / "drive-voice"
            download_file(get_drive_service(), args.drive_audio_id, str(audio))
        clips = [Clip(audio, args.avatar, args.expression)] if audio else demo_clips(work_dir, args.avatar)
        render_preview(clips, args.output, args.side)


if __name__ == "__main__":
    main()
