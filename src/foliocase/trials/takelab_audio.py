"""Mix a reviewed private TakeLab scene and save its Phase 5 audio handoff."""

import argparse
import math
from pathlib import Path
import subprocess
import tempfile
import wave

import numpy as np

from foliocase.audio import mastering, takelab_mix as audio
from foliocase.trials import takelab_motion
from foliocase.trials.takelab import (FPS, SAMPLE_RATE, SAMPLES_PER_FRAME, file_manifest, fingerprint,
                                     pcm_samples, read_json, sha256, verify_files, write_json)
from foliocase.video.media_tools import require_media_tools


VERSION = 1
BEDS = {"melody": -18.0, "rhythm": -18.0, "ambience": -27.0}
FILES = ("voice.wav", "foley.wav", "melody.wav", "rhythm.wav", "ambience.wav", "room.wav",
         "premaster.wav", "master_audio.wav")


def fields(row, allowed, label):
    if not isinstance(row, dict) or set(row) - set(allowed):
        raise ValueError(f"Unexpected fields in TakeLab audio {label}.")


def gain_db(value, name):
    if type(value) not in (int, float) or not -60 <= value <= 0 or not math.isfinite(value):
        raise ValueError(f"{name} must be a gain from -60 to 0 dB.")
    return float(value)


def timed_input(root, row, frames, default_gain):
    fields(row, ("file", "start_frame", "end_frame", "gain_db"), "track")
    name = row.get("file")
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Each audio track needs a local file.")
    path = (root / name).resolve()
    if not path.is_file():
        raise ValueError(f"Audio file is missing: {path}.")
    start, end = row.get("start_frame", 0), row.get("end_frame", frames)
    if type(start) is not int or type(end) is not int or not 0 <= start < end <= frames:
        raise ValueError("Audio track frame ranges must fit inside the private scene.")
    return path, {"sha256": sha256(path), "start_sample": start * SAMPLES_PER_FRAME,
                  "end_sample": end * SAMPLES_PER_FRAME, "gain_db": gain_db(row.get("gain_db", default_gain), name)}


def settings(path, frames):
    source = Path(path).resolve() if path else None
    options = read_json(source) if source else {}
    fields(options, ("target_lufs", "foley_gain_db", "duck_melody", "beds", "rooms"), "settings")
    target = options.get("target_lufs", mastering.TARGET_LUFS)
    if target not in (mastering.TARGET_LUFS, -14.0) or type(target) not in (int, float):
        raise ValueError("Use the FolioCase -13.5 LUFS target or the proposed -14 LUFS comparison.")
    duck = options.get("duck_melody", True)
    if type(duck) is not bool:
        raise ValueError("duck_melody must be a JSON boolean.")
    choices = options.get("beds", {})
    fields(choices, BEDS, "beds")
    rooms = options.get("rooms", [])
    if not isinstance(rooms, list):
        raise ValueError("rooms must be a list of authored impulse-response windows.")
    root = source.parent if source else Path.cwd()
    beds = {role: timed_input(root, row, frames, BEDS[role]) for role, row in choices.items()}
    rooms = sorted((timed_input(root, row, frames, -18.0) for row in rooms),
                   key=lambda track: track[1]["start_sample"])
    if any(left[1]["end_sample"] > right[1]["start_sample"] for left, right in zip(rooms, rooms[1:])):
        raise ValueError("Authored room windows must not overlap.")
    config = {"target_lufs": float(target), "foley_gain_db": gain_db(options.get("foley_gain_db", -12.0), "Foley"),
              "duck_melody": duck, "beds": {role: row for role, (_, row) in beds.items()},
              "rooms": [row for _, row in rooms]}
    return config, beds, rooms


def current_assembly(path):
    if path != takelab_motion.assembly_input(path.with_name("plan.json")):
        raise ValueError("Select the current reviewed TakeLab assembly-input manifest.")
    data = read_json(path)
    if data["fps"] != FPS or data["sample_rate"] != SAMPLE_RATE or audio.RATE != SAMPLE_RATE:
        raise ValueError("The assembly handoff must use 24 fps and 48 kHz audio.")
    end = 0
    for item in data["shots"]:
        if item["start_frame"] != end or item["end_frame"] <= end:
            raise ValueError("The assembly handoff must cover a continuous private scene.")
        end = item["end_frame"]
    if end <= 0 or end != data["frames"]:
        raise ValueError("The assembly frame total and shot ranges disagree.")
    return data


def locked_pcm(path, samples, digest):
    if sha256(path) != digest or pcm_samples(path) != samples:
        raise ValueError(f"{path.name} does not match the locked WAV digest and sample count.")
    with wave.open(str(path), "rb") as reader:
        raw = reader.readframes(samples)
    if len(raw) != samples * 4:
        raise ValueError(f"{path.name} has a truncated PCM payload.")
    return np.frombuffer(raw, dtype="<i2").reshape(-1, 2).astype(np.float32) / 32768


def foley_stem(folder, shots, stem, gain):
    cues = []
    for item in shots:
        if "foley" not in item:
            continue
        start, end = (item[key] * SAMPLES_PER_FRAME for key in ("start_frame", "end_frame"))
        if item["foley_start_sample"] != start:
            raise ValueError("Approved Foley must start on its locked shot boundary.")
        track = locked_pcm(folder / item["foley"], end - start, item["foley_sha256"])
        stem[start:end] = track * audio.linear(gain)
        cues.append({"shot": item["shot"], "start_sample": start, "end_sample": end,
                     "sha256": item["foley_sha256"], "review_sha256": item["foley_review_sha256"]})
    return cues


