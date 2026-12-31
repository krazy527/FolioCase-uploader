from collections import Counter
from contextlib import contextmanager, nullcontext
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
from threading import Thread
from unittest.mock import Mock
from urllib.parse import urlsplit

from PIL import Image
import pytest

from foliocase.artwork import image_qa, keyframe_qa
from foliocase.trials import takelab, takelab_keyframes as keys, takelab_daily as daily, takelab_cloud as cloud


def private_bundle(root, frames, shots=()):
    inputs = root / "input"
    inputs.mkdir(parents=True)
    takelab.write_json(inputs / "episode.json", {"beats": [{"text": "The door is open."}]})
    (inputs / "voice.wav").write_bytes(b"voice fixture")
    (inputs / "picture.mp4").write_bytes(b"picture fixture")
    source = {"episode_id": "ep_private_p1", "scene_id": 1}
    takelab.write_json(root / "render_plan.json", {"version": takelab.VERSION, "source": source,
                       "revision": takelab.fingerprint(source), "frames": frames, "fps": 24, "source_shots": list(shots),
                       "files": takelab.file_manifest(inputs, takelab.INPUT_FILES)})
    return root


def reviewed_take(folder, plan, number, *, text=False, blank=False, wrong=False, minor=False, pending=False):
    shot, take = keys.attempt_folder(folder, plan, "shot-001", number)
    take.mkdir(parents=True)
    image = Image.new("RGB", (keys.WIDTH, keys.HEIGHT), "#151422")
    if not blank:
        image.paste("orange", (20, 20, 420, 420))
    image.save(take / "keyframe.png")
    takelab.write_json(take / "request.json", {})
    candidate = {"shot": shot["id"], "attempt": number, "references": {}, "plan_sha256": takelab.sha256(folder / "plan.json"),
                 "request_sha256": takelab.sha256(take / "request.json"), "image_sha256": takelab.sha256(take / "keyframe.png")}
    takelab.write_json(take / "keyframe.json", candidate)
    evidence = {"image_sha256": candidate["image_sha256"]}
    if pending:
        evidence["provider_pending"] = True
    else:
        evidence.update(ocr={"engine": "fixture", "text": ["lettering"] if text else []},
                        visual={"engine": "fixture", "verdict": "fail", "wrong_identity": wrong, "minor_position": minor})
    takelab.write_json(take / "review.json", keys.assess(candidate, evidence))
    return take


def test_daily_dispatch_uses_four_drive_portraits_and_saves_a_reviewable_take(tmp_path, monkeypatch):
    names = ["anvita", "hari", "kabir", "vikram"]
    bundle = private_bundle(tmp_path / "bundle", 48, [{
        "number": 1, "start_frame": 0, "end_frame": 48, "character_ids": names,
        "visual_prompt": "The four characters meet in the courtroom.",
    }])
    portraits = {}
    for index, name in enumerate(names):
        path = tmp_path / f"{name}.jpg"
        Image.new("RGB", (120, 120), (60 * index, 26, 35)).save(path)
        portraits[name] = path
    generated = Image.new("RGB", (keys.WIDTH, keys.HEIGHT), "#234567")
    generated.paste("#ab3424", (40, 40, 750, 500))
    raw = io.BytesIO()
    generated.save(raw, format="JPEG")
    fetch = Mock(return_value=raw.getvalue())
    monkeypatch.setattr(keys.artwork_providers, "fetch_cloudflare_flux_image", fetch)
    monkeypatch.setattr(keys.artwork_providers, "cloudflare_account", Mock(return_value=("account", {})))
    monkeypatch.setenv("R2_BUCKET", "fixture")
    monkeypatch.setattr(cloud, "r2", Mock())
    monkeypatch.setattr(cloud, "dispatch", Mock(side_effect=AssertionError("unexpected Modal keyframe")))
    checkpoint = "takelab/ep_private_p1/scene-1/" + "a" * 64 + ".zip"
    monkeypatch.setattr(cloud, "publish", Mock(return_value=checkpoint))
    state = daily.SceneState("ep_private_p1", 1)
    state.daily_preview = True
    state.cast_references = portraits

    @contextmanager
    def open_bundle(checkpoint=None):
        yield bundle, tmp_path

    monkeypatch.setattr(state, "bundle", open_bundle)
    for _ in range(2):
        state.dispatch("keyframe", Mock(), shot="shot-001", attempt=1, correction="")
    fetch.assert_called_once()
    assert fetch.call_args.kwargs["references"] == tuple((name, path.read_bytes()) for name, path in portraits.items())
    folder, plan = keys.prepare(bundle)
    _, take = keys.attempt_folder(folder, plan, "shot-001", 1)
    request = takelab.read_json(take / "request.json")
    assert request["engine"] == keys.REFERENCE_ENGINE
    assert all((folder / "references" / f"{digest}.jpeg").is_file() for digest in request["references"].values())
    report = Mock(return_value={"engine": "fixture", "text": [], "correction": "", "visual": True,
                                "minor_position": False, "wrong_identity": False,
                                **{f"reference_{index}": True for index in range(1, 5)}})
    monkeypatch.setattr(daily, "review_media", report)
    evidence, approved = daily.keyframe_evidence(state, checkpoint, "shot-001", 1, "gemini-fixture")
    assert approved and evidence["identity"]["scores"] == dict.fromkeys(names, 1)
    assert len(report.call_args.args[2]) == 5
    Image.new("RGB", (120, 120), "#043763").save(portraits["kabir"])
    with pytest.raises(ValueError, match="different portraits"):
        state.dispatch("keyframe", Mock(), shot="shot-001", attempt=1, correction="")
    fetch.assert_called_once()


