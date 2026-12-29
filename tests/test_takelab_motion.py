from collections import Counter
from email import policy
from email.parser import BytesParser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import json
from pathlib import Path
import subprocess
from threading import Thread
from contextlib import contextmanager
from unittest.mock import Mock
from urllib.parse import parse_qs, urlsplit
import wave

import numpy as np
from PIL import Image
import pytest

from foliocase.audio import takelab_mix as audio_mix
from foliocase.publishing import takelab_preview
from foliocase.trials import takelab, takelab_assemble, takelab_audio, takelab_keyframes as keys, takelab_motion as motion
from foliocase.trials import takelab_daily as daily, takelab_cloud as cloud
from foliocase.video.media_tools import ffmpeg, unsupported_media_tools
from foliocase.video.motion import takelab_media


pytestmark = pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")


def fixture_media(root):
    plate = root / "plate.mp4"
    audio = root / "fx.flac"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=2",
           "-f", "lavfi", "-i", "sine=frequency=320:sample_rate=48000:duration=2", "-c:v", "libx264",
           "-threads", "2", "-c:a", "aac", str(plate))
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=610:sample_rate=44100:duration=1.49", str(audio))
    return plate, audio


def stage_two_bundle(root, picture):
    voice = root / "preview-original.wav"
    ffmpeg("-i", str(picture), "-map", "0:a:0", "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le",
           "-af", "atrim=end_sample=94000", str(voice))
    episode = {"episode_id": "ep_pilot_p1", "script": {"scenes": [{"scene_id": 1, "narration": "A courier opens a door."}]}}
    native = {"scene_id": 1, "frames": 50, "shots": [{"number": 1, "start_frame": 0, "end_frame": 37},
              {"number": 2, "start_frame": 37, "end_frame": 50, "card": True}]}
    paced = takelab_preview.paced_voice(voice, root / "preview-paced.wav", 1.0)
    bundle = takelab.export_scene(episode, 1, paced, picture, output_root=root / "trials", native_plan=native, native_fps=25,
                                  preview_tempo=1.0)
    folder, _ = keys.prepare(bundle)
    take = folder / "shot-001" / "take-1"
    take.mkdir(parents=True)
    picture = take / "keyframe.png"
    Image.new("RGB", (1280, 720), "#062734").save(picture)
    takelab.write_json(take / "request.json", {"engine": "fixture"})
    takelab.write_json(take / "keyframe.json", {"shot": "shot-001", "attempt": 1, "references": {},
                       "image_sha256": takelab.sha256(picture), "request_sha256": takelab.sha256(take / "request.json"),
                       "plan_sha256": takelab.sha256(folder / "plan.json")})
    verified = keys.verified_candidate(take)
    report = keys.assess(verified, {"image_sha256": verified["image_sha256"],
                         "ocr": {"engine": "fixture", "text": []}, "visual": {"engine": "fixture", "verdict": "pass"}})
    takelab.write_json(take / "review.json", report)
    return bundle, episode, voice, native


def write_profiles(root):
    common = {"filename_prefix": "__FOLIOCASE_OUTPUT__"}
    for stage, output, fields in [
        ("dialogue_14b", "SaveVideo", ("KEYFRAME", "FRAMES", "FPS", "PROMPT", "SEED")),
        ("lip-sync", "VHS_VideoCombine", ("VIDEO", "AUDIO")),
        ("foley", "SaveAudio", ("VIDEO", "SECONDS", "PROMPT", "NEGATIVE")),
    ]:
        takelab.write_json(root / f"{stage}.json", {"1": {"class_type": "FixtureModel",
                            "inputs": {key.lower(): f"__FOLIOCASE_{key}__" for key in fields}},
                           "2": {"class_type": output, "inputs": common}})
    path = root / "profiles.json"
    takelab.write_json(path, {stage: {"workflow": f"{stage}.json", "output_node": "2", "engine": f"pinned-{stage}",
                                     "frame_step": 4} for stage in ("dialogue_14b", "lip-sync", "foley")})
    return path


