import io
import json
from pathlib import Path
import shutil
import subprocess
from unittest.mock import Mock
from zipfile import ZipFile

import pytest

from foliocase.trials import takelab, takelab_cloud as cloud
from foliocase.video import media_tools


def scene(root):
    folder = root / "bundle"
    inputs = folder / "input"
    inputs.mkdir(parents=True)
    for name in takelab.INPUT_FILES:
        (inputs / name).write_bytes(name.encode())
    source = {"episode_id": "ep_cloud_p1", "scene_id": 2}
    takelab.write_json(folder / "render_plan.json", {"version": 1, "source": source,
                       "revision": takelab.fingerprint(source), "files": takelab.file_manifest(inputs, takelab.INPUT_FILES)})
    return folder


def test_only_animated_episode_finishing_sets_the_ffmpeg_deadline(tmp_path, monkeypatch):
    runner = Mock()
    monkeypatch.setattr(cloud.subprocess, "run", runner)
    cloud.m2(tmp_path, "ep_cloud_p1", "--takelab-export-scene", 2)
    assert "env" not in runner.call_args.kwargs
    cloud.m2(tmp_path, "ep_cloud_p1", "--takelab-episode-delivery", "delivery.json")
    assert runner.call_args.kwargs["env"]["FOLIOCASE_FFMPEG_FINISH_TIMEOUT"] == "900"


def test_animated_source_cache_is_scoped_to_the_storyboard_compiler(tmp_path, monkeypatch):
    episode, source = "ep_cloud_p1", "a" * 64
    old_key = f"takelab/{episode}/episode-sources-{source}.json"
    objects, captured = {old_key: b'[{"state":"old-held-source"}]'}, []

    class ClientError(Exception):
        response = {"Error": {"Code": "NoSuchKey"}}

    class R2:
        exceptions = Mock(ClientError=ClientError)

        def get_object(self, *, Bucket, Key):
            if Key not in objects:
                raise ClientError()
            return {"Body": io.BytesIO(objects[Key])}

        def put_object(self, *, Bucket, Key, Body, ContentType):
            objects[Key] = Body

    def capture(_, episode_id, flag, destination):
        assert (episode_id, flag) == (episode, "--takelab-export-episode")
        captured.append(cloud.takelab_storyboard.VERSION)
        destination.mkdir(exist_ok=True)
        takelab.write_json(destination / "episode-sources.json", {"bundles": [str(destination)]})

    monkeypatch.setattr(cloud, "m2", capture)
    monkeypatch.setattr(takelab, "bundle_plan", lambda _: {"source": {"episode_id": episode, "scene_id": 1,
        "animation_cut": "long", "storyboard_version": captured[-1]}})
    monkeypatch.setattr(cloud, "publish", lambda *args: f"archive-v{captured[-1]}")
    cached = cloud.episode_sources(R2(), "private", episode, source, tmp_path)
    assert cached == [{"scene": 1, "cut": "long", "state": f"archive-v{captured[0]}"}]
    assert cloud.episode_sources(R2(), "private", episode, source, tmp_path) == cached
    monkeypatch.setattr(cloud.takelab_storyboard, "VERSION", captured[0] + 1)
    assert cloud.episode_sources(R2(), "private", episode, source, tmp_path) != cached
    assert len(captured) == 2
    assert objects[old_key] == b'[{"state":"old-held-source"}]'


def test_finish_deadline_reports_the_media_output(tmp_path, monkeypatch):
    monkeypatch.setenv("FOLIOCASE_FFMPEG_FINISH_TIMEOUT", "90")
    runner = Mock(side_effect=subprocess.TimeoutExpired("ffmpeg", 90))
    monkeypatch.setattr(media_tools.subprocess, "run", runner)
    with pytest.raises(ValueError, match="clip_001.mp4 after 90 seconds"):
        media_tools.ffmpeg("-i", "input.mp4", str(tmp_path / "clip_001.mp4"))
    assert runner.call_args.kwargs["timeout"] == 90


def test_cloud_state_round_trip_checks_digest_and_rejects_traversal(tmp_path):
    bundle = scene(tmp_path)
    archive, copy = tmp_path / "scene.zip", tmp_path / "copy.zip"
    state = cloud.pack(bundle, archive)
    assert cloud.pack(bundle, copy) == state
    restored = tmp_path / "restored"
    assert cloud.unpack(archive, restored, state) == "ep_cloud_p1"
    assert takelab.bundle_plan(restored) == takelab.bundle_plan(bundle)
    with ZipFile(copy, "a") as unsafe:
        unsafe.writestr("../escaped", "bad")
    with pytest.raises(ValueError, match="digest"):
        cloud.unpack(copy, tmp_path / "bad", state)
    with pytest.raises(ValueError, match="Unsafe"):
        cloud.unpack(copy, tmp_path / "bad", state.replace(takelab.sha256(archive), takelab.sha256(copy)))
    assert not (tmp_path / "escaped").exists()