@pytest.mark.parametrize("invalid_last", [False, True])
def test_daily_held_creative_choice_resumes_without_gpu_and_keeps_rejection(tmp_path, monkeypatch, invalid_last):
    monkeypatch.chdir(tmp_path)
    bundle = private_bundle(tmp_path / "bundle", 48)
    folder, plan = keys.prepare(bundle)
    reviewed_take(folder, plan, 1, text=True)
    reviewed_take(folder, plan, 2)
    reviewed_take(folder, plan, 3, wrong=True)
    if invalid_last:
        _, take = keys.attempt_folder(folder, plan, "shot-001", 4)
        take.mkdir()
        takelab.write_json(take / "request.json", {"shot": "shot-001", "attempt": 4})
        takelab.write_json(take / "job.json", {"prompt_id": "test-job"})
        takelab.write_json(take / "failure.json", {"prompt_id": "test-job", "invalid_image": True,
                            "request_sha256": takelab.sha256(take / "request.json")})
    else:
        reviewed_take(folder, plan, 4, text=True)
    archive = tmp_path / "held.zip"
    held = cloud.pack(bundle, archive)
    files = {held: archive.read_bytes()}
    client = Mock()
    client.get_object.return_value = {"Body": io.BytesIO(json.dumps({"state": held, "hold": True, "source": "same"}).encode())}
    client.head_object.return_value = {"ContentLength": archive.stat().st_size}
    client.download_file.side_effect = lambda bucket, key, path: Path(path).write_bytes(files[key])
    client.upload_file.side_effect = lambda path, bucket, key: files.update({key: Path(path).read_bytes()})
    monkeypatch.setattr(cloud, "r2", lambda: client)
    monkeypatch.setenv("R2_BUCKET", "private")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    state = daily.SceneState("ep_private_p1", 1, source="same")
    state.daily_preview = True
    assert state.resume() == held
    state.dispatch = Mock()
    for _ in range(2):
        daily.keyframe_step(state, "shot-001", "gemini-test", Mock())
    state.dispatch.assert_not_called()
    assert state.state != held and len(files) == 2
    with state.bundle() as (saved, _):
        manifest = takelab.read_json(keys.motion_input(saved))
        selected = manifest["shots"][0]
        assert selected["creator_review"] == "Visual audit failed" and "take-2" in selected["image"]
        motion_plan = daily.motion.prepare(saved)
        assert daily.motion.context(motion_plan)[-1]["shots"][0]["creator_review"] == "Visual audit failed"
        root, _ = keys.prepare(saved)
        chosen = root / selected["image"]
        assert takelab.read_json(chosen.with_name("review.json"))["status"] == "rejected"
        chosen.write_bytes(b"changed")
        with pytest.raises(ValueError, match="changed"):
            keys.motion_input(saved)
    with Image.open("output/trials/takelab-review/shot-001.jpg") as sheet:
        assert sheet.size == (1024, 704)


