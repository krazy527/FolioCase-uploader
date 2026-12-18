from copy import deepcopy
from unittest.mock import patch

import pytest

from foliocase.artwork.visual_direction import continues_previous_frame, scene_image_prompt, uses_anonymous_art

from foliocase.channel.content_formats import resolve_format
from foliocase.drafting import draft_progress, format_draft
from foliocase.pipeline import m3_autonomous_loop as m3
from foliocase.publishing.production_review import story_scorecard
from test_channel_portal import brand, submission


def brief(preset):
    item = submission(preset)
    item["content_submission"].pop("scenes")
    item["content_submission"].update(input_kind="brief", brief="घर की छत पर पहली बारिश")
    return item


def response(stage):
    if stage == "format_outline":
        return {"promise": "पहली बारिश", "scenes": [
            {"scene_id": 1, "chapter": "छत", "beat": "एक बूँद"},
            {"scene_id": 2, "chapter": "आँगन", "beat": "भीगी मिट्टी"}]}
    return {"scenes": [
        {"scene_id": 1, "narration": "पहली बूँद गिरी।", "visual_prompt": "Raindrop"},
        {"scene_id": 2, "narration": "आँगन में मिट्टी महकी।", "visual_prompt": "Wet soil"}]}


@pytest.mark.parametrize("preset,opening", [("original_story", "fiction"), ("poetry", "poetry"),
                                            ("custom", "custom"), ("kids_story", "fiction")])
def test_format_routing_trial_and_saved_passes(monkeypatch, preset, opening):
    monkeypatch.setenv("OPENAI_API_KEY", "paid")
    monkeypatch.setenv("GEMINI_TRIAL_API_KEY", "free")
    monkeypatch.delenv("NVIDIA_API_KEY", raising=False)
    saved, calls = {}, []

    def generate(prompt, validator, *, api_key, stage, **kwargs):
        assert api_key == "free" and "book_bridge" not in prompt
        calls.append(stage)
        result = response(stage)
        validator(result)
        return result

    def write(_, name, state, folder):
        saved[name] = deepcopy(state)

    with (patch.object(draft_progress, "ask_gemini", side_effect=generate),
          patch.object(draft_progress, "ask_openai") as paid,
          patch.object(draft_progress, "read_json", side_effect=lambda _, name, folder: deepcopy(saved.get(name, {"passes": {}}))),
          patch.object(draft_progress, "upsert_json", side_effect=write)):
        for _ in range(2):
            script, profile, sources = format_draft.format_draft(brief(preset), brand(made_for_kids=True),
                                                                  None, "private", trial=True)
            assert profile["input_kind"] == "brief" and not sources
            assert script["opening_mode"] == opening
            assert story_scorecard(script, {}, {})["hook"]["promise"] == "पहली बारिश"
        paid.assert_not_called()
    assert calls == ["format_outline", "format_script"]


def test_source_check_precedes_generation_and_rejects_invented_quotes():
    item = brief("explainer")
    with patch.object(format_draft, "ScriptProgress") as progress:
        with pytest.raises(ValueError, match="excerpt"):
            format_draft.format_draft(item, brand(), None, None)
        progress.assert_not_called()
    item["editorial_sources"] = [{"id": "note", "reference": "My notes", "excerpt": "आँगन में मिट्टी महकी।"}]
    support = "गलत शब्द"

    def generate(stage, prompt, validator, **kwargs):
        result = response(stage)
        if stage == "format_outline":
            for scene in result["scenes"]:
                scene.update(source_id="note", support=support)
        validator(result)
        return result

    with patch.object(draft_progress.ScriptProgress, "run", side_effect=generate):
        with pytest.raises(ValueError, match="exact supplied"):
            format_draft.format_draft(item, brand(), None, None)
        support = "मिट्टी महकी"
        script, _, sources = format_draft.format_draft(item, brand(), None, None)
        assert sources == item["editorial_sources"]
        assert "claim" in story_scorecard(script, {}, {})["story_clarity"]["question"]


def test_format_fallback_and_authored_preservation():
    assert resolve_format({}, brand(preset="poetry")) == ("book_narration", "book")
    item = submission("poetry")
    del item["content_submission"]["preset"]
    with patch.object(format_draft, "ScriptProgress") as progress:
        script, profile, _ = format_draft.format_draft(item, brand(preset="poetry"), None, None)
        progress.assert_not_called()
    assert profile["input_kind"] == "authored"
    assert script["scenes"][0]["narration"] == item["content_submission"]["scenes"][0]["narration"]
    item["content_submission"]["input_kind"] = "brief"
    with pytest.raises(ValueError, match="preserve"):
        resolve_format(item, brand(preset="poetry"))


@pytest.mark.parametrize("preset", ["original_story", "poetry", "custom", "kids_story"])
def test_recurring_setting_reaches_long_and_short_without_anonymous_fallback(preset):
    entry = submission(preset)
    for scene in entry["content_submission"]["scenes"]:
        scene.update(chapter="Home", continuity="Green tiles and a brass kettle", continue_frame=True)
    script, *_ = format_draft.format_draft(entry, brand(made_for_kids=True), None, None)
    first, second = script["scenes"]
    for visual in [first, second, *script["short_visuals"]]:
        assert not uses_anonymous_art(visual, script["opening_mode"], "Fiction")
        assert "Green tiles and a brass kettle" in scene_image_prompt(visual, script["visual_bible"], {})
    assert continues_previous_frame(first, second) == (preset in {"original_story", "kids_story"})
    second["chapter"] = "Outside"
    assert not continues_previous_frame(first, second)
    assert uses_anonymous_art({"visual_basis": "book_case"}, script["opening_mode"], "Fiction")


@pytest.mark.parametrize("settings", [brand(preset="poetry"), brand(), brand(preset="explainer")])
def test_creator_queue_never_refilled_with_books(settings):
    with (patch.object(m3, "get_drive_service"), patch.object(m3, "get_or_create_folder"),
          patch.object(m3, "read_json", side_effect=[settings, {"queue": [submission()]}, {"uploaded": []}]),
          patch.object(m3, "save_observations"), patch.object(m3, "upsert_json"),
          patch.object(m3, "generate_new_books") as books, patch.object(m3, "available_pending_episodes") as pending):
        m3.main()
        books.assert_not_called()
        pending.assert_not_called()