@pytest.fixture
def media_server(tmp_path):
    plate, foley = fixture_media(tmp_path)
    speech = tmp_path / "speech25.mp4"
    ffmpeg("-i", str(plate), "-vf", "fps=25", "-an", "-threads", "2", "-c:v", "libx264", str(speech))
    counts, prompts, uploads = Counter(), {}, {}
    state = {"pending": True}

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def send_bytes(self, data, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def send_json(self, value):
            self.send_bytes(json.dumps(value).encode(), "application/json")

        def do_POST(self):
            counts[self.path] += 1
            data = self.rfile.read(int(self.headers["Content-Length"]))
            if self.path == "/upload/image":
                mime = self.headers["Content-Type"].encode()
                parts = BytesParser(policy=policy.default).parsebytes(b"Content-Type: " + mime + b"\r\n\r\n" + data)
                file = next(part for part in parts.iter_parts() if part.get_filename())
                name = file.get_filename()
                uploads[name] = file.get_payload(decode=True)
                self.send_json({"name": name, "type": "input", "subfolder": ""})
                return
            graph = json.loads(data)["prompt"]
            kind = graph["2"]["class_type"]
            identifier = f"job-{counts['/prompt']}"
            prompts[identifier] = graph
            assert kind in {"SaveVideo", "VHS_VideoCombine", "SaveAudio"}
            self.send_json({"prompt_id": identifier})

        def do_GET(self):
            target = urlsplit(self.path)
            if target.path == "/view":
                filename = parse_qs(target.query)["filename"][0]
                media = {"animate.mp4": plate, "speech.mp4": speech, "foley.flac": foley}
                self.send_bytes(media[filename].read_bytes(), "application/octet-stream")
                return
            prompt_id = target.path.rsplit("/", 1)[1]
            if state["pending"]:
                self.send_json({})
                return
            kind = prompts[prompt_id]["2"]["class_type"]
            slot, file = {"SaveVideo": ("images", "animate.mp4"), "VHS_VideoCombine": ("gifs", "speech.mp4"),
                          "SaveAudio": ("audio", "foley.flac")}[kind]
            self.send_json({prompt_id: {"status": {"completed": True}, "outputs": {"2": {
                slot: [{"filename": file, "type": "output", "subfolder": ""}]}}}})

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.server_port, plate, counts, state, prompts, uploads
        finally:
            server.shutdown()
            thread.join()


def reviewed(plan, stage, file, tmp_path):
    data = {"sha256": takelab.sha256(file), "verdict": "pass", **{key: True for key in motion.QA[stage]}}
    path = tmp_path / "evidence.json"
    takelab.write_json(path, data)
    return motion.review(plan, "shot-001", stage, 1, path)


def test_daily_media_failure_retries_once_and_assembles_verified_take(tmp_path, media_server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    port, plate, counts, server, prompts, _ = media_server
    server["pending"] = False
    scene, _, _, _ = stage_two_bundle(tmp_path, plate)
    plan = motion.prepare(scene)
    profiles = write_profiles(tmp_path)
    config = takelab.read_json(profiles)
    config["narration_fast"] = config["dialogue_14b"]
    takelab.write_json(profiles, config)
    original = takelab_media.conform_video
    def conform(*args, **kwargs):
        if counts["/prompt"] == 1:
            raise ValueError("Motion output is too short. It must cover 46 frames on the 24 fps clock.")
        return original(*args, **kwargs)
    monkeypatch.setattr(takelab_media, "conform_video", conform)
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(tmp_path / "summary.md"))
    monkeypatch.setattr(daily, "review_media", Mock(return_value={
        "engine": "fixture", "continuity": True, "motion": False, "identity_preserved": True,
        "text": [], "correction": "Move the door."}))
    monkeypatch.setattr(cloud, "publish", Mock(return_value="selected"))

    class State:
        daily_preview = True
        client = bucket = state = None
        @contextmanager
        def bundle(self):
            yield scene, tmp_path

        def save(self, saved):
            self.state = saved

        def dispatch(self, step, worker=None, **values):
            if step == "motion":
                try:
                    motion.render(plan, values["shot"], values["stage"], profiles, port=port,
                                  attempt=values["attempt"], correction=values["correction"])
                except ValueError as exc:
                    assert "too short" in str(exc)
                    assert daily.recoverable_motion(plan)
                    raise cloud.HostedShotError("failed", "held") from exc
            else:
                report = tmp_path / "evidence.json"
                takelab.write_json(report, json.loads(values["evidence"]))
                motion.review(plan, values["shot"], values["stage"], values["attempt"], report)

    state = State()
    for _ in range(2):
        daily.motion_step(state, "shot-001", "animate", "fixture", Mock())
    assert state.state == "selected" and counts["/prompt"] == 2
    assert prompts["job-2"]["1"]["inputs"]["frames"] > prompts["job-1"]["1"]["inputs"]["frames"]
    assert "Motion output is too short" in (tmp_path / "summary.md").read_text()
    assert "take-2" in takelab.read_json(motion.assembly_input(plan))["shots"][0]["picture"]
    base = plan.parent / "shot-001" / "animate"
    takelab.write_json(base / "take-1" / "failure.json", {"request_sha256": "changed"})
    with pytest.raises(ValueError, match="does not match"):
        motion.accepted(base, "animate")


def test_daily_animation_hold_uses_existing_verified_takes(tmp_path, media_server, monkeypatch):
    monkeypatch.chdir(tmp_path)
    port, plate, counts, server, _, _ = media_server
    server["pending"] = False
    bundle, _, _, _ = stage_two_bundle(tmp_path, plate)
    plan = motion.prepare(bundle)
    profiles = write_profiles(tmp_path)
    config = takelab.read_json(profiles)
    config["narration_fast"] = config["dialogue_14b"]
    takelab.write_json(profiles, config)
    for number in (1, 2):
        picture = motion.render(plan, "shot-001", "animate", profiles, port=port, attempt=number,
                                correction="Keep the door still." if number == 2 else "")
        evidence = tmp_path / "review.json"
        takelab.write_json(evidence, {"verdict": "fail", "sha256": takelab.sha256(picture),
                                     "continuity": number == 1, "motion": False})
        motion.review(plan, "shot-001", "animate", number, evidence)
    base = picture.parent.parent
    with pytest.raises(ValueError, match="reviewed animate"):
        motion.accepted(base, "animate")
    archive = tmp_path / "held.zip"
    held = cloud.pack(bundle, archive)
    files = {held: archive.read_bytes()}
    client = Mock()
    client.get_object.return_value = {"Body": io.BytesIO(json.dumps({"state": held, "source": "same", "hold": True}).encode())}
    client.head_object.return_value = {"ContentLength": archive.stat().st_size}
    client.download_file.side_effect = lambda bucket, key, path: Path(path).write_bytes(files[key])
    client.upload_file.side_effect = lambda path, bucket, key: files.update({key: Path(path).read_bytes()})
    monkeypatch.setattr(cloud, "r2", lambda: client)
    monkeypatch.setenv("R2_BUCKET", "fixture")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    state = daily.SceneState("ep_pilot_p1", 1, source="same")
    state.daily_preview = True
    state.dispatch = Mock()
    assert state.resume() == held
    for _ in range(2):
        daily.motion_step(state, "shot-001", "animate", "gemini-test", Mock())
    state.dispatch.assert_not_called()
    assert counts["/prompt"] == 2 and len(files) == 2
    assert Path("output/trials/takelab-review/shot-001-animation.jpg").is_file()
    with state.bundle() as (saved, _):
        path = cloud.motion_plan(saved)
        assembly = takelab.read_json(motion.assembly_input(path))
        assert "take-1" in assembly["shots"][0]["picture"]
        chosen = path.parent / assembly["shots"][0]["picture"]
        assert takelab.read_json(chosen.with_name("review.json"))["evidence"]["verdict"] == "fail"
        chosen.write_bytes(b"changed")
        with pytest.raises(ValueError, match="checksum"):
            motion.assembly_input(path)
    for number in (1, 2):
        review = base / f"take-{number}" / "review.json"
        receipt = takelab.read_json(review)
        if number == 1:
            receipt["evidence"]["wrong_identity"] = True
        else:
            receipt["evidence"]["identity_preserved"] = False
        takelab.write_json(review, receipt)
    # Both takes lost the character: the least flawed one still lets the preview finish, and says why.
    choice = motion.animation_choice(base)
    assert choice["attempt"] == 1 and choice["reason"] == "Least flawed take: motion, identity"


def test_private_motion_lip_sync_and_foley_handoff(tmp_path, media_server):
    port, plate, counts, state, prompts, uploads = media_server
    bundle, episode, original_voice, native_plan = stage_two_bundle(tmp_path, plate)
    directions = tmp_path / "directions.json"
    takelab.write_json(directions, {"shot-001": {"tier": "dialogue_14b"}})
    with pytest.raises(ValueError, match="named speaker"):
        motion.prepare(bundle, directions)
    takelab.write_json(directions, {"shot-001": {"tier": "dialogue_14b", "foley": True, "foley_prompt": "A wooden latch",
                       "speech": {"speaker": "courier", "start_frame": 4, "end_frame": 25}}})
    plan = motion.prepare(bundle, directions)
    assert motion.prepare(bundle, directions) == plan
    profiles = write_profiles(tmp_path)
    with pytest.raises(TimeoutError, match="resume"):
        motion.render(plan, "shot-001", "animate", profiles, port=port, wait=1)
    state["pending"] = False
    picture = motion.render(plan, "shot-001", "animate", profiles, port=port)
    assert motion.render(plan, "shot-001", "animate", profiles, port=port) == picture
    assert counts["/prompt"] == 1 and prompts["job-1"]["1"]["inputs"]["frames"] == 49
    stream, = takelab_media.streams(picture, count=True)
    assert (stream["nb_read_frames"], stream["avg_frame_rate"], stream["time_base"]) == ("36", "24/1", "1/24000")
    assert len(takelab.read_json(picture.with_name("result.json"))["review_frames"]) == 3
    with pytest.raises(ValueError, match="reviewed animate"):
        motion.render(plan, "shot-001", "lip-sync", profiles, port=port)
    reviewed(plan, "animate", picture, tmp_path)
    lips = motion.render(plan, "shot-001", "lip-sync", profiles, port=port)
    lip_stream, = takelab_media.streams(lips, count=True)
    assert lip_stream["avg_frame_rate"] == "24/1" and lip_stream["nb_read_frames"] == "36"
    spoken = prompts["job-2"]["1"]["inputs"]["audio"]
    with wave.open(io.BytesIO(uploads[spoken]), "rb") as audio:
        raw = audio.readframes(audio.getnframes())
        assert audio.getnframes() == 72_000
        assert not any(raw[:4 * 2000 * 4]) and any(raw[4 * 2000 * 4:25 * 2000 * 4])
        assert not any(raw[25 * 2000 * 4:])
    reviewed(plan, "lip-sync", lips, tmp_path)
    foley = motion.render(plan, "shot-001", "foley", profiles, port=port)
    assert takelab.pcm_samples(foley) == 72_000
    assert "No music or speech" in prompts["job-3"]["1"]["inputs"]["prompt"]
    with pytest.raises(ValueError, match="reviewed foley"):
        motion.assembly_input(plan)
    review = reviewed(plan, "foley", foley, tmp_path)
    handoff = motion.assembly_input(plan)
    accepted = takelab.read_json(handoff)
    assert [item["kind"] for item in accepted["shots"]] == ["motion", "preserved_card"]
    assert accepted["shots"][0]["picture_sha256"] == takelab.sha256(lips)
    assert accepted["shots"][0]["foley_review_sha256"] == takelab.sha256(review)
    assert accepted["shots"][0]["foley_start_sample"] == 0
    config = tmp_path / "mix-settings.json"
    takelab.write_json(config, {"target_lufs": -14, "beds": {"ambience": {"file": str(foley),
                                                                        "start_frame": 8, "end_frame": 20}}})
    receipt_path = takelab_audio.mix(handoff, config)
    assert takelab_audio.mix(handoff, config) == receipt_path
    receipt = takelab.read_json(receipt_path)
    output = receipt_path.parent
    assert receipt["request"]["samples"] == 96_000
    assert receipt["request"]["assembly_sha256"] == takelab.sha256(handoff)
    assert receipt["foley"][0]["review_sha256"] == takelab.sha256(review)
    assert receipt["listening_master"]["status"] == "verified"
    assert receipt["listening_master"]["output_true_peak_dbtp"] <= -1
    assert -15 <= receipt["listening_master"]["output_lufs"] <= -13
    voice = audio_mix.read_audio(bundle / "input" / "voice.wav", 96_000)
    np.testing.assert_array_equal(audio_mix.read_audio(output / "voice.wav", 96_000), voice)
    placements = audio_mix.read_audio(output / "foley.wav", 96_000)
    assert np.any(placements[:72_000]) and not np.any(placements[72_000:])
    bed = audio_mix.read_audio(output / "ambience.wav", 96_000)
    assert not np.any(bed[:16_000]) and np.any(bed[16_000:40_000]) and not np.any(bed[40_000:])
    np.testing.assert_allclose(audio_mix.read_audio(output / "premaster.wav", 96_000), voice + placements + bed)
    srt = tmp_path / "scene.srt"
    srt.write_text("1\n00:00:00,400 --> 00:00:01,400\nThe courier opens the door.\n", encoding="utf-8")
    settings = tmp_path / "delivery.json"
    font_path = next((candidate for candidate in (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
                                                     Path("C:/Windows/Fonts/arialbd.ttf")) if candidate.is_file()), None)
    delivery = {"outro": {"video": str(plate)}, "captions": str(srt)}
    if font_path:
        delivery.update(latin_font=str(font_path), titles=[{"shot": "shot-001", "text": "Courier at the gate",
                                                            "start_frame": 6, "end_frame": 30}])
    takelab.write_json(settings, delivery)
    export = takelab_assemble.assemble(handoff, receipt_path, settings)
    report = takelab.read_json(export)
    assert takelab_assemble.assemble(handoff, receipt_path, settings) == export
    assert report["request"]["mix_sha256"] == takelab.sha256(receipt_path)
    assert report["picture"]["frames"] == 96
    assert [(row["kind"], row["start_frame"]) for row in report["segments"]] == [
        ("motion", 0), ("preserved_card", 36), ("outro", 48),
    ]
    if font_path:
        assert report["segments"][0]["operation"] == "title_composited"
        region = "select=eq(n\\,12),crop=1550:130:185:124"
        raw = [takelab_media.run_ffmpeg("-i", path, "-vf", region, "-frames:v", 1, "-pix_fmt", "gray", "-f",
                                       "rawvideo", "-").stdout for path in (lips, export.with_name("preview.mp4"))]
        assert len(raw[0]) == len(raw[1]) == 1550 * 130
        assert np.count_nonzero(np.abs(np.frombuffer(raw[0], dtype=np.uint8).astype(int)
                                      - np.frombuffer(raw[1], dtype=np.uint8)) > 40) > 1500
    assert report["audio"]["samples"] == 192_000 and report["audio"]["av_end_delta_samples"] == 0
    assert -15 <= report["audio"]["encoded_lufs"] <= -13 and report["audio"]["encoded_true_peak_dbtp"] <= -1
    assert report["caption_cues"] == 1 and export.with_name("captions.srt").read_bytes() == srt.read_bytes()
    release_input = takelab_preview.SceneDelivery(episode, export)
    assert release_input.scene_media(tmp_path, 2, original_voice, native_plan, 25, 1.0) == {}
    with pytest.raises(ValueError, match="timing or shot plan changed"):
        release_input.scene_media(tmp_path, 1, original_voice, native_plan, 25, 1.01)
    released = release_input.scene_media(tmp_path, 1, original_voice, native_plan, 25, 1.0)
    assert release_input.used and released["scene_picture_frames"] == 48
    assert takelab.sha256(released["scene_foley"]) == release_input.provenance["foley_sha256"]
    assert takelab.sha256(released["scene_picture"]) == report["files"]["preview.mp4"]["sha256"]
    export.with_name("preview.mp4").write_bytes(b"tampered")
    with pytest.raises(ValueError, match="checksum"):
        takelab_assemble.assemble(handoff, receipt_path, settings)
    (output / "premaster.wav").write_bytes(b"changed premaster")
    with pytest.raises(ValueError, match="checksum"):
        takelab_assemble.assemble(handoff, receipt_path, settings)
    foley.write_bytes(b"changed")
    with pytest.raises(ValueError, match="checksum"):
        takelab_audio.mix(handoff, config)


def test_motion_qc_rejects_short_and_frozen_takes(tmp_path):
    source = tmp_path / "still.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=320x180:r=24:d=1.5", "-c:v", "libx264", str(source))
    with pytest.raises(ValueError, match="too short"):
        takelab_media.conform_video(source, tmp_path / "short.mp4", 36, animate=True, allow_hold=False)
    with pytest.raises(ValueError, match="freeze"):
        takelab_media.conform_video(source, tmp_path / "freeze.mp4", 36, animate=False, allow_hold=False)


