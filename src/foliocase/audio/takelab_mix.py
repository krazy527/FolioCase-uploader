"""Mix aligned private scene stems and measure a lossless listening master."""

import json
import math
import subprocess

import numpy as np

from foliocase.audio import mastering


RATE = 48_000
CHANNELS = 2
CONTROL_HZ = 200
ATTACK_MS = 40
RELEASE_MS = 180
DUCK_DB = -5.5
DUCK_HZ = 2500
FADE_SECONDS = 1.5
PCM_ARGS = ("-f", "f32le", "-ar", str(RATE), "-ac", str(CHANNELS))


def ffmpeg(*args, data=None):
    try:
        return subprocess.run(["ffmpeg", "-nostdin", "-hide_banner", "-v", "error", "-xerror", "-y",
                               *map(str, args)], input=data, capture_output=True, check=True, timeout=300).stdout
    except subprocess.CalledProcessError as error:
        raise ValueError(f"FFmpeg audio processing failed. {error.stderr.decode(errors='replace').strip()}") from error


def read_audio(path, limit, *, extra_sample=False):
    """Decode a local first audio stream up to an exact 48 kHz sample boundary."""
    end = limit + int(extra_sample)
    raw = ffmpeg("-protocol_whitelist", "file,pipe", "-i", path, "-map", "0:a:0", "-vn",
                 "-af", f"aresample={RATE},atrim=end_sample={end}", *PCM_ARGS, "-")
    samples = np.frombuffer(raw, dtype="<f4").reshape(-1, CHANNELS).copy()
    if not len(samples) or not np.isfinite(samples).all():
        raise ValueError(f"{path.name} needs finite audio samples.")
    if len(samples) > limit:
        raise ValueError(f"{path.name} exceeds the allowed audio length of {limit} samples.")
    return samples


def write_stem(path, samples):
    ffmpeg(*PCM_ARGS, "-i", "pipe:0", "-c:a", "pcm_f32le", path,
           data=samples.astype("<f4", copy=False).tobytes())


def linear(db):
    return 10 ** (db / 20)


def control_envelope(voice):
    """Measure dry speech RMS in 5 ms blocks, with a smoothed activity threshold."""
    block = RATE // CONTROL_HZ
    # Scene boundaries are on a video frame, which need not be a multiple of 5 ms.
    remainder = len(voice) % block
    full = voice[:len(voice) - remainder].reshape(-1, block, CHANNELS)
    levels = np.sqrt(np.mean(full ** 2, axis=(1, 2)))
    if remainder:
        levels = np.append(levels, np.sqrt(np.mean(voice[-remainder:] ** 2)))
    activity = np.clip((20 * np.log10(np.maximum(levels, 1e-8)) + 45) / 15, 0, 1)
    attack = math.exp(-1000 / (ATTACK_MS * CONTROL_HZ))
    release = math.exp(-1000 / (RELEASE_MS * CONTROL_HZ))
    envelope = np.empty_like(activity)
    previous = 0.0
    for index, level in enumerate(activity):
        rate = attack if level >= previous else release
        previous = level + (previous - level) * rate
        envelope[index] = previous
    return envelope


def duck_melody(melody, envelope):
    """Attenuate the speech band of the melody while retaining the rest of its spectrum."""
    raw = ffmpeg(*PCM_ARGS, "-i", "pipe:0", "-af", f"bandpass=f={DUCK_HZ}:t=q:w=1.5",
                 *PCM_ARGS, "-", data=melody.astype("<f4", copy=False).tobytes())
    band = np.frombuffer(raw, dtype="<f4").reshape(-1, CHANNELS)
    delta = np.power(10, DUCK_DB * envelope / 20) - 1
    block = RATE // CONTROL_HZ
    gain = np.interp(np.arange(len(melody)), np.arange(len(delta)) * block, delta).astype(np.float32)
    return melody + band * gain[:, None]


def fade_tail(samples, length):
    if length:
        samples[-length:] *= np.linspace(1, 0, length, dtype=np.float32)[:, None]


