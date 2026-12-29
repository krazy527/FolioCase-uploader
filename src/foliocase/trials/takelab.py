"""Export a private FolioCase scene and verify its offline TakeLab picture candidate."""

import argparse
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import wave

from foliocase.video.media_tools import ffmpeg, require_media_tools


OUTPUT_ROOT = Path("output/trials/takelab")
VERSION = 1
FPS = 24
SAMPLE_RATE = 48_000
SAMPLES_PER_FRAME = SAMPLE_RATE // FPS
MAX_SECONDS = 240
WIDTH, HEIGHT = 1280, 720
INPUT_FILES = ("episode.json", "voice.wav", "picture.mp4")


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def fingerprint(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False).encode("utf-8")).hexdigest()


def read_json(path):
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError(f"Expected a JSON object in {path.name}.")
    return data


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def pcm_samples(path):
    with wave.open(str(path), "rb") as audio:
        if (audio.getnchannels(), audio.getsampwidth(), audio.getframerate()) != (2, 2, SAMPLE_RATE):
            raise ValueError("The TakeLab voice must be 48 kHz stereo PCM.")
        return audio.getnframes()


def verify_picture(path, frames, *, silent):
    args = ["ffprobe", "-v", "error", "-count_frames", "-show_entries",
            "stream=codec_type,width,height,avg_frame_rate,nb_read_frames,pix_fmt", "-of", "json", str(path)]
    streams = json.loads(subprocess.check_output(args, text=True, timeout=300))["streams"]
    video = next((row for row in streams if row["codec_type"] == "video"), {})
    actual = tuple(video.get(key) for key in ("width", "height", "avg_frame_rate", "nb_read_frames", "pix_fmt"))
    if actual != (WIDTH, HEIGHT, f"{FPS}/1", str(frames), "yuv420p"):
        raise ValueError(f"{path.name} does not match the expected {frames}-frame TakeLab picture: {actual}.")
    if silent and len(streams) != 1:
        raise ValueError(f"{path.name} must contain only the picture stream.")


def verify_files(folder, files):
    if not isinstance(files, dict) or not files:
        raise ValueError("TakeLab artifact manifest has no file inventory.")
    for name, expected in files.items():
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*", name):
            raise ValueError(f"Invalid TakeLab artifact name: {name!r}.")
        path = folder / name
        if (not isinstance(expected, dict) or not path.is_file() or path.stat().st_size != expected.get("bytes")
                or sha256(path) != expected.get("sha256")):
            raise ValueError(f"TakeLab checksum or size mismatch for {name}.")


def file_manifest(folder, names):
    return {name: {"bytes": (folder / name).stat().st_size, "sha256": sha256(folder / name)} for name in names}


def bundle_plan(bundle):
    plan = read_json(bundle / "render_plan.json")
    source = plan.get("source") or {}
    expected = set(INPUT_FILES)
    if source.get("animation_cut") in {"long", "short"} and source.get("picture_sha256") is None:
        expected.remove("picture.mp4")
    if (plan.get("version") != VERSION or plan.get("revision") != fingerprint(source)
            or set(plan.get("files", {})) != expected):
        raise ValueError("Invalid TakeLab Trial bundle manifest.")
    verify_files(bundle / "input", plan["files"])
    return plan