@pytest.mark.parametrize("case", ["wrong", "blank", "pending", "minor"])
def test_private_review_eligibility(tmp_path, monkeypatch, case):
    monkeypatch.chdir(tmp_path)
    folder, plan = keys.prepare(private_bundle(tmp_path / "scene", 48))
    reviewed_take(folder, plan, 1, **{case: True})
    choice = daily.creator.select(folder, plan["shots"][0], exhausted=case in {"wrong", "blank"})
    if case == "blank":
        assert choice is None
    elif case == "wrong":
        # A daily preview must finish: after every take, a wrong-identity image is the last resort, never earlier.
        assert choice["reason"] == "Visual audit failed, Wrong identity"
        assert daily.creator.select(folder, plan["shots"][0]) is None
    else:
        assert choice["reason"].startswith("Minor" if case == "minor" else "Gemini unavailable")


def test_daily_outage_records_pending_without_fabricating_visual_evidence(tmp_path, monkeypatch):
    bundle = private_bundle(tmp_path / "scene", 48)
    folder, plan = keys.prepare(bundle)
    take = reviewed_take(folder, plan, 1)
    (take / "review.json").unlink()
    from contextlib import nullcontext
    state = Mock(daily_preview=True)
    state.bundle.return_value = nullcontext((bundle, tmp_path))
    monkeypatch.setattr(daily, "review_media", Mock(side_effect=daily.ReviewUnavailable("503")))
    evidence, approved = daily.keyframe_evidence(state, "saved", "shot-001", 1, "gemini-test")
    assert not approved and evidence == {"image_sha256": takelab.sha256(take / "keyframe.png"), "provider_pending": True}
    state.daily_preview = False
    with pytest.raises(daily.ReviewUnavailable):
        daily.keyframe_evidence(state, "saved", "shot-001", 1, "gemini-test")


def test_repeated_text_changes_staging_without_dropping_review_detail():
    receipt = {"issues": ["Visible text", "Visual audit failed"],
               "evidence": {"correction": "Remove lettering on the wooden panel."}}
    assert daily.retry_direction([receipt]) == receipt["evidence"]["correction"]
    direction = daily.retry_direction([receipt, receipt])
    assert "matte background" in direction and direction.endswith("wooden panel.")
    assert daily.retry_direction([receipt], recovery=True) == direction
    receipt["evidence"]["correction"] = "x" * 380
    assert len(daily.retry_direction([receipt, receipt])) <= 400


