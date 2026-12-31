from contextlib import contextmanager
from io import BytesIO
import json
from pathlib import Path
from threading import Event
from unittest.mock import Mock, call

import pytest

from foliocase.publishing import episode_release, production_review as review
from foliocase.trials import takelab_cloud as cloud, takelab_daily as daily, takelab_motion as motion


@pytest.mark.parametrize("reason", [
    "An unexpected freeze was detected in the delivered picture.",
    "A black interval was detected in the delivered picture.",
    "Execution failed https://example.org/?token=private",
])
def test_a_held_shot_with_failed_takes_always_resumes(tmp_path, monkeypatch, reason):
    """A failed first take gets a corrective (or generic) second take; two failed takes use the keyframe still."""
    plan = tmp_path / "plan.json"
    shots = [{"shot": name, "image_sha256": name} for name in ("shot-001", "shot-002")]
    daily.takelab.write_json(plan, {"shots": shots})
    monkeypatch.setattr(motion, "context", lambda path: (tmp_path, tmp_path, None, {"shots": shots}))
    previous = tmp_path / "shot-001" / "animate"
    previous.mkdir(parents=True)
    (previous / "creator-review.json").touch()
    monkeypatch.setattr(motion, "accepted", Mock())
    summary = tmp_path / "report.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))

    for number in (1, 2):
        take = tmp_path / "shot-002" / "animate" / f"take-{number}"
        take.mkdir(parents=True)
        daily.takelab.write_json(take / "request.json", {
            "plan_sha256": daily.takelab.sha256(plan), "shot": "shot-002", "attempt": number,
            "inputs": {"KEYFRAME": "shot-002"}, "stage": "animate"})
        daily.takelab.write_json(take / "failure.json", {
            "request_sha256": daily.takelab.sha256(take / "request.json"), "reason": reason})
        assert daily.recoverable_motion(plan) is True
    motion.accepted.assert_called_with(previous, "animate")
    assert "shot-002 animate take 2" in summary.read_text()
    assert "private" not in summary.read_text()


def test_pending_motion_requires_exact_technical_result(tmp_path):
    take = tmp_path / "take-1"
    take.mkdir()
    (take / "picture.mp4").write_bytes(b"fixture")
    daily.takelab.write_json(take / "request.json", {})
    result = {"files": daily.takelab.file_manifest(take, ["picture.mp4"]),
              "request_sha256": daily.takelab.sha256(take / "request.json")}
    daily.takelab.write_json(take / "result.json", result)
    with pytest.raises(ValueError, match="technically verified"):
        motion.pending_review(take, "animate")
    result["technical"] = {"frames": 24}
    daily.takelab.write_json(take / "result.json", result)
    daily.takelab.write_json(take / "pending-review.json", motion.pending_review(take, "animate"))
    assert motion.accepted(tmp_path, "animate")[0] == take / "picture.mp4"
    assert not (take / "review.json").exists()
    (take / "picture.mp4").write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        motion.accepted(tmp_path, "animate")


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
    monkeypatch.delenv("TAKELAB_DAILY_MOTION_TIER", raising=False)
    monkeypatch.delenv("TAKELAB_DAILY_DIRECTIONS", raising=False)
    monkeypatch.delenv("TAKELAB_DAILY_SEED_STATE", raising=False)
    monkeypatch.setattr(daily, "SceneState", State)
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(daily.keys, "prepare", lambda _: (tmp_path, {"shots": [{"id": "shot-001", "character_ids": []}]}))
    monkeypatch.setattr(cloud, "motion_plan", lambda _: tmp_path / "motion.json")
    monkeypatch.setattr(daily, "keyframe_step", lambda state, shot, model, worker, **_: events.append(("keyframe", shot)))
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
    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", "gemini-backup")
    response = Mock(ok=True)
    response.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"text": [], "visual": "yes"}'}]}}]}
    monkeypatch.setattr(daily.requests, "post", Mock(return_value=response))
    with pytest.raises(ValueError, match="incomplete TakeLab review"):
        daily.review_media("gemini-fixture", "review", [(image, "image/png")], ("visual",))
    daily.requests.post.assert_called_once()


