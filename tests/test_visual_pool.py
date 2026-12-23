import asyncio
import json
import shutil
import subprocess
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import pytest
from PIL import Image

from foliocase.artwork import artwork_assets
from foliocase.artwork.visual_pool import allocated_frames, image_limit, validate_pools
from foliocase.audio import speech_pipeline
from foliocase.drafting import cinematic
from foliocase.pipeline import m2_render_upload as m2
from foliocase.publishing import production_review
from foliocase.trials import trial_pipeline
from foliocase.video import render_assets
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.video.render_shared import pool_artwork
from foliocase.video.visual_pacing import STORYBOARD_FILE, measure_speech, plan_visual_shots, spoken_tokens
from test_visual_pacing import create_brand, create_voice
from media_support import requires_media


def cafe():
    lines = [("narrator", "बाहर बारिश थी। कबीर ने चाय आगे सरकाई।"),
             ("kabir", "चाय गरम है।"), ("aanya", "शुक्रिया।"), ("kabir", "तुम ठीक हो?")]
    beats = [{"beat_id": f"b{i}", "speaker": speaker, "text": line}
             for i, (speaker, line) in enumerate(lines)]
    pool = [{"visual_id": key, "visual_prompt": f"Marine Drive cafe, {key} in the rain",
             "role": role, "framing": framing, "character_ids": [],
             **({"speaker": key} if role == "speaker" else {})}
            for key, role, framing in [("wide", "establishing", "wide"), ("chai", "action_insert", "detail"),
                                       ("kabir", "speaker", "close_up"), ("aanya", "speaker", "close_up")]]
    scene = {"scene_id": 1, "chapter": "EK MULAKAT", "visual_basis": "fictional_scene",
             "visual_prompt": pool[0]["visual_prompt"], "visual_pool": pool, "beats": beats,
             "narration": " ".join(line for _, line in lines),
             "shots": [{"shot_id": key, "beat_id": beat, "visual_id": key, "anchor": anchor}
                       for key, beat, anchor in [("wide", "b0", "बाहर बारिश"), ("chai", "b0", "कबीर ने"),
                                                 ("kabir", "b1", "चाय गरम")]]}
    script = {"scenes": [scene], "opening_mode": "fiction", "story_first": True}
    cinematic.finalize(script, {key: {"name": key, "voice_role": role, "role": "guest"}
                                for key, role in [("kabir", "male"), ("aanya", "female")]})
    return script, scene


def test_pool_contract_budget_and_timing():
    script, scene = cafe()
    for field, value in [("visual_id", "missing"), ("anchor", "शुक्रिया"), ("beat_id", "b2")]:
        bad = deepcopy(scene)
        bad["shots"][0][field] = value
        with pytest.raises(ValueError):
            validate_pools([bad])
    with pytest.raises(ValueError):
        validate_pools([scene, {**scene, "scene_id": 2}])
    assert allocated_frames([scene], 2) == {"wide", "chai"}
    tokens = list(spoken_tokens(scene["narration"]))
    speech = measure_speech(scene["narration"], 17, [], aligned_words=[
        (word, i, i + .5) for i, (word, _, _) in enumerate(tokens)])
    beats = cinematic.scene_beats(script, scene)
    turns = [{**beat, "start_seconds": start, "end_seconds": start + 2}
             for beat, start in zip(beats, (0, 7, 10, 13))]
    cuts = cinematic.shot_cues(scene, speech, beats, turns)
    assert [at for at, _, _ in cuts] == [0, 3, 7, 10, 13]
    assert cuts[1][1] == "provider"
    shots = plan_visual_shots(scene, speech, 425, 25, cinematic_cuts=[*cuts, (10.5, *cuts[1][1:])])
    assert [shot.intent["visual_id"] for shot in shots] == ["wide", "chai", "kabir", "aanya", "kabir"]
    assert min(shot.frames for shot in shots) >= 45


def test_pool_m1_refresh_m2_reuse_and_fallback(tmp_path):
    script, scene = cafe()
    files = {}

    def save(_, name, data, mime, folder):
        files[name] = name
        return name

    with (patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})),
          patch.object(artwork_assets, "check_cloudflare_subscriptions"),
          patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"art") as fetch,
          patch.object(artwork_assets, "upsert_bytes", side_effect=save),
          patch.object(render_assets, "download_file") as download):
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep", defer_long=True, include_short=False)
        assert fetch.call_count == 5
        before = scene["image_file"]
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep", scene_id=1)
        assert scene["image_file"] != before
        assert scene["image_file"] == scene["visual_pool"][0]["image_file"]
        episode = {"episode_id": "ep", "audio_first_visuals": 1, "script": script}
        render_assets.resolve_long_art(None, "folder", episode, {}, tmp_path, files, [[]])
        assert download.call_count == 4
        assert fetch.call_count == 9
    intent = {"visual_id": "chai", "speaker_visual_id": "kabir"}
    assert pool_artwork(scene, intent, tmp_path) == (None, None)
    path = tmp_path / scene["visual_pool"][2]["image_file"]
    Image.new("RGB", (64, 64)).save(path)
    assert pool_artwork(scene, intent, tmp_path)[0] == path