def test_held_keyframe_diagnostics_and_scoped_recovery(tmp_path, monkeypatch, capsys, comfy_server):
    bundle = private_bundle(tmp_path / "scene", 180)
    folder, plan = keys.prepare(bundle)
    for shot, approved in [("shot-001", True), ("shot-002", False)]:
        for attempt in range(1, 2 if approved else 5):
            _, take = keys.attempt_folder(folder, plan, shot, attempt)
            take.mkdir(parents=True)
            takelab.write_json(take / "request.json", {"correction": "previous"})
            (take / "keyframe.png").write_bytes(shot.encode())
            data = {"shot": shot, "attempt": attempt, "references": {}, "plan_sha256": takelab.sha256(folder / "plan.json"),
                    "request_sha256": takelab.sha256(take / "request.json"), "image_sha256": takelab.sha256(take / "keyframe.png")}
            takelab.write_json(take / "keyframe.json", data)
            evidence = {"image_sha256": data["image_sha256"], "ocr": {"engine": "test", "text": []},
                        "visual": {"engine": "test", "verdict": "pass" if approved else "fail"}, "correction": "Fix framing"}
            takelab.write_json(take / "review.json", keys.assess(data, evidence))
    archive = tmp_path / "held.zip"
    held = cloud.pack(bundle, archive)
    original = archive.read_bytes()
    client = Mock()
    client.get_object.side_effect = lambda **_: {"Body": io.BytesIO(json.dumps(
        {"hold": True, "state": held, "source": "same"}).encode())}
    client.head_object.return_value = {"ContentLength": len(original)}
    client.download_file.side_effect = lambda bucket, key, path: Path(path).write_bytes(original)
    uploads = {}
    client.upload_file.side_effect = lambda path, bucket, key: uploads.update({key: Path(path).read_bytes()})
    monkeypatch.setattr(cloud, "r2", lambda: client)
    monkeypatch.setenv("R2_BUCKET", "fixture")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    state = daily.SceneState("ep_private_p1", 1, source="same")
    report = daily.held_keyframe(state, state.receipt(), "")
    assert report == {"status": "rejected keyframe", "shot": "shot-002", "issues": ["Visual audit failed"],
                      "missing": [], "correction": "Fix framing"}
    assert daily.held_keyframe(state, state.receipt(), "shot-001")["status"] == "no eligible keyframe"
    assert daily.held_keyframe(state, state.receipt(), "", follow_up=True)["status"] == "no eligible keyframe"
    with pytest.raises(ValueError, match="takelab_retry_shot=shot-002"):
        state.resume()
    assert "Fix framing" in capsys.readouterr().out
    with pytest.raises(ValueError, match="unchanged"):
        daily.SceneState("ep_private_p1", 1, source="edited").resume(retry_shot="shot-002")
    assert state.resume(retry_shot="shot-002") == held
    state.dispatch = Mock()
    with pytest.raises(ValueError, match="rejected"):
        daily.recover_keyframe(state, "shot-001", "", None)
    with pytest.raises(ValueError, match="already tried"):
        daily.recover_keyframe(state, "shot-002", "previous", None)
    assert not uploads
    daily.recover_keyframe(state, "shot-002", "", None, automatic=True)
    direction = state.dispatch.call_args.kwargs["correction"]
    assert "Simplify" in direction and direction.endswith("Fix framing")
    state.dispatch.assert_called_once_with("keyframe", None, shot="shot-002", attempt=4, correction=direction)
    client.put_object.assert_not_called()
    assert archive.read_bytes() == original and held not in uploads
    fork = tmp_path / "fork.zip"
    fork.write_bytes(uploads[state.state])
    cloud.unpack(fork, tmp_path / "new", state.state)
    new_folder, _ = keys.prepare(tmp_path / "new")
    assert not (new_folder / "shot-002/take-4").exists()
    assert takelab.read_json(new_folder / "shot-002/recovery.json")["automatic"] is True
    for name in ("shot-001/take-1/review.json", "shot-002/take-3/review.json"):
        assert (new_folder / name).read_bytes() == (folder / name).read_bytes()
    port, calls, server, _ = comfy_server
    server["pending"] = False
    workflow = tmp_path / "graph.json"
    takelab.write_json(workflow, {"1": {"class_type": "Example", "inputs": {
        "text": "__FOLIOCASE_PROMPT__"}},
        "2": {"class_type": "Sampler", "inputs": {"seed": "__FOLIOCASE_SEED__"}},
        "3": {"class_type": "SaveImage", "inputs": {"filename_prefix": "__FOLIOCASE_OUTPUT__"}}})
    args = (tmp_path / "new", "shot-002", workflow, "3", "fixture", {})
    image = keys.render(*args, port=port, attempt=4, correction=direction)
    request = takelab.read_json(image.parent / "request.json")
    original_seed = int(takelab.fingerprint([plan, "shot-002", 4])[:8], 16)
    assert server["seed"] == request["seed"] != original_seed
    assert server["prompt"].endswith(direction)
    assert keys.take_seed(plan, "shot-002", 3, new_folder) == keys.take_seed(plan, "shot-002", 3, folder)
    assert keys.render(*args, port=port, attempt=4, correction=direction) == image
    assert calls["/prompt"] == 1
    monkeypatch.setattr(state, "bundle", lambda *_: nullcontext((tmp_path / "new", tmp_path)))
    assert daily.held_keyframe(state, {"state": state.state, "hold": False}, "") == {
        "status": "saved replacement", "shot": "shot-002"}
    receipt = {"state": state.state, "hold": False, "source": "edited"}
    monkeypatch.setattr(state, "receipt", lambda: receipt)
    report = {}
    daily.recover_held_keyframe(state, "test-model", None, requested="", correction="", report=report)
    assert report == {"state": state.state, "status": "source changed"}
    receipt["source"] = "same"
    generate = Mock()
    audit = Mock(side_effect=daily.ReviewUnavailable("Try Gemini later"))
    with monkeypatch.context() as patch:
        patch.setattr(daily, "recover_keyframe", generate)
        patch.setattr(daily, "keyframe_step", audit)
        with pytest.raises(daily.ReviewUnavailable):
            daily.recover_held_keyframe(state, "test-model", None, requested="", correction="", report=report)
    assert report == {"state": receipt["state"], "status": "saved replacement", "shot": "shot-002"}
    audit.assert_called_once_with(state, "shot-002", "test-model", None)
    generate.assert_not_called()
    candidate = keys.verified_candidate(image.parent)
    evidence.update(image_sha256=candidate["image_sha256"])
    takelab.write_json(image.parent / "review.json", keys.assess(candidate, evidence))
    assert daily.held_keyframe(state, {"state": state.state, "hold": True}, "")["status"] == "manual direction required"
    with pytest.raises(ValueError, match="needs an approved keyframe"):
        keys.motion_input(tmp_path / "new")
    receipt["hold"] = True
    assert daily.held_keyframe(state, receipt, "", follow_up=True)["status"] == "follow-up ready"
    state.dispatch.reset_mock()
    audit.reset_mock()
    monkeypatch.setattr(daily, "keyframe_step", audit)
    with pytest.raises(daily.ReviewUnavailable):
        daily.recover_held_keyframe(state, "test-model", None, requested="", correction="", report=report, follow_up=True)
    replacement = takelab.read_json(new_folder / "shot-002/recovery.json")
    assert replacement["automatic"] is True and replacement["follow_up"] is True
    assert replacement["correction"].startswith("Follow the storyboard") and replacement["correction"].endswith("Fix framing")
    assert replacement["seed"] == (request["seed"] + 1) % 2**32
    state.dispatch.assert_called_once_with("keyframe", None, shot="shot-002", attempt=4,
                                           correction=replacement["correction"])
    audit.assert_called_once_with(state, "shot-002", "test-model", None)
    # Replay the same fixture bytes to exercise both saved audit states without another render.
    (tmp_path / "rejected-take").rename(image.parent)
    state.dispatch.reset_mock()
    audit.reset_mock()
    daily.recover_held_keyframe(state, "test-model", None, requested="", correction="", report=report, follow_up=True)
    assert report["status"] == "manual direction required"
    state.dispatch.assert_not_called()
    audit.assert_not_called()
    (image.parent / "review.json").unlink()
    receipt["hold"] = False
    with pytest.raises(daily.ReviewUnavailable):
        daily.recover_held_keyframe(state, "test-model", None, requested="", correction="", report=report, follow_up=True)
    assert report["status"] == "saved replacement"
    state.dispatch.assert_not_called()
    audit.assert_called_once_with(state, "shot-002", "test-model", None)


