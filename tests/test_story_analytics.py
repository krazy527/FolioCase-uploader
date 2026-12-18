"""M3 for original fiction: Long and Short cohorts, genre scope, scene-mapped retention and genre lessons."""

from copy import deepcopy
from datetime import date
from unittest.mock import Mock

import pytest

from foliocase.editorial.editorial_lessons import (
    approve_rule, approved_rules, retention_at, rule_digest, update_observations,
)
from foliocase.pipeline.m3_autonomous_loop import sync_youtube_statistics
from foliocase.publishing.youtube_analytics import sync_launch_metrics, sync_subscriber_gains

WINDOW = {"start_date": "2026-01-02", "end_date": "2026-01-08"}
LAUNCH = {"watch_time": {**WINDOW, "views": 180, "averageViewDuration": 160, "averageViewPercentage": 31},
          "retention": {**WINDOW, "points": [{"elapsedVideoTimeRatio": .04, "audienceWatchRatio": .82},
                                             {"elapsedVideoTimeRatio": .05, "audienceWatchRatio": .58},
                                             {"elapsedVideoTimeRatio": .1, "audienceWatchRatio": .5}]},
          "subscribers": {**WINDOW, "subscribersGained": 4, "subscribersLost": 1}}
FICTION = {"preset": "original_story", "youtube_language": "hi", "genre": "mystery_thriller_suspense",
           "subgenre": "domestic_suspense"}


def uploads(count=15, profile=None):
    return [{"youtube_video_id": f"long-{index}", "short_video_id": f"short-{index}", "episode_id": f"ep-{index}",
             "category": "Fiction", "published_at": "2026-01-01T16:00:00Z", "short_published_at": "2026-01-01T20:00:00Z",
             "stats": {"privacy_status": "public"}, "short_stats": {"privacy_status": "public"},
             **({"content_profile": profile} if profile else {})} for index in range(count)]


def timeline(entry):
    if entry.get("cut") == "short":
        return {"duration_seconds": 40, "shots": [{"scene_id": 4, "start_seconds": 0, "end_seconds": 40}]}
    return {"duration_seconds": 500, "brand": [{"type": "opening_sting", "start_seconds": 25}],
            "shots": [{"scene_id": 1, "beat_id": "s1_b2", "start_seconds": 20, "end_seconds": 30}]}


def test_longs_and_shorts_form_separate_genre_cohorts_and_map_drops_to_scenes():
    episodes = uploads(profile=FICTION)
    videos = {f"{cut}-{index}": {"launch": deepcopy(LAUNCH)} for index in range(2) for cut in ("long", "short")}
    history = {"uploaded": episodes, "youtube_analytics": {"videos": videos}}
    report = update_observations(history, {}, timeline, today=date(2026, 1, 12))
    long, short = report["observations"]["long-0:2026-01-02"], report["observations"]["short:short-0:2026-01-02"]
    assert "cut" not in long and short["cut"] == "short"
    assert long["genre"] == short["genre"] == "mystery_thriller_suspense" and long["subgenre"] == "domestic_suspense"
    assert long["landmarks"][0]["scene_id"] == 1 and long["landmarks"][0]["beat_id"] == "s1_b2"
    assert long["first_30s_retention"] == retention_at(LAUNCH["retention"]["points"], 30, 500)
    assert short["first_30s_retention"] == retention_at(LAUNCH["retention"]["points"], 30, 40)
    assert long["subscribers"] == {"subscribersGained": 4, "subscribersLost": 1}
    candidates = report["promotion_review"]["candidates"]
    assert {row["cut"] for row in candidates} == {"long", "short"}
    assert all(row["genre"] == "mystery_thriller_suspense" for row in candidates)
    assert all(set(row["episode_ids"]) == {"ep-0", "ep-1"} for row in candidates)
    assert update_observations(history, report, timeline, today=date(2026, 1, 12)) == report


def test_public_shorts_do_not_count_toward_the_long_review_threshold():
    episodes = uploads(count=14, profile=FICTION) + [
        {**row, "youtube_video_id": None, "stats": {}} for row in uploads(count=20, profile=FICTION)[14:]]
    report = update_observations({"uploaded": episodes}, {}, timeline, today=date(2026, 1, 12))
    assert report["promotion_review"] == {"status": "waiting_for_public_longs", "public_longs": 14, "next_review_at": 15}


def test_retention_interpolates_only_inside_the_measured_curve():
    points = [{"elapsedVideoTimeRatio": .0, "audienceWatchRatio": 1}, {"elapsedVideoTimeRatio": .1, "audienceWatchRatio": .6}]
    assert retention_at(points, 15, 300) == .8
    assert retention_at(points, 60, 300) is None
    assert retention_at(points, 30, 20) is None and retention_at([], 30, 300) is None


