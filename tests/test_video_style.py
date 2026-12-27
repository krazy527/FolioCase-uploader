"""Video style (image / 2.5D): the setting, the depth-parallax engine, render integration and the shard plan."""

import json
import os
from pathlib import Path
import subprocess
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pytest
from PIL import Image, ImageDraw

from foliocase.pipeline import m2_render_upload as m2
from foliocase.pipeline import motion_jobs, render_workflow
from foliocase.publishing import production_review as review
from foliocase.video import video_style as vs
from foliocase.video.render_clips import picture_moves
from foliocase.video.visual_pacing import STORYBOARD_FILE, VisualShot
from media_support import requires_media
from test_visual_pacing import LINES, create_brand, create_voice, example_scene

np = pytest.importorskip("numpy")
cv2 = pytest.importorskip("cv2")

from foliocase.video.motion import atmosphere, depth, parallax  # noqa: E402
from foliocase.video.motion import renderer as motion  # noqa: E402


def books(**extra):
    return {"episode_id": "ep_book_001_p1", "script": {"scenes": []}, **extra}


def fiction(**extra):
    return {"episode_id": "ep_story_001_p1", "script": {"scenes": [], "story_bible": {"characters": []}}, **extra}


def test_channel_defaults_pin_once_before_the_first_preview():
    brand = {"content": {"video_style_books": "image", "video_style_fiction": "2.5d"}}
    assert vs.channel_default(books(), {}) == "2.5d"
    assert vs.channel_default(fiction(), {}) == "image"
    assert vs.channel_default(books(), brand) == "image"
    assert vs.channel_default(fiction(), brand) == "2.5d"
    assert vs.channel_default(books(), {"content": {"video_style_books": "video"}}) == "video"
    # Unpinned episodes keep still images, so a preview made before this feature keeps its fingerprint.
    assert vs.video_style(books()) == "image"
    episode = books()
    assert vs.pin_video_style(episode, {}, has_preview=False) is True
    assert episode["video_style"] == "2.5d"
    assert vs.pin_video_style(episode, brand, has_preview=False) is False
    assert episode["video_style"] == "2.5d"
    previewed = books()
    assert vs.pin_video_style(previewed, {}, has_preview=True) is False
    assert "video_style" not in previewed
    for receipt in ({"youtube_video_id": "v"}, {"approved_preview_sha256": "a"}, {"short_status": "failed"}):
        releasing = books(youtube_upload=receipt)
        assert vs.pin_video_style(releasing, {}, has_preview=False) is False
        assert vs.planned_style(releasing, {}, has_preview=False) == "image"
    assert vs.planned_style(books(), {}, has_preview=False) == "2.5d"
    assert vs.planned_style(books(), {}, has_preview=True) == "image"
    assert vs.planned_style(books(video_style="image"), {}, has_preview=False) == "image"


def test_preview_fingerprint_adds_the_engine_only_for_25d_episodes():
    captured = []
    with patch.object(review, "list_file_metadata", return_value={}), \
            patch.object(review, "find_folder", return_value=None), \
            patch.object(review, "digest", side_effect=lambda payload: captured.append(payload) or "sha"):
        for episode in (books(), books(video_style="image"), books(video_style="2.5d")):
            review.preview_source(None, "folder", "state", episode, {})
    assert ["motion_engine" in payload for payload in captured] == [False, False, True]
    assert captured[2]["motion_engine"] == vs.MOTION_ENGINE_VERSION
    assert "video_style" not in captured[0]["episode"]