def test_plan_retains_source_cuts_and_leaves_cards_out_of_motion(tmp_path):
    bundle = private_bundle(tmp_path, 210, [
        {"number": 1, "start_frame": 0, "end_frame": 180, "visual_prompt": "A courier at the western door",
         "character_ids": ["courier"], "framing": "close_up"},
        {"number": 2, "start_frame": 180, "end_frame": 210, "card": True},
    ])
    root, plan = keys.prepare(bundle)
    assert keys.prepare(bundle) == (root, plan)
    assert [(shot["start_frame"], shot["end_frame"]) for shot in plan["shots"]] == [(0, 90), (90, 180)]
    assert plan["shots"][0]["character_ids"] == ["courier"]
    assert "Close up. A courier at the western door" in plan["shots"][0]["prompt"]
    assert plan["preserved_cards"] == [{"source_shot": 2, "start_frame": 180, "end_frame": 210}]

    cards = private_bundle(tmp_path / "cards", 36, [{"number": 1, "start_frame": 0, "end_frame": 36, "card": True}])
    assert takelab.read_json(keys.motion_input(cards))["shots"] == []


@pytest.fixture
def comfy_server():
    image = io.BytesIO()
    Image.new("RGB", (1280, 720), "#25334b").save(image, format="PNG")
    calls = Counter()
    state = {"pending": True}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def reply(self, body, mime="application/json"):
            content = json.dumps(body).encode() if mime == "application/json" else body
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def do_POST(self):
            calls[self.path] += 1
            raw = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/upload/image":
                name = raw.split(b'filename="')[1].split(b'"', 1)[0].decode()
                self.reply({"name": name, "type": "input", "subfolder": ""})
                return
            assert self.path == "/prompt"
            graph = json.loads(raw)["prompt"]
            assert isinstance(graph["2"]["inputs"]["seed"], int)
            state["seed"] = graph["2"]["inputs"]["seed"]
            state["prompt"] = graph["1"]["inputs"]["text"]
            if calls["/upload/image"]:
                assert graph["1"]["inputs"]["reference"].startswith("foliocase-ref-")
            assert "Keep the image free of lettering" in graph["1"]["inputs"]["text"]
            self.reply({"prompt_id": f"job-{calls['/prompt']}"})

        def do_GET(self):
            route = urlsplit(self.path).path
            calls[route] += 1
            if route == "/view":
                self.reply(image.getvalue(), "image/png")
                return
            assert route.startswith("/history/job-")
            result = {"status": {"completed": True}, "outputs": {"3": {"images": [
                {"filename": "scene.png", "type": "output", "subfolder": ""}]}}}
            self.reply({} if state["pending"] else {route.rsplit("/", 1)[1]: result})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, calls, state, image.getvalue()
        finally:
            server.shutdown()
            thread.join()


