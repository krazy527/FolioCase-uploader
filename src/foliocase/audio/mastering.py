"""Bring each finished cut to a streaming loudness without touching its mix.

Previews measured -16.5 to -19.5 LUFS, so they played quieter than other videos. After the Long and the Short are
assembled, the whole soundtrack gets one fixed gain and an oversampled peak limiter: the target is -13.5 LUFS
integrated (accepted between -15 and -12) with true peak at or below -1 dBTP. A fixed gain keeps every relation in
the mix (ducking, story-sound silences, the ending card) exactly as it was; only the loudest peaks are limited.

The gain is found on a decoded copy, then applied once to the original file, so the soundtrack is re-encoded once
(twice only when the encoder pushes a peak over the ceiling). A failed measurement or encode leaves the cut as it
was rendered and the report says why.
"""

import os
from pathlib import Path
import re
import subprocess
import tempfile

from foliocase.audio.speech_audio import PCM_RATE

MASTER_VERSION = 1
TARGET_LUFS = -13.5
LOUDNESS_WINDOW = (-15.0, -12.0)
TRUE_PEAK_CEILING = -1.0
LIMITER_CEILING_DB = -2.5  # sample peak at 4x oversampling; the AAC encoder adds a little overshoot on top
LOWEST_CEILING_DB = -4.0
MAX_GAIN_DB = 12.0
SKIP_TOLERANCE_LU = .5  # a cut already this close to the target with a safe peak is left untouched
FIT_TOLERANCE_LU = .1
MAX_FITS = 4
MAX_RENDERS = 2
MASTER_BITRATE = "192k"
SILENT_LUFS = -60.0
ERRORS = (OSError, ValueError, subprocess.SubprocessError)


def summary_value(stderr, label, unit):
    """A value from the summary FFmpeg's ebur128 filter prints at the end, or None."""
    summary = stderr.rsplit("Summary:", 1)[-1] if "Summary:" in stderr else ""
    match = re.search(rf"{label}:\s+(-?[\d.]+|-inf)\s+{unit}", summary)
    return None if not match or match[1] == "-inf" else float(match[1])


def measure(path, chain=""):
    """(integrated LUFS, true peak dBTP) of the first audio stream after an optional filter chain."""
    result = subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-i", str(path), "-map", "0:a:0",
         "-af", f"{chain + ',' if chain else ''}ebur128=peak=true", "-f", "null", "-"],
        capture_output=True, text=True, check=True, timeout=600,
    )
    loudness = summary_value(result.stderr, "I", "LUFS")
    peak = summary_value(result.stderr, "Peak", "dBFS")
    if loudness is None:
        raise ValueError("no loudness in the FFmpeg summary")
    return loudness, -120.0 if peak is None else peak


def master_filter(gain_db, ceiling_db=LIMITER_CEILING_DB, *, sample_rate=PCM_RATE):
    """Fixed gain, then a lookahead limiter at four times the sample rate so inter-sample peaks are caught."""
    return (f"aresample={4 * sample_rate},volume={gain_db:.2f}dB,"
            f"alimiter=limit={10 ** (ceiling_db / 20):.4f}:attack=1:release=50:level=false:latency=true,"
            f"aresample={sample_rate}")


def fit_gain(decoded, loudness, ceiling_db, *, target_lufs=TARGET_LUFS, sample_rate=PCM_RATE):
    """The gain that lands on the target after the limiter, found on the decoded soundtrack."""
    gain = target_lufs - loudness
    for _ in range(MAX_FITS):
        gain = max(-MAX_GAIN_DB, min(MAX_GAIN_DB, gain))
        fitted, _ = measure(decoded, master_filter(gain, ceiling_db, sample_rate=sample_rate))
        if abs(fitted - target_lufs) <= FIT_TOLERANCE_LU or gain >= MAX_GAIN_DB:
            break
        # The limiter takes some loudness with the peaks; ask for the difference.
        gain += target_lufs - fitted
    return max(-MAX_GAIN_DB, min(MAX_GAIN_DB, gain))


def render(source, target, gain_db, ceiling_db):
    subprocess.run(
        ["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(source),
         "-map", "0:v?", "-map", "0:a:0", "-c:v", "copy", "-af", master_filter(gain_db, ceiling_db),
         "-c:a", "aac", "-b:a", MASTER_BITRATE, "-ar", str(PCM_RATE), "-movflags", "+faststart", str(target)],
        check=True, timeout=900,
    )