def test_cloud_worker_receives_scoped_urls_and_cpu_publishes_result(tmp_path, monkeypatch):
    bundle = scene(tmp_path)
    bucket = tmp_path / "r2"
    archive = tmp_path / "input.zip"
    state = cloud.pack(bundle, archive)
    objects = {state: archive}
    deleted = []

    class R2:
        def generate_presigned_url(self, operation, *, Params, ExpiresIn):
            assert Params["Bucket"] == "private"
            return operation, Params["Key"]

        def head_object(self, *, Bucket, Key):
            return {"ContentLength": objects[Key].stat().st_size}

        def download_file(self, bucket, key, path):
            shutil.copyfile(objects[key], path)

        def upload_file(self, path, _, key):
            saved = bucket / key
            saved.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, saved)
            objects[key] = saved

        def delete_object(self, *, Bucket, Key):
            deleted.append(Key)
            del objects[Key]

    def worker(request, download, upload):
        assert request["shot"] == "shot-001"
        assert download == ("get_object", state) and upload[0] == "put_object"
        restored = tmp_path / "worker"
        cloud.unpack(objects[download[1]], restored, request["state"])
        (restored / "response.json").write_text("{}")
        result = tmp_path / "result.zip"
        output_state = cloud.pack(restored, result)
        objects[upload[1]] = result
        return output_state, "complete"

    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.setattr(cloud, "r2", R2)
    request = cloud.parse_request('{"step":"keyframe","shot":"shot-001","state":"' + state + '"}')
    saved = cloud.dispatch(request, worker)
    assert saved != state and len(deleted) == 1 and deleted[0].startswith("takelab/pending/")
    cloud.unpack(objects[saved], tmp_path / "result", saved)
    assert (tmp_path / "result" / "response.json").read_text() == "{}"


def test_hosted_capture_and_preview_only_invoke_m2_preview(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(cloud.subprocess, "run", lambda args, **options: calls.append((args, options)))
    cloud.m2(tmp_path, "ep_cloud_p1", "--takelab-export-scene", 2)
    cloud.m2(tmp_path, "ep_cloud_p1", "--takelab-preview-delivery", Path("receipt.json"))
    assert [args[2:6] for args, _ in calls] == [["--mode", "preview", "--episode", "ep_cloud_p1"]] * 2


@pytest.mark.parametrize("number", [1, "1"])
def test_capture_accepts_actions_numeric_input_and_reaches_export(tmp_path, monkeypatch, number):
    bundle = scene(tmp_path)
    calls = []

    def export(work, episode, flag, scene_number):
        calls.append((episode, flag, scene_number))
        shutil.copytree(bundle, work / takelab.OUTPUT_ROOT / episode / "scene-1" / "fixture")

    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.setattr(cloud, "r2", object)
    monkeypatch.setattr(cloud, "m2", export)
    monkeypatch.setattr(cloud, "publish", lambda *args: "saved-state")
    request = cloud.parse_request(json.dumps({"step": "capture", "episode": "ep_cloud_p1", "scene": number,
                                             "stage": "animate", "attempt": number}))
    assert cloud.dispatch(request) == "saved-state"
    assert calls == [("ep_cloud_p1", "--takelab-export-scene", 1)]
    assert type(request["attempt"]) is int


@pytest.mark.parametrize("number", [True, 1.5, "1.5", "one"])
def test_hosted_request_rejects_non_integer_attempt(number):
    with pytest.raises(ValueError, match="attempt must be a whole number"):
        cloud.parse_request(json.dumps({"step": "capture", "attempt": number}))


@pytest.mark.parametrize(("step", "stage", "limit"), [
    ("keyframe", "animate", 4), ("review-keyframe", "animate", 4),
    ("motion", "animate", 4), ("review-motion", "animate", 4),
    ("motion", "lip-sync", 2), ("review-motion", "foley", 2),
])
def test_hosted_take_limits_match_generation_and_review(step, stage, limit):
    for attempt in range(1, limit + 1):
        request = cloud.parse_request(json.dumps({"step": step, "stage": stage, "attempt": str(attempt)}))
        assert request["attempt"] == attempt
    for attempt in (0, limit + 1):
        with pytest.raises(ValueError, match="attempt must be between"):
            cloud.parse_request(json.dumps({"step": step, "stage": stage, "attempt": attempt}))