@pytest.mark.parametrize("count, ceiling", [(10, 60), (12, 72), (14, 84), (24, 144)])
def test_shared_headroom_and_unequal_scene_demand(count, ceiling):
    assert image_limit({}, count) == ceiling
    assert image_limit({"content": {"image_headroom_percent": 10}}, count) == count * 55 // 10
    assert image_limit({"content": {"max_long_images": 40, "image_headroom_percent": 0}}, count) == 40
    scenes = [{"visual_pool": [{"visual_id": f"s{i}_{n}"} for n in range(1 if i % 2 else 11)]}
              for i in range(count)]
    assert len(allocated_frames(scenes, ceiling)) == ceiling
    scenes[0]["visual_pool"].append({"visual_id": "extra"})
    assert len(allocated_frames(scenes, ceiling)) == ceiling


def test_long_dialogue_has_no_per_scene_cut_quota():
    _, scene = cafe()
    speech = measure_speech(scene["narration"], 25, [])
    cuts = [(2 * i, "measured_turn", {"shot_type": "close_up", "anchor": str(i)}) for i in range(12)]
    assert len(plan_visual_shots(scene, speech, 625, 25, cinematic_cuts=cuts)) == 12


@pytest.mark.parametrize("requested, expected", [(48, 48), (65, 65), (73, 72)])
def test_twelve_scene_budget_and_isolated_portraits(requested, expected):
    script, template = cafe()
    script["characters"] = [{"id": "char_1", "appearance": "Yellow scarf"},
                            {"id": "char_2", "appearance": "Blue shirt"}]
    script["visual_bible"] = {"settings": [{"id": "cafe", "description": "Oak tables"}]}
    script["scenes"] = []
    for number in range(1, 13):
        scene = deepcopy(template)
        scene.update(scene_id=number, setting_id="cafe", shots=[])
        for item in scene["visual_pool"]:
            item["visual_id"] = f"s{number}_{item['visual_id']}"
            item["character_ids"] = ["char_2"] if item.get("speaker") == "kabir" else ["char_1"]
        script["scenes"].append(scene)
    for index in range(requested - 48):
        pool = script["scenes"][index % 3]["visual_pool"]
        pool.append({**pool[0], "visual_id": f"insert_{index}", "role": "action_insert",
                     "visual_prompt": f"Distinct cafe action {index}"})
    with (patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})),
          patch.object(artwork_assets, "get_or_create_folder", return_value="refs"),
          patch.object(artwork_assets, "list_files_in_folder", return_value={}),
          patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"ref"),
          patch.object(artwork_assets, "check_cloudflare_subscriptions"),
          patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"art") as fetch,
          patch.object(artwork_assets, "upsert_json"),
          patch.object(artwork_assets, "upsert_bytes", return_value="saved")):
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep", long_only=True)
    assert fetch.call_count == expected + 2  # Two separate cast references
    assert all(s["image_file"] for s in script["scenes"])
    assert len({v["image_file"] for s in script["scenes"] for v in s["visual_pool"] if v["image_file"]}) == expected
    closeup = next(call for call in fetch.call_args_list if "cafe, kabir" in call.args[0])
    assert closeup.kwargs["references"] == (("char_2", b"ref"),)
    assert "Oak tables" in closeup.args[0] and "Yellow scarf" not in closeup.args[0]


def test_pool_trial_and_preview_identity(tmp_path):
    script, scene = cafe()
    for item in scene["visual_pool"]:
        item["image_file"] = item["visual_id"] + ".jpg"
    scene["image_file"] = "wide.jpg"
    episode = {"script": script, "episode_id": "cafe", "book_title": "Cafe", "category": "Fiction"}
    files = {name: {"id": name, "version": "1"} for name in
             ("thumbnail_base.jpg", "wide.jpg", "chai.jpg", "kabir.jpg", "aanya.jpg")}
    with (patch.object(production_review, "find_folder", return_value=None),
          patch.object(production_review, "list_file_metadata", return_value=files)):
        before = production_review.preview_source(None, "ep", "state", episode, {})
        files["chai.jpg"]["version"] = "2"
        assert before != production_review.preview_source(None, "ep", "state", episode, {})

    def copy(_, file_id, target):
        Image.new("RGB", (160, 90), "blue").save(target)

    with (patch.object(trial_pipeline, "list_files_in_folder", return_value={}),
          patch.object(trial_pipeline, "upsert_bytes"),
          patch.object(trial_pipeline, "download_file", side_effect=copy) as download,
          patch.object(trial_pipeline, "nvidia_art") as generate):
        trial_pipeline.trial_artwork(None, "trial", episode, {}, tmp_path, "reuse", originals=files)
        assert download.call_count == 5
        generate.assert_not_called()
        assert all((tmp_path / item["image_file"]).is_file() for item in scene["visual_pool"])