def within_target(loudness, peak):
    return LOUDNESS_WINDOW[0] <= loudness <= LOUDNESS_WINDOW[1] and peak <= TRUE_PEAK_CEILING


def master_loudness(path):
    """Master the finished cut at ``path`` in place and return what was measured and done."""
    path = Path(path)
    report = {"version": MASTER_VERSION, "target_lufs": TARGET_LUFS}
    try:
        loudness, peak = measure(path)
    except ERRORS as error:
        print(f"[Warn] Loudness of {path.name} was not measured ({type(error).__name__}). "
              "Keeping the mix as rendered.", flush=True)
        return {**report, "status": "unmeasured", "reason": type(error).__name__}
    report.update(input_lufs=round(loudness, 2), input_true_peak_dbtp=round(peak, 2))
    if loudness < SILENT_LUFS:
        return {**report, "status": "silent"}
    if abs(loudness - TARGET_LUFS) <= SKIP_TOLERANCE_LU and peak <= TRUE_PEAK_CEILING:
        return {**report, "status": "within_target", "gain_db": 0.0}
    candidate = path.with_name(f"{path.stem}.mastered{path.suffix}")
    ceiling = LIMITER_CEILING_DB
    try:
        with tempfile.TemporaryDirectory(prefix="master_", dir=path.parent) as scratch:
            decoded = Path(scratch, "soundtrack.wav")
            subprocess.run(["ffmpeg", "-hide_banner", "-nostdin", "-loglevel", "error", "-y", "-i", str(path),
                            "-map", "0:a:0", "-c:a", "pcm_f32le", str(decoded)], check=True, timeout=300)
            for renders in range(1, MAX_RENDERS + 1):
                gain = fit_gain(decoded, loudness, ceiling)
                render(path, candidate, gain, ceiling)
                out_loudness, out_peak = measure(candidate)
                if out_peak <= TRUE_PEAK_CEILING or ceiling <= LOWEST_CEILING_DB or renders == MAX_RENDERS:
                    break
                # The encoder pushed a peak over the ceiling: lower the limiter by the overshoot and redo once.
                ceiling = max(LOWEST_CEILING_DB, ceiling - (out_peak - TRUE_PEAK_CEILING) - .3)
        os.replace(candidate, path)
    except ERRORS as error:
        candidate.unlink(missing_ok=True)
        print(f"[Warn] Loudness mastering of {path.name} failed ({type(error).__name__}). "
              "Keeping the mix as rendered.", flush=True)
        return {**report, "status": "failed", "reason": type(error).__name__}
    status = "mastered" if within_target(out_loudness, out_peak) else "outside_target"
    print(f"Mastered {path.name}: {loudness:.1f} → {out_loudness:.1f} LUFS, true peak {out_peak:.1f} dBTP "
          f"({gain:+.1f} dB, limiter {ceiling:.1f} dB, {renders} encode{'s' if renders > 1 else ''}).", flush=True)
    # Loudness the limiter took with the peaks; above about 3 LU the mix itself is too peaky and worth a listen.
    limiter_loss = max(0.0, loudness + gain - out_loudness)
    return {**report, "status": status, "gain_db": round(gain, 2), "limiter_ceiling_db": round(ceiling, 2),
            "limiter_loss_lu": round(limiter_loss, 2), "output_lufs": round(out_loudness, 2),
            "output_true_peak_dbtp": round(out_peak, 2), "encodes": renders}


HEAVY_LIMITING_LU = 3.0  # the limiter took this much loudness: the mix is peaky and worth a listen
MASTER_SUMMARY = ("status", "input_lufs", "output_lufs", "gain_db", "limiter_loss_lu", "reason")


def mastering_warnings(report):
    """Preview warnings from a mastering report: heavy limiting, or a cut left unmastered by a failure."""
    report = report if isinstance(report, dict) else {}
    warnings = []
    if (report.get("limiter_loss_lu") or 0) > HEAVY_LIMITING_LU:
        warnings.append("heavy_limiting")
    if report.get("status") in {"failed", "unmeasured"}:
        warnings.append("loudness_not_mastered")
    return warnings


def mastering_enabled():
    """On by default; ``FOLIOCASE_LOUDNESS_MASTER=off`` keeps cuts at their mixed level."""
    return os.environ.get("FOLIOCASE_LOUDNESS_MASTER", "").strip().lower() not in {"off", "0", "false", "no"}


def master_cut(path):
    if not mastering_enabled():
        return {"version": MASTER_VERSION, "status": "off"}
    return master_loudness(path)
