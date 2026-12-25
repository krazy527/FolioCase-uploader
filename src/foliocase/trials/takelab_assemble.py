"""Assemble a verified private TakeLab scene for playback and later preview review."""

import argparse
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

from foliocase.audio import mastering, takelab_mix
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER
from foliocase.trials import takelab_audio
from foliocase.trials.takelab import (FPS, SAMPLE_RATE, SAMPLES_PER_FRAME, file_manifest, fingerprint, read_json,
                                     sha256, verify_files, write_json)
from foliocase.video import render_settings
from foliocase.video.media_tools import require_media_tools
from foliocase.video.motion import takelab_assembly as media


VERSION = 1
MAIN_FILE = "preview.mp4"
SRT_TIME = re.compile(r"(\d{2,}):([0-5]\d):([0-5]\d),(\d{3})")


def locked_inputs(assembly, mix_path):
    data = takelab_audio.current_assembly(assembly)
    receipt = read_json(mix_path)
    request = receipt["request"]
    expected = {"version": takelab_audio.VERSION, "assembly_sha256": sha256(assembly),
                "bundle_sha256": data["bundle_sha256"], "voice_sha256": data["voice_sha256"], "frames": data["frames"],
                "fps": FPS, "sample_rate": SAMPLE_RATE, "samples": data["frames"] * SAMPLES_PER_FRAME}
    if (mix_path.name != "mix.json" or mix_path.parent.parent != assembly.parent / "audio"
            or fingerprint(request)[:24] != mix_path.parent.name
            or any(request.get(key) != value for key, value in expected.items())):
        raise ValueError("The mix receipt must belong to this exact reviewed assembly input.")
    takelab_audio.verify_mix(mix_path.parent, request)
    target = request["config"]["target_lufs"]
    if target not in (mastering.TARGET_LUFS, -14.0):
        raise ValueError("The mix receipt contains an unsupported mastering target.")
    takelab_mix.verify_wav(mix_path.with_name("premaster.wav"), "pcm_f32le", expected["samples"])
    return data, expected["assembly_sha256"], target


def valid_range(start, end, lower, upper):
    if type(start) is not int or type(end) is not int or not lower <= start < end <= upper:
        raise ValueError("Authored frame ranges must fit inside the selected shot or scene.")
    return start, end


def settings(path, data):
    source = Path(path).resolve() if path else None
    raw = read_json(source) if source else {}
    takelab_audio.fields(raw, ("titles", "outro", "captions", "allow_black", "latin_font", "hindi_font"), "assembly settings")
    root = source.parent if source else Path.cwd()
    assets = {}

    def register(key, name):
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Provide a local file for {key}.")
        asset = (root / name).resolve()
        if not asset.is_file():
            raise ValueError(f"Missing {key} file. {asset}")
        assets[key] = (asset, sha256(asset))

    shots = {item["shot"]: item for item in data["shots"] if item["kind"] == "motion"}
    titles = {}
    rows = raw.get("titles", [])
    if not isinstance(rows, list) or len(rows) > 5:
        raise ValueError("Use a list of up to five marked shots for literal titles.")
    for row in rows:
        takelab_audio.fields(row, ("shot", "text", "start_frame", "end_frame"), "title")
        shot_id, value = row.get("shot"), row.get("text")
        if not isinstance(shot_id, str) or shot_id not in shots or shot_id in titles:
            raise ValueError("Each title must identify a different approved motion shot.")
        if not isinstance(value, str) or not value.strip() or len(value) > 100 or any(ord(ch) < 32 for ch in value):
            raise ValueError("Title text must be one line of at most 100 characters.")
        shot = shots[shot_id]
        first, last = valid_range(row.get("start_frame", shot["start_frame"]), row.get("end_frame", shot["end_frame"]),
                                  shot["start_frame"], shot["end_frame"])
        hindi = bool(DEVANAGARI_LETTER.search(value))
        key = "hindi_font" if hindi else "latin_font"
        if key not in assets:
            default = render_settings.FONT_HINDI_PATH if hindi else render_settings.FONT_BOLD_PATH
            register(key, raw.get(key, default))
        titles[shot_id] = {"text": value, "start_frame": first, "end_frame": last, "font": key, "hindi": hindi}

    if "outro" in raw:
        outro = raw["outro"]
        takelab_audio.fields(outro, ("video", "audio"), "outro")
        register("outro_video", outro.get("video"))
        if "audio" in outro:
            register("outro_audio", outro["audio"])
    if "captions" in raw:
        register("captions", raw["captions"])
    allow_black = raw.get("allow_black", [])
    if not isinstance(allow_black, list) or any(not isinstance(row, list) or len(row) != 2 for row in allow_black):
        raise ValueError("allow_black must list intended pairs of scene start and end frames.")
    windows = [valid_range(*row, 0, data["frames"]) for row in allow_black]
    return {"assets": {key: digest for key, (_, digest) in assets.items()}, "titles": titles,
            "allow_black": [list(row) for row in sorted(windows)]}, {key: asset for key, (asset, _) in assets.items()}