def test_local_comfy_retries_and_exact_image_gate(tmp_path, comfy_server, monkeypatch):
    port, calls, state, image = comfy_server
    bundle = private_bundle(tmp_path / "bundle", 72, [
        {"number": 1, "start_frame": 0, "end_frame": 72, "character_ids": ["courier"]}])
    portrait = tmp_path / "portrait.png"
    portrait.write_bytes(image)
    workflow = tmp_path / "api.json"
    takelab.write_json(workflow, {"1": {"class_type": "Example", "inputs": {"text": "__FOLIOCASE_PROMPT__",
                        "reference": "__FOLIOCASE_REF_courier__"}},
                       "2": {"class_type": "Sampler", "inputs": {"seed": "__FOLIOCASE_SEED__"}},
                       "3": {"class_type": "SaveImage", "inputs": {"filename_prefix": "__FOLIOCASE_OUTPUT__"}}})
    args = (bundle, "shot-001", workflow, "3", "pinned-test-profile", {"courier": portrait})
    with pytest.raises(TimeoutError, match="resume"):
        keys.render(*args, port=port, wait=1)
    assert calls["/prompt"] == 1
    state["pending"] = False
    first = keys.render(*args, port=port)
    assert keys.render(*args, port=port) == first
    assert calls["/prompt"] == calls["/upload/image"] == 1
    with pytest.raises(ValueError, match="confirmed failure or rejection"):
        keys.render(*args, port=port, attempt=2, correction="Frame the door clearly")

    evidence_file = tmp_path / "audit.json"
    evidence = {"image_sha256": takelab.sha256(first), "reviewer": "Editor",
                "ocr": {"engine": "PaddleOCR test receipt", "text": []},
                "visual": {"engine": "Vision test receipt", "verdict": "pass"}}
    takelab.write_json(evidence_file, evidence)
    assert keys.review(bundle, "shot-001", 1, evidence_file)["status"] == "held"
    with pytest.raises(ValueError, match="needs an approved keyframe"):
        keys.motion_input(bundle)
    evidence["identity"] = {"engine": "OpenCLIP test receipt", "scores": {"courier": .69}}
    takelab.write_json(evidence_file, evidence)
    assert keys.review(bundle, "shot-001", 1, evidence_file)["status"] == "rejected"
    second = keys.render(*args, port=port, attempt=2, correction="Match the courier's approved appearance")
    assert calls["/prompt"] == 2 and second != first

    def ocr(path, *_):
        assert path.read_bytes() == second.read_bytes()
        return {"engine": "Paddle fixture", "text": ["unwanted letters"]}

    def unexpected(*_):
        pytest.fail("Rejecting text must skip identity and paid visual checks")

    monkeypatch.setattr(keyframe_qa, "ocr_receipt", ocr)
    monkeypatch.setattr(keyframe_qa, "identity_receipt", unexpected)
    monkeypatch.setattr(keyframe_qa, "vision_receipt", unexpected)
    config = {"detection": "ocr-detect", "recognition": "ocr-read", "references": {"courier": portrait},
              "weights": "clip-weights", "regions": {}, "vision_model": "gemini-test"}
    assert keys.audit(bundle, "shot-001", 2, **config)["issues"] == ["Visible text"]

    monkeypatch.setattr(keyframe_qa, "ocr_receipt", lambda *_: {"engine": "Paddle fixture", "text": []})
    monkeypatch.setattr(keyframe_qa, "identity_receipt", lambda *_: {"engine": "OpenCLIP fixture", "scores": {"courier": .84}})
    monkeypatch.setattr(keyframe_qa, "vision_receipt", lambda *_: {"engine": "Gemini fixture", "verdict": "pass"})
    assert keys.audit(bundle, "shot-001", 2, **config)["status"] == "approved"
    with pytest.raises(ValueError, match="findings"):
        image_qa.parse_verdict({"verdict": "fail", "problems": []}, strict=True)
    handoff = keys.motion_input(bundle)
    assert takelab.read_json(handoff)["shots"][0]["image"] == "shot-001/take-2/keyframe.png"
    second.write_bytes(b"tampered")
    with pytest.raises(ValueError, match="keyframe or its request has changed"):
        keys.motion_input(bundle)