def test_portrait_animation_keeps_the_audited_crop_moving(tmp_path):
    source, conformed = tmp_path / "portrait.mp4", tmp_path / "locked.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=180x320:rate=24:duration=2", "-c:v", "libx264", str(source))
    report = takelab_media.conform_video(source, conformed, 36, animate=True, allow_hold=False, portrait=True)
    assert report["frames"] == 36 and report["freeze_detected"] is False
    still = tmp_path / "still.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=180x320:r=24:d=2", "-c:v", "libx264", str(still))
    with pytest.raises(ValueError, match="freeze"):
        takelab_media.conform_video(still, tmp_path / "freeze.mp4", 36, animate=True, allow_hold=False, portrait=True)


def test_wan_recovery_workflow_binds_native_image_to_video_inputs():
    profiles = Path(__file__).resolve().parents[1] / "docker/takelab-comfy/motion-pilot/profiles-wan-recovery.json"
    profile, graph, fps, step = motion.profile(profiles, {"tier": "wan_recovery"}, "animate")
    values = {"PROMPT": "The witness turns to speak.", "KEYFRAME": "approved.png", "FRAMES": 49,
              "FPS": fps, "SEED": 42, "OUTPUT": "clip"}
    inputs = {f"__FOLIOCASE_{key}__": value for key, value in values.items()}
    bound, used = motion.bind(graph, inputs)
    latent = bound["8"]
    assert step == 4 and fps == 24
    assert profile["engine"] == f"wan2.2-ti2v-5b@{motion.WAN_RECOVERY_REVISION}"
    assert used == set(inputs)
    assert latent["class_type"] == "Wan22ImageToVideoLatent"
    assert latent["inputs"]["start_image"] == ["7", 0] and bound["7"]["inputs"]["image"] == "approved.png"
    assert latent["inputs"]["length"] == 49 and bound[profile["output_node"]]["class_type"] == "SaveVideo"