def map_native_shots(native_plan, native_fps, scene_id):
    if type(native_fps) is not int or native_fps < 1 or native_plan.get("scene_id") != scene_id:
        raise ValueError("The native shot plan does not match the selected scene.")
    native_end = 0
    mapped_end = 0
    shots = []
    for row in native_plan["shots"]:
        end = row["end_frame"]
        if row["start_frame"] != native_end or type(end) is not int or end <= native_end:
            raise ValueError("The native shot plan has a gap or invalid duration.")
        mapped = (end * FPS + native_fps - 1) // native_fps
        if mapped <= mapped_end:
            raise ValueError("A FolioCase shot is shorter than one TakeLab frame.")
        shots.append({"number": row["number"], "source_start_frame": native_end, "source_end_frame": end,
                      "start_frame": mapped_end, "end_frame": mapped,
                      "start_sample": mapped_end * SAMPLES_PER_FRAME, "end_sample": mapped * SAMPLES_PER_FRAME})
        intent = row.get("intent") or {}
        shots[-1].update(framing=row.get("framing") or "", visual_prompt=intent.get("visual_prompt") or "",
                         visual_id=intent.get("visual_id") or "", character_ids=intent.get("character_ids") or [],
                         card=bool(row.get("card")))
        native_end, mapped_end = end, mapped
    if not shots or native_end != native_plan["frames"]:
        raise ValueError("The native shot plan does not cover the scene.")
    return mapped_end, shots