def refused(code=400, body=None):
    from urllib.error import HTTPError

    raw = body if isinstance(body, bytes) else json.dumps(body if body is not None else {"success": False, "errors": [
        {"code": 3030, "message": "AiError: AiError: Input prompt contains NSFW content. (ab12)"}]}).encode()
    return HTTPError("https://api.cloudflare.com/ai/run/model", code, "Bad Request", {}, io.BytesIO(raw))


def portrait_shot(tmp_path, monkeypatch, responses):
    bundle = private_bundle(tmp_path / "bundle", 48, [{
        "number": 1, "start_frame": 0, "end_frame": 48, "character_ids": ["kabir"],
        "visual_prompt": "Kabir stands in the rain at the edge of the terrace where Rohan fell. " * 20,
    }])
    portrait = tmp_path / "kabir.jpg"
    Image.new("RGB", (120, 120), "#335577").save(portrait)
    picture = io.BytesIO()
    Image.new("RGB", (keys.WIDTH, keys.HEIGHT), "#456789").save(picture, format="JPEG")
    fetch = Mock(side_effect=[picture.getvalue() if row == "image" else row for row in responses])
    monkeypatch.setattr(keys.artwork_providers, "fetch_cloudflare_flux_image", fetch)
    monkeypatch.setattr(keys.artwork_providers, "cloudflare_account", Mock(return_value=("account", {})))
    return bundle, {"kabir": portrait}, fetch


def test_a_refused_portrait_shot_retries_with_a_shorter_non_graphic_prompt_and_the_next_seed(tmp_path, monkeypatch, capsys):
    bundle, references, fetch = portrait_shot(tmp_path, monkeypatch, [refused(), "image"])
    take = keys.render_with_portraits(bundle, "shot-001", references).parent
    first, second = (call.args[0] for call in fetch.call_args_list)
    assert keys.SAFE_DIRECTION not in first and keys.SAFE_DIRECTION in second and len(second) < len(first)
    seed = takelab.read_json(take / "request.json")["seed"]
    assert [call.kwargs["seed"] for call in fetch.call_args_list] == [seed, (seed + 1) % 2**32]
    assert fetch.call_args_list[0].kwargs["references"] == fetch.call_args_list[1].kwargs["references"]
    saved = takelab.read_json(take / "keyframe.json")
    assert saved["provider_retry"] == {"status": 400, "code": 3030, "prompt": "safe", "seed": (seed + 1) % 2**32,
                                       "reason": "Input prompt contains NSFW content. (ab12)"}
    assert "provider_retry" not in takelab.read_json(take / "request.json")
    assert "HTTP 400, code 3030: Input prompt contains NSFW content" in capsys.readouterr().out
    # Resuming the same take reuses the saved image and never asks Cloudflare again.
    keys.render_with_portraits(bundle, "shot-001", references)
    assert fetch.call_count == 2


def test_repeated_refusals_report_cloudflares_reason_and_save_nothing(tmp_path, monkeypatch):
    bundle, references, fetch = portrait_shot(tmp_path, monkeypatch, [refused(), refused(), refused()])
    with pytest.raises(keys.ReferenceGenerationError,
                       match=r"shot-001 with cast references \(HTTP 400, code 3030: Input prompt contains NSFW content"):
        keys.render_with_portraits(bundle, "shot-001", references)
    folder, plan = keys.prepare(bundle)
    assert not keys.attempt_folder(folder, plan, "shot-001", 1)[1].exists()
    assert fetch.call_count == 1 + keys.SAFE_RETRIES