def test_full_animation_requires_exact_long_and_short_deliveries(tmp_path, media_server, monkeypatch):
    port, plate, _, server, prompts, _ = media_server
    server["pending"] = False
    voice = tmp_path / "story-voice.wav"
    ffmpeg("-i", str(plate), "-map", "0:a", "-ar", "48000", "-ac", "2", "-af", "atrim=end_sample=70000", str(voice))
    opening = {"scene_id": 1, "narration": "A courier opens a door.", "visual_prompt": "A courier beside a sealed door.",
               "shot_plan": [{"anchor": "opens a door", "action": "The courier pushes the door inward."}]}
    ending = {"scene_id": 2, "narration": "A witness waves him inside.", "visual_prompt": "A witness beside a desk.",
              "shot_plan": [{"anchor": "waves him inside", "action": "The witness raises her hand and waves."}]}
    episode = {"episode_id": "ep_full_p1", "script": {"scenes": [opening, ending]}}
    capture = takelab_preview.EpisodeExport(episode, tmp_path / "sources")
    native_plans = {}
    for scene in (opening, ending):
        scene_id = scene["scene_id"]
        native_plans[scene_id] = {"scene_id": scene_id, "frames": 38, "shots": [{
            "number": 1, "start_frame": 0, "end_frame": 38, "card": True,
            "animation": takelab_preview.animation_shot(scene, None, scene["narration"], "long"),
        }]}
        capture.capture_scene(tmp_path, scene_id, voice, native_plans[scene_id], 25, 1)
    short = [{"number": 1, "start_frame": 0, "end_frame": 36,
              "animation": takelab_preview.animation_shot(ending, None, ending["narration"], "short")}]
    capture.capture_short(voice, short, 36, 24)
    profiles = write_profiles(tmp_path)
    config = takelab.read_json(profiles)
    config["narration_fast"] = config["dialogue_14b"]
    config["hero_14b"] = {**config["dialogue_14b"], "engine": "fixture-hero"}
    takelab.write_json(profiles, config)
    wan_profiles = tmp_path / "wan-profiles.json"
    takelab.write_json(wan_profiles, {"wan_recovery": {**config["dialogue_14b"], "engine": "fixture-wan"}})
    receipts = []
    for source_path in takelab.read_json(capture.destination / "episode-sources.json")["bundles"]:
        bundle = Path(source_path)
        assert set(takelab.bundle_plan(bundle)["files"]) == {"episode.json", "voice.wav"}
        assert not (bundle / "input" / "picture.mp4").exists()
        folder, plan = keys.prepare(bundle)
        assert not plan["preserved_cards"] and len(plan["shots"]) == 1
        shot = plan["shots"][0]
        take = folder / shot["id"] / "take-1"
        take.mkdir(parents=True)
        image = take / "keyframe.png"
        Image.new("RGB", (1280, 720), "#062734").save(image)
        request = take / "request.json"
        takelab.write_json(request, {"engine": "fixture"})
        data = {"shot": shot["id"], "attempt": 1, "references": {}, "image_sha256": takelab.sha256(image),
                "request_sha256": takelab.sha256(request), "plan_sha256": takelab.sha256(folder / "plan.json")}
        takelab.write_json(take / "keyframe.json", data)
        takelab.write_json(take / "review.json", keys.assess(data, {"image_sha256": data["image_sha256"],
                           "ocr": {"engine": "fixture", "text": []}, "visual": {"engine": "fixture", "verdict": "pass",
                               "story_beat": True, "story_framing": True}}))
        plan_path = motion.prepare(bundle)
        clip = motion.render(plan_path, shot["id"], "animate", profiles, port=port)
        assert shot["action"] in list(prompts.values())[-1]["1"]["inputs"]["prompt"]
        evidence = tmp_path / "animation-review.json"
        report = {"sha256": takelab.sha256(clip), "verdict": "pass", "continuity": True,
                  "motion": True, "story_action": True, "identity_preserved": True, "portrait_framing": True}
        takelab.write_json(evidence, {**report, "story_action": False})
        with pytest.raises(ValueError, match="story_action"):
            motion.review(plan_path, shot["id"], "animate", 1, evidence)
        if takelab.bundle_plan(bundle)["source"].get("scene_id") == 1:
            rejected = {**report, "verdict": "fail", "identity_preserved": False, "wrong_identity": True,
                        "correction": "Keep the courier's face consistent."}
            takelab.write_json(evidence, rejected)
            motion.review(plan_path, shot["id"], "animate", 1, evidence)
            clip = motion.render(plan_path, shot["id"], "animate", profiles, port=port, attempt=2,
                                 correction=rejected["correction"])
            takelab.write_json(evidence, {**rejected, "sha256": takelab.sha256(clip)})
            review = motion.review(plan_path, shot["id"], "animate", 2, evidence)
            base = clip.parent.parent
            marker = base / "creator-review.json"
            takelab.write_json(marker, {"attempt": 2, "reason": "Least flawed take: identity",
                                      "sha256": takelab.sha256(clip), "review_sha256": takelab.sha256(review)})
            stale = plan_path.parent / "assembly" / "previous"
            stale.mkdir(parents=True)
            assert daily.refresh_story_choice(bundle, tmp_path)
            assert not marker.exists() and not stale.exists() and clip.is_file()
            assert daily.recoverable_motion(plan_path) and motion.animation_choice(base) is None

            class State:
                daily_preview = True
                use_wan = False

                def __init__(self, *_args, **_kwargs):
                    self.state = "takelab/ep_full_p1/scene-1/" + "a" * 64 + ".zip"

                def receipt(self):
                    return {"state": self.state, "source": "saved-source", "hold": True}

                @contextmanager
                def bundle(self):
                    yield bundle, tmp_path

                def dispatch(self, step, worker=None, **values):
                    if step == "motion":
                        assert values["attempt"] == (4 if self.use_wan else 3)
                        assert "steady" in values["correction"]
                        if self.use_wan:
                            assert self.wan_correction in values["correction"]
                        motion.render(plan_path, values["shot"], values["stage"], profiles, port=port,
                                      attempt=values["attempt"], correction=values["correction"], wan_profiles=wan_profiles)
                    else:
                        takelab.write_json(evidence, json.loads(values["evidence"]))
                        motion.review(plan_path, values["shot"], values["stage"], values["attempt"], evidence)

            monkeypatch.setattr(daily, "review_media", Mock(return_value={
                **report, "text": [], "engine": "fixture", "correction": "",
            }))
            daily.motion_step(State(), shot["id"], "animate", "fixture", Mock())
            selected, _, _ = motion.accepted(base, "animate")
            assert selected.parent.name == "take-3"
            assert takelab.read_json(selected.with_name("request.json"))["engine"] == "fixture-hero"
            selected.with_name("review.json").unlink()
            takelab.write_json(evidence, {**rejected, "sha256": takelab.sha256(selected)})
            motion.review(plan_path, shot["id"], "animate", 3, evidence)
            assert not daily.recoverable_motion(plan_path)
            assert daily.recoverable_motion(plan_path, use_wan=True)
            monkeypatch.setattr(daily, "SceneState", State)
            monkeypatch.setattr(daily, "reviewer", lambda: "fixture")
            output = tmp_path / "recovery-artifact"
            with pytest.raises(ValueError, match="latest state"):
                daily.recover_wan_shot(State().state.replace("a" * 64, "b" * 64), shot["id"], "", Mock(), output)
            daily.recover_wan_shot(State().state, shot["id"], "Keep both hands on the door.", Mock(), output)
            selected, _, _ = motion.accepted(base, "animate")
            assert selected.parent.name == "take-4"
            assert takelab.read_json(selected.with_name("request.json"))["engine"] == "fixture-wan"
            assert takelab.sha256(output / f"scene-1-{shot['id']}-wan.mp4") == takelab.sha256(selected)
            assert (output / "review.json").read_bytes() == selected.with_name("review.json").read_bytes()
        else:
            takelab.write_json(evidence, report)
            motion.review(plan_path, shot["id"], "animate", 1, evidence)
        handoff = motion.assembly_input(plan_path)
        receipts.append(takelab_assemble.assemble(handoff, takelab_audio.mix(handoff)))
    manifest = tmp_path / "deliveries.json"
    takelab.write_json(manifest, {"receipts": [str(receipt) for receipt in receipts[:2]]})
    with pytest.raises(ValueError, match="every Long scene and the Short"):
        takelab_preview.EpisodeDelivery(episode, manifest)
    takelab.write_json(manifest, {"receipts": [str(receipt) for receipt in receipts]})
    delivery = takelab_preview.EpisodeDelivery(episode, manifest)
    assert delivery.provenance["coverage"] == "long_and_short"
    for scene_id in (1, 2):
        inputs = delivery.scene_media(tmp_path, scene_id, voice, native_plans[scene_id], 25, 1)
        assert inputs["scene_picture_required"]
    assert delivery.used
    assert delivery.short_picture(tmp_path, voice, short, 36, 24).is_file()
    with pytest.raises(ValueError, match="Short voice or shot plan changed"):
        delivery.short_picture(tmp_path, voice, short, 37, 24)


