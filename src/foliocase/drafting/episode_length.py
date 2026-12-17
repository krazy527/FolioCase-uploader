"""Shared planning limits for new episodes and production runtime checks."""

import math


MIN_RUNTIME_SECONDS = 8 * 60
MAX_RUNTIME_SECONDS = 15 * 60
LEGACY_WORD_RANGE = (1800, 2200)
FLEXIBLE_WORD_RANGE = (1200, 2250)
LENGTH_PLAN_VERSION = 1

# A chapter can contain multiple narration scenes. Cap new artwork at the existing 24 scenes.
LENGTH_PROFILES = {
    "Compact": ((8, 10), (12, 16), (4, 5)),
    "Standard": ((10, 13), (16, 20), (5, 7)),
    "Deep Dive": ((13, 15), (20, 24), (6, 8)),
}


def episode_length_plan(target_minutes, scene_count, reason, *, story_first=False):
    if story_first:
        if type(target_minutes) not in (int, float) or not math.isfinite(target_minutes) or target_minutes <= 0:
            raise ValueError("Estimate a positive runtime in minutes")
        if not 2 <= scene_count <= 24:
            raise ValueError("Plan 2-24 distinct scenes")
    elif (type(target_minutes) not in (int, float) or not 8 <= target_minutes <= 15
          or target_minutes * 2 % 1):
        raise ValueError("Choose target_minutes from 8 to 15 in half-minute increments")
    profile = "Compact" if target_minutes <= 10 else "Standard" if target_minutes < 13 else "Deep Dive"
    _, (min_scenes, max_scenes), _ = LENGTH_PROFILES[profile]
    if not story_first and not min_scenes <= scene_count <= max_scenes:
        raise ValueError(f"{profile} needs {min_scenes}-{max_scenes} scene beats")
    if not isinstance(reason, str) or not reason.strip():
        raise ValueError("Explain why this episode needs this length")
    min_words, max_words = FLEXIBLE_WORD_RANGE
    # Use a planning estimate. Actual synthesis, pauses and brand clips determine runtime.
    midpoint = min(max_words - 90, max(min_words + 90, round(min(target_minutes, 15) * 147)))
    return {"version": LENGTH_PLAN_VERSION, "profile": profile, "target_minutes": target_minutes,
            "scene_count": scene_count, "reason": " ".join(reason.split()),
            "word_range": [midpoint - 90, midpoint + 90]}


def length_plan(script):
    plan = script.get("episode_length")
    return plan if isinstance(plan, dict) and plan.get("version") == LENGTH_PLAN_VERSION else None


def pass_boundary(scenes):
    midpoint = len(scenes) // 2
    boundaries = [index for index in range(max(1, midpoint - 2), min(len(scenes), midpoint + 3))
                  if scenes[index - 1]["chapter"].strip() != scenes[index]["chapter"].strip()]
    return min(boundaries, key=lambda index: (abs(index - midpoint), index), default=midpoint)


class DurationNeedsReview(ValueError):
    def __init__(self, reason, **measurements):
        super().__init__(reason)
        self.details = {"status": "needs_review", "reason": reason, **measurements}


def flexible_pace(durations, brand_seconds, scene_pad, frame_rate):
    speech = sum(durations)
    # Match the per-scene frame rounding in render_long_video().
    def runtime(pace):
        return brand_seconds + sum(math.ceil((duration / pace + scene_pad) * frame_rate) / frame_rate
                                   for duration in durations)

    natural = runtime(1.0)
    if MIN_RUNTIME_SECONDS <= natural <= MAX_RUNTIME_SECONDS:
        return 1.0, natural

    # Allow a small global correction near the delivery limit and leave room for muxing drift.
    target = MIN_RUNTIME_SECONDS + 2 if natural < MIN_RUNTIME_SECONDS else MAX_RUNTIME_SECONDS - 2
    overhead = natural - speech
    preferred = speech / (target - overhead) if target > overhead else math.inf
    pace = min(1.08, max(.94, preferred))
    estimated = runtime(pace)
    if MIN_RUNTIME_SECONDS <= estimated <= MAX_RUNTIME_SECONDS:
        return pace, natural
    direction = "too short" if natural < MIN_RUNTIME_SECONDS else "too long"
    raise DurationNeedsReview(
        f"Narration is {direction} for 8-15 minutes within the allowed tempo adjustment.",
        stage="narration", natural_seconds=round(natural, 2),
        estimated_seconds=round(estimated, 2), pace=round(pace, 4),
    )
