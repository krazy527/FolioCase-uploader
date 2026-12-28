"""Work ahead: scheduled M2 days without a posting slot advance the next Video (TakeLab) episode."""

from unittest.mock import Mock

import pytest

from foliocase.pipeline import render_queue
from foliocase.publishing import episode_release
from foliocase.publishing import production_review as review


def inputs(name, **episode):
    return ("state", "buffer", "archive", {"content": {}}, (f"folder-{name}", {"episode_id": name, "script": {}, **episode}))


@pytest.fixture
def scheduled(monkeypatch, tmp_path):
    output = tmp_path / "github-output"
    monkeypatch.setenv("GITHUB_OUTPUT", str(output))
    monkeypatch.setenv("GITHUB_EVENT_NAME", "schedule")
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "prod")
    monkeypatch.setenv("FOLIOCASE_TAKELAB_DAILY", "true")
    monkeypatch.setenv("TAKELAB_DAILY_FULL_EPISODE", "true")  # as the production-review job sets it
    monkeypatch.delenv("FOLIOCASE_M2_EPISODE", raising=False)
    monkeypatch.delenv("FOLIOCASE_WORK_AHEAD", raising=False)
    monkeypatch.setattr(episode_release, "get_drive_service", Mock(return_value="drive"))
    monkeypatch.setattr(episode_release, "m2_input", Mock(return_value=None))  # the posting slot is not due
    monkeypatch.setattr(episode_release, "upsert_json", Mock())
    monkeypatch.setattr(episode_release.cost, "bind", Mock())
    monkeypatch.setattr(review, "preview_source", Mock(return_value="source"))
    monkeypatch.setattr(review, "preview_for_approval", Mock(return_value=None))
    monkeypatch.setattr(review, "announce_preview", Mock())
    return output


def test_a_day_without_a_slot_advances_the_next_video_episode_that_still_needs_work(monkeypatch, scheduled):
    animated = {"coverage": "long_and_short", "episode_delivery_sha256": "delivery"}
    candidates = [
        inputs("ep_image_p1", video_style="image"),
        inputs("ep_released_p1", video_style="video", youtube_upload={"youtube_video_id": "abc"}),
        inputs("ep_ready_p1", video_style="video", **{review.TAKELAB_SELECTION: animated}),
        inputs("ep_next_p1", video_style="video"),
    ]
    monkeypatch.setattr(episode_release, "work_ahead_candidates", Mock(return_value=iter(candidates)))
    ready = {"source_sha256": "source", "assets": {}, "metadata": {review.TAKELAB_METADATA: animated}}
    monkeypatch.setattr(review, "existing_preview",
                        lambda _drive, folder: ("review", ready) if folder == "folder-ep_ready_p1" else (None, None))
    episode_release.review_preflight("")
    assert scheduled.read_text().splitlines() == [
        "render=true", "episode_id=ep_next_p1", "takelab_requested=true", "takelab_source=source"]
    review.announce_preview.assert_called_once()  # the finished preview is only announced, never rebuilt


@pytest.mark.parametrize("setting", ["switched off", "manual run", "no hosted video", "image only"])
def test_work_ahead_waits_for_the_slot_when_it_does_not_apply(monkeypatch, scheduled, setting):
    if setting == "switched off":
        monkeypatch.setenv("FOLIOCASE_WORK_AHEAD", "false")
    elif setting == "manual run":
        monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    elif setting == "no hosted video":
        monkeypatch.delenv("FOLIOCASE_TAKELAB_DAILY")
    candidates = Mock(return_value=iter([inputs("ep_image_p1", video_style="2.5d")]))
    monkeypatch.setattr(episode_release, "work_ahead_candidates", candidates)
    monkeypatch.setattr(review, "existing_preview", Mock(return_value=(None, None)))
    episode_release.review_preflight("")
    assert scheduled.read_text().splitlines() == ["render=false"]
    assert candidates.called is (setting == "image only")


