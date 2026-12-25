from copy import deepcopy
from unittest.mock import Mock, patch

import pytest

from foliocase.drafting.authored_draft import authored_draft
from foliocase.pipeline import buffer_workflow
from foliocase.channel import episode_queue
from foliocase.channel.channel_profile import needs_preview, upload_profile, verify_youtube_channel
from foliocase.publishing import episode_release
from foliocase.publishing import production_review as review
from foliocase.pipeline import render_queue
from foliocase.publishing.publish_metadata import episode_tags, long_upload_metadata


def brand(**content):
    return {
        "channel_name": "कहानी घर", "tagline": "New stories", "tagline_hi": "नई कहानियाँ।",
        "content": {"default_tags": ["कहानी"], **content},
    }


def submission(preset="original_story"):
    return {
        "id": "authored_fixture", "title": "नई राह", "author": "Creator", "category": "Fiction",
        "status": "pending", "content_submission": {
            "preset": preset, "rights_reference": "Original script by Creator",
            "scenes": [
                {"chapter": "Opening", "narration": "उसने सुबह दरवाज़ा खोला।\nबाहर कोई नहीं था।", "visual_prompt": "Morning doorway"},
                {"chapter": "Ending", "narration": "वह चुपचाप घर की तरफ चला।", "visual_prompt": "Path to a quiet house"},
            ],
        },
    }


def test_authored_episode_preserves_narration_rights_and_preset():
    item = submission("poetry")
    settings = brand(youtube_category_id="22", youtube_language="hi", authored_min_seconds=25)
    script, profile = authored_draft(item, settings)
    assert script["scenes"][0]["narration"] == item["content_submission"]["scenes"][0]["narration"]
    assert profile["rights_reference"] == "Original script by Creator"
    assert profile["min_long_seconds"] == 25
    assert "कहानी घर" in script["channel_copy"]["short_cta"]
    episode = {"book_title": item["title"], "author": item["author"], "script": script, "content_profile": profile}
    assert episode_tags(episode, short=True) == ["Shorts", "कहानी", "कहानी घर"]
    assert "Poetry: नई राह by Creator" in long_upload_metadata(episode, settings, [])[1]
    assert needs_preview(settings, episode)


def test_kids_profile_requires_explicit_audience_and_sends_it_to_each_cut():
    with pytest.raises(ValueError, match="Made for Kids"):
        authored_draft(submission("kids_story"), brand())
    _, profile = authored_draft(submission("kids_story"), brand(made_for_kids=True))
    episode = {"content_profile": profile}
    assert upload_profile(episode)["made_for_kids"] is True
    youtube = Mock()
    youtube.videos.return_value.insert.return_value.next_chunk.return_value = (None, {"id": "video"})
    with patch.object(episode_release, "MediaFileUpload"):
        for cut in ("long.mp4", "short.mp4"):
            episode_release.upload_video(youtube, cut, "Title", "", [], "2027-02-01T00:00:00Z", **upload_profile(episode))
    assert youtube.videos.return_value.insert.call_count == 2
    assert all(call.kwargs["body"]["status"]["selfDeclaredMadeForKids"]
               for call in youtube.videos.return_value.insert.call_args_list)