def captions(source, target, frames):
    srt = source.read_text(encoding="utf-8-sig").strip()
    previous = -1
    cues = re.split(r"\n\s*\n", srt)
    for cue in cues:
        rows = cue.splitlines()
        times = rows[1].split(" --> ") if len(rows) >= 3 and rows[0].isdigit() else []
        matches = [SRT_TIME.fullmatch(value.strip()) for value in times]
        if len(matches) != 2 or not all(matches) or not any(line.strip() for line in rows[2:]):
            raise ValueError("Use a numbered UTF-8 SRT with valid timed text cues.")
        start, end = [sum(int(part) * scale for part, scale in zip(match.groups(), (3600000, 60000, 1000, 1)))
                      for match in matches]
        if not previous <= start < end or end * FPS > frames * 1000 + FPS:
            raise ValueError("SRT cues must be ordered and finish inside the authored scene.")
        previous = start
    shutil.copyfile(source, target)
    return len(cues)


def prepare_picture(assembly, data, choices, assets, scratch):
    plate = assembly.parents[2] / "input" / "picture.mp4"
    segments, rows = [], []
    allowed = list(choices["allow_black"])
    for index, item in enumerate(data["shots"]):
        start, end = item["start_frame"], item["end_frame"]
        frames = end - start
        prepared = scratch / f"part-{index:03d}.mp4"
        row = {"start_frame": start, "end_frame": end, "kind": item["kind"]}
        if item["kind"] == "preserved_card":
            media.conform_segment(plate, prepared, start=start, end=end)
            allowed.append((start, end))
            row.update(source_shot=item["source_shot"], operation="source_card_conformed")
        elif item["kind"] == "motion":
            shot = item["shot"]
            path = assembly.parent / item["picture"]
            if sha256(path) != item["picture_sha256"]:
                raise ValueError(f"Approved motion picture changed for {shot}.")
            row.update(shot=shot, picture_sha256=item["picture_sha256"], review_sha256=item["review_sha256"])
            title = choices["titles"].get(shot)
            if title:
                png = scratch / f"title-{index:03d}.png"
                media.render_title(png, title["text"], assets[title["font"]], hindi=title["hindi"])
                span = (png, title["start_frame"] - start, title["end_frame"] - start)
                media.conform_segment(path, prepared, end=frames, title=span)
                row.update(operation="title_composited", title=title)
            else:
                prepared = path
                row["operation"] = "approved_motion"
        else:
            raise ValueError("Unknown picture segment in the assembly handoff.")
        segments.append((prepared, frames))
        rows.append(row)
    return segments, rows, allowed