def render_mix(stage, path, data, config, beds, rooms):
    total = data["frames"] * SAMPLES_PER_FRAME
    voice = locked_pcm(path.parents[2] / "input" / "voice.wav", total, data["voice_sha256"])
    premaster = voice.copy()
    stem = np.zeros_like(voice)
    cues = foley_stem(path.parent, data["shots"], stem, config["foley_gain_db"])
    measurements = {"voice": audio.levels(voice), "foley": audio.levels(stem)}
    audio.write_stem(stage / "voice.wav", voice)
    audio.write_stem(stage / "foley.wav", stem)
    premaster += stem

    duck = "melody" in beds and config["duck_melody"]
    envelope = audio.control_envelope(voice) if duck else None
    for role in BEDS:
        stem.fill(0)
        if role in beds:
            source, row = beds[role]
            start, end = row["start_sample"], row["end_sample"]
            track = audio.read_audio(source, end - start)
            track *= audio.linear(row["gain_db"])
            if role in {"melody", "rhythm"}:
                audio.fade_tail(track, min(int(audio.FADE_SECONDS * SAMPLE_RATE), len(track) // 2))
            stem[start:start + len(track)] = track
            if role == "melody" and duck:
                stem[:] = audio.duck_melody(stem, envelope)
                stem[start + len(track):] = 0
        measurements[role] = audio.levels(stem)
        audio.write_stem(stage / f"{role}.wav", stem)
        premaster += stem

    stem.fill(0)
    for source, row in rooms:
        start, end = row["start_sample"], row["end_sample"]
        impulse = audio.read_audio(source, 2 * SAMPLE_RATE, extra_sample=True)
        stem[start:end] = audio.room_wet(voice[start:end], impulse) * audio.linear(row["gain_db"])
    measurements["room"] = audio.levels(stem)
    audio.write_stem(stage / "room.wav", stem)
    premaster += stem
    measurements["premaster"] = audio.levels(premaster)
    source, master = stage / "premaster.wav", stage / "master_audio.wav"
    audio.write_stem(source, premaster)
    report = audio.listening_master(source, master, total, config["target_lufs"], silent=not np.any(premaster))
    warnings = []
    if measurements["premaster"]["mono_loss_db"] > 5:
        warnings.append("Premaster loses more than 5 dB RMS when folded to mono.")
    if report["limiter_loss_lu"] > mastering.HEAVY_LIMITING_LU:
        warnings.append("The limiter removes more than 3 LU from this scene. Review the mix peaks.")
    for name in FILES[:-1]:
        audio.verify_wav(stage / name, "pcm_f32le", total)
    return {"foley": cues, "levels": measurements, "listening_master": report, "warnings": warnings,
            "melody_duck": {"enabled": duck, "control_hz": audio.CONTROL_HZ, "center_hz": audio.DUCK_HZ,
                            "attack_ms": audio.ATTACK_MS, "release_ms": audio.RELEASE_MS, "depth_db": audio.DUCK_DB}}


def verify_mix(folder, request):
    receipt = read_json(folder / "mix.json")
    files = receipt.get("files", {})
    if receipt.get("request") != request or set(files) != set(FILES):
        raise ValueError("The TakeLab mix receipt does not match this assembly input and settings.")
    verify_files(folder, files)
    return receipt


def mix(assembly, config_path=None):
    """Recheck exact approved motion and Foley, then publish one verified audio revision."""
    path = Path(assembly).resolve()
    data = current_assembly(path)
    config, beds, rooms = settings(config_path, data["frames"])
    request = {"version": VERSION, "assembly_sha256": sha256(path), "bundle_sha256": data["bundle_sha256"],
               "voice_sha256": data["voice_sha256"], "frames": data["frames"], "fps": FPS, "sample_rate": SAMPLE_RATE,
               "samples": data["frames"] * SAMPLES_PER_FRAME, "config": config}
    result = path.parent / "audio" / fingerprint(request)[:24]
    if not result.exists():
        result.parent.mkdir(exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".mix-", dir=result.parent) as scratch:
            stage = Path(scratch) / "result"
            stage.mkdir()
            report = render_mix(stage, path, data, config, beds, rooms)
            current_assembly(path)
            if sha256(path) != request["assembly_sha256"] or any(
                sha256(source) != row["sha256"] for source, row in [*beds.values(), *rooms]
            ):
                raise ValueError("A reviewed or authored input changed during mixing. Run the mix again.")
            write_json(stage / "mix.json", {"request": request, **report, "files": file_manifest(stage, FILES)})
            try:
                stage.rename(result)
            except OSError:
                if not result.is_dir():
                    raise
    verify_mix(result, request)
    return result / "mix.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path, help="Current assembly-input JSON printed by the motion stage")
    parser.add_argument("--settings", type=Path, help="Optional authored stems, room windows and comparison target")
    args = parser.parse_args()
    require_media_tools()
    try:
        print(mix(args.assembly, args.settings))
    except (OSError, ValueError, KeyError, wave.Error, subprocess.SubprocessError) as error:
        parser.exit(1, f"TakeLab audio: {error}\n")


if __name__ == "__main__":
    main()
