"""Exercise the same queued episode ID under two independent Drive roots."""

from copy import deepcopy
from unittest.mock import patch

import pytest

from foliocase.drafting import draft_progress, format_draft
from foliocase.editorial import editorial_lessons
from foliocase.publishing.production_review import story_scorecard
from foliocase.publishing.publish_metadata import long_upload_metadata, short_upload_title
from foliocase.services import drive_utils
from test_channel_portal import brand, submission
from test_format_draft import brief, response


def snapshot():
    return {"id": "preset_" + "a" * 32, "version": 1, "base": "custom", "name": "Letters",
            "writing": "Open with the date and greeting.", "review": "Does the ending address the recipient?"}


def test_matching_episode_ids_use_independent_lessons_and_checkpoints(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    episode_id = "ep_same_p1"
    store, calls = {}, []
    item = brief("custom")
    item["content_submission"]["creative_preset"] = snapshot()

    def read(_, name, folder):
        if (folder, name) not in store:
            raise FileNotFoundError(name)
        return deepcopy(store[folder, name])

    def save(_, name, data, folder):
        store[folder, name] = deepcopy(data)

    def write(prompt, validator, *, stage, **_):
        assert snapshot()["writing"] in prompt
        assert ("instruction_A" in prompt) != ("instruction_B" in prompt)
        calls.append((stage, "A" if "instruction_A" in prompt else "B"))
        result = response(stage)
        validator(result)
        return result

    for channel in ("A", "B"):
        rule = {"id": channel, "instruction": "instruction_" + channel, "language": "hi",
                "format": snapshot()["id"], "stage": "opening", "rationale": "Viewer feedback",
                "categories": [], "episode_ids": ["ep_evidence_p1"]}
        store[channel + "/state", editorial_lessons.LESSONS_FILE] = {
            "rules": [editorial_lessons.approve_rule(rule, "Editor")]}

    with (patch.object(drive_utils, "drive_file_metadata", return_value={"mimeType": "application/vnd.google-apps.folder"}),
          patch.object(editorial_lessons, "read_json", side_effect=read),
          patch.object(draft_progress, "read_json", side_effect=read),
          patch.object(draft_progress, "upsert_json", side_effect=save),
          patch.object(draft_progress, "ask_gemini", side_effect=write)):
        for channel in ("A", "B", "A"):
            monkeypatch.setenv("FOLIOCASE_DRIVE_ROOT_ID", channel)
            root = drive_utils.channel_drive_root(None, None)
            script, profile, _ = format_draft.format_draft(
                item, brand(), None, root + "/buffer/" + episode_id, state_id=root + "/state")
            assert script["editorial_rules"] == [channel]
            assert profile["creative_preset_name"] == "Letters"
            assert story_scorecard(script, {}, {})["creator_review"]["question"] == snapshot()["review"]
            # A later revocation must not change the pinned writing retry.
            store[root + "/state", editorial_lessons.LESSONS_FILE] = {"rules": []}
    assert calls == [(stage, channel) for channel in ("A", "B") for stage in ("format_outline", "format_script")]


def test_saved_preset_cannot_change_source_or_child_audience_checks():
    item = brief("explainer")
    item["content_submission"]["creative_preset"] = snapshot()
    with pytest.raises(ValueError, match="snapshot"):
        format_draft.format_draft(item, brand(), None, None)
    item["content_submission"]["creative_preset"]["base"] = "explainer"
    with pytest.raises(ValueError, match="source reference"):
        format_draft.format_draft(item, brand(), None, None)
    item["content_submission"].update(preset="kids_story", creative_preset={**snapshot(), "base": "kids_story"})
    with pytest.raises(ValueError, match="Made for Kids"):
        format_draft.format_draft(item, brand(), None, None)


@pytest.mark.parametrize("language,title", [("hi", "आधी धूप"), ("en-US", "Letters from Home")])
def test_custom_metadata_preserves_title_and_language(language, title):
    item = submission("custom")
    item["title"] = title
    item["content_submission"]["creative_preset"] = snapshot()
    settings = brand(youtube_language=language)
    script, profile, _ = format_draft.format_draft(item, settings, None, None)
    episode = {"script": script, "content_profile": profile, "book_title": title, "author": "Creator"}
    long, description = long_upload_metadata(episode, settings, [])
    assert "हिंदी में" not in long
    assert f"Letters: {title} by Creator" in description
    assert short_upload_title(episode, standalone=True) == title + " #Shorts"
