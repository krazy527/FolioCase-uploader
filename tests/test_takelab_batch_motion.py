from contextlib import contextmanager
import importlib.util
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
from unittest.mock import Mock

from PIL import Image, ImageDraw
import pytest

from foliocase.trials import takelab, takelab_batch_motion as batch, takelab_cloud as cloud, takelab_daily as daily
from foliocase.trials import takelab_keyframes as keys
from foliocase.trials import takelab_motion as motion
from foliocase.trials.takelab_storyboard_report import PROFILES
from foliocase.video.motion.takelab_media import RejectedPicture


def test_first_review_runs_while_worker_streams_second_shot(monkeypatch):
    started, rendered = Event(), Event()
    shot_ids = ("shot-001", "shot-002")
    requests = [{"shot": shot, "step": "motion", "stage": "animate", "attempt": 1, "correction": ""} for shot in shot_ids]
    monkeypatch.setattr(batch, "schedule", lambda state, attempt: (requests, []))

    class State:
        state = "initial"
        reviews = []

        def save(self, state):
            self.state = state

        def dispatch(self, step, **values):
            self.reviews.append((step, values["shot"], self.state))

    def stream(initial, jobs, worker):
        yield jobs[0], "first-render", "complete"
        assert started.wait(3), "First review was never submitted while streaming"
        rendered.set()
        yield jobs[1], "second-render", "complete"

    def evidence(state, shot, stage, attempt, model, *, checkpoint, allow_candidate):
        assert allow_candidate
        if shot == shot_ids[0]:
            assert checkpoint == "first-render"
            started.set()
            assert rendered.wait(3), "The second render waited for the first review"
        else:
            assert checkpoint == "second-render"
        return {"verdict": "pass"}

    monkeypatch.setattr(cloud, "stream_motion", stream)
    monkeypatch.setattr(daily, "motion_evidence", evidence)
    state, manifest = State(), {}
    assert batch.round_of_motion(state, "fixture", None, 1, manifest) == []
    assert state.reviews == [("review-motion", shot, "second-render") for shot in shot_ids]
    assert all(manifest[shot]["1"]["status"] == "pass" for shot in shot_ids)


def test_review_outage_keeps_render_for_the_next_run(monkeypatch):
    monkeypatch.setattr(batch, "schedule", lambda state, attempt: ([], ["shot-001"]))

    def unavailable(*args, **kwargs):
        raise daily.ReviewUnavailable("Temporary provider outage")

    monkeypatch.setattr(daily, "motion_evidence", unavailable)

    class State:
        state = "unchanged-render"

        def dispatch(self, *args, **kwargs):
            raise AssertionError("A failed review must not be recorded as a rejection")

    manifest = {}
    assert batch.round_of_motion(State(), "fixture", None, 1, manifest) == ["shot-001"]
    assert manifest["shot-001"]["1"] == {"status": "review pending", "state": "unchanged-render"}


def test_round_two_queues_only_confirmed_rejections_with_correction(tmp_path, monkeypatch):
    plan = tmp_path / "plan.json"
    takelab.write_json(plan, {"shots": [{"shot": f"shot-{number:03d}"} for number in range(1, 5)]})

    class State:
        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

    monkeypatch.setattr(cloud, "motion_plan", lambda bundle: plan)
    monkeypatch.setattr(batch, "unapproved", lambda base: base.name != "shot-001")
    monkeypatch.setattr(motion, "stage_path", lambda folder, shot, stage: (folder / shot["shot"], None))
    monkeypatch.setattr(motion, "failed_media", lambda base, stage, attempt:
                        ("freeze", "Keep the waveform moving.") if base.name == "shot-002" and attempt == 1 else None)
    prior = tmp_path / "shot-003" / "take-2"
    prior.mkdir(parents=True)
    (prior / "result.json").write_text("{}", encoding="utf-8")
    jobs, saved = batch.schedule(State(), 2)
    assert [(row["shot"], row["correction"]) for row in jobs] == [("shot-002", "Keep the waveform moving.")]
    assert saved == ["shot-003"]  # shot-004 has neither a reviewed rejection nor a saved retry


def test_wan_first_last_uses_two_explicit_endpoints_and_both_noise_stages():
    _, graph, fps, step, portrait = motion.animation_profile(PROFILES / "profiles-wan-flf.json",
        {"tier": "wan_flf", "animation_cut": "short", "end_image": "ending.png"}, "animate")
    values = {"KEYFRAME": "start.png", "END_KEYFRAME": "end.png", "PROMPT": "The prop changes.",
              "SEED": 9, "OUTPUT": "shot", "FPS": fps, "FRAMES": 65}
    bound, used = motion.bind(graph, {f"__FOLIOCASE_{key}__": value for key, value in values.items()})
    assert len(used) == len(values) and fps == 16 and step == 4 and portrait
    assert bound["13"]["inputs"]["end_image"] == ["12", 0]
    assert bound["13"]["inputs"]["width"] < bound["13"]["inputs"]["height"]
    assert bound["14"]["inputs"]["end_at_step"] == bound["15"]["inputs"]["start_at_step"] == 2