@requires_media
@pytest.mark.parametrize("missing_insert", [False, True])
def test_pool_encoded_cafe_dialogue(tmp_path, missing_insert):
    script, scene = cafe()
    episode = {"episode_id": "cafe", "script": script, "category": "Fiction", "book_title": "Ek Mulakat"}
    for item, color in zip(scene["visual_pool"], ["red", "blue", "green", "yellow"]):
        item["image_file"] = item["visual_id"] + ".jpg"
        Image.new("RGB", (1280, 720), color).save(tmp_path / item["image_file"])
    scene["image_file"] = "wide.jpg"
    if missing_insert:
        (tmp_path / "chai.jpg").unlink()

    async def voice(words, path, *_args, **_kwargs):
        create_voice(path, 1, voiced=5.5 if words.startswith("बाहर") else 3)

    with patch.object(speech_pipeline, "synthesize_text", side_effect=voice):
        audio, cta, outro = asyncio.run(m2.synthesize_cinematic_batch(script, {}, str(tmp_path), "edge"))
    create_brand(tmp_path / "outro.mp4", "black", 2)
    movie, *_ = m2.render_long_video(episode, [audio], str(tmp_path), outro_path=str(tmp_path / "outro.mp4"), trial=True)
    short = m2.build_vertical_short(episode, {}, None, [audio], cta, str(tmp_path))
    for filename, video in ((STORYBOARD_FILE, movie), (SHORT_STORYBOARD_FILE, short)):
        shots = json.loads((tmp_path / filename).read_text())["shots"]
        if missing_insert:
            assert shots[1]["fallback_reason"]
        assert [s["asset"] for s in shots if s.get("scene_id")] == [
            "wide.jpg", "wide.jpg" if missing_insert else "chai.jpg", "kabir.jpg", "aanya.jpg", "kabir.jpg"]
        for shot, channels in zip(shots, [(0,), (0,) if missing_insert else (2,), (1,), (0, 1), (1,)]):
            midpoint = (shot["start_seconds"] + shot["end_seconds"]) / 2
            rgb = subprocess.check_output(["ffmpeg", "-loglevel", "error", "-ss", str(midpoint),
                                           "-i", str(video), "-frames:v", "1", "-vf", "scale=1:1",
                                           "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            assert tuple(i for i, value in enumerate(rgb) if value > max(rgb) * .65) == channels


@requires_media
def test_fiction_long_ends_on_a_silent_title_card_before_the_outro(tmp_path):
    from foliocase.video.render_settings import ENDING_CARD_SECONDS

    script, scene = cafe()
    script["story_profile"] = {"genre": "drama"}
    episode = {"episode_id": "cafe", "script": script, "category": "Fiction", "book_title": "Ek Mulakat"}
    for item, color in zip(scene["visual_pool"], ["red", "blue", "green", "yellow"]):
        item["image_file"] = item["visual_id"] + ".jpg"
        Image.new("RGB", (1280, 720), color).save(tmp_path / item["image_file"])
    scene["image_file"] = "wide.jpg"

    async def voice(words, path, *_args, **_kwargs):
        create_voice(path, 1, voiced=5.5 if words.startswith("बाहर") else 3)

    with patch.object(speech_pipeline, "synthesize_text", side_effect=voice):
        audio, _, _ = asyncio.run(m2.synthesize_cinematic_batch(script, {}, str(tmp_path), "edge"))
    create_brand(tmp_path / "outro.mp4", "black", 2)
    m2.render_long_video(episode, [audio], str(tmp_path), outro_path=str(tmp_path / "outro.mp4"), trial=True)
    board = json.loads((tmp_path / STORYBOARD_FILE).read_text())
    card = next(event for event in board["brand"] if event["type"] == "ending_card")
    outro = next(event for event in board["brand"] if event["type"] == "outro")
    assert card["status"] == "used" and card["end_seconds"] == pytest.approx(outro["start_seconds"])
    assert card["end_seconds"] - card["start_seconds"] == pytest.approx(ENDING_CARD_SECONDS, abs=.05)
    assert [round(start, 3) for start, _, depth in board["quiet_music"] if depth > .9] == [round(card["start_seconds"], 3)]
    assert board["duration_seconds"] == pytest.approx(outro["end_seconds"], abs=.15)
    # The finished cut is mastered to streaming loudness.
    assert board["loudness_master"]["status"] in ("mastered", "within_target")