def test_invalid_backup_reviewer_stops_before_capture(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_MODEL", "gemini-primary")
    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", "gemini-invalid/extra")
    monkeypatch.setattr(daily, "SceneState", Mock())
    with pytest.raises(ValueError, match="TAKELAB_DAILY_REVIEW_FALLBACK_MODEL"):
        daily.run("ep_daily_p1", Mock())
    daily.SceneState.assert_not_called()


def test_daily_audit_retries_transient_gemini_errors(tmp_path, monkeypatch):
    image = tmp_path / "keyframe.png"
    image.write_bytes(b"image")
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    busy = Mock(ok=False, status_code=503, headers={})
    ready = Mock(ok=True, status_code=200, headers={})
    ready.json.return_value = {"candidates": [{"content": {"parts": [{"text": '{"text": [], "correction": "", "visual": true}'}]}}]}
    post = Mock(side_effect=[busy, ready])
    monkeypatch.setattr(daily.requests, "post", post)
    monkeypatch.setattr(daily.time, "sleep", Mock())
    assert daily.review_media("gemini-fixture", "review", [(image, "image/png")], ("visual",))["visual"] is True
    assert post.call_count == 2


def test_daily_review_outage_resumes_saved_keyframe_with_actual_reviewer(tmp_path, monkeypatch):
    shot = {"id": "shot-001", "prompt": "Open the door"}
    take = tmp_path / shot["id"] / "take-1"
    take.mkdir(parents=True)
    (take / "request.json").write_text("{}")
    daily.Image.new("RGB", (64, 36)).save(take / "keyframe.png")
    digest = daily.takelab.sha256(take / "keyframe.png")
    daily.takelab.write_json(take / "keyframe.json", {
        "image_sha256": digest, "request_sha256": daily.takelab.sha256(take / "request.json"), "references": {},
    })
    state = Mock(state="saved")

    @contextmanager
    def bundle(checkpoint=None):
        assert checkpoint in (None, "saved")
        yield tmp_path, tmp_path

    state.bundle = bundle
    monkeypatch.setattr(daily.keys, "prepare", lambda _: (tmp_path, {"shots": [shot]}))
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.delenv("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", raising=False)
    busy = Mock(ok=False, status_code=503, headers={})
    post, sleep = Mock(return_value=busy), Mock()
    monkeypatch.setattr(daily.requests, "post", post)
    monkeypatch.setattr(daily.time, "sleep", sleep)
    with pytest.raises(ValueError, match="HTTP 503.*saved checkpoint"):
        daily.keyframe_step(state, shot["id"], "gemini-primary", Mock())
    assert post.call_count == 5
    assert sleep.call_args_list == [call(5), call(15), call(30), call(60)]
    state.dispatch.assert_not_called()
    state.save.assert_not_called()

    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", "gemini-backup")
    ready = Mock(ok=True)
    report = {"visual": True, "text": [], "correction": "", "engine": "untrusted"}
    ready.json.return_value = {"candidates": [{"content": {"parts": [{"text": json.dumps(report)}]}}]}
    post.reset_mock()
    post.side_effect = [busy, daily.requests.Timeout(), ready]
    attempts = Mock(return_value=None)
    monkeypatch.setattr(daily.cost, "text_attempt", attempts)
    daily.keyframe_step(state, shot["id"], "gemini-primary", Mock())
    assert attempts.call_args_list == [call("Gemini", "gemini-primary", retry=False),
                                       call("Gemini", "gemini-primary", retry=True),
                                       call("Gemini", "gemini-backup", retry=True)]
    assert "/gemini-backup:" in post.call_args.args[0]
    assert all(item.kwargs["json"] == post.call_args.kwargs["json"] for item in post.call_args_list)
    state.dispatch.assert_called_once()
    assert state.dispatch.call_args.args == ("review-keyframe",)
    evidence = json.loads(state.dispatch.call_args.kwargs["evidence"])
    assert evidence["image_sha256"] == digest
    assert evidence["ocr"]["engine"] == evidence["visual"]["engine"] == "gemini-backup"


@pytest.mark.parametrize(("status", "hint", "delays"), [(403, "10", []), (503, "301", []), (429, "45", [45])])
def test_daily_review_obeys_retry_hint_and_budget(monkeypatch, status, hint, delays):
    monkeypatch.setenv("GEMINI_API_KEY", "fixture")
    monkeypatch.setenv("TAKELAB_DAILY_REVIEW_FALLBACK_MODEL", "gemini-backup")
    error = Mock(ok=False, status_code=status, headers={"Retry-After": hint})
    post = Mock(side_effect=[error, Mock(ok=True)])
    monkeypatch.setattr(daily.requests, "post", post)
    sleep = Mock()
    monkeypatch.setattr(daily.time, "sleep", sleep)
    if delays:
        daily.request_review("gemini-fixture", {})
    else:
        with pytest.raises(ValueError, match=f"HTTP {status}"):
            daily.request_review("gemini-fixture", {})
    assert post.call_count == 1 + len(delays)
    assert sleep.call_args_list == [call(delay) for delay in delays]


def test_motion_review_uses_one_targeted_retake(tmp_path, monkeypatch):
    shot = {"shot": "shot-001", "image": "image.png", "start_frame": 0, "end_frame": 48, "prompt": "Open the door"}
    base = tmp_path / "animate"
    events = []

    class State:
        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

        def dispatch(self, operation, worker=None, **options):
            events.append((operation, options))
            take = base / f"take-{options['attempt']}"
            take.mkdir(parents=True, exist_ok=True)
            if operation == "motion":
                (take / "result.json").touch()
            else:
                daily.takelab.write_json(take / "review.json", {"evidence": json.loads(options["evidence"])})

    monkeypatch.setattr(cloud, "motion_plan", lambda _: tmp_path / "plan.json")
    daily.takelab.write_json(tmp_path / "plan.json", {"shots": [shot]})
    monkeypatch.setattr(motion, "context", lambda _: (tmp_path, tmp_path, tmp_path, {"shots": [shot]}))
    monkeypatch.setattr(motion, "stage_path", lambda *_: (base, None))
    monkeypatch.setattr(motion, "verified_result", lambda _: {"files": {"picture.mp4": {"sha256": "picture"}}, "review_frames": {}})
    monkeypatch.setattr(daily, "review_image", lambda source, *_: (source, "image/jpeg"))
    monkeypatch.setattr(daily, "review_media", Mock(side_effect=[
        {"continuity": False, "motion": True, "text": [], "correction": "Keep the door on the left.", "engine": "gemini-fixture"},
        {"continuity": True, "motion": True, "text": [], "correction": "", "engine": "gemini-backup"},
    ]))
    daily.motion_step(State(), "shot-001", "animate", "gemini-fixture", Mock())
    assert [step for step, _ in events] == ["motion", "review-motion", "motion", "review-motion"]
    assert events[2][1]["correction"] == "Keep the door on the left."
    assert json.loads(events[-1][1]["evidence"])["verdict"] == "pass"
    assert json.loads(events[-1][1]["evidence"])["engine"] == "gemini-backup"


def test_keyframe_review_keeps_its_snapshot_while_prefetching_the_next_shot(tmp_path, monkeypatch):
    started, generated = Event(), Event()
    events = []
    shots = [{"id": "shot-001"}, {"id": "shot-002"}]

    class State:
        state = "capture"

        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

        def dispatch(self, step, worker=None, *, shot, **options):
            events.append((step, shot, self.state))
            if step == "keyframe":
                self.state = shot
                if shot == "shot-002":
                    assert started.wait(3)
                    generated.set()
            if step == "review-keyframe":
                assert json.loads(options["evidence"])["image_sha256"] == "first-image"

    def evidence(state, checkpoint, shot, attempt, model):
        assert (checkpoint, shot) == ("shot-001", "shot-001")
        started.set()
        assert generated.wait(3)
        return {"image_sha256": "first-image"}, True

    monkeypatch.setattr(daily.keys, "prepare", lambda _: (tmp_path, {"shots": shots}))
    monkeypatch.setattr(daily, "keyframe_evidence", evidence)
    daily.keyframe_step(State(), "shot-001", "gemini-fixture", Mock(), next_shot="shot-002")
    assert events == [("keyframe", "shot-001", "capture"), ("keyframe", "shot-002", "shot-001"),
                      ("review-keyframe", "shot-001", "shot-002")]


def test_takelab_route_disables_native_render_but_preserves_manual_approval():
    workflow = Path(".github/workflows/m2_render_upload.yml").read_text(encoding="utf-8")
    daily_job = workflow.split("\n  takelab-daily-preview:\n", 1)[1]
    native_job = workflow.split("\n  render-and-upload:\n", 1)[1].split("\n  takelab-daily-preview:", 1)[0]
    assert "outputs.takelab_requested == 'true'" in daily_job and "vars.FOLIOCASE_TAKELAB_DAILY == 'true'" in daily_job
    assert "GOOGLE_YT_REFRESH_TOKEN" not in daily_job
    assert "outputs.takelab_requested != 'true'" in native_job
    assert '--review-preflight --approve-preview "$PREVIEW_APPROVAL"' in workflow
    assert "vars.TAKELAB_DAILY_REVIEW_FALLBACK_MODEL" in daily_job
    assert "TAKELAB_DAILY_FULL_EPISODE: 'true'" in daily_job


def test_animated_episode_resumes_completed_cuts_after_one_scene_holds(tmp_path, monkeypatch):
    episode = "ep_story_p1"
    completed = set()
    started = []
    submitted = []
    fail_second = True
    portrait = tmp_path / "kabir.jpg"
    portrait.write_bytes(b"fixture portrait")
    load_cast = Mock(return_value={"kabir": portrait})
    validate = Mock()

    class State:
        def __init__(self, episode_id, scene, *, source, checkpoint):
            assert episode_id == episode and checkpoint == "animated-state"
            self.scene = scene

        def resume(self, *, retry_shot):
            return self.scene in completed

        def save(self, initial):
            assert initial == f"source-{self.scene}"

        @contextmanager
        def bundle(self):
            from tempfile import TemporaryDirectory

            with TemporaryDirectory(dir=tmp_path) as folder:
                bundle = Path(folder) / "bundle"
                bundle.mkdir()
                if self.scene in completed:
                    path = bundle / "motion" / "revision" / "assembly" / "verified" / "receipt.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(str(self.scene))
                yield bundle, Path(folder)

        def dispatch(self, step):
            assert step == "assemble"
            completed.add(self.scene)

    def render(state, *_):
        started.append(state.scene)
        if fail_second and state.scene == 2:
            raise ValueError("Second scene failed motion review.")

    monkeypatch.setenv("TAKELAB_DAILY_SOURCE", "a" * 64)
    monkeypatch.setenv("R2_BUCKET", "test")
    monkeypatch.setattr(daily, "reviewer", lambda: "gemini-fixture")
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(cloud, "r2", Mock())
    monkeypatch.setattr(cloud, "episode_sources", Mock(return_value=[
        {"scene": index, "cut": cut, "state": f"source-{index}"} for index, cut in [(1, "long"), (2, "long"), (3, "short")]
    ]))
    monkeypatch.setattr(cloud, "save_animated_preview", lambda work, episode, paths:
                        submitted.append([path.read_text() for path in paths]))
    monkeypatch.setattr(daily, "SceneState", State)
    monkeypatch.setattr(daily, "shot_plan", lambda *_: ([{"id": "shot-001"}], False))
    monkeypatch.setattr(daily, "render_keyframes", Mock())
    monkeypatch.setattr(daily, "render_motion", render)
    with pytest.raises(ValueError, match="Long scene 2"):
        daily.run_episode(episode, Mock(), load_cast=load_cast, validate=validate)
    assert started == [1, 2, 3] and completed == {1, 3} and not submitted
    fail_second = False
    daily.run_episode(episode, Mock(), load_cast=load_cast, validate=validate)
    assert started == [1, 2, 3, 2] and submitted == [["1", "2", "3"]]
    assert load_cast.call_count == 2 and validate.call_count == 4
    assert all(call.kwargs["drive_cast"] == {"kabir": portrait} for call in validate.call_args_list)


@pytest.mark.parametrize(("selection", "retry", "scenes"), [
    ({"TAKELAB_RECOVER_HELD": "2,short,2"}, "", [2, 19]),
    ({"TAKELAB_RECOVER_HELD": "follow-up"}, "", [1, 2, 19]),
    ({"TAKELAB_RETRY_SCENE": "short", "TAKELAB_RETRY_SHOT": "shot-012"}, "shot-012", [19]),
])
def test_episode_keyframe_recovery_loads_only_saved_sources_and_targets_selected_cuts(
        tmp_path, monkeypatch, selection, retry, scenes):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "preview")
    monkeypatch.setenv("TAKELAB_DAILY_SOURCE", "a" * 64)
    monkeypatch.setenv("R2_BUCKET", "test")
    for key, value in selection.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setattr(daily, "reviewer", lambda: "gemini-fixture")
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(cloud, "r2", Mock())
    sources = Mock(return_value=[
        {"scene": index, "cut": cut, "state": f"source-{index}"} for index, cut in [(1, "long"), (2, "long"), (19, "short")]
    ])
    monkeypatch.setattr(cloud, "episode_sources", sources)
    save_preview = Mock()
    monkeypatch.setattr(cloud, "save_animated_preview", save_preview)
    state = Mock()
    state.state = None
    make_state = Mock(return_value=state)
    monkeypatch.setattr(daily, "SceneState", make_state)
    load_cast = Mock(return_value={})

    def recover(state, model, worker, *, requested, correction, report, follow_up):
        assert requested == retry
        assert follow_up is (selection.get("TAKELAB_RECOVER_HELD") == "follow-up")
        report["status"] = "keyframe approved"

    monkeypatch.setattr(daily, "recover_held_keyframe", recover)
    daily.run_episode("ep_story_p1", Mock(), load_cast=load_cast)
    assert [row.args[1] for row in make_state.call_args_list] == scenes
    sources.assert_called_once()
    assert sources.call_args.kwargs == load_cast.call_args.kwargs == {"cached_only": True}
    save_preview.assert_not_called()
    state.dispatch.assert_not_called()
    report = json.loads((tmp_path / "output/trials/takelab-keyframe-recovery/recovery.json").read_text())
    assert [row["scene"] for row in report["cuts"]] == scenes