def verify_result(result, request):
    receipt = read_json(result / "receipt.json")
    expected = {MAIN_FILE, "captions.srt"} if "captions" in request["settings"]["assets"] else {MAIN_FILE}
    if receipt.get("request") != request or set(receipt.get("files", {})) != expected or receipt.get("status") != "verified":
        raise ValueError("The assembly receipt does not match this private delivery.")
    verify_files(result, receipt["files"])
    return receipt


def assemble(assembly, mix, settings_path=None):
    assembly, mix = Path(assembly).resolve(), Path(mix).resolve()
    data, assembly_sha, target_lufs = locked_inputs(assembly, mix)
    choices, assets = settings(settings_path, data)
    request = {"version": VERSION, "assembly_sha256": assembly_sha, "mix_sha256": sha256(mix), "settings": choices}
    result = assembly.parent / "assembly" / fingerprint(request)[:24]
    if not result.exists():
        result.parent.mkdir(exist_ok=True)
        premaster = mix.with_name("premaster.wav")
        source_bytes = sum((assembly.parent / row["picture"]).stat().st_size for row in data["shots"] if "picture" in row)
        input_bytes = source_bytes + premaster.stat().st_size + sum(path.stat().st_size for path in assets.values())
        if shutil.disk_usage(result.parent).free < 3 * input_bytes + 64 * 1024**2:
            raise ValueError("Available disk space is below the estimated assembly scratch requirement.")
        with tempfile.TemporaryDirectory(prefix=".assemble-", dir=result.parent) as directory:
            scratch = Path(directory)
            staged = scratch / "delivery"
            staged.mkdir()
            segments, rows, allowed = prepare_picture(assembly, data, choices, assets, scratch)
            if "outro_video" in assets:
                outro = scratch / "outro.mp4"
                frames = media.conform_segment(assets["outro_video"], outro)
                segments.append((outro, frames))
                rows.append({"kind": "outro", "start_frame": data["frames"], "end_frame": data["frames"] + frames,
                             "operation": "outro_conformed"})
                combined = scratch / "combined.wav"
                media.append_outro_audio(premaster, assets["outro_video"], assets.get("outro_audio"), combined, frames)
                premaster = combined
            picture = scratch / "picture.mp4"
            picture_report = media.join_picture(segments, picture, scratch)
            frames = picture_report["frames"]
            takelab_mix.verify_wav(premaster, "pcm_f32le", frames * SAMPLES_PER_FRAME)
            output = staged / MAIN_FILE
            audio_report = media.mux_master(picture, premaster, output, frames, target_lufs)
            black = media.black_intervals(output, allowed)
            output_files = [MAIN_FILE]
            cue_count = 0
            if "captions" in assets:
                cue_count = captions(assets["captions"], staged / "captions.srt", data["frames"])
                output_files.append("captions.srt")
            locked_inputs(assembly, mix)
            if sha256(assembly) != assembly_sha or sha256(mix) != request["mix_sha256"] or any(
                sha256(asset) != choices["assets"][key] for key, asset in assets.items()
            ):
                raise ValueError("An assembly input changed during export. Re-run with stable inputs.")
            write_json(staged / "receipt.json", {"request": request, "status": "verified", "fps": FPS,
                       "scene_frames": data["frames"], "segments": rows, "picture": picture_report, "audio": audio_report,
                       "black_intervals": black, "caption_cues": cue_count, "files": file_manifest(staged, output_files)})
            try:
                staged.rename(result)
            except OSError:
                if not result.is_dir():
                    raise
    verify_result(result, request)
    return result / "receipt.json"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("assembly", type=Path, help="Current reviewed motion assembly-input manifest")
    parser.add_argument("mix", type=Path, help="Verified mix.json from the same scene")
    parser.add_argument("--settings", type=Path, help="Optional authored titles, outro and SRT inputs")
    args = parser.parse_args()
    require_media_tools()
    try:
        print(assemble(args.assembly, args.mix, args.settings))
    except (OSError, ValueError, KeyError, subprocess.SubprocessError) as error:
        parser.exit(1, f"TakeLab assembly: {error}\n")


if __name__ == "__main__":
    main()
