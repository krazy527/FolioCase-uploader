from contextlib import contextmanager
import wave
from PIL import Image, ImageDraw
import pytest

from foliocase.trials import takelab, takelab_daily as daily, takelab_keyframes as keys, takelab_motion as motion
from foliocase.trials import takelab_storyboard as board, takelab_storyboard_report as report
from foliocase.video.media_tools import ffmpeg, unsupported_media_tools
from foliocase.video.motion import takelab_media


def reveal_scene():
    return {"scene_id": 1, "location_id": "court", "character_ids": ["anvita"], "shot_plan": [{
        "shot_id": "leak", "anchor": "rooftop video", "framing": "detail", "camera_angle": "front-facing",
        "camera": "locked camera", "character_ids": [], "prop_ids": ["screen"],
        "visual_prompt": "Wide cinematic shot inside the courtroom", "opening_state": "The monitor is dark.",
        "action": "The monitor turns on and displays rooftop footage.", "ending_state": "A blurred figure is visible on the monitor.",
        "requires_end_frame": True,
    }]}


def test_storyboard_uses_authored_beat_and_repairs_missing_prop_in_both_prompts():
    source = reveal_scene()
    source = board.story_context(source, {"story_bible": {"world": {"locations": [{"id": "court", "name": "Mumbai courtroom"}]},
                                                         "props": [{"id": "screen", "name": "courtroom monitor"}]}})
    spoken = "The rooftop video appeared on the monitor."
    row = board.compile_shot(source, {"shot_id": "leak", "anchor": "different anchor"}, spoken, "short", "wide")
    brief = row["storyboard"]
    opening = board.opening_prompt(brief, "short")
    animation = board.motion_prompt(brief, "short")
    assert row["character_ids"] == [] and row["narration_anchor"] == "rooftop video"
    assert brief["framing"] == "detail insert" and brief["context"] == spoken and brief["requires_end_frame"]
    assert "courtroom monitor" in opening and "Mumbai courtroom" in opening and "Wide cinematic" not in opening
    assert "displays rooftop footage" in animation and "blurred figure" in animation and "center third" in animation
    assert keys.attempt_limit(row) == 2
    assert not keys.storyboard_approved(row, {"visual": {"story_beat": True, "story_framing": False}})


def test_ambiguous_timed_beat_blocks_rendering_even_if_visual_looks_reusable():
    scene = reveal_scene()
    scene["shot_plan"].append({**scene["shot_plan"][0], "shot_id": "reaction"})
    row = board.compile_shot(scene, {}, "The rooftop video appeared.", "long")
    with pytest.raises(ValueError, match="Multiple authored shots"):
        keys.require_storyboard({**row, "id": "shot-001"})


@pytest.mark.parametrize("cut", ["long", "short"])
def test_scene_nine_macro_insert_overrides_inherited_cast_and_wide_metadata(cut):
    visual = ("Macro shot of Kabir's fingers holding a silver five-rupee coin "
              "against a scratched black plastic intercom handset.")
    scene = {"character_ids": ["kabir", "anvita"], "visual_prompt": visual}
    narration = "अन्विता देखती रही। सिक्का रिसीवर से चिपककर हल्का काँपा।"
    intent = {"anchor": "सिक्का रिसीवर से चिपककर", "character_ids": ["kabir", "anvita"]}
    original = board.compile_shot(scene, intent, narration, cut, "wide", version=1)
    current = board.compile_shot(scene, intent, narration, cut, "wide")
    assert original["character_ids"] == scene["character_ids"]
    assert original["storyboard"]["version"] == 1 and original["storyboard"]["framing"] == "wide shot"
    assert "Exact narration beat" in board.opening_prompt(original["storyboard"], cut)
    assert current["character_ids"] == [] and scene["character_ids"] == ["kabir", "anvita"]
    brief = current["storyboard"]
    assert brief["version"] == 2 and brief["framing"] == "detail insert" and brief["faces_out_of_frame"]
    assert brief["beat"] == intent["anchor"] and brief["context"] == narration
    opening = board.opening_prompt(brief, cut)
    assert "silver five-rupee coin" in opening and "faces out of frame" in opening
    assert narration not in opening and "Exact narration beat" not in opening
    motion_prompt = board.motion_prompt(brief, cut, "The coin trembles lightly against the handset.")
    assert motion_prompt.startswith("The coin trembles")
    assert "faces out of frame" in motion_prompt and "Narration context" not in motion_prompt
    if cut == "short":
        assert "center third" in opening and "center third" in motion_prompt