@pytest.mark.parametrize("job", ["render-trial", "production-review"])
def test_m2_lightweight_jobs_install_takelab_import_dependencies(job):
    workflow = Path(".github/workflows/m2_render_upload.yml").read_text(encoding="utf-8")
    steps = workflow.split(f"\n  {job}:\n", 1)[1].split("\n\n  ", 1)[0]
    assert "numpy" in steps or "-r requirements.txt" in steps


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


@pytest.mark.parametrize(("tier", "filename", "size"), [
    ("narration_fast", "profiles.json", (512, 288)),
    ("narration_detail", "profiles-detail.json", (832, 480)),
])
def test_motion_pilot_profile_binds_the_hosted_graph(tier, filename, size):
    config = Path("docker/takelab-comfy/motion-pilot") / filename
    profile, graph, fps, step = motion.profile(config, {"tier": tier}, "animate")
    markers = {"PROMPT": "A figure walks through a quiet room", "KEYFRAME": "key.png", "FPS": fps,
               "FRAMES": 97, "SEED": 42, "OUTPUT": "preview"}
    substitutions = {f"__FOLIOCASE_{name}__": value for name, value in markers.items()}
    bound, used = motion.bind(graph, substitutions)
    assert used == set(substitutions)
    assert fps == 24 and (97 - 1) % step == 0
    assert bound[profile["output_node"]]["inputs"]["filename_prefix"] == "preview"
    node = next(row for row in bound.values() if row["class_type"] == "LTXVImgToVideo")
    assert (node["inputs"]["width"], node["inputs"]["height"]) == size