@pytest.mark.parametrize("directed", [False, True])
@pytest.mark.parametrize("target", [None, "ep_authored_fixture_p1"])
def test_buffer_packages_authored_queue_entry_without_calling_book_writer(directed, target):
    item = submission()
    if directed:
        item["content_submission"]["directions"] = [
            {"cues": [], "protect": [], "silent": True} for _ in item["content_submission"]["scenes"]]
    settings = brand()
    values = {("state", "brand.json"): settings, ("state", "books.json"): {"queue": [item]},
              ("state", "history.json"): {"uploaded": []}}
    other = {**submission(), "id": "other", "title": "Automatic choice"}
    values["state", "books.json"]["queue"].insert(0, other)
    selected = "ep_other_p1" if target else "ep_authored_fixture_p1"
    values["state", episode_queue.selection.SELECTION_FILE] = {"selected": {"episode_id": selected, "angle": "Opening"}}
    def read(_drive, name, folder):
        if (folder, name) not in values:
            raise FileNotFoundError(name)
        return deepcopy(values[folder, name])

    def save(_drive, name, data, folder):
        values[folder, name] = deepcopy(data)

    with (
        patch.object(buffer_workflow, "get_drive_service", return_value=Mock()),
        patch.object(buffer_workflow, "get_or_create_folder", side_effect=lambda _drive, name, *_: name),
        patch.object(buffer_workflow, "read_json", side_effect=read),
        patch.object(buffer_workflow, "upsert_json", side_effect=save),
        patch.object(buffer_workflow, "archive_records", return_value=[]),
        patch.object(buffer_workflow, "recent_buffer_records", return_value=[]),
        patch.object(buffer_workflow, "scheduled_slot_due", return_value=target is None) as due,
        patch.object(episode_queue, "list_episode_folders", return_value=[]),
        patch.object(episode_queue, "read_json", side_effect=read),
        patch.object(episode_queue, "upsert_json") as selection_write,
        patch.object(buffer_workflow, "generate_hinglish_script") as writer,
        patch.object(buffer_workflow, "apply_editorial_review") as editorial,
        patch.object(buffer_workflow, "upload_visuals") as artwork,
    ):
        buffer_workflow.main(target_episode=target)
    if target:
        due.assert_not_called()
    selection_write.assert_not_called()
    saved = values["ep_authored_fixture_p1", "episode.json"]
    assert saved["status"] == "buffered"
    assert saved["content_profile"]["preset"] == "original_story"
    if directed:
        assert saved["production_plan"] == values["ep_authored_fixture_p1", "production_plan.json"]
        assert saved["production_plan"]["locks"] == ["spoken_text"]
    else:
        assert "production_plan" not in saved
    assert values["state", "books.json"]["queue"][0] == other
    assert values["state", "books.json"]["queue"][1]["parts_done"] == 1
    assert saved["script"]["scenes"][0]["narration"] == item["content_submission"]["scenes"][0]["narration"]
    writer.assert_not_called()
    editorial.assert_not_called()
    artwork.assert_called_once()


def test_manual_m1_never_falls_back_on_stale_part_duplicate_or_story_hold():
    item = {**submission(), "parts_done": 1, "parts_total": 2}
    other = {**submission(), "id": "other", "title": "Eligible alternative"}
    target = "ep_authored_fixture_p2"
    def pick(episode, archived=()):
        return episode_queue.choose_next_episode(None, "state", "buffer", {"queue": [other, item]},
                                                  {}, archived, brand(), target_episode=episode)

    with patch.object(episode_queue, "list_episode_folders", return_value=[{"name": target, "id": "folder"}]), \
            patch.object(episode_queue, "editorial_hold_is_waiting", return_value=False), \
            patch.object(episode_queue, "story_hold_is_waiting", return_value="Waiting for story approval") as hold:
        with pytest.raises(ValueError, match="no longer pending"):
            pick("ep_authored_fixture_p1")
        with pytest.raises(ValueError, match="Waiting for story approval"):
            pick(target)
        with pytest.raises(ValueError, match="already covered"):
            pick(target, [{"episode_id": target}])
        hold.return_value = None
        book, notes = pick(target)
        assert book is item and notes["episode_id"] == target and notes["resume_existing"]


def test_preview_theme_does_not_stale_an_approval_and_private_mode_blocks_release():
    episode = {"episode_id": "ep_authored_fixture_p1", "script": {"scenes": []}}
    settings = brand(publication_mode="private")
    with patch.object(review, "find_folder", return_value=None), patch.object(review, "list_file_metadata", return_value={}):
        before = review.preview_source(None, "episode", "state", episode, settings)
        after = review.preview_source(None, "episode", "state", episode, {**settings, "portal": {"theme": "warm"}})
    assert before == after
    inputs = ("state", "buffer", "archive", settings, ("episode", episode))
    with patch.object(episode_release, "get_youtube_service") as connect, pytest.raises(ValueError, match="private"):
        episode_release.release_preview(None, inputs, {})
    connect.assert_not_called()