@pytest.mark.parametrize("visual", [
    "Close-up of Anvita's eyes widening as she sees Kabir's fingers grip the coin.",
    "Macro shot of Kabir’s fingers closing over a coin, with Anvita's face visible behind it.",
    "Macro shot of Kabir’s fingers gripping the coin while Anvita watches from the bench.",
])
def test_detail_that_includes_a_face_preserves_identity_requirements(visual):
    scene = {"character_ids": ["anvita", "kabir"], "visual_prompt": visual}
    current = board.compile_shot(scene, None, "अन्विता चौंक गई।", "long", "close_up")
    assert current["character_ids"] == scene["character_ids"]
    assert not current["storyboard"].get("faces_out_of_frame")


def test_waveform_only_reframes_but_ambiguous_closeup_keeps_cast():
    scene = {"character_ids": ["anvita"], "visual_prompt": "Blue audio waveform on a black background"}
    shot = board.compile_shot(scene, None, "आवाज़ गूँज उठी।", "long", "wide")
    assert not shot["character_ids"] and shot["storyboard"]["framing"] == "detail insert"
    scene["visual_prompt"] = "Close-up of a phone in Anvita's office"
    assert board.compile_shot(scene, None, "फ़ोन बजा।", "long", "close_up")["character_ids"] == ["anvita"]


def test_end_frame_is_locked_to_both_the_image_and_the_storyboard(tmp_path):
    brief = board.compile_shot(reveal_scene(), {"shot_id": "leak"}, "The rooftop video appeared.", "long")["storyboard"]
    shot = {"id": "shot-001", "storyboard": brief}
    ending = tmp_path / "shot-001" / "ending"
    ending.mkdir(parents=True)
    image = ending / "keyframe.png"
    picture = Image.new("RGB", (1280, 720), "red")
    ImageDraw.Draw(picture).rectangle((0, 0, 620, 700), fill="white")
    picture.save(image)
    with pytest.raises(ValueError, match="reviewed end frame"):
        keys.ending_input(tmp_path, shot)
    takelab.write_json(ending / "review.json", {"storyboard_sha256": takelab.fingerprint(brief),
                                              "image_sha256": takelab.sha256(image), "verdict": "pass"})
    assert keys.ending_input(tmp_path, shot)["end_image"] == "shot-001/ending/keyframe.png"
    with pytest.raises(ValueError, match="no longer matches"):
        keys.ending_input(tmp_path, {**shot, "storyboard": {**brief, "ending": "The screen is now blank."}})


def test_ltx_end_guide_binds_both_images_and_keeps_native_portrait_size():
    profiles = report.PROFILES / "profiles-detail.json"
    shot = {"tier": "narration_detail", "animation_cut": "short", "end_image": "end.png"}
    _, graph, fps, step, portrait = motion.animation_profile(profiles, shot, "animate")
    values = {"KEYFRAME": "start.png", "END_KEYFRAME": "end.png", "PROMPT": "The screen turns on.",
              "SEED": 7, "OUTPUT": "clip", "FPS": fps, "FRAMES": 49}
    bound, used = motion.bind(graph, {f"__FOLIOCASE_{key}__": value for key, value in values.items()})
    controls = motion.animation_controls(bound)
    assert len(used) == len(values) and portrait and step == 8
    assert controls["LTXVImgToVideo"] == {"width": 480, "height": 832, "strength": .65, "length": 49}
    assert bound["14"]["inputs"]["image"] == "end.png" and controls["LTXVAddGuide"]["frame_idx"] == -1
    assert bound["11"]["inputs"]["samples"] == ["16", 2]
    with pytest.raises(ValueError, match="first/last-frame"):
        motion.animation_profile(report.PROFILES / "profiles-wan-recovery.json", {**shot, "tier": "wan_recovery"}, "animate")


@pytest.mark.skipif(bool(unsupported_media_tools()), reason="FFmpeg media tools required")
def test_guided_clip_keeps_the_last_frame_after_duration_conform(tmp_path):
    source, target = tmp_path / "source.mp4", tmp_path / "target.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=24", "-vf", "drawbox=color=lime:t=fill:enable='eq(n,48)'",
           "-frames:v", "49", "-threads", "2", "-c:v", "libx264", str(source))
    technical = takelab_media.conform_video(source, target, 36, animate=True, allow_hold=False, end_guided_frames=49)
    assert technical["frames"] == 36
    samples = takelab_media.review_frames(target, tmp_path, 36)
    with Image.open(tmp_path / max(samples, key=samples.get)) as ending:
        red, green, blue = ending.convert("RGB").getpixel((480, 300))
        assert green > 170 and red < 70 and blue < 70