def test_private_comparison_matches_seeds_and_never_dispatches_a_drive_preview(tmp_path, monkeypatch):
    seed = "takelab/ep_daily_p1/scene-1/" + "a" * 64 + ".zip"
    calls = []

    class State:
        def __init__(self, episode, scene, *, checkpoint, source=""):
            self.state = None
            self.checkpoint = checkpoint

        def resume(self):
            return None

        def save(self, value):
            self.state = value

        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

        def dispatch(self, step):
            calls.append((self.checkpoint, step))

    monkeypatch.setattr(daily, "reviewer", lambda: "gemini-fixture")
    monkeypatch.setattr(daily, "SceneState", State)
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(daily, "shot_plan", lambda *_: ([{"id": "shot-001"}], False))
    monkeypatch.setattr(daily, "keyframe_step", lambda *args, **options: None)
    render = Mock()
    monkeypatch.setattr(daily, "render_motion", render)
    monkeypatch.setattr(cloud, "motion_plan", lambda _: tmp_path / "plan.json")
    receipt = tmp_path / "assembly" / "fixture" / "receipt.json"
    receipt.parent.mkdir(parents=True)
    receipt.touch()
    receipt.with_name("preview.mp4").write_bytes(b"fixture")
    daily.compare(seed, Mock(), tmp_path / "compare")
    assert [step for _, step in calls] == ["assemble", "assemble"]
    control, detail = [call.args[3]["shot-001"] for call in render.call_args_list]
    assert (control["tier"], detail["tier"]) == ("narration_fast", "narration_detail")
    assert control["seed"] == detail["seed"]
    assert len(list((tmp_path / "compare").glob("*.mp4"))) == 2


