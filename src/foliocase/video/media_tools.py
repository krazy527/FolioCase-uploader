"""FFmpeg, FFprobe and media timing helpers."""

import json
import math
from pathlib import Path
import re
import subprocess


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
