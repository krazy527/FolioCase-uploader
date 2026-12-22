from unittest.mock import patch

import pytest

from foliocase.artwork import artwork_assets
from foliocase.publishing import production_review
from foliocase.video import shot_locks
from foliocase.video.visual_pacing import VisualShot

PLAN = [VisualShot(1, 0, 90, "wide", None, "", None, "scene_start"),
        VisualShot(2, 90, 200, "close_up", 1, "चिट्ठी", {"visual_id": "s1_meera", "shot_type": "close_up"}, "provider",
                   {"type": "quote", "rows": [{"evidence": "x"}]})]


def test_a_locked_plan_round_trips_exactly_while_timing_holds():
    record = shot_locks.plan_record(1, 200, PLAN)
    episode = {"shot_locks": {"1": record}}
    shots, status = shot_locks.locked_plan(episode, 1, 200)
    assert status == "locked" and shots == PLAN
    assert shot_locks.locked_plan(episode, 2, 200) == (None, None)
    shots, status = shot_locks.locked_plan(episode, 1, 230)
    assert shots is None and "timing changed" in status


def test_broken_locks_never_produce_gaps():
    record = shot_locks.plan_record(1, 200, PLAN)
    record["shots"][1]["start_frame"] = 95
    shots, status = shot_locks.locked_plan({"shot_locks": {"1": record}}, 1, 200)
    assert shots is None and "does not cover" in status
    record["shots"] = [{"number": 1}]
    assert "unreadable" in shot_locks.locked_plan({"shot_locks": {"1": record}}, 1, 200)[1]


def test_auto_lock_adds_unlocked_scenes_only():
    episode = {"shot_locks": {"1": {"source": "editor"}}}
    plan = {"1": {"version": 1}, "2": {"version": 1}}
    locks = shot_locks.auto_lock(episode, plan)
    assert locks["1"] == {"source": "editor"} and locks["2"]["source"] == "first_preview"
    assert shot_locks.locked_scene_ids({"shot_locks": locks}) == [1, 2]


def test_refresh_keeps_locked_art_and_refuses_a_locked_target():
    package = {"episode_id": "ep_x_p1", "status": "buffered", "script": {"scenes": []}, "shot_locks": {"2": {}}}
    with patch.object(artwork_assets, "list_episode_folders", return_value=[{"name": "ep_x_p1", "id": "f"}]), \
            patch.object(artwork_assets, "read_json", return_value=package), \
            patch.object(artwork_assets, "upsert_json"), \
            patch.object(artwork_assets, "upload_visuals") as art:
        artwork_assets.refresh_buffered_visuals(None, "buffer", "ep_x_p1", {})
        assert art.call_args.kwargs["skip_scene_ids"] == (2,)
        with pytest.raises(ValueError, match="locked shots"):
            artwork_assets.refresh_buffered_visuals(None, "buffer", "ep_x_p1", {}, scene_id=2)


def test_locking_alone_does_not_invalidate_the_reviewed_preview():
    episode = {"script": {"scenes": []}, "content_profile": {}}
    with patch.object(production_review, "find_folder", return_value=None), \
            patch.object(production_review, "list_file_metadata", return_value={}):
        before = production_review.preview_source(None, "f", "s", episode, {})
        after = production_review.preview_source(None, "f", "s", {**episode, "shot_locks": {"1": {}}}, {})
    assert before == after
