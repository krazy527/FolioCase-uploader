from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
from unittest.mock import Mock

import pytest

from foliocase.publishing import episode_release, production_review as review
from foliocase.trials import takelab_cloud as cloud, takelab_daily as daily, takelab_motion as motion


def test_daily_pipeline_processes_shots_and_saves_one_preview(tmp_path, monkeypatch):
    episode = "ep_daily_p1"
    events = []

    class State:
        def __init__(self, episode_id, scene, *, source):
            assert (episode_id, scene) == (episode, 1)
            assert source == ""

        def resume(self, seed):
            return None

        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

        def dispatch(self, step, **options):
            events.append(step)

    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_MODEL", "gemini-fixture")
    monkeypatch.setenv("TAKELAB_DAILY_MAX_SHOTS", "2")
    monkeypatch.delenv("TAKELAB_DAILY_SOURCE", raising=False)
    monkeypatch.setattr(daily, "SceneState", State)
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(daily.keys, "prepare", lambda _: (tmp_path, {"shots": [{"id": "shot-001", "character_ids": []}]}))
    monkeypatch.setattr(cloud, "motion_plan", lambda _: tmp_path / "motion.json")
    monkeypatch.setattr(daily, "keyframe_step", lambda state, shot, model, worker: events.append(("keyframe", shot)))
    monkeypatch.setattr(daily, "motion_step", lambda state, shot, stage, model, worker: events.append((stage, shot)))
    daily.takelab.write_json(tmp_path / "motion.json", {"shots": [{"shot": "shot-001", "speech": None, "foley": True}]})
    daily.run(episode, Mock())
    assert events == ["capture", ("keyframe", "shot-001"), "plan-motion", ("animate", "shot-001"),
                      ("foley", "shot-001"), "preview"]


def test_failed_gpu_checkpoint_is_kept_and_marked_held(monkeypatch):
    old = "takelab/ep_daily_p1/scene-1/" + "a" * 64 + ".zip"
    new = "takelab/ep_daily_p1/scene-1/" + "b" * 64 + ".zip"
    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.setattr(cloud, "r2", Mock(return_value=Mock()))
    monkeypatch.setattr(cloud, "dispatch", Mock(side_effect=cloud.HostedShotError("failed", new)))
    state = daily.SceneState("ep_daily_p1", 1)
    state.state = old
    with pytest.raises(cloud.HostedShotError):
        state.dispatch("keyframe", Mock(), shot="shot-001")
    assert state.state == new and b'"hold": true' in state.client.put_object.call_args.kwargs["Body"]


@pytest.mark.parametrize("old_source", ["current", "edited"])
def test_daily_checkpoint_resumes_only_for_the_same_preview_source(monkeypatch, old_source):
    previous = "takelab/ep_daily_p1/scene-1/" + "a" * 64 + ".zip"
    stored = BytesIO(json.dumps({"state": previous, "source": old_source}).encode())
    client = Mock()
    client.get_object.return_value = {"Body": stored}
    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.setattr(cloud, "r2", Mock(return_value=client))
    state = daily.SceneState("ep_daily_p1", 1, source="current")
    expected = previous if old_source == "current" else None
    assert state.resume() == state.state == expected


def test_daily_audit_refuses_missing_boolean_evidence(tmp_path, monkeypatch):
    image = tmp_path / "keyframe.png"
    image.write_bytes(b"image")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    response = Mock(ok=True)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"text": [], "visual": "yes"}'}]}}]}
    monkeypatch.setattr(daily.requests, "post", Mock(return_value=response))
    with pytest.raises(ValueError, match="incomplete TakeLab review"):
        daily.review_media("gemini-fixture", "review", [(image, "image/png")], ("visual",))


def test_takelab_route_disables_native_render_but_preserves_manual_approval():
    workflow = Path(".github/workflows/m2_render_upload.yml").read_text(encoding="utf-8")
    daily_job = workflow.split("\n  takelab-daily-preview:\n", 1)[1]
    native_job = workflow.split("\n  render-and-upload:\n", 1)[1].split("\n  takelab-daily-preview:", 1)[0]
    assert "outputs.takelab_requested == 'true'" in daily_job and "vars.FOLIOCASE_TAKELAB_DAILY == 'true'" in daily_job
    assert "GOOGLE_YT_REFRESH_TOKEN" not in daily_job
    assert "outputs.takelab_requested != 'true'" in native_job
    assert '--review-preflight --approve-preview "$PREVIEW_APPROVAL"' in workflow


@pytest.mark.parametrize(("style", "channel_default", "enabled", "requested"), [
    ("video", "image", True, True), (None, "video", True, True),
    ("image", "video", True, False), ("2.5d", "video", True, False),
    ("video", "image", False, False),
])
def test_m2_preflight_routes_only_eligible_video(monkeypatch, tmp_path, style, channel_default, enabled, requested):
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "preview")
    monkeypatch.setenv("FOLIOCASE_TAKELAB_DAILY", str(enabled).lower())
    episode = {"episode_id": "ep_daily_p1", "script": {}}
    if style:
        episode["video_style"] = style
    brand = {"content": {"video_style_books": channel_default}}
    monkeypatch.setattr(episode_release, "get_drive_service", Mock(return_value="drive"))
    monkeypatch.setattr(episode_release, "m2_input", Mock(return_value=("state", "buffer", "archive", brand, ("episode", episode))))
    monkeypatch.setattr(episode_release, "upsert_json", Mock())
    monkeypatch.setattr(review, "existing_preview", Mock(return_value=(None, None)))
    monkeypatch.setattr(review, "preview_source", Mock(return_value="source"))
    if not enabled:
        with pytest.raises(ValueError, match="FOLIOCASE_TAKELAB_DAILY=true"):
            episode_release.review_preflight("")
        assert not output.exists()
    else:
        episode_release.review_preflight("")
        expected = ["render=true", "episode_id=ep_daily_p1"]
        if requested:
            expected.extend(["takelab_requested=true", "takelab_source=source"])
        assert output.read_text().splitlines() == expected


def test_motion_pilot_profile_binds_the_hosted_graph():
    config = Path("docker/takelab-comfy/motion-pilot/profiles.json")
    profile, graph, fps, step = motion.profile(config, {"tier": "narration_fast"}, "animate")
    markers = {"PROMPT": "A figure walks through a quiet room", "KEYFRAME": "key.png", "FPS": fps,
               "FRAMES": 97, "SEED": 42, "OUTPUT": "preview"}
    substitutions = {f"__FOLIOCASE_{name}__": value for name, value in markers.items()}
    bound, used = motion.bind(graph, substitutions)
    assert used == set(substitutions)
    assert fps == 24 and (97 - 1) % step == 0
    assert bound[profile["output_node"]]["inputs"]["filename_prefix"] == "preview"