def test_a_story_cut_reports_a_still_interval_for_review_instead_of_failing(tmp_path):
    source = tmp_path / "still.mp4"
    ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=320x180:r=24:d=2", "-c:v", "libx264", str(source))
    with pytest.raises(ValueError, match="freeze"):
        takelab_media.conform_video(source, tmp_path / "frozen.mp4", 36, animate=True, allow_hold=False,
                                    tolerate_freeze=True)
    partial = tmp_path / "partial.mp4"
    ffmpeg("-i", str(source), "-f", "lavfi", "-i", "testsrc2=s=320x180:r=24:d=1",
           "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264", str(partial))
    report = takelab_media.conform_video(partial, tmp_path / "paused.mp4", 60, animate=True, allow_hold=False,
                                         tolerate_freeze=True)
    assert report["freeze_detected"] is True and report["frames"] == 60


def failed_take(base, path, shot, number, reason="An unexpected freeze was detected in the delivered picture."):
    take = base / f"take-{number}"
    take.mkdir(parents=True)
    takelab.write_json(take / "request.json", {"plan_sha256": takelab.sha256(path), "shot": shot["shot"],
                       "stage": "animate", "attempt": number, "inputs": {"KEYFRAME": shot["image_sha256"]}})
    takelab.write_json(take / "failure.json", {"request_sha256": takelab.sha256(take / "request.json"), "reason": reason})