def test_m2_target_skips_the_queue_and_never_falls_back(monkeypatch, capsys):
    first = {"episode_id": "ep_book_013_p1", "book_id": "book_013", "book_title": "First"}
    selected = {"episode_id": "ep_book_014_p1", "book_id": "book_014", "book_title": "Selected"}
    book_files = {"first": first, "selected": selected}
    folders = [{"id": key, "name": row["episode_id"]} for key, row in book_files.items()]
    monkeypatch.setenv("FOLIOCASE_M2_EPISODE", selected["episode_id"])
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "prod")
    monkeypatch.delenv("FOLIOCASE_DRIVE_ROOT_ID", raising=False)
    with (
        patch.object(render_queue, "channel_drive_root", return_value="root"),
        patch.object(render_queue, "archive_records", return_value=[]),
        patch.object(render_queue, "list_episode_folders", return_value=folders),
        patch.object(render_queue, "read_json", side_effect=lambda _, name, folder: book_files[folder] if name == "episode.json" else {}),
        patch.object(render_queue, "scheduled_slot_due", return_value=False) as cadence,
        patch.object(render_queue.cost, "bind"),
    ):
        assert render_queue.m2_input("drive", lambda _, name, __: name)[-1] == ("selected", selected)
        cadence.assert_not_called()
        selected["status"] = "awaiting_visuals"
        with pytest.raises(ValueError, match="ep_book_014_p1 is not eligible"):
            render_queue.m2_input("drive", lambda _, name, __: name)
        assert "visuals are pending" in capsys.readouterr().out
        monkeypatch.setenv("FOLIOCASE_M2_EPISODE", "ep_book_missing_p1")
        with pytest.raises(ValueError, match="ep_book_missing_p1 is not eligible"):
            render_queue.m2_input("drive", lambda _, name, __: name)
        assert "no folder in the default FolioCase Drive buffer" in capsys.readouterr().out


def test_m2_forced_preview_pins_the_episode_and_preserves_release_safety(monkeypatch, tmp_path):
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "preview")
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    episode = {"episode_id": "ep_book_014_p1", "script": {"scenes": []}}
    inputs = ("state", "buffer", "archive", brand(publication_mode="scheduled"), ("episode", episode))
    with (
        patch.object(episode_release, "get_drive_service", return_value="drive"),
        patch.object(episode_release, "m2_input", return_value=inputs),
        patch.object(review, "existing_preview", return_value=(None, None)),
        patch.object(review, "preview_source", return_value="source"),
        patch.object(episode_release, "get_youtube_service") as youtube,
        patch.object(episode_release, "upsert_json") as save,
    ):
        episode_release.review_preflight("")
        assert output.read_text() == "render=true\nepisode_id=ep_book_014_p1\n"
        # The first preview pins the channel's video style (book episodes default to 2.5D).
        assert episode["video_style"] == "2.5d"
        save.assert_called_once_with("drive", "episode.json", episode, "episode")
        with pytest.raises(ValueError, match="without a saved release or approval"):
            episode_release.review_preflight("a" * 64)
        with pytest.raises(ValueError, match="only save a Drive preview"):
            episode_release.release_preview("drive", inputs, {})
        youtube.assert_not_called()


def test_resume_detects_changed_youtube_account_before_writes():
    first = "UC" + "A" * 22
    second = "UC" + "B" * 22
    youtube = Mock()
    youtube.channels.return_value.list.return_value.execute.return_value = {"items": [{"id": second}]}
    with pytest.raises(ValueError, match="different YouTube"):
        verify_youtube_channel(youtube, brand(expected_youtube_channel_id=second), first)
    youtube.channels.assert_not_called()
    with pytest.raises(ValueError, match="expected YouTube"):
        verify_youtube_channel(youtube, brand(expected_youtube_channel_id=first))