def export_scene(episode, scene_id, voice, picture, *, output_root=OUTPUT_ROOT, native_plan=None, native_fps=None,
                 preview_tempo=None, animation_cut=None):
    """Export only the selected scene's supplied picture and dry voice, with an immutable local manifest."""
    episode_id = episode.get("episode_id", "")
    if not isinstance(episode_id, str) or not re.fullmatch(r"ep_[A-Za-z0-9_-]+_p[1-9][0-9]*", episode_id):
        raise ValueError("Use a saved FolioCase episode.json with a valid episode ID.")
    if type(scene_id) is not int or scene_id < 1:
        raise ValueError("Select one positive scene number.")
    scenes = (episode.get("script") or {}).get("scenes", ())
    selected = [scene for scene in scenes if scene.get("scene_id") == scene_id]
    if len(selected) != 1:
        raise ValueError(f"The saved episode must contain exactly one scene numbered {scene_id}.")
    scene = selected[0]
    text = str(scene.get("visual_prompt") or scene.get("narration") or "").replace("\0", "").strip()[:1600]
    if not text:
        raise ValueError("The selected scene needs a visual prompt or narration.")
    voice = Path(voice).resolve()
    picture = Path(picture).resolve() if picture is not None else None
    if picture is None and animation_cut is None:
        raise ValueError("A TakeLab Trial source needs a picture.")
    sources = {"version": VERSION, "episode_id": episode_id, "scene_id": scene_id, "scene_sha256": fingerprint(scene),
               "voice_sha256": sha256(voice), "picture_sha256": sha256(picture) if picture is not None else None,
               "native_plan_sha256": fingerprint(native_plan), "native_fps": native_fps, "keyframe_hints": 1}
    if preview_tempo is not None:
        sources["drive_preview_tempo"] = preview_tempo
    if animation_cut is not None:
        if animation_cut not in {"long", "short"} or native_plan is None:
            raise ValueError("Animated cuts need a timed Long or Short shot plan.")
        sources["animation_cut"] = animation_cut
        if any("storyboard" in row.get("animation", {}) for row in native_plan["shots"]):
            from foliocase.trials.takelab_storyboard import VERSION as STORYBOARD_VERSION

            sources["storyboard_version"] = STORYBOARD_VERSION
    revision = fingerprint(sources)
    folder = Path(output_root).resolve() / episode_id / f"scene-{scene_id}" / revision[:24]
    if folder.exists():
        if bundle_plan(folder)["revision"] != revision:
            raise ValueError("TakeLab bundle revision conflict.")
        return folder

    frames, shots = map_native_shots(native_plan, native_fps, scene_id) if native_plan is not None else (None, [])
    visual_people = {item.get("visual_id"): item.get("character_ids") or [] for item in scene.get("visual_pool") or []}
    for shot in shots:
        shot["character_ids"] = shot["character_ids"] or visual_people.get(shot["visual_id"], [])
    if animation_cut is not None:
        for shot, native_shot in zip(shots, native_plan["shots"], strict=True):
            shot.update(native_shot["animation"], card=False)
    folder.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".takelab-", dir=folder.parent) as scratch:
        stage = Path(scratch) / "bundle"
        inputs = stage / "input"
        inputs.mkdir(parents=True)
        normalized = Path(scratch) / "voice.wav"
        ffmpeg("-nostdin", "-xerror", "-i", str(voice), "-map", "0:a:0", "-t", str(MAX_SECONDS + 1),
               "-ar", str(SAMPLE_RATE), "-ac", "2", "-c:a", "pcm_s16le", str(normalized))
        voice_samples = pcm_samples(normalized)
        if not SAMPLE_RATE <= voice_samples <= MAX_SECONDS * SAMPLE_RATE:
            raise ValueError("TakeLab Trial needs 1 to 240 seconds of dry narration.")
        frames = frames if frames is not None else (voice_samples + SAMPLES_PER_FRAME - 1) // SAMPLES_PER_FRAME
        samples = frames * SAMPLES_PER_FRAME
        if not voice_samples <= samples <= MAX_SECONDS * SAMPLE_RATE:
            raise ValueError("The supplied scene span must cover the dry narration and fit in 240 seconds.")
        output_voice = inputs / "voice.wav"
        if samples == voice_samples:
            normalized.replace(output_voice)
        else:
            ffmpeg("-nostdin", "-i", str(normalized), "-af", f"apad=whole_len={samples}", str(output_voice))
        if pcm_samples(output_voice) != samples:
            raise ValueError("The normalized voice does not fill the planned frame grid.")

        if picture is not None:
            output_picture = inputs / "picture.mp4"
            filters = (f"fps={FPS}:round=up,scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=increase:out_range=tv,"
                       f"crop={WIDTH}:{HEIGHT},setsar=1")
            ffmpeg("-nostdin", "-xerror", "-i", str(picture), "-map", "0:v:0", "-an", "-vf", filters,
                   "-frames:v", str(frames), "-c:v", "libx264", "-preset", "veryfast", "-threads", "2", "-pix_fmt",
                   "yuv420p", "-color_range", "tv", "-video_track_timescale", "24000", str(output_picture))
            verify_picture(output_picture, frames, silent=True)
        if sha256(voice) != sources["voice_sha256"] or (picture is not None and sha256(picture) != sources["picture_sha256"]):
            raise ValueError("A source changed during TakeLab export. Retry with the saved media.")

        # The continuous supplied plate carries the native cuts, including cuts shorter than one second.
        # TakeLab gets a single timed beat and derives its own finishing boundaries within that plate.
        write_json(inputs / "episode.json", {"style": "western_ink", "cast": {}, "grade": False,
                   "music": "off", "room": "off", "foley": "off", "beats": [{"text": text, "end": frames / FPS}]})
        write_json(stage / "render_plan.json", {"version": VERSION, "revision": revision, "source": sources,
                   "frames": frames, "fps": FPS, "sample_rate": SAMPLE_RATE, "samples": samples,
                   "dry_voice_samples": voice_samples, "source_shots": shots,
                   "files": file_manifest(inputs, INPUT_FILES if picture is not None else ("episode.json", "voice.wav"))})
        try:
            stage.rename(folder)
        except OSError:
            # A concurrent export can finish the same revision while this process is encoding.
            if not folder.is_dir() or bundle_plan(folder)["revision"] != revision:
                raise
    return folder


def verify_result(result, plan_sha256, engine):
    receipt = read_json(result / "receipt.json")
    if (receipt.get("version") != VERSION or receipt.get("plan_sha256") != plan_sha256
            or receipt.get("engine") != engine or receipt.get("new_gpu_tasks") != 0
            or set(receipt.get("files", {})) != {"picture.mp4"}):
        raise ValueError("TakeLab result does not match this bundle and checkout.")
    verify_files(result, receipt["files"])
    delivery = result / "delivery"
    manifest_path = delivery / "complete.json"
    if sha256(manifest_path) != receipt.get("delivery_manifest_sha256"):
        raise ValueError("TakeLab delivery manifest checksum mismatch.")
    verify_files(delivery, read_json(manifest_path)["files"])