def test_modal_worker_class_is_defined_in_its_own_container():
    source = Path("src/foliocase/trials/takelab_modal.py").read_text(encoding="utf-8")
    env_line = next(line for line in source.splitlines() if line.strip().startswith("env={\"TAKELAB_COMFY_ENTRY\""))
    assert "TAKELAB_COMFY_IMAGE" in env_line and "TAKELAB_MODAL_VOLUME" in env_line


def test_modal_worker_mount_includes_non_python_package_data():
    source = Path("src/foliocase/trials/takelab_modal.py").read_text(encoding="utf-8")
    # Modal's default policy would omit the JSON read by the Story Bible import.
    assert '.add_local_python_source("foliocase", ignore=[])' in source


def test_a_failed_prefetch_leaves_the_current_review_running(tmp_path, monkeypatch, capsys):
    events = []
    shots = [{"id": "shot-001"}, {"id": "shot-002"}]

    class State:
        state = "capture"

        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

        def dispatch(self, step, worker=None, *, shot, **options):
            events.append((step, shot))
            if step == "keyframe" and shot == "shot-002":
                raise daily.keys.ReferenceGenerationError(
                    "Cloudflare could not generate shot-002 with cast references (HTTP 400, code 3030).")
            if step == "keyframe":
                self.state = shot

    monkeypatch.setattr(daily.keys, "prepare", lambda _: (tmp_path, {"shots": shots}))
    monkeypatch.setattr(daily, "keyframe_evidence", lambda *_: ({"image_sha256": "first-image"}, True))
    daily.keyframe_step(State(), "shot-001", "gemini-fixture", Mock(), next_shot="shot-002")
    assert events == [("keyframe", "shot-001"), ("keyframe", "shot-002"), ("review-keyframe", "shot-001")]
    assert "shot-002 could not be prepared ahead" in capsys.readouterr().out


