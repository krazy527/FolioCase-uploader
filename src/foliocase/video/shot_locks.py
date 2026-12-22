"""Locked shots: keep a scene's cuts, framing and artwork exactly as previewed.

Every Long render saves its per-scene shot plan in ``shot_plan.json``. Locking a scene copies that plan into
``episode["shot_locks"][scene_id]``. Later renders reuse the locked plan as long as the scene's narration still lasts
the same number of frames; artwork refreshes skip locked scenes. When the timing changed, the scene is re-planned and
the report says why, so a lock never silently produces a broken cut.
"""

from dataclasses import asdict
import json

from foliocase.video.visual_pacing import VisualShot

SHOT_PLAN_FILE = "shot_plan.json"
SHOT_PLAN_VERSION = 1


def serialise(plan):
    return [json.loads(json.dumps(asdict(shot), default=str)) for shot in plan]


def locked_plan(episode, scene_id, frames):
    """(shots, status) for a locked scene; shots is None when the scene is unlocked or the lock cannot hold."""
    lock = (episode.get("shot_locks") or {}).get(str(scene_id))
    if not lock:
        return None, None
    if lock.get("version") != SHOT_PLAN_VERSION or lock.get("frames") != frames:
        return None, "narration timing changed since the lock; the scene was re-planned"
    try:
        shots = [VisualShot(**row) for row in lock["shots"]]
    except (KeyError, TypeError) as error:
        return None, f"saved lock is unreadable ({type(error).__name__}); the scene was re-planned"
    if not shots or shots[0].start_frame != 0 or shots[-1].end_frame != frames or any(
            left.end_frame != right.start_frame for left, right in zip(shots, shots[1:])):
        return None, "saved lock does not cover the scene; the scene was re-planned"
    return shots, "locked"


def plan_record(scene_id, frames, plan):
    return {"version": SHOT_PLAN_VERSION, "scene_id": scene_id, "frames": frames, "shots": serialise(plan)}


def locked_scene_ids(episode):
    return sorted(int(key) for key in (episode.get("shot_locks") or {}) if str(key).isdigit())


def auto_lock(episode, shot_plan):
    """Lock every scene that is not locked yet, from a fresh render's shot plan (after the first preview)."""
    locks = dict(episode.get("shot_locks") or {})
    for key, record in (shot_plan or {}).items():
        locks.setdefault(str(key), {**record, "source": "first_preview"})
    return locks