def test_candidates_follow_the_posting_order_and_skip_a_broken_plan(monkeypatch, capsys):
    episodes = {"a": {"episode_id": "ep_a_p1"}, "b": {"episode_id": "ep_b_p1", "broken": True},
                "c": {"episode_id": "ep_c_p1"}, "d": {"episode_id": "ep_d_p1"}}
    order = ["a", "b", "c", "d"]
    seen = []

    def select(*_args, skip_ids, **_kwargs):
        seen.append(set(skip_ids))
        folder = next((name for name in order if name not in skip_ids), None)
        return (folder, episodes[folder]) if folder else None

    def verify(episode):
        if episode.get("broken"):
            raise ValueError("Production plan no longer matches locked narration.")

    monkeypatch.setattr(render_queue, "channel_state", Mock(return_value=("s", "b", "a", {}, {}, {})))
    monkeypatch.setattr(render_queue, "select_buffered_episode", select)
    monkeypatch.setattr(render_queue, "verify_plan", verify)
    names = [row[-1][1]["episode_id"] for row in render_queue.work_ahead_candidates("drive", Mock())]
    assert names == ["ep_a_p1", "ep_c_p1"]  # three folders considered; b's plan is broken
    assert seen == [set(), {"a"}, {"a", "b"}]
    assert "Work ahead skips ep_b_p1" in capsys.readouterr().out


def test_select_passes_over_folders_already_considered(monkeypatch):
    folders = [{"id": "one", "name": "ep_one_p1"}, {"id": "two", "name": "ep_two_p1"}]
    stored = {"one": {"episode_id": "ep_one_p1", "book_title": "One", "book_id": "one", "status": "buffered"},
              "two": {"episode_id": "ep_two_p1", "book_title": "Two", "book_id": "two", "status": "buffered"}}
    monkeypatch.setattr(render_queue, "list_episode_folders", Mock(return_value=folders))
    monkeypatch.setattr(render_queue, "read_json", lambda _drive, _name, folder: dict(stored[folder]))
    monkeypatch.setattr(render_queue, "archive_records", Mock(return_value=[]))
    monkeypatch.setattr(render_queue, "current_claim_trace", Mock(return_value=True))
    select = render_queue.select_buffered_episode
    assert select("drive", "buffer", "archive", {"queue": []}, {"uploaded": []})[0] == "one"
    assert select("drive", "buffer", "archive", {"queue": []}, {"uploaded": []}, skip_ids={"one"})[0] == "two"
    assert select("drive", "buffer", "archive", {"queue": []}, {"uploaded": []}, skip_ids={"one", "two"}) is None


def test_a_due_episode_waiting_for_approval_leaves_the_day_to_the_next_video_episode(monkeypatch, scheduled):
    animated = {"coverage": "long_and_short", "episode_delivery_sha256": "delivery"}
    due = inputs("ep_due_p1", video_style="video", **{review.TAKELAB_SELECTION: animated})
    monkeypatch.setattr(episode_release, "m2_input", Mock(return_value=due))
    monkeypatch.setattr(episode_release, "work_ahead_candidates",
                        Mock(return_value=iter([due, inputs("ep_next_p1", video_style="video")])))
    ready = {"source_sha256": "source", "assets": {}, "metadata": {review.TAKELAB_METADATA: animated}}
    monkeypatch.setattr(review, "existing_preview",
                        lambda _drive, folder: ("review", ready) if folder == "folder-ep_due_p1" else (None, None))
    episode_release.review_preflight("")
    assert scheduled.read_text().splitlines() == [
        "render=true", "episode_id=ep_next_p1", "takelab_requested=true", "takelab_source=source"]


def test_an_approval_run_never_works_ahead(monkeypatch, scheduled):
    candidates = Mock(return_value=iter([inputs("ep_next_p1", video_style="video")]))
    monkeypatch.setattr(episode_release, "work_ahead_candidates", candidates)
    with pytest.raises(ValueError, match="No eligible buffered episode for this approval code"):
        episode_release.review_preflight("a" * 64)
    candidates.assert_not_called()