def held_still_bundle(tmp_path):
    plate, _ = fixture_media(tmp_path)
    bundle, _, _, _ = stage_two_bundle(tmp_path, plate)
    # A keyframe with detail, so the slow push visibly moves it.
    folder, _ = keys.prepare(bundle)
    take = folder / "shot-001" / "take-1"
    image = Image.new("RGB", (1280, 720), "#062734")
    for x in range(0, 1280, 80):
        image.paste("#f2c14e", (x, 300, x + 40, 420))
    image.save(take / "keyframe.png")
    candidate = {**takelab.read_json(take / "keyframe.json"), "image_sha256": takelab.sha256(take / "keyframe.png")}
    takelab.write_json(take / "keyframe.json", candidate)
    takelab.write_json(take / "review.json", keys.assess(candidate, {
        "image_sha256": candidate["image_sha256"], "ocr": {"engine": "fixture", "text": []},
        "visual": {"engine": "fixture", "verdict": "pass"}}))
    path = motion.prepare(bundle)
    _, folder, reference, plan = motion.context(path)
    shot = plan["shots"][0]
    base, _ = motion.stage_path(folder, shot, "animate")
    for number in (1, 2):
        failed_take(base, path, shot, number)
    return bundle, path, base, shot, reference


def test_both_failed_animation_takes_fall_back_to_a_moving_keyframe_still(tmp_path):
    bundle, path, base, shot, reference = held_still_bundle(tmp_path)
    assert motion.animation_choice(base) is None and motion.technical_failures(base)
    picture = motion.make_still(base, shot, reference / shot["image"])
    frames = shot["end_frame"] - shot["start_frame"]
    assert takelab_media.streams(picture, count=True)[0]["nb_read_frames"] == str(frames)
    first, last = (subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(picture), "-vf", f"select=eq(n\\,{n})",
                                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]) for n in (0, frames - 1))
    assert first != last  # a slow push, not a frozen frame
    choice = motion.animation_choice(base)
    assert choice["attempt"] == motion.STILL and choice["reason"] == motion.STILL_REASON
    keys.publish_file(base / "creator-review.json", metadata=choice)
    assert motion.accepted(base, "animate")[0] == base / motion.STILL / "picture.mp4"
    assembly = takelab.read_json(motion.assembly_input(path))
    assert assembly["shots"][0]["picture"].endswith("still/picture.mp4")
    request = takelab.read_json(base / motion.STILL / "request.json")
    takelab.write_json(base / motion.STILL / "request.json", {**request, "zoom": 0.5})
    with pytest.raises(ValueError, match="still no longer matches"):
        motion.animation_choice(base)