def test_genre_lessons_apply_only_within_their_genre_and_old_fingerprints_hold():
    rule = {"id": "fair-clue", "stage": "outline", "instruction": "Plant the second clue before the midpoint.",
            "rationale": "Viewers left at an unearned reveal", "episode_ids": ["ep_a_p1"], "categories": [],
            "format": "original_story", "language": "hi"}
    general = approve_rule(rule, "Editor")
    scoped = approve_rule({**rule, "id": "fair-clue-mystery", "genre": "mystery_thriller_suspense"}, "Editor")
    assert general["approval"]["sha256"] == rule_digest(rule) and scoped["approval"]["sha256"] != rule_digest(rule)
    lessons = {"rules": [general, scoped]}
    def ids(genre):
        return [row["id"] for row in approved_rules(lessons, "Fiction", preset="original_story", genre=genre)]
    assert ids("mystery_thriller_suspense") == ["fair-clue", "fair-clue-mystery"]
    assert ids("") == ["fair-clue"]
    scoped["genre"] = "horror_supernatural"
    assert ids("horror_supernatural") == ["fair-clue"]
    with pytest.raises(ValueError):
        approve_rule({**rule, "genre": "unknown"}, "Editor")


def test_short_launch_windows_and_subscriber_gains_sync_separately():
    request = Mock()
    rows = {"views": {"columnHeaders": [{"name": "video"}, {"name": "views"}], "rows": [["x", 90]]},
            "audienceWatchRatio,relativeRetentionPerformance": {
                "columnHeaders": [{"name": "elapsedVideoTimeRatio"}, {"name": "audienceWatchRatio"}], "rows": [[.5, .7]]},
            "subscribersGained,subscribersLost": {
                "columnHeaders": [{"name": "video"}, {"name": "subscribersGained"}, {"name": "subscribersLost"}],
                "rows": [["x", 3, 0]]}}
    request.side_effect = lambda *_, params, **__: Mock(**{"json.return_value": rows.get(params["metrics"], rows["views"])})
    entry = uploads(count=1)[0]
    videos = {}
    sync_launch_metrics(request, [entry], videos, today=date(2026, 1, 12))
    assert set(videos) == {"long-0", "short-0"}
    assert videos["short-0"]["launch"]["watch_time"]["start_date"] == "2026-01-02"
    calls = request.call_count
    sync_launch_metrics(request, [entry], videos, today=date(2026, 1, 12))
    assert request.call_count == calls
    sync_subscriber_gains(request, [entry], videos, today=date(2026, 1, 12))
    assert videos["short-0"]["launch"]["subscribers"]["subscribersGained"] == 3


def test_statistics_sync_records_short_privacy_and_publish_dates():
    youtube = Mock()
    youtube.videos().list().execute.return_value = {"items": [
        {"id": "long", "statistics": {"viewCount": "5"}, "status": {"privacyStatus": "public"},
         "snippet": {"publishedAt": "2026-01-01T16:00:00Z"}},
        {"id": "short", "statistics": {"viewCount": "9"}, "status": {"privacyStatus": "public"},
         "snippet": {"publishedAt": "2026-01-01T20:00:00Z"}}]}
    history = {"uploaded": [{"youtube_video_id": "long", "short_video_id": "short"}]}
    sync_youtube_statistics(youtube, history)
    entry = history["uploaded"][0]
    assert entry["stats"]["views"] == 5 and entry["short_stats"]["views"] == 9
    assert entry["short_published_at"] == "2026-01-01T20:00:00Z"


def test_genre_lesson_digest_matches_the_portal():
    rule = {"id": "fair-clue", "stage": "outline", "instruction": "दूसरा सुराग बीच से पहले रखें।",
            "rationale": "Unearned reveal", "episode_ids": ["ep_a_p1"], "categories": [], "format": "original_story",
            "language": "hi", "genre": "mystery_thriller_suspense"}
    # The same value is asserted in web/tests/regressions.test.cjs.
    assert approve_rule(rule, "Editor")["approval"]["sha256"] == \
        "dea11f965874262c78d42693dbb64b4119835697e2be1367d7a3d9f9dbddcf1b"


def test_launch_sync_fetches_every_long_before_any_short():
    order = []

    def request(*_, params, **__):
        order.append(params["filters"])
        return Mock(**{"json.return_value": {"columnHeaders": [{"name": "video"}, {"name": "views"}], "rows": []}})

    sync_launch_metrics(request, uploads(count=2), {}, today=date(2026, 1, 12))
    videos = [item.split("==")[1] for item in order]
    assert videos.index("short-0") > max(videos.index("long-0"), videos.index("long-1"))