@pytest.mark.parametrize("make_error, detail", [
    (lambda: refused(429, {"errors": [{"code": 3036, "message": "Account limited"}]}), r"HTTP 429, code 3036: Account limited"),
    (lambda: refused(500, b"<html>upstream error</html>"), r"HTTP 500\)"),
])
def test_a_busy_provider_gets_one_more_try_after_a_wait(tmp_path, monkeypatch, make_error, detail):
    waits = []
    monkeypatch.setattr(keys.time, "sleep", waits.append)
    bundle, references, fetch = portrait_shot(tmp_path, monkeypatch, [make_error(), make_error()])
    with pytest.raises(keys.ReferenceGenerationError, match=detail) as raised:
        keys.render_with_portraits(bundle, "shot-001", references)
    assert not isinstance(raised.value, keys.ProviderQuotaExhausted)
    assert fetch.call_count == 2 and waits == [keys.BUSY_WAIT_SECONDS]
    bundle, references, fetch = portrait_shot(tmp_path / "again", monkeypatch, [make_error(), "image"])
    assert keys.render_with_portraits(bundle, "shot-001", references).is_file()


def test_a_used_up_daily_quota_stops_without_retrying(tmp_path, monkeypatch):
    waits = []
    monkeypatch.setattr(keys.time, "sleep", waits.append)
    quota = refused(429, {"errors": [{"code": 4006, "message": "you have used up your daily free allocation of 10,000 neurons"}]})
    bundle, references, fetch = portrait_shot(tmp_path, monkeypatch, [quota])
    with pytest.raises(keys.ProviderQuotaExhausted, match="code 4006: you have used up your daily free allocation"):
        keys.render_with_portraits(bundle, "shot-001", references)
    fetch.assert_called_once()
    assert waits == []


def lettering_only(folder, plan, number):
    """Correct staging, but OCR read lettering: the reviewer passed the picture itself."""
    take = reviewed_take(folder, plan, number, text=True)
    candidate = keys.verified_candidate(take)
    evidence = {"image_sha256": candidate["image_sha256"], "ocr": {"engine": "fixture", "text": ["सेल"]},
                "visual": {"engine": "fixture", "verdict": "pass", "wrong_identity": False, "minor_position": False}}
    takelab.write_json(take / "review.json", keys.assess(candidate, evidence))
    return take


def test_daily_keyframes_converge_instead_of_holding(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    select = daily.creator.select

    # Lettering alone on a correct picture goes on at once.
    folder, plan = keys.prepare(private_bundle(tmp_path / "one", 48))
    lettering_only(folder, plan, 1)
    assert select(folder, plan["shots"][0]) == keys.creator_option(folder, plan["shots"][0], 1)
    assert select(folder, plan["shots"][0])["reason"] == "Visible text"

    # A staging miss gets a second take; then the better of the two is used.
    folder, plan = keys.prepare(private_bundle(tmp_path / "two", 48))
    reviewed_take(folder, plan, 1)
    assert select(folder, plan["shots"][0]) is None
    reviewed_take(folder, plan, 2, text=True)
    choice = select(folder, plan["shots"][0])
    assert choice["attempt"] == 1 and choice["reason"] == "Visual audit failed"

    # Identity misses keep all four takes; only then is the least bad image used, and motion accepts it.
    bundle = private_bundle(tmp_path / "four", 48)
    folder, plan = keys.prepare(bundle)
    shot = plan["shots"][0]
    for number in (1, 2):
        reviewed_take(folder, plan, number, wrong=True, text=number == 1)
    assert select(folder, shot) is None
    for number in (3, 4):
        reviewed_take(folder, plan, number, wrong=True, text=True)
    choice = select(folder, shot, exhausted=True)
    assert choice["attempt"] == 2 and choice["reason"] == "Visual audit failed, Wrong identity"
    assert keys.creator_option(folder, shot, 2) is None
    keys.publish_file(folder / shot["id"] / "creator-review.json", metadata=choice)
    manifest = takelab.read_json(keys.motion_input(bundle))
    assert manifest["shots"][0]["creator_review"] == "Visual audit failed, Wrong identity"