def test_picture_moves_follow_the_still_image_edit():
    a, b = Path("a.jpg"), Path("b.jpg")
    assert picture_moves([(VisualShot(1, 0, 90, "wide"), a, "wide")], 90, zoom_in=False, opening=True,
                         shot_type="wide") == [{"frames": 90, "framing": "wide", "zoom_in": False, "opening": True,
                                                "pooled": False, "reframe": False}]
    assert picture_moves([(VisualShot(1, 0, 90, "", card={"type": "stat"}), a, "wide")], 90) == [None]
    pictures = [
        (VisualShot(1, 0, 60, "", intent={"visual_id": "v1"}), a, "close_up"),
        (VisualShot(2, 60, 200, "", intent={"visual_id": "v2"}), b, "wide"),
        (VisualShot(3, 200, 260, "", intent={"visual_id": "v1"}), a, "close_up"),
        (VisualShot(4, 260, 300, "medium"), a, "medium"),
        (VisualShot(5, 300, 330, "", card={"type": "stat"}), b, "wide"),
        (VisualShot(6, 330, 400, "", reframe_base=True), b, "interaction"),
    ]
    moves = picture_moves(pictures, 400, zoom_in=True, opening=True)
    assert [move and move["frames"] for move in moves] == [60, 140, 60, 40, None, 70]
    # A repeated pool frame reverses its push; the scene's base image reframes when it comes back.
    assert [move and move["zoom_in"] for move in moves] == [True, True, False, False, None, False]
    assert [move and move["pooled"] for move in moves] == [True, True, True, False, None, False]
    assert [move and move["reframe"] for move in moves] == [False, False, False, True, None, True]
    assert [move and move["opening"] for move in moves] == [True, False, False, False, None, False]


def test_camera_path_mirrors_the_zoom_filter():
    push = parallax.camera_path({"framing": "", "zoom_in": True}, 101)
    assert push[0] == pytest.approx((1.025, .40)) and push[-1] == pytest.approx((1.13, .60))
    opening = parallax.camera_path({"framing": "", "zoom_in": False, "opening": True}, 101)
    assert opening[0][0] == pytest.approx(1.155) and opening[-1][0] == pytest.approx(1.025)
    wide = parallax.camera_path({"framing": "wide", "zoom_in": True}, 51)
    assert {round(zoom, 6) for zoom, _ in wide} == {1.06} and wide[-1][1] == pytest.approx(.77)
    # A held close-up drifts a little so the layers still separate.
    held = parallax.camera_path({"framing": "close_up", "zoom_in": True, "reframe": True}, 40)
    assert held[0][0] == pytest.approx(1.155) and held[-1][0] == pytest.approx(1.155 + parallax.STATIC_DRIFT)
    pooled = parallax.camera_path({"framing": "close_up", "zoom_in": True, "pooled": True}, 26 * 5)
    assert pooled[0][0] == pytest.approx(1.0) and pooled[-1][0] == pytest.approx(1.04)
    short = parallax.camera_path({"framing": "", "zoom_in": True, "pooled": True}, 100, fps=24)
    assert short[-1][0] == pytest.approx(1.04)


def test_layer_slip_is_visible_but_capped_against_halos():
    for move in ({"framing": "", "zoom_in": True}, {"framing": "wide", "zoom_in": False},
                 {"framing": "detail", "zoom_in": True, "reframe": True}, {"framing": "interaction"}):
        for vertical, size in ((False, (1280, 720)), (True, (720, 1280))):
            slip = parallax.displacement(move, 150, size, vertical=vertical)
            assert 2 < slip <= parallax.HALO_CAP * size[0] + .5, (move, vertical, slip)


def test_atmosphere_comes_from_the_scene_words_and_is_seeded():
    assert atmosphere.effects_for({"visual_prompt": "A tea stall in heavy monsoon rain"}) == ("rain",)
    assert atmosphere.effects_for({"narration": "बाहर बारिश हो रही थी और दीया जल रहा था।"}) == ("flicker", "rain")
    assert atmosphere.effects_for({"visual_prompt": "An office at noon"}) == ()
    assert atmosphere.effects_for({"visual_prompt": "brainstorm"}) == ()
    assert atmosphere.mood_of({"emotion": "tense"}) == "strong"
    assert atmosphere.mood_of({}) == "soft"
    frames = []
    for _ in range(2):
        air = atmosphere.Atmosphere(("dust", "fog", "flicker", "rain"), (64, 36), "ep:3", mood="strong", fps=24)
        frame = np.full((36, 64, 3), 128, np.uint8)
        air.apply_behind(frame, 5)
        frames.append(air.apply(frame, 5).copy())
    assert np.array_equal(*frames)