def test_stream_rejects_out_of_order_checkpoint(monkeypatch):
    initial = "takelab/ep_batch_p1/scene-1/" + "a" * 64 + ".zip"

    class Bucket:
        deleted = []

        def generate_presigned_url(self, method, **options):
            return options["Params"]["Key"]

        def delete_object(self, **options):
            self.deleted.append(options["Key"])

    bucket = Bucket()
    monkeypatch.setattr(cloud, "r2", lambda: bucket)
    monkeypatch.setenv("R2_BUCKET", "fixture")

    def worker(state, get_url, jobs):
        yield 1, initial, "complete", {}

    job = {"step": "motion", "stage": "animate", "shot": "shot-001", "attempt": 1, "state": initial}
    with pytest.raises(ValueError, match="unexpected scene checkpoint"):
        list(cloud.stream_motion(initial, [job], worker))
    assert len(bucket.deleted) == 1


def test_picture_qc_keeps_the_model_warm_for_the_next_shot(tmp_path, monkeypatch):
    app = SimpleNamespace(local_entrypoint=lambda: (lambda function: function))
    monkeypatch.setitem(sys.modules, "modal", SimpleNamespace(App=lambda name: app))
    monkeypatch.delenv("TAKELAB_COMFY_IMAGE", raising=False)
    monkeypatch.delenv("TAKELAB_MODAL_VOLUME", raising=False)
    file = Path("src/foliocase/trials/takelab_modal.py")
    spec = importlib.util.spec_from_file_location("test_worker", file)
    worker = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(worker)
    server = Mock()
    server.media_size.return_value = 0
    monkeypatch.setattr(worker, "render", Mock(side_effect=[RejectedPicture("freeze", "Frozen picture"), None]))
    monkeypatch.setattr(worker, "observe_gpu", lambda path: pytest.MonkeyPatch.context())
    request = {"step": "motion"}
    assert worker.checked_render(server, request, tmp_path, tmp_path)[0] == "picture rejected (freeze)"
    assert worker.checked_render(server, request, tmp_path, tmp_path)[0] == "complete"
    server.stop.assert_not_called()


def test_end_edit_reuses_its_exact_opening_without_a_second_provider_request(tmp_path, monkeypatch):
    opening = tmp_path / "opening.png"
    image = Image.new("RGB", (1280, 720), "red")
    ImageDraw.Draw(image).rectangle((0, 0, 610, 680), fill="white")
    image.save(opening)
    image_sha = takelab.sha256(opening)
    result = opening.read_bytes()
    generate = Mock(return_value=result)
    monkeypatch.setattr(keys.artwork_providers, "cloudflare_account", lambda: ("fixture", {}))
    monkeypatch.setattr(keys.artwork_providers, "fetch_cloudflare_flux_image", generate)
    shot = {"id": "shot-001", "storyboard": {"ending": "The lamp is on", "action": "Switch on the lamp",
                                              "framing": "detail insert"}}
    source = {"image": opening.name, "image_sha256": image_sha}
    first = keys.ending_candidate(tmp_path, shot, source)
    assert first == keys.ending_candidate(tmp_path, shot, source)
    assert generate.call_count == 1 and generate.call_args.kwargs["references"][0][1] == result
    changed = {**shot, "storyboard": {**shot["storyboard"], "ending": "The lamp is now off"}}
    with pytest.raises(ValueError, match="no longer matches"):
        keys.ending_candidate(tmp_path, changed, source)


def test_changed_predecessor_rechecks_only_its_next_accepted_shot(tmp_path, monkeypatch):
    shots = [{"shot": f"shot-{index:03d}"} for index in range(1, 4)]
    plan = tmp_path / "plan.json"
    takelab.write_json(plan, {"shots": shots})
    for index in (2, 3):
        folder = tmp_path / f"shot-{index:03d}" / "take-1"
        folder.mkdir(parents=True)
        takelab.write_json(folder / "review.json", {"evidence": {"preceding_sha256": f"shot-{index - 1:03d} old"}})

    class State:
        state = "latest"
        dispatch = Mock()

        @contextmanager
        def bundle(self):
            yield tmp_path, tmp_path

    monkeypatch.setattr(cloud, "motion_plan", lambda _: plan)
    monkeypatch.setattr(motion, "stage_path", lambda folder, shot, stage: (folder / shot["shot"], None))
    monkeypatch.setattr(motion, "accepted", lambda base, _: (base / "take-1" / "picture.mp4",
                        f"{base.name} {'new' if base.name == 'shot-001' else 'old'}", "review-hash"))
    audit = Mock(return_value={"verdict": "pass"})
    monkeypatch.setattr(daily, "motion_evidence", audit)
    state = State()
    assert batch.final_seams(state, "fixture") == []
    audit.assert_called_once_with(state, "shot-002", "animate", 1, "fixture", checkpoint="latest")
    assert state.dispatch.call_args.kwargs["shot"] == "shot-002"
