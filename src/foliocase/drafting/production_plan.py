"""Opt-in direction for supplied text. No writing, synthesis or Drive calls."""

from collections import Counter
from hashlib import sha256
import re

from foliocase.audio.custom_sfx import CUE_DURATION_MS, custom_fields
from foliocase.audio.story_sounds import MOMENTS, sync_story_holds
from foliocase.channel.channel_profile import AUTHORED_PRESETS
from foliocase.audio.pronunciation import voice_text
from foliocase.video.visual_pacing import spoken_tokens


PLAN_FILE = "production_plan.json"
EFFECTS = frozenset({"glass_clink", "light_switch", "door_close", "clock_tick", "page_rustle",
                     "footsteps", "phone_vibrate", "paper_flip", "drawer_slide"})


def text_hash(text):
    return sha256(text.encode("utf-8")).hexdigest()


def scene_anchors(scene):
    """Keep IDs stable across sound and artwork edits, including repeated lines."""
    text = scene["narration"]
    counts = Counter()
    lines = []
    for line in re.split(r"\n+|(?<=[।!?…\.])\s+", text):
        if not line.strip():
            continue
        key = text_hash(line.strip())[:16]
        counts[key] += 1
        lines.append(f"s{scene['scene_id']}-{key}-{counts[key]}")
    return {"scene_id": scene["scene_id"], "spoken_sha256": text_hash(text), "line_ids": lines}


def validate_direction(scene, direction):
    if not isinstance(direction, dict) or set(direction) != {"cues", "protect", "silent"}:
        raise ValueError("Each scene needs cues, protect and silent settings")
    cues, protected = direction["cues"], direction["protect"]
    if (not isinstance(cues, list) or len(cues) > 12 or not isinstance(protected, list)
            or len(protected) > 12 or type(direction["silent"]) is not bool):
        raise ValueError("Invalid scene direction or too many sound edits")
    tokens = [word for word, *_ in spoken_tokens(scene["narration"])]
    if any(not isinstance(word, str) or word not in tokens for word in protected):
        raise ValueError("Select protected words from the saved narration")
    for cue in cues:
        if (not isinstance(cue, dict) or set(cue) - {"gain_percent", "allow_trim", "prompt", "source", "room", "moment", "echo"} != {
                "kind", "anchor", "occurrence", "offset_ms", "duration_ms"}
                or type(cue.get("gain_percent", 100)) is not int or not 0 <= cue.get("gain_percent", 100) <= 100
                or type(cue.get("allow_trim", False)) is not bool
                or type(cue["occurrence"]) is not int or not 1 <= cue["occurrence"] <= tokens.count(cue["anchor"])
                or type(cue["offset_ms"]) is not int or not -1000 <= cue["offset_ms"] <= 1000
                or type(cue["duration_ms"]) is not int
                or not CUE_DURATION_MS[0] <= cue["duration_ms"] <= CUE_DURATION_MS[1]):
            raise ValueError(f"Invalid sound or missing spoken anchor in scene {scene['scene_id']}")
        if (type(cue.get("room", False)) is not bool or type(cue.get("echo", False)) is not bool
                or cue.get("moment") not in (None, *MOMENTS) or (cue.get("moment") and not cue.get("room"))):
            raise ValueError(f"A story sound needs room true to use a climax, and room and echo are true or false "
                             f"(scene {scene['scene_id']})")
        try:
            fields = custom_fields(cue, builtin=EFFECTS)
        except ValueError as error:
            raise ValueError(f"{error} (scene {scene['scene_id']})") from None
        if cue.get("prompt") is not None and cue["prompt"] != fields["prompt"]:
            raise ValueError(f"Save the sound description for {cue['kind']} without extra spaces (scene {scene['scene_id']})")


def build_plan(episode, directions, *, revision=1):
    profile = episode["content_profile"]
    scenes = episode["script"]["scenes"]
    if profile.get("preset") not in AUTHORED_PRESETS or type(revision) is not int or revision < 1:
        raise ValueError("Unsupported production plan format or revision")
    if not isinstance(directions, list) or len(directions) != len(scenes):
        raise ValueError("Match each authored scene to its direction")
    for scene, direction in zip(scenes, directions, strict=True):
        voice_text(scene)
        validate_direction(scene, direction)
    return {"schema_version": 1, "revision": revision, "input_kind": "authored",
            "format": profile["preset"], "language": profile["youtube_language"],
            "locks": ["spoken_text"], "anchors": [scene_anchors(scene) for scene in scenes],
            "directions": directions}


def attach_plan(episode, entry):
    submission = entry.get("content_submission") or {}
    if "directions" in submission:
        episode["production_plan"] = build_plan(episode, submission["directions"])
    sync_story_holds(episode)


def verify_plan(episode):
    if "production_plan" not in episode:
        return
    plan = episode["production_plan"]
    if (not isinstance(plan, dict) or type(plan.get("schema_version")) is not int
            or plan.get("schema_version") != 1 or not isinstance(episode.get("content_profile"), dict)):
        raise ValueError("Unsupported production plan. Check the saved version before rendering.")
    expected = build_plan(episode, plan.get("directions"), revision=plan.get("revision"))
    if plan != expected:
        raise ValueError("Production plan no longer matches locked narration or format. Restore the saved draft.")
    # Story-sound holds follow the plan, so every voice worker leaves the same pauses.
    sync_story_holds(episode)