def fake_depth(rgb):
    """Near at the bottom, far at the top: enough to separate layers without the model."""
    height, width = rgb.shape[:2]
    return np.repeat(np.linspace(0, 1, height, dtype=np.float32)[:, None], width, axis=1)


@pytest.fixture
def depth_engine(tmp_path, monkeypatch):
    models = tmp_path / "models"
    models.mkdir()
    (models / depth.MODEL_FILE).write_bytes(b"model")
    monkeypatch.setenv("FOLIOCASE_MOTION_MODELS", str(models))
    monkeypatch.setattr(depth, "estimate", fake_depth)
    return models


def painting(path, size=(1280, 720)):
    art = Image.new("RGB", size, "#3d5a80")
    draw = ImageDraw.Draw(art)
    draw.rectangle((0, size[1] * 2 // 3, size[0], size[1]), fill="#98c1d9")
    draw.ellipse((size[0] // 3, size[1] // 3, size[0] // 2, size[1] * 5 // 6), fill="#ee6c4d")
    art.save(path)
    return path


def test_clip_names_follow_the_full_spec(tmp_path):
    image = painting(tmp_path / "scene.jpg")
    move = {"frames": 50, "framing": "wide", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    scene = {"scene_id": 3, "visual_prompt": "Rain at night"}
    spec = motion.motion_spec(move, image, scene, episode_id="ep")
    assert spec["effects"] == ["rain"] and spec["fps"] == 25 and spec["seed"] == "ep:3"
    assert motion.clip_name(spec) == motion.clip_name(motion.motion_spec(dict(move), image, dict(scene), episode_id="ep"))
    for changed in ({**move, "frames": 51}, {**move, "zoom_in": False}):
        assert motion.clip_name(motion.motion_spec(changed, image, scene, episode_id="ep")) != motion.clip_name(spec)
    vertical = motion.motion_spec(move, image, scene, size=motion.SHORT_SIZE, vertical=True, episode_id="ep")
    assert vertical["fps"] == 24 and vertical["size"] == [720, 1280]
    painting(image, (1280, 700))
    assert motion.motion_spec(move, image, scene, episode_id="ep")["image_md5"] != spec["image_md5"]


@requires_media
def test_rendered_clip_has_exact_frames_and_moves_in_depth(tmp_path, depth_engine):
    image = painting(tmp_path / "scene.jpg")
    renderer = motion.MotionRenderer(tmp_path / "work", episode_id="ep")
    move = {"frames": 37, "framing": "", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    clip = renderer.clip(move, image, {"scene_id": 1}, label="s001_sh01")
    assert clip and motion.probe(clip) == (37, 1280, 720, "25/1", "yuv420p")
    assert renderer.shot_modes == {"s001_sh01": "depth"}
    short = renderer.clip({**move, "frames": 30}, image, {"scene_id": 1}, vertical=True, label="short_001")
    assert motion.probe(short) == (30, 720, 1280, "24/1", "yuv420p")
    first, last = (subprocess.check_output(["ffmpeg", "-loglevel", "error", "-i", str(clip), "-vf", f"select=eq(n\\,{n})",
                                            "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"]) for n in (0, 36))
    assert first != last
    # The depth map is cached: a second clip of the same picture does not run the model again.
    assert len(list((tmp_path / "work" / "motion_cache").glob("depth_*.png"))) == 1


@requires_media
def test_plan_only_collects_clips_then_prerender_makes_each_once(tmp_path, depth_engine):
    image = painting(tmp_path / "scene.jpg")
    move = {"frames": 20, "framing": "close_up", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    planner = motion.MotionRenderer(tmp_path / "work", episode_id="ep", plan_only=True)
    assert planner.clip(move, image, {"scene_id": 1}) is None
    assert planner.clip(move, image, {"scene_id": 1}) is None
    assert planner.clip({**move, "frames": 21}, image, {"scene_id": 1}) is None
    assert len(planner.planned) == 3 and not planner.modes
    with patch.object(motion, "render_many", wraps=motion.render_many) as pool:
        made, failed = planner.prerender(workers=1)
    assert (made, failed) == (2, {}) and len(pool.call_args.args[0]) == 2
    renderer = motion.MotionRenderer(tmp_path / "work", episode_id="ep")
    assert renderer.clip(move, image, {"scene_id": 1}) is not None
    assert renderer.modes == {"depth": 1}


@requires_media
def test_store_clips_are_checked_and_a_broken_render_keeps_the_still(tmp_path, depth_engine):
    image = painting(tmp_path / "scene.jpg")
    move = {"frames": 15, "framing": "", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    maker = motion.MotionRenderer(tmp_path / "shard", episode_id="ep")
    made = maker.clip(move, image, {"scene_id": 2})

    class Store:
        def __init__(self, source):
            self.source = source

        def fetch(self, name, path):
            Path(path).write_bytes(Path(self.source).read_bytes())
            return True

    renderer = motion.MotionRenderer(tmp_path / "render", episode_id="ep", store=Store(made))
    assert renderer.clip(move, image, {"scene_id": 2}) is not None and renderer.from_store == 1
    # A clip of the wrong length from the store is discarded and rendered here instead.
    other = motion.MotionRenderer(tmp_path / "other", episode_id="ep", store=Store(made))
    assert other.clip({**move, "frames": 16}, image, {"scene_id": 2}) is not None and other.from_store == 0
    broken = motion.MotionRenderer(tmp_path / "broken", episode_id="ep")
    with patch.object(motion, "render_clip", side_effect=RuntimeError("boom")):
        assert broken.clip(move, image, {"scene_id": 2}, label="s002_sh01") is None
    assert broken.report("2.5d") == {"style": "2.5d", "modes": {"image": 1}, "clips_from_shards": 0,
                                     "fallbacks": {"s002_sh01": "depth render failed (RuntimeError: boom)"}}
    assert broken.shot_modes == {"s002_sh01": "image"}


def long_fixture(root):
    intro, outro = root / "intro.mp4", root / "outro.mp4"
    create_brand(intro, "green", 2)
    create_brand(outro, "black", 2)
    scenes, paths = [], []
    for index in (1, 2):
        scene = example_scene(index, chapter="OPENING")
        scene["narration"] = " ".join(LINES[:2])
        scene["image_file"] = f"scene_{index:03d}.jpg"
        scene.pop("shot_intent")
        scenes.append(scene)
        painting(root / scene["image_file"])
        paths.append(str(root / f"voice{index}.wav"))
        create_voice(paths[-1], 2)
    episode = {"episode_id": "fixture", "category": "Fiction", "book_title": "Fixture", "script": {"scenes": scenes}}
    return episode, paths, intro, outro


@requires_media
def test_full_animation_capture_never_resolves_or_renders_long_artwork(tmp_path):
    from foliocase.publishing.takelab_preview import EpisodeExport
    from foliocase.trials import takelab
    from foliocase.video import render_long

    episode, paths, intro, outro = long_fixture(tmp_path)
    episode["episode_id"] = "ep_test_p1"
    for image in tmp_path.glob("scene_*.jpg"):
        image.unlink()
    capture = EpisodeExport(episode, tmp_path / "sources")
    with patch.object(render_long, "render_scene_clip", side_effect=AssertionError("unexpected scene render")):
        result = m2.render_long_video(
            episode, paths, str(tmp_path), str(intro), outro_path=str(outro), take_lab_export=capture,
            resolve_visuals=Mock(side_effect=AssertionError("unexpected artwork request")),
        )
    assert result == (None, None, None, None)
    assert set(capture.bundles) == {1, 2}
    for bundle in capture.bundles.values():
        plan = takelab.bundle_plan(Path(bundle))
        assert set(plan["files"]) == {"episode.json", "voice.wav"}
        assert all(row["animation_cut"] == "long" for row in plan["source_shots"])


@requires_media
def test_25d_long_keeps_the_image_timeline_and_reports_each_shot(tmp_path, depth_engine):
    timelines = {}
    for style in ("image", "2.5d"):
        root = tmp_path / style
        root.mkdir()
        episode, paths, intro, outro = long_fixture(root)
        options = {"outro_path": str(outro), "trial": True}
        renderer = None
        if style == "2.5d":
            planner = motion.MotionRenderer(root, episode_id="fixture", plan_only=True)
            assert m2.render_long_video(episode, paths, str(root), str(intro), motion=planner, **options) is None
            assert not list(root.glob("clip_*.mp4"))
            assert planner.prerender(workers=2)[0] == len({row["name"] for row in planner.planned}) > 0
            renderer = motion.MotionRenderer(root, episode_id="fixture")
        video, *_ = m2.render_long_video(episode, paths, str(root), str(intro), motion=renderer, **options)
        board = json.loads((root / STORYBOARD_FILE).read_text())
        frames = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
            "stream=nb_read_packets", "-of", "json", video], text=True))["streams"][0]["nb_read_packets"]
        timelines[style] = (board, int(frames), m2.media_duration(video))
    (image, image_frames, image_seconds), (depth_board, depth_frames, depth_seconds) = timelines["image"], timelines["2.5d"]
    assert depth_frames == image_frames
    assert depth_seconds == pytest.approx(image_seconds, abs=.05)
    strip = lambda shots: [{key: value for key, value in shot.items() if key != "picture_mode"} for shot in shots]
    assert strip(depth_board["shots"]) == strip(image["shots"])
    assert depth_board["sentences"] == image["sentences"]
    assert all(shot["picture_mode"] == "depth" for shot in depth_board["shots"])
    assert "picture_mode" not in image["shots"][0] and "video_style" not in image
    assert depth_board["video_style"]["modes"] == {"depth": len(depth_board["shots"])}


@requires_media
def test_25d_short_shots_concatenate_with_the_same_timing(tmp_path, depth_engine):
    from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE

    boards = {}
    for style in ("image", "2.5d"):
        root = tmp_path / style
        root.mkdir()
        episode, paths, _, _ = long_fixture(root)
        cta = str(root / "cta.wav")
        create_voice(cta, 1)
        renderer = motion.MotionRenderer(root, episode_id="fixture") if style == "2.5d" else None
        short = m2.build_vertical_short(episode, {}, None, paths, cta, str(root), motion=renderer)
        boards[style] = (json.loads((root / SHORT_STORYBOARD_FILE).read_text()), m2.media_duration(short))
    (image, image_seconds), (depth_board, depth_seconds) = boards["image"], boards["2.5d"]
    assert depth_seconds == pytest.approx(image_seconds, abs=.05)
    assert [(s["start_seconds"], s["end_seconds"]) for s in depth_board["shots"]] == \
        [(s["start_seconds"], s["end_seconds"]) for s in image["shots"]]
    assert {shot["picture_mode"] for shot in depth_board["shots"] if shot["visual_type"] == "artwork"} == {"depth"}
    assert depth_board["video_style"]["modes"]["depth"] >= 1 and "video_style" not in image


def planned_row(name, frames, asset="scene_001.jpg", md5="m1"):
    return {"name": name, "image": f"/work/{asset}", "spec": {"frames": frames, "image_md5": md5}}


def test_shards_balance_frames_and_skip_small_plans(monkeypatch):
    rows = [{"name": f"c{index}", "spec": {"frames": frames}} for index, frames in
            enumerate((900, 800, 700, 600, 500, 400, 300, 200))]
    assert motion_jobs.assign_shards(rows, 3) == 2  # 4400 frames: two shards of about 1500 or more
    load = {1: 0, 2: 0}
    for row in rows:
        load[row["shard"]] += row["spec"]["frames"]
    assert abs(load[1] - load[2]) <= 200
    assert motion_jobs.assign_shards([{"name": "a", "spec": {"frames": 1499}}], 8) == 0
    monkeypatch.setenv("FOLIOCASE_MOTION_SHARDS", "")
    assert motion_jobs.requested_shards() == 8
    monkeypatch.setenv("FOLIOCASE_MOTION_SHARDS", "16")
    assert motion_jobs.requested_shards() == 16
    for bad in ("17", "-1", "eight"):
        monkeypatch.setenv("FOLIOCASE_MOTION_SHARDS", bad)
        with pytest.raises(ValueError):
            motion_jobs.requested_shards()


def test_plan_shards_only_clips_whose_source_is_on_drive(tmp_path, monkeypatch):
    output = tmp_path / "output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("FOLIOCASE_MOTION_SHARDS", "4")
    planner = SimpleNamespace(planned=[
        planned_row("a.mp4", 2000), planned_row("a.mp4", 2000), planned_row("b.mp4", 1600),
        planned_row("c.mp4", 1500, asset="local_scene_002.jpg"), planned_row("d.mp4", 900, md5="stale"),
    ])
    saved = {}
    with patch.object(motion_jobs, "get_or_create_folder", return_value="motion-folder") as folder, \
            patch.object(motion_jobs, "upsert_json", side_effect=lambda _d, name, payload, parent:
                         saved.update({(name, parent): payload})):
        shards = motion_jobs.publish_plan("drive", "episode-folder", "ep_book_001_p1", planner,
                                          {"scene_001.jpg": {"md5Checksum": "m1"}})
    assert shards == 2
    folder.assert_called_once_with("drive", motion_jobs.MOTION_FOLDER, "episode-folder")
    plan = saved[(motion_jobs.PLAN_FILE, "motion-folder")]
    assert [row["name"] for row in plan["clips"]] == ["a.mp4", "b.mp4"]
    assert {row["shard"] for row in plan["clips"]} == {1, 2}
    assert plan["episode_folder"] == "episode-folder" and plan["version"] == motion_jobs.PLAN_VERSION
    assert output.read_text() == "shards=[1, 2]\nfolder_id=motion-folder\n"
    output.write_text("")
    with patch.object(motion_jobs, "get_or_create_folder") as folder:
        assert motion_jobs.publish_plan("drive", "f", "ep", SimpleNamespace(planned=[planned_row("a.mp4", 100)]),
                                        {"scene_001.jpg": {"md5Checksum": "m1"}}) == 0
    folder.assert_not_called()
    assert output.read_text() == "shards=[]\nfolder_id=\n"


def test_plan_gate_reasons(monkeypatch, depth_engine):
    monkeypatch.delenv("FOLIOCASE_MOTION_SHARDS", raising=False)
    assert motion_jobs.plan_gate(books(), {}, False) is None
    assert "still images" in motion_jobs.plan_gate(books(), {}, True)
    assert "still images" in motion_jobs.plan_gate(fiction(), {}, False)
    assert "release" in motion_jobs.plan_gate(books(youtube_upload={"youtube_video_id": "v"}), {}, False)
    monkeypatch.setenv("FOLIOCASE_MOTION_SHARDS", "0")
    assert "is 0" in motion_jobs.plan_gate(books(), {}, False)
    monkeypatch.delenv("FOLIOCASE_MOTION_SHARDS")
    (depth_engine / depth.MODEL_FILE).unlink()
    assert "unavailable" in motion_jobs.plan_gate(books(), {}, False)


@requires_media
def test_shard_renders_its_clips_and_uploads_them(tmp_path, monkeypatch, depth_engine):
    image = painting(tmp_path / "scene_001.jpg")
    move = {"frames": 12, "framing": "", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    spec = motion.motion_spec(move, image, {"scene_id": 1}, episode_id="ep")
    other = motion.motion_spec({**move, "frames": 13}, image, {"scene_id": 1}, episode_id="ep")
    plan = {"version": motion_jobs.PLAN_VERSION, "episode_folder": "episode", "shards": 2, "clips": [
        {"name": motion.clip_name(spec), "asset": image.name, "spec": spec, "shard": 1},
        {"name": motion.clip_name(other), "asset": image.name, "spec": other, "shard": 2},
        {"name": "../outside.mp4", "asset": image.name, "spec": spec, "shard": 1},
        {"name": motion.clip_name(other), "asset": "../" + image.name, "spec": other, "shard": 1},
    ]}
    uploads = []
    monkeypatch.setenv("FOLIOCASE_MOTION_FOLDER", "motion-folder")
    listing = {"motion-folder": [], "episode": [{"id": "img", "name": image.name, "md5Checksum": spec["image_md5"]}]}
    with patch("foliocase.services.drive_utils.get_drive_service", return_value="drive"), \
            patch.object(motion_jobs, "read_json", return_value=plan), \
            patch.object(motion_jobs, "iter_file_metadata", side_effect=lambda _d, folder: iter(listing[folder])), \
            patch.object(motion_jobs, "download_file", side_effect=lambda _d, _id, path: Path(path).write_bytes(image.read_bytes())), \
            patch.object(motion_jobs, "upload_review_asset", side_effect=lambda _d, name, path, *_a, **_k:
                         uploads.append((name, motion.probe(path))) or {"id": name}):
        motion_jobs.run_shard(1)
    assert uploads == [(motion.clip_name(spec), (12, 1280, 720, "25/1", "yuv420p"))]


def test_resolve_once_reuses_artwork_for_the_same_plan():
    calls = []
    resolver = render_workflow.resolve_once(lambda plans: calls.append(plans) or {"1": "art.jpg"})
    plan = [[VisualShot(1, 0, 50, "wide")]]
    assert resolver(plan) == resolver([[VisualShot(1, 0, 50, "wide")]]) == {"1": "art.jpg"}
    assert len(calls) == 1
    resolver([[VisualShot(1, 0, 51, "wide")]])
    assert len(calls) == 2


def test_m2_pins_the_style_only_before_any_preview():
    for preview, expected in ((None, "2.5d"), ({"source_sha256": "x"}, None)):
        episode = books()
        with patch.object(review, "existing_preview", return_value=("folder", preview)), \
                patch.object(render_workflow, "upsert_json") as save:
            render_workflow.settle_video_style("drive", "folder", episode, {})
        assert episode.get("video_style") == expected
        assert save.called is bool(expected)
    with patch.object(review, "existing_preview") as lookup:
        render_workflow.settle_video_style("drive", "folder", books(video_style="image"), {})
    lookup.assert_not_called()


def test_motion_plan_never_synthesizes_voices(tmp_path, monkeypatch):
    from foliocase.audio import speech_pipeline

    monkeypatch.setenv("FOLIOCASE_TTS_PROVIDER", "auto")
    monkeypatch.setenv("FOLIOCASE_HF_VOICE_RESULT", "failure")
    monkeypatch.delenv("FOLIOCASE_ELEVENLABS_READY_FOLDER", raising=False)
    episode = {"episode_id": "ep", "script": {"scenes": [{"scene_id": 1, "narration": "नमस्ते।"}]}}
    with patch.object(speech_pipeline, "synthesize_episode") as synthesize:
        assert speech_pipeline.prepare_episode_voice(None, {}, episode, {}, str(tmp_path), 0, 0, episode_folder_id="f",
                                                     allow_synthesis=False) == (None, None, None)
    synthesize.assert_not_called()


def test_cli_accepts_the_motion_jobs(monkeypatch):
    monkeypatch.setattr(m2.cost, "start", lambda *_: None)
    monkeypatch.setattr(m2, "require_media_tools", lambda: None)
    with patch.object(m2, "main") as main, patch("sys.argv", ["m2", "--motion-plan"]):
        m2.cli()
    main.assert_called_once_with(motion_plan=True)
    with patch.object(m2, "run_motion_shard") as shard, patch("sys.argv", ["m2", "--motion-shard", "16"]):
        m2.cli()
    shard.assert_called_once_with(16)
    with patch("sys.argv", ["m2", "--motion-shard", "17"]), pytest.raises(SystemExit):
        m2.cli()


def test_installer_and_engine_pin_the_same_model():
    script = Path(__file__).resolve().parents[1] / "scripts" / "install_motion_models.sh"
    text = script.read_text()
    assert depth.MODEL_SHA256 in text and depth.MODEL_URL in text and depth.MODEL_FILE in text
    assert os.access(script, os.X_OK)


def test_review_pins_the_style_before_the_first_preview_fingerprint():
    from foliocase.publishing import episode_release

    for preview, pinned in ((None, "2.5d"), (review.set_preview_digest({"source_sha256": "old", "assets": {}, "metadata": {}}), None)):
        episode = books()
        inputs = ("state", "buffer", "archive", {}, ("folder", episode))
        seen = []
        with patch.object(review, "existing_preview", return_value=("review", preview)), \
                patch.object(review, "preview_source", side_effect=lambda *_a, **_k: seen.append(episode.get("video_style")) or "new"), \
                patch.object(episode_release, "upsert_json") as save:
            assert episode_release.pending_review("drive", inputs) == (True, "new")
        assert episode.get("video_style") == pinned and seen == [pinned]
        assert save.called is bool(pinned)


@requires_media
def test_a_broken_pool_finishes_only_the_missing_clips(tmp_path, depth_engine):
    from concurrent.futures.process import BrokenProcessPool

    image = painting(tmp_path / "scene.jpg")
    move = {"frames": 10, "framing": "", "zoom_in": True, "opening": False, "pooled": False, "reframe": False}
    done = motion.motion_spec(move, image, {"scene_id": 1}, episode_id="ep")
    missing = motion.motion_spec({**move, "frames": 11}, image, {"scene_id": 1}, episode_id="ep")
    jobs = [(spec, str(image), tmp_path / motion.clip_name(spec), tmp_path / "depth") for spec in (done, missing)]
    motion.render_clip(done, image, jobs[0][2], tmp_path / "depth")

    class BrokenPool:
        def __init__(self, **_options):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *_exc):
            return False

        def map(self, *_args):
            raise BrokenProcessPool("worker died")

    with patch.object(motion, "ProcessPoolExecutor", BrokenPool), \
            patch.object(motion, "_render_job", side_effect=lambda job: (job[2], None)) as render:
        assert motion.render_many(jobs, workers=2) == {jobs[0][2]: None, jobs[1][2]: None}
    assert [call.args[0][2] for call in render.call_args_list] == [jobs[1][2]]


def test_shard_clips_are_deleted_only_after_the_long_is_saved():
    store = SimpleNamespace(remove=lambda: calls.append("removed"))
    calls = []
    factory = SimpleNamespace(store=store)
    render_workflow.drop_motion_clips(factory)
    render_workflow.drop_motion_clips(None)
    assert calls == ["removed"]
    store.remove = lambda: (_ for _ in ()).throw(OSError("drive"))
    render_workflow.drop_motion_clips(factory)  # a Drive error only leaves the clips behind
    source = Path(render_workflow.__file__).read_text()
    main = source[source.index("def main("):]
    drops = [index for index in range(len(main)) if main.startswith("drop_motion_clips(new_motion)", index)]
    assert len(drops) == 2
    # One right after the preview is saved, one after the Long upload; never before either.
    saved = main.index("review.save_preview(")
    assert main[saved:drops[1]].count("\n") == 1
    assert main.index("upload_video(youtube, final_mp4") < drops[0] < saved
