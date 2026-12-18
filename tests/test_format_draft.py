from copy import deepcopy
from unittest.mock import patch

import pytest

from foliocase.artwork.visual_direction import continues_previous_frame, scene_image_prompt, uses_anonymous_art
from foliocase.audio.elevenlabs_voice import elevenlabs_audio_tracks
from foliocase.audio.pronunciation import caption_words, voice_text
from foliocase.audio.speech_tracks import hf_audio_tracks, narration_tracks
from foliocase.publishing import production_review

from foliocase.channel.content_formats import resolve_format
from foliocase.drafting import draft_progress, format_draft
from foliocase.drafting.short_story import validated_short_story
from foliocase.pipeline import m3_autonomous_loop as m3
from foliocase.publishing.production_review import story_scorecard
from test_channel_portal import brand, submission


def brief(preset):
    item = submission(preset)
    item["content_submission"].pop("scenes")
    item["content_submission"].update(input_kind="brief", brief="घर की छत पर पहली बारिश")
    return item


def test_dictionary_does_not_collapse_decimal_or_compound_tokens():
    item = submission()
    item["content_submission"]["scenes"][0]["narration"] = "1.0, 1/0, “10!” और 1-0।"
    item["content_submission"]["scenes"][1]["narration"] = "1.0।"
    settings = brand(pronunciation_dictionary=[{"language": "hi", "word": "10", "say": "दस"}])
    script, *_ = format_draft.format_draft(item, settings, None, None)
    assert voice_text(script["scenes"][0]) == "1.0, 1/0, “दस!” और 1-0।"
    assert "voice_dictionary" not in script["scenes"][1]


def test_channel_pronunciation_is_frozen_per_language_and_overridable():
    rows = [{"language": "hi-IN", "word": "सुबह", "say": "सुबाह"},
            {"language": "hi", "word": "सुबह", "say": "सुब्ह"}]
    settings = brand(youtube_language="hi-in", pronunciation_dictionary=rows)
    item = submission()
    item["content_submission"]["scenes"][0]["narration"] = "सुबह, “सुबह!”"
    script, *_ = format_draft.format_draft(item, settings, None, None, trial=True)
    first, second = script["scenes"]
    assert "voice_dictionary" not in second
    assert voice_text(first) == "सुबाह, “सुबाह!”"
    assert caption_words(first, [("सुबाह", 0, 1), ("सुबाह", 1, 2)]) == [("सुबह", 0, 1), ("सुबह", 1, 2)]
    with patch.object(production_review, "find_folder", return_value=None), \
            patch.object(production_review, "list_file_metadata", return_value={}):
        def preview():
            return production_review.preview_source(None, "folder", "state", {"script": script}, settings)
        saved = preview()
        rows[0]["say"] = "सवेरा"
        assert preview() == saved
        assert voice_text(first) == "सुबाह, “सुबाह!”"
        first["pronunciations"] = [{"anchor": "सुबह", "occurrence": 2, "say": "सुबह"}]
        assert preview() != saved
    assert voice_text(first) == "सुबाह, “सुबह!”"
    assert first["narration"] == "सुबह, “सुबह!”"
    fresh, *_ = format_draft.format_draft(item, settings, None, None)
    assert voice_text(fresh["scenes"][0]) == "सवेरा, “सवेरा!”"


@pytest.mark.parametrize("invalid", [
    [{"word": "AI", "say": "ए आई", "language": "hi"}],
    [{"word": "AI", "say": "एआई", "language": "hi"}, {"word": "ai", "say": "एआइ", "language": "HI"}],
    [{"word": "AI", "say": "एआई", "language": "hi"}] * 101,
])
def test_bad_dictionary_fails_before_generation(invalid):
    with patch.object(format_draft, "_write") as writer, pytest.raises(ValueError, match="pronunciation"):
        format_draft.format_draft(brief("poetry"), brand(pronunciation_dictionary=invalid), None, None)
    writer.assert_not_called()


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


@pytest.mark.parametrize("language", ["hi", "en"])
def test_brief_short_uses_only_verified_sentences_from_selected_opening(language):
    entry = brief("original_story")
    entry["content_submission"]["standalone_short"] = True
    lines = [
        "सुबह दरवाज़ा खोला तो पायदान पर वही पीला लिफ़ाफ़ा था जिसे मैंने कल शाम डाकघर में छोड़ा था।",
        "लिफ़ाफ़े पर नाम मेरा ही था लेकिन नीचे लिखी छोटी सी पंक्ति में माँ ने घर का पुराना पता फिर से लिख दिया था।",
    ] if language == "hi" else [
        "When I opened the front door the yellow envelope I had posted the evening before was sitting on the mat.",
        "The envelope was addressed to me but a line below my name gave the address of our childhood home.",
    ]

    def generate(stage, prompt, validator, **kwargs):
        result = response(stage)
        if stage == "format_script":
            assert "short_story" in prompt
            for row, line in zip(result["scenes"], lines, strict=True):
                row["narration"] = line
            result["short_story"] = [{"scene_id": index, "narration": line} for index, line in enumerate(lines, 1)]
            result["alternate_opening"] = "वह लिफ़ाफ़ा लौटा।" if language == "hi" else "The envelope came back."
        validator(result)
        return result

    with patch.object(draft_progress.ScriptProgress, "run", side_effect=generate):
        script, *_ = format_draft.format_draft(entry, brand(youtube_language=language), None, None)
        assert [row["narration"] for row in validated_short_story(script)] == lines
        assert [row["visual_prompt"] for row in script["short_visuals"]] == ["Raindrop", "Wet soil", "Wet soil"]
        word = "सुबह" if language == "hi" else "When"
        say = "सुबाह" if language == "hi" else "Wen"
        config = brand(youtube_language=language, pronunciation_dictionary=[dict(word=word, say=say, language=language)])
        pinned, *_ = format_draft.format_draft(entry, config, None, None)
        story = validated_short_story(pinned)
        assert story[0]["narration"] == lines[0]
        tracks = narration_tracks(pinned["scenes"], short_story=story)
        assert tracks[0][0] == tracks[-2][0] == lines[0].replace(word, say)
        for builder in (lambda s: hf_audio_tracks(s, {}), lambda s: elevenlabs_audio_tracks({"script": s}, "actor")):
            before, after = list(builder(script)), list(builder(pinned))
            assert [i for i, (a, b) in enumerate(zip(before, after, strict=True)) if a != b] == [0, 4]
        entry["content_submission"]["opening_choice"] = "alternate"
        changed, *_ = format_draft.format_draft(entry, brand(youtube_language=language), None, None)
        assert not validated_short_story(changed)
        assert "Reusing" in changed["short_edit_note"]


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
