from pathlib import Path
import sys
from zipfile import ZipFile

import pytest

from foliocase.trials import takelab, takelab_drive
from foliocase.video.media_tools import ffmpeg, unsupported_media_tools


EPISODE = {"episode_id": "ep_existing_p1", "script": {"scenes": [
    {"scene_id": 1, "narration": "पहले दरवाज़ा खुला।", "visual_prompt": "A paper door opens."},
]}, "youtube_upload": {"youtube_video_id": "saved-id"}}


def test_maps_native_frames_to_contiguous_take_lab_frames_and_samples():
    native = {"scene_id": 1, "frames": 63, "shots": [
        {"number": 1, "start_frame": 0, "end_frame": 24},
        {"number": 2, "start_frame": 24, "end_frame": 63},
    ]}
    frames, shots = takelab.map_native_shots(native, 25, 1)
    assert frames == 61
    assert [(shot["start_frame"], shot["end_frame"]) for shot in shots] == [(0, 24), (24, 61)]
    assert [(shot["start_sample"], shot["end_sample"]) for shot in shots] == [(0, 48_000), (48_000, 122_000)]
    native["shots"][1]["start_frame"] = 25
    with pytest.raises(ValueError, match="gap"):
        takelab.map_native_shots(native, 25, 1)


def test_drive_bundle_contains_only_verified_inputs_and_reuses_unchanged_zip(tmp_path, monkeypatch):
    bundle = tmp_path / "bundle"
    inputs = bundle / "input"
    inputs.mkdir(parents=True)
    for name in takelab.INPUT_FILES:
        (inputs / name).write_bytes(name.encode("utf-8"))
    source = {"episode_id": "ep_existing_p1", "scene_id": 1}
    takelab.write_json(bundle / "render_plan.json", {"version": takelab.VERSION, "source": source,
                       "revision": takelab.fingerprint(source), "files": takelab.file_manifest(inputs, takelab.INPUT_FILES)})
    (bundle / "scratch.txt").write_text("ignore", encoding="utf-8")
    saved, uploads = {}, []

    def create_folder(drive, name, parent):
        assert (drive, name, parent) == ("drive", "takelab", "trial-folder")
        return "pilot-folder"

    def upload(drive, name, path, mime, folder):
        assert (drive, mime, folder) == ("drive", "application/zip", "pilot-folder")
        with ZipFile(path) as archive:
            assert set(archive.namelist()) == {"render_plan.json", *(f"input/{name}" for name in takelab.INPUT_FILES)}
            assert archive.read("input/voice.wav") == (inputs / "voice.wav").read_bytes()
        uploads.append(name)
        saved[name] = {"id": "zip-file", "md5Checksum": takelab_drive.file_digest(path)}
        return saved[name]

    monkeypatch.setattr(takelab_drive, "get_or_create_folder", create_folder)
    monkeypatch.setattr(takelab_drive, "list_file_metadata", lambda *_: saved)
    monkeypatch.setattr(takelab_drive, "upload_review_asset", upload)
    name = takelab_drive.save_bundle("drive", "trial-folder", bundle, tmp_path)
    assert takelab_drive.save_bundle("drive", "trial-folder", bundle, tmp_path) == name
    assert uploads == [name]
    saved[name]["md5Checksum"] = "corrupted"
    with pytest.raises(ValueError, match="Drive checksum mismatch"):
        takelab_drive.save_bundle("drive", "trial-folder", bundle, tmp_path)
    assert uploads == [name]


@pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")
def test_offline_scene_bundle_reuses_source_and_verifies_picture_only_delivery(tmp_path):
    voice = tmp_path / "dry.wav"
    picture = tmp_path / "plate.mp4"
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=389:sample_rate=44100:duration=2.45", str(voice))
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=25", "-frames:v", "63", "-c:v", "libx264",
           "-threads", "2", "-vf", "scale=out_range=pc", "-pix_fmt", "yuv420p", "-color_range", "pc", str(picture))
    original = takelab.fingerprint(EPISODE)
    native = {"scene_id": 1, "frames": 63, "shots": [{"number": 1, "start_frame": 0, "end_frame": 63}]}
    options = {"output_root": tmp_path / "trials", "native_plan": native, "native_fps": 25}
    bundle = takelab.export_scene(EPISODE, 1, voice, picture, **options)
    assert takelab.export_scene(EPISODE, 1, voice, picture, **options) == bundle
    assert takelab.fingerprint(EPISODE) == original
    plan = takelab.bundle_plan(bundle)
    assert plan["frames"] == 61 and plan["samples"] == 122_000
    assert plan["dry_voice_samples"] == 117_600
    config = takelab.read_json(bundle / "input" / "episode.json")
    assert [config[field] for field in ("music", "room", "foley")] == ["off"] * 3
    assert "youtube_upload" not in config

    checkout = tmp_path / "take_lab_stub"
    checkout.mkdir()
    (checkout / "styles.json").write_text("{}", encoding="utf-8")
    (checkout / "local_finish.py").write_text(
        "import hashlib, json, shutil, sys\n"
        "from pathlib import Path\n"
        "output = Path(sys.argv[3]); output.mkdir()\n"
        "preview = output / 'preview.mp4'\n"
        "shutil.copyfile(Path(sys.argv[1]) / 'picture.mp4', preview)\n"
        "data = preview.read_bytes()\n"
        "(output / 'complete.json').write_text(json.dumps({'status': 'REVIEW', 'new_gpu_tasks': 0, "
        "'files': {'preview.mp4': {'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()}}}))\n",
        encoding="utf-8",
    )
    result = takelab.finish_scene(bundle, checkout, sys.executable)
    assert result.is_file() and takelab.finish_scene(bundle, checkout, sys.executable) == result
    receipt = takelab.read_json(result.with_name("receipt.json"))
    assert receipt["status"] == "REVIEW" and receipt["new_gpu_tasks"] == 0
    result.write_bytes(b"damaged")
    with pytest.raises(ValueError, match="checksum"):
        takelab.finish_scene(bundle, checkout, sys.executable)

    (bundle / "input" / "voice.wav").write_bytes(b"damaged")
    with pytest.raises(ValueError, match="checksum"):
        takelab.export_scene(EPISODE, 1, voice, picture, **options)
