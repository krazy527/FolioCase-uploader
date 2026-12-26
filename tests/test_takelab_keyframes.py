from collections import Counter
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


def test_held_keyframe_diagnostics_and_scoped_recovery(tmp_path, monkeypatch, capsys):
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
    daily.recover_keyframe(state, "shot-002", "", None)
    state.dispatch.assert_called_once_with("keyframe", None, shot="shot-002", attempt=4, correction="Fix framing")
    client.put_object.assert_not_called()
    assert archive.read_bytes() == original and held not in uploads
    fork = tmp_path / "fork.zip"
    fork.write_bytes(uploads[state.state])
    cloud.unpack(fork, tmp_path / "new", state.state)
    new_folder, _ = keys.prepare(tmp_path / "new")
    assert not (new_folder / "shot-002/take-4").exists()
    for name in ("shot-001/take-1/review.json", "shot-002/take-3/review.json"):
        assert (new_folder / name).read_bytes() == (folder / name).read_bytes()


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