def room_wet(voice, impulse):
    """Convolve only the authored window, using overlap-add and an exact-length wet return."""
    if not np.any(impulse):
        raise ValueError("A room impulse response must contain an audible reflection.")
    block = max(4096, len(impulse))
    size = 1 << (block + len(impulse) - 2).bit_length()
    response = np.fft.rfft(impulse, n=size, axis=0)
    wet = np.zeros_like(voice)
    for start in range(0, len(voice), block):
        chunk = voice[start:start + block]
        length = min(len(chunk) + len(impulse) - 1, len(voice) - start)
        spectrum = np.fft.rfft(chunk, n=size, axis=0)
        wet[start:start + length] += np.fft.irfft(spectrum * response, n=size, axis=0)[:length]
    fade_tail(wet, min(RATE // 50, len(wet)))
    return wet


def levels(samples):
    peak = float(np.max(np.abs(samples)))
    rms = float(np.sqrt(np.mean(samples ** 2, dtype=np.float64)))
    mono = float(np.sqrt(np.mean(np.mean(samples, axis=1) ** 2, dtype=np.float64)))
    db = lambda value: round(20 * math.log10(max(1e-8, value)), 2)
    return {"sample_peak_dbfs": db(peak), "rms_dbfs": db(rms), "mono_loss_db": max(0, round(db(rms) - db(mono), 2))}


def verify_wav(path, codec, samples):
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-show_entries",
                                     "stream=codec_name,sample_rate,channels,time_base,duration_ts",
                                     "-of", "json", str(path)], timeout=60)
    expected = {"codec_name": codec, "sample_rate": str(RATE), "channels": CHANNELS,
                "time_base": f"1/{RATE}", "duration_ts": samples}
    if json.loads(probe)["streams"] != [expected]:
        raise ValueError(f"{path.name} does not have the exact stereo 48 kHz sample count.")


def listening_master(source, target, samples, target_lufs, *, silent=False):
    loudness, peak = mastering.measure(source)
    measurable = samples >= int(.4 * RATE) and loudness >= mastering.SILENT_LUFS
    ceiling = mastering.LIMITER_CEILING_DB
    for renders in range(1, mastering.MAX_RENDERS + 1):
        gain = mastering.fit_gain(source, loudness, ceiling, target_lufs=target_lufs, sample_rate=RATE) if measurable else 0
        chain = mastering.master_filter(gain, ceiling, sample_rate=RATE)
        # WAV output is exact length even for scenes shorter than the limiter lookahead.
        ffmpeg("-i", source, "-map", "0:a:0", "-af", f"{chain},apad=whole_len={samples},atrim=end_sample={samples}",
               "-c:a", "pcm_s24le", target)
        actual_lufs, actual_peak = mastering.measure(target)
        if actual_peak <= mastering.TRUE_PEAK_CEILING:
            break
        ceiling = max(mastering.LOWEST_CEILING_DB, ceiling - (actual_peak - mastering.TRUE_PEAK_CEILING) - .3)
    verify_wav(target, "pcm_s24le", samples)
    if actual_peak > mastering.TRUE_PEAK_CEILING:
        raise ValueError("The listening master exceeds the true peak ceiling. Reduce the mix peaks and retry.")
    loss = max(0, round(loudness + gain - actual_lufs, 2)) if measurable else 0
    window = (-15.0, -13.0) if target_lufs == -14.0 else mastering.LOUDNESS_WINDOW
    status = "verified" if measurable and window[0] <= actual_lufs <= window[1] else "review_required"
    if silent:
        status = "silent"
    return {"status": status, "target_lufs": target_lufs, "loudness_window_lufs": list(window),
            "true_peak_ceiling_dbtp": mastering.TRUE_PEAK_CEILING,
            "input_lufs": loudness if measurable else None, "input_true_peak_dbtp": peak,
            "output_lufs": actual_lufs if measurable else None, "output_true_peak_dbtp": actual_peak,
            "gain_db": round(gain, 2), "limiter_ceiling_db": round(ceiling, 2), "limiter_loss_lu": loss,
            "renders": renders}