@pytest.mark.skipif(bool(unsupported_media_tools()), reason="FFmpeg media tools required")
def test_guided_render_uses_reviewed_assets_and_requires_ending_evidence(tmp_path, monkeypatch):
    scene = reveal_scene() | {"narration": "The rooftop video appeared on the monitor."}
    animation = board.compile_shot(scene, {"shot_id": "leak"}, scene["narration"], "long")
    plan = {"scene_id": 1, "frames": 36, "shots": [{"number": 1, "start_frame": 0, "end_frame": 36,
                                                    "animation": animation}]}
    voice = tmp_path / "voice.wav"
    with wave.open(str(voice), "wb") as wav:
        wav.setparams((2, 2, 48000, 0, "NONE", "not compressed"))
        wav.writeframes(b"\0\0\0\0" * 72000)
    episode = {"episode_id": "ep_flf_p1", "script": {"scenes": [scene]}}
    bundle = takelab.export_scene(episode, 1, voice, None, output_root=tmp_path / "bundles", native_plan=plan,
                                  native_fps=24, animation_cut="long")
    folder, _ = keys.prepare(bundle)
    take = folder / "shot-001" / "take-1"
    take.mkdir(parents=True)
    image = Image.new("RGB", (1280, 720), "black")
    ImageDraw.Draw(image).rectangle((100, 100, 600, 500), fill="yellow")
    opening = take / "keyframe.png"
    image.save(opening)
    request = take / "request.json"
    takelab.write_json(request, {"engine": "fixture"})
    candidate = {"image_sha256": takelab.sha256(opening), "request_sha256": takelab.sha256(request),
                 "plan_sha256": takelab.sha256(folder / "plan.json"), "shot": "shot-001", "attempt": 1, "references": {}}
    takelab.write_json(take / "keyframe.json", candidate)
    takelab.write_json(take / "review.json", keys.assess(candidate, {"image_sha256": candidate["image_sha256"],
                       "ocr": {"engine": "fixture", "text": []}, "visual": {"engine": "fixture", "verdict": "pass",
                                                                     "story_beat": True, "story_framing": True}}))
    with pytest.raises(ValueError, match="reviewed end frame"):
        motion.prepare(bundle)
    ending = tmp_path / "ending.png"
    ImageDraw.Draw(image).rectangle((600, 150, 900, 600), fill="lime")
    image.save(ending)
    keys.approve_ending(bundle, "shot-001", ending)
    motion_plan = motion.prepare(bundle)
    raw = tmp_path / "raw.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=s=320x180:r=24", "-vf", "drawbox=color=lime:t=fill:enable='eq(n,40)'",
           "-frames:v", "41", "-threads", "2", "-c:v", "libx264", str(raw))

    def submit(take, request, graph, inputs, node, stage, port, wait):
        assert set(inputs) == {"KEYFRAME", "END_KEYFRAME"}
        assert request["inputs"]["END_KEYFRAME"] == takelab.sha256(ending)
        assert graph["6"]["inputs"]["length"] == 41 and graph["15"]["inputs"]["frame_idx"] == -1
        return raw.read_bytes()

    monkeypatch.setattr(motion, "submit", submit)
    clip = motion.render(motion_plan, "shot-001", "animate", report.PROFILES / "profiles.json")
    assert motion.verified_result(clip.parent)["generation"]["native_frames"] == 41
    assert motion.verified_result(clip.parent)["technical"]["frames"] == 36
    evidence = {"sha256": takelab.sha256(clip), "verdict": "pass", "continuity": True, "motion": True,
                "story_action": True, "identity_preserved": True}
    with pytest.raises(ValueError, match="ending_preserved"):
        motion.assess(clip.parent, "animate", evidence)
    assert motion.assess(clip.parent, "animate", {**evidence, "ending_preserved": True})["evidence"]["verdict"] == "pass"


def test_offline_report_only_writes_under_output_and_records_missing_media(tmp_path, monkeypatch):
    bundle, output = tmp_path / "source", tmp_path / "review"
    bundle.mkdir()
    (bundle / "render_plan.json").write_text("{}", encoding="utf-8")
    manifest = {"source": {"episode_id": "ep_fixture_p1", "scene_id": 1, "animation_cut": "long"}, "fps": 24,
                "source_shots": [{"number": 1, "start_frame": 0, "end_frame": 49, "framing": "detail",
                                  "animation_cut": "long", "narration_anchor": "A leaked video appears.",
                                  "action": board.GENERIC_ACTION, "visual_prompt": "A crowded courtroom."}]}
    monkeypatch.setattr(takelab, "bundle_plan", lambda path: manifest if path == bundle else None)
    path = report.build_report(bundle, output, {"shot-001": {"action": "The screen switches on.", "props": ["screen"]}})
    assert path == output / "index.html" and "No verified file in this bundle" in path.read_text(encoding="utf-8")
    row = takelab.read_json(output / "storyboard.json")["shots"][0]
    assert "screen" in row["opening_prompt"] and "switches on" in row["motion_prompt"]
    assert list(bundle.iterdir()) == [bundle / "render_plan.json"]