def test_a_scene_held_by_two_failed_takes_resumes_with_the_still_and_no_gpu(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    bundle, _, _, _, _ = held_still_bundle(tmp_path)
    archive = tmp_path / "held.zip"
    held = cloud.pack(bundle, archive)
    files = {held: archive.read_bytes()}
    client = Mock()
    client.get_object.return_value = {"Body": io.BytesIO(json.dumps({"state": held, "source": "same", "hold": True}).encode())}
    client.head_object.return_value = {"ContentLength": archive.stat().st_size}
    client.download_file.side_effect = lambda bucket, key, path: Path(path).write_bytes(files[key])
    client.upload_file.side_effect = lambda path, bucket, key: files.update({key: Path(path).read_bytes()})
    monkeypatch.setattr(cloud, "r2", lambda: client)
    monkeypatch.setenv("R2_BUCKET", "fixture")
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)
    state = daily.SceneState("ep_pilot_p1", 1, source="same")
    state.daily_preview = True
    state.dispatch = Mock()
    assert state.resume() == held
    daily.motion_step(state, "shot-001", "animate", "gemini-test", Mock())
    state.dispatch.assert_not_called()
    with state.bundle() as (saved, _):
        path = cloud.motion_plan(saved)
        marker = takelab.read_json(path.parent / "shot-001" / "animate" / "creator-review.json")
        assert marker["attempt"] == motion.STILL
        assert takelab.read_json(motion.assembly_input(path))["shots"][0]["picture"].endswith("still/picture.mp4")


def test_a_short_still_keeps_the_portrait_crop_inside_the_locked_frame(tmp_path):
    _, _, base, shot, reference = held_still_bundle(tmp_path)
    short = {**shot, "animation_cut": "short"}
    picture = motion.make_still(base, short, reference / shot["image"])
    video = takelab_media.streams(picture, count=True)[0]
    assert (video["width"], video["height"], video["nb_read_frames"]) == (1920, 1080, str(shot["end_frame"] - shot["start_frame"]))
    frame = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(picture), "-frames:v", "1", "-f", "rawvideo",
                                     "-pix_fmt", "gray", "-"])
    row = frame[540 * 1920:541 * 1920]
    assert max(row[:600]) < 20 and max(row[656:1264]) > 20  # black pillars beside the centred portrait picture