@pytest.mark.parametrize("quota", [True, False])
def test_a_provider_failure_pauses_or_holds_only_what_it_must(tmp_path, monkeypatch, quota):
    started, completed = [], set()

    class State:
        def __init__(self, episode_id, scene, *, source, checkpoint):
            self.scene = scene

        def resume(self, *, retry_shot):
            return False

        def save(self, initial):
            pass

        @contextmanager
        def bundle(self):
            from tempfile import TemporaryDirectory

            with TemporaryDirectory(dir=tmp_path) as folder:
                bundle = Path(folder) / "bundle"
                bundle.mkdir()
                if self.scene in completed:
                    path = bundle / "motion" / "revision" / "assembly" / "verified" / "receipt.json"
                    path.parent.mkdir(parents=True)
                    path.write_text(str(self.scene))
                yield bundle, Path(folder)

        def dispatch(self, step):
            completed.add(self.scene)

    def keyframes(state, *_):
        started.append(state.scene)
        if state.scene == 2:
            kind = daily.keys.ProviderQuotaExhausted if quota else daily.keys.ReferenceGenerationError
            raise kind("Cloudflare could not generate shot-004 with cast references (HTTP 429, code 4006).")

    monkeypatch.setenv("TAKELAB_DAILY_SOURCE", "a" * 64)
    monkeypatch.setenv("R2_BUCKET", "test")
    monkeypatch.setattr(daily, "reviewer", lambda: "gemini-fixture")
    monkeypatch.setattr(daily.cost, "start", Mock())
    monkeypatch.setattr(daily.cost, "bind", Mock())
    monkeypatch.setattr(cloud, "r2", Mock())
    monkeypatch.setattr(cloud, "episode_sources", Mock(return_value=[
        {"scene": index, "cut": cut, "state": f"source-{index}"} for index, cut in [(1, "long"), (2, "long"), (3, "long"), (4, "short")]
    ]))
    monkeypatch.setattr(cloud, "save_animated_preview", Mock())
    monkeypatch.setattr(daily, "SceneState", State)
    monkeypatch.setattr(daily, "shot_plan", lambda *_: ([{"id": "shot-001"}], False))
    monkeypatch.setattr(daily, "render_keyframes", keyframes)
    monkeypatch.setattr(daily, "render_motion", Mock())
    with pytest.raises(ValueError, match="allowance ran out at Long scene 2" if quota else "recovery in Long scene 2") as error:
        daily.run_episode("ep_story_p1", Mock())
    # A used-up quota stops at once: later scenes would only fail the same way and resume next run.
    assert started == ([1, 2] if quota else [1, 2, 3, 4])
    assert ("00:00 UTC" in str(error.value)) is quota
