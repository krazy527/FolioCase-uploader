import copy
import os
from datetime import date, datetime, timezone
from unittest.mock import Mock, patch

from foliocase.channel.categories import CATEGORY_LABELS, category_key, category_label
from foliocase.editorial.editorial_lessons import approve_rule, approved_rules, seed_lessons, update_observations
from foliocase.pipeline.m2_render_upload import get_or_create_playlist
from foliocase.publishing.publishing_schedule import next_long_slot, scheduled_slot_due, short_slot
from foliocase.publishing.youtube_analytics import sync_launch_metrics


def test_music_categories_and_playlist_lookup_reuse_legacy_group():
    assert len(CATEGORY_LABELS) == 7
    assert category_key(" BUSINESS ") == "entrepreneurship"
    assert category_label("Investing") == "Personal Finance"
    assert category_key("Public-Domain Fiction") == "fiction"
    youtube = Mock()
    youtube.playlists().list().execute.side_effect = [
        {"items": [{"id": "old", "snippet": {"title": "FolioCase — Business"}}], "nextPageToken": "next"},
        {"items": [{"id": "exact", "snippet": {"title": "FolioCase — Entrepreneurship"}}]},
    ]
    assert get_or_create_playlist(youtube, "FolioCase — Entrepreneurship") == "exact"
    youtube.playlists().insert.assert_not_called()


def test_publish_slots_use_elapsed_spacing_and_existing_long_for_the_short():
    history = {"uploaded": [
        {"youtube_video_id": "old", "publish_at": "2026-01-31T10:30:00Z"},
        {"short_video_id": "short", "publish_at": "2026-02-27T00:00:00Z"},
    ]}
    brand = {"publishing": {"slot_local_time": "16:00", "slot_timezone": "Asia/Kolkata"}}
    now = datetime(2026, 1, 31, 10, tzinfo=timezone.utc)
    assert next_long_slot(brand, history, now) == datetime(2026, 2, 2, 10, 30, tzinfo=timezone.utc)
    with patch.dict(os.environ, {"GITHUB_EVENT_NAME": "schedule"}):
        assert scheduled_slot_due(brand, history, now)
        assert not scheduled_slot_due(brand, history, datetime(2026, 1, 30, 10, tzinfo=timezone.utc))
    assert short_slot(brand, "2026-02-02T10:30:00Z", now) == datetime(2026, 2, 2, 22, 30, tzinfo=timezone.utc)


def test_changed_lessons_need_a_fresh_named_approval():
    lessons = seed_lessons()
    assert len(approved_rules(lessons, "Business")) == 6
    changed = lessons["rules"][0]
    changed["instruction"] = "Lead with the result when the consequence is the interesting part."
    assert len(approved_rules(lessons, "Business")) == 5
    lessons["rules"][0] = approve_rule(changed, "Editor")
    assert len(approved_rules(lessons, "Entrepreneurship")) == 6


def test_first_week_has_its_own_analytics_window_and_skips_private_uploads():
    request = Mock()
    request.side_effect = [
        Mock(**{"json.return_value": {"columnHeaders": [{"name": "video"}, {"name": "views"}],
                                       "rows": [["long", 180]]}}),
        Mock(**{"json.return_value": {"columnHeaders": [{"name": "elapsedVideoTimeRatio"},
                                                       {"name": "audienceWatchRatio"}], "rows": [[.05, .6]]}}),
    ]
    uploads = [{"youtube_video_id": video, "published_at": "2026-01-01T16:00:00Z",
                "stats": {"privacy_status": privacy}} for video, privacy in (("long", "public"), ("draft", "private"))]
    videos = {}
    sync_launch_metrics(request, uploads, videos, today=date(2026, 1, 12))
    sync_launch_metrics(request, uploads, videos, today=date(2026, 1, 12))
    assert request.call_count == 2
    assert videos["long"]["launch"]["watch_time"]["views"] == 180
    assert request.call_args.kwargs["params"]["startDate"] == "2026-01-02"
    assert request.call_args.kwargs["params"]["endDate"] == "2026-01-08"


def test_observation_rerun_is_idempotent_and_repeated_drop_only_requests_editor_review():
    episodes = [
        {"youtube_video_id": f"long-{index}", "episode_id": f"ep-{index}", "category": "Business",
         "published_at": "2026-01-01T16:00:00Z", "stats": {"privacy_status": "public"}}
        for index in range(15)
    ]
    window = {"start_date": "2026-01-02", "end_date": "2026-01-08"}
    launch = {"watch_time": {**window, "views": 180, "averageViewDuration": 160, "averageViewPercentage": 31},
              "retention": {**window, "points": [
                  {"elapsedVideoTimeRatio": .04, "audienceWatchRatio": .82},
                  {"elapsedVideoTimeRatio": .05, "audienceWatchRatio": .58},
              ]}}
    history = {"uploaded": episodes, "youtube_analytics": {
        "videos": {f"long-{index}": {"launch": copy.deepcopy(launch)} for index in range(2)},
    }}
    timeline = lambda _: {"duration_seconds": 500, "brand": [{"type": "opening_sting", "start_seconds": 25}]}
    before = seed_lessons()
    report = update_observations(history, {}, timeline, today=date(2026, 1, 12))
    rerun = update_observations(history, report, timeline, today=date(2026, 1, 12))
    assert report == rerun
    assert len(report["observations"]) == 15
    assert report["promotion_review"]["status"] == "editor_review"
    assert report["promotion_review"]["candidates"][0]["episode_ids"] == ["ep-0", "ep-1"]
    assert "thumbnail_reach" in report["observations"]["long-0:2026-01-02"]["pending"]
    assert seed_lessons() == before
    episodes[0]["content_profile"] = {"preset": "poetry", "youtube_language": "hi"}
    scoped = update_observations(history, report, timeline, today=date(2026, 1, 12))
    assert scoped["promotion_review"]["candidates"] == []
    episodes[1]["content_profile"] = {"preset": "poetry", "youtube_language": "en"}
    assert not update_observations(history, scoped, timeline, today=date(2026, 1, 12))["promotion_review"]["candidates"]


def test_web_lesson_digest_scope_and_revocation():
    rule = {"id": "poem-1", "stage": "opening", "instruction": "पहली पंक्ति से शुरू करें।",
            "rationale": "Clear opening", "episode_ids": ["ep_rain_p1"], "categories": [],
            "format": "poetry", "language": "hi"}
    signed = approve_rule(rule, "Editor")
    assert signed["approval"]["sha256"] == "27e75105e8b6df5aed5e6fb6c56733d0695af53c0d6dffd68e3f360bcd0e0c6d"
    lessons = {"rules": [signed]}
    assert approved_rules(lessons, "Poetry", preset="poetry")[0]["id"] == "poem-1"
    assert not approved_rules(lessons, "Poetry", preset="poetry", language="en")
    assert not approved_rules(lessons, "Poetry")
    signed["format"] = "original_story"
    assert not approved_rules(lessons, "Poetry", preset="original_story")
    signed.update(format="poetry", approval=None)
    assert not approved_rules(lessons, "Poetry", preset="poetry")
