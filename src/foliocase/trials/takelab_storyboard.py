"""Compile the same timed story brief for pictures, motion, and review."""

import re

from foliocase.drafting.story_bible import phrase_hits


VERSION = 1
GENERIC_ACTION = "Animate the visible subject responding to this beat with a clear movement and settle."
FRAMING = {
    "wide": "wide shot",
    "interaction": "medium interaction shot",
    "medium": "medium shot",
    "close up": "close-up",
    "detail": "detail insert",
}
CAMERA_WORDS = re.compile(
    r"\b(wide|medium|close[- ]up|detail)\s+(?:cinematic\s+)?(?:shot|view|insert)\b|\bdetail\.\s*",
    re.IGNORECASE,
)


def framing_name(value):
    return FRAMING.get(str(value or "").casefold().replace("_", " ").replace("-", " "), "")


def story_context(scene, script):
    bible = script.get("story_bible") or {}
    world = bible.get("world") or {}
    location = next((row for row in world.get("locations", []) if row["id"] == scene.get("location_id")), {})
    return {**scene, "storyboard_location": location.get("name", ""),
            "storyboard_people": {row["id"]: row["name"] for row in bible.get("characters", [])},
            "storyboard_props": {row["id"]: row["name"] for row in bible.get("props", [])}}


def authored_shot(scene, intent, spoken):
    planned = scene.get("shot_plan") or []
    identifier = intent.get("shot_id")
    anchor = intent.get("anchor")
    ranked = []
    for row in planned:
        phrase = row.get("anchor")
        if identifier and row.get("shot_id") == identifier:
            rank = (3, 0)
        elif anchor and phrase == anchor:
            rank = (2, 0)
        elif phrase and len(phrase_hits(spoken, phrase)) == 1:
            rank = (1, len(phrase.split()))
        else:
            continue
        if intent.get("beat_id") and row.get("beat_id") not in {None, intent["beat_id"]}:
            continue
        ranked.append((rank, row))
    if not ranked:
        return {}, []
    best_rank = max(rank for rank, _ in ranked)
    best = [row for rank, row in ranked if rank == best_rank]
    if len(best) != 1:
        return {}, ["Multiple authored shots match this timed beat. Select the shot before rendering."]
    return best[0], []


def make_brief(*, beat, visual, framing, camera="", angle="", people=(), props=(), location="", action="",
               opening="", ending="", issues=(), require_ending=False):
    resolved_framing = framing_name(framing)
    if not resolved_framing:
        inferred = CAMERA_WORDS.search(visual)
        resolved_framing = framing_name(inferred.group(1) or "detail") if inferred else "medium shot"
    visual = visual.removeprefix("Original 2D cel-shaded film illustration.").removesuffix("Keep the image free of lettering.")
    staging = " ".join(CAMERA_WORDS.sub("", visual).split()).strip(" .,")
    if re.match(r"^(static|locked)(\s|$)", camera, re.IGNORECASE):
        camera = "locked camera"
    problems = list(issues)
    if not beat.strip():
        problems.append("No exact narration beat is available for this shot.")
    if require_ending and not ending:
        problems.append("The required ending state needs a visual description.")
    return {"version": VERSION, "beat": beat, "framing": resolved_framing, "camera_angle": angle or "eye level",
            "camera_movement": camera or "locked camera", "characters": list(people), "props": list(props),
            "location": location, "opening": opening or staging,
            "action": action if action and action != GENERIC_ACTION else f"Show the visible event in this beat: {beat}",
            "ending": ending or "Settle on the visible result of the action, preserving the framing and identities.",
            "requires_end_frame": require_ending, "issues": problems}


def compile_shot(scene, intent, spoken, cut, framing=""):
    intent = intent or {}
    shot, issues = authored_shot(scene, intent, spoken)
    visual_id = intent.get("visual_id") or shot.get("visual_id")
    visual = next((row for row in scene.get("visual_pool", []) if row.get("visual_id") == visual_id), {})
    staging = (shot.get("visual_prompt") or intent.get("visual_prompt") or visual.get("visual_prompt")
               or scene.get("visual_prompt") or spoken)
    beat = (shot.get("anchor") or intent.get("anchor") or spoken)[:1200]
    # Timed narration gives context to short authored anchors without replacing the anchor itself.
    context = spoken[:1200] if beat and len(phrase_hits(spoken, beat)) == 1 and spoken.strip() != beat else ""
    people = next((row["character_ids"] for row in (shot, intent, visual, scene) if "character_ids" in row), []) or []
    props = shot.get("prop_ids", [])
    brief = make_brief(beat=beat, visual=staging, framing=shot.get("framing") or framing or intent.get("shot_type"),
                       camera=shot.get("camera", ""), angle=shot.get("camera_angle", ""), action=shot.get("action", ""),
                       people=[scene.get("storyboard_people", {}).get(name, name) for name in people],
                       props=[scene.get("storyboard_props", {}).get(name, name) for name in props],
                       location=scene.get("storyboard_location", ""), opening=shot.get("opening_state", ""),
                       ending=shot.get("ending_state", ""), issues=issues, require_ending=shot.get("requires_end_frame", False))
    if context:
        brief["context"] = context
    return {"animation_cut": cut, "action": brief["action"], "narration_anchor": beat, "visual_prompt": staging,
            "character_ids": people, "storyboard": brief}


def opening_prompt(brief, cut):
    parts = ["Original 2D cel-shaded film illustration.", f"Framing: {brief['framing']}, {brief['camera_angle']}.",
             f"Opening image: {brief['opening']}.", f"Exact narration beat: {brief['beat']}.",
             "Show the people and objects needed to establish this beat. Depict the opening state before movement."]
    for field in ("location", "characters", "props", "context"):
        if value := brief.get(field):
            parts.append(f"{field.capitalize()}: {', '.join(value) if isinstance(value, list) else value}.")
    if cut == "short":
        parts.append("Keep the essential subject and props in the center third for the portrait cut.")
    return " ".join([*parts, "Keep the image free of accidental lettering."])


def motion_prompt(brief, cut, action=None):
    parts = [f"One continuous cel-shaded shot. Framing: {brief['framing']}, {brief['camera_angle']}.",
             f"Camera movement: {brief['camera_movement']}.", f"Opening: {brief['opening']}.",
             f"Visible action: {action or brief['action']}.", f"Ending: {brief['ending']}.",
             f"Narration context: {brief['beat']}.",
             "Start the action early. Preserve the approved identities, props, and scene geometry."]
    if props := brief["props"]:
        parts.append(f"Required visible props: {', '.join(props)}.")
    if cut == "short":
        parts.append("Keep the essential action and subject in the center third throughout.")
    return " ".join(parts)