def finish_scene(bundle, checkout, python=None):
    """Run the user-selected TakeLab checkout locally and return a verified picture-only candidate."""
    bundle, checkout = Path(bundle).resolve(), Path(checkout).resolve()
    plan = bundle_plan(bundle)
    if "picture.mp4" not in plan["files"]:
        raise ValueError("Use a TakeLab Trial containing a source picture for offline finishing.")
    entrypoint = checkout / "local_finish.py"
    if not entrypoint.is_file() or not (checkout / "styles.json").is_file():
        raise ValueError("Select a TakeLab checkout containing local_finish.py and styles.json.")
    engine = fingerprint({path.name: sha256(path) for path in [*checkout.glob("*.py"), checkout / "styles.json"]})
    plan_hash = sha256(bundle / "render_plan.json")
    result = bundle / "results" / engine[:24]
    if result.exists():
        verify_result(result, plan_hash, engine)
        return result / "picture.mp4"

    interpreter = Path(python).resolve() if python else Path(sys.executable)
    result.parent.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=".takelab-", dir=result.parent) as scratch:
        stage = Path(scratch) / "result"
        stage.mkdir()
        delivery = stage / "delivery"
        subprocess.run([str(interpreter), "-B", "-X", "utf8", str(entrypoint), str(bundle / "input"),
                        "--out", str(delivery)], cwd=checkout, check=True, timeout=1800)
        manifest = read_json(delivery / "complete.json")
        files = manifest.get("files")
        verify_files(delivery, files)
        if manifest.get("new_gpu_tasks") != 0 or "preview.mp4" not in files or not manifest.get("status"):
            raise ValueError("Expected a complete, zero-GPU TakeLab preview.")
        if sha256(bundle / "render_plan.json") != plan_hash:
            raise ValueError("The TakeLab bundle plan changed during rendering.")
        verify_files(bundle / "input", plan["files"])
        imported = stage / "picture.mp4"
        ffmpeg("-nostdin", "-xerror", "-i", str(delivery / "preview.mp4"), "-map", "0:v:0", "-an", "-c:v", "copy",
               str(imported))
        verify_picture(imported, plan["frames"], silent=True)
        write_json(stage / "receipt.json", {"version": VERSION, "plan_sha256": plan_hash, "engine": engine,
                   "status": manifest["status"], "new_gpu_tasks": 0,
                   "delivery_manifest_sha256": sha256(delivery / "complete.json"),
                   "preview_sha256": files["preview.mp4"]["sha256"],
                   "files": file_manifest(stage, ("picture.mp4",))})
        try:
            stage.rename(result)
        except OSError:
            if not result.is_dir():
                raise
            verify_result(result, plan_hash, engine)
    return result / "picture.mp4"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    export = commands.add_parser("export", help="Build a local bundle from saved scene assets.")
    export.add_argument("episode", type=Path)
    export.add_argument("--scene", required=True, type=int)
    export.add_argument("--voice", required=True, type=Path)
    export.add_argument("--picture", required=True, type=Path)
    finish = commands.add_parser("finish", help="Run TakeLab offline and verify a picture-only result.")
    finish.add_argument("bundle", type=Path)
    finish.add_argument("--checkout", required=True, type=Path)
    finish.add_argument("--python", type=Path, help="TakeLab virtual environment's Python executable.")
    args = parser.parse_args()
    require_media_tools()
    try:
        if args.command == "export":
            path = export_scene(read_json(args.episode), args.scene, args.voice, args.picture)
        else:
            path = finish_scene(args.bundle, args.checkout, args.python)
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        parser.exit(1, f"TakeLab Trial: {error}\n")
    print(f"TakeLab Trial {args.command}: {path}", flush=True)


if __name__ == "__main__":
    main()
