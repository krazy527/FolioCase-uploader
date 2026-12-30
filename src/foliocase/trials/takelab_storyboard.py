"""Compile the same timed story brief for pictures, motion, and review."""

import re

from foliocase.drafting.story_bible import phrase_hits


VERSION = 2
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
INSERT_SUBJECT = re.compile(
    r"^\s*(?:extreme\s+)?(?:macro|close[- ]up|detail|insert)(?:\s+(?:shot|view|insert|detail))?\s+(?:of|on)\s+"
    r"(?:(?:[\w-]+[’']s|a|the|his|her|their|both|two|gloved)\s+){0,3}(?:fingers|fingertips|hands?)\b",
    re.IGNORECASE,
)
VISIBLE_FACE = re.compile(
    r"\b(?:faces?|eyes?|mouths?|lips?|portraits?|profiles?|head(?:s|shot)?|smil\w+|frown\w+|"
    r"look\w+|watch\w+|background\s+(?:people|characters?|crowd)|reflect\w*)\b", re.IGNORECASE,
)
FACELESS_FRAME = re.compile(
    r"\b(?:no (?:visible )?(?:faces?|people|characters?|(?:human )?figures?)|"
    r"(?:hands|props|objects|screen|waveform)[- ]only|only (?:the )?(?:hands|fingers|object|prop|screen|waveform)"
    r"(?:\s+(?:is|are)\s+visible)?)\b",
    re.IGNORECASE,
)
SCREEN_INSERT = re.compile(
    r"^\s*(?:(?:macro|close[- ]up|detail)\s+(?:shot\s+)?(?:of\s+)?)?"
    r"(?:an?\s+|the\s+)?(?:(?:glowing|blue|green|cyan|audio)\s+)*waveform\b.*"
    r"\b(?:fills? (?:the )?(?:frame|screen)|"
    r"(?:against|on) (?:a |the )?(?:plain )?black background)\b", re.IGNORECASE,
)


def detail_without_faces(visual, opening, action, ending):
    """Use explicit visibility cues. A detail framing alone can still show a face."""
    staging = " ".join((visual, opening))
    planned = " ".join((staging, action, ending))
    if VISIBLE_FACE.search(FACELESS_FRAME.sub("", planned)):
        return False
    return bool(FACELESS_FRAME.search(staging) or any(
        INSERT_SUBJECT.match(text) or SCREEN_INSERT.match(text) for text in (visual, opening)
    ))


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
               opening="", ending="", issues=(), require_ending=False, version=VERSION):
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
    return {"version": version, "beat": beat, "framing": resolved_framing, "camera_angle": angle or "eye level",
            "camera_movement": camera or "locked camera", "characters": list(people), "props": list(props),
            "location": location, "opening": opening or staging,
            "action": action if action and action != GENERIC_ACTION else f"Show the visible event in this beat: {beat}",
            "ending": ending or "Settle on the visible result of the action, preserving the framing and identities.",
            "requires_end_frame": require_ending, "issues": problems}


def compile_shot(scene, intent, spoken, cut, framing="", *, version=VERSION):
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
    shot_framing = shot.get("framing") or framing or intent.get("shot_type")
    faceless = version >= 2 and detail_without_faces(staging, shot.get("opening_state", ""), shot.get("action", ""),
                                                     shot.get("ending_state", ""))
    if faceless:
        people = []
        shot_framing = "detail"
    brief = make_brief(beat=beat, visual=staging, framing=shot_framing,
                       camera=shot.get("camera", ""), angle=shot.get("camera_angle", ""), action=shot.get("action", ""),
                       people=[scene.get("storyboard_people", {}).get(name, name) for name in people],
                       props=[scene.get("storyboard_props", {}).get(name, name) for name in props],
                       location=scene.get("storyboard_location", ""), opening=shot.get("opening_state", ""),
                       ending=shot.get("ending_state", ""), issues=issues, require_ending=shot.get("requires_end_frame", False),
                       version=version)
    if faceless:
        brief["faces_out_of_frame"] = True
        if not shot.get("ending_state") and not brief["requires_end_frame"]:
            brief["ending"] = "Keep the relevant object in the same framing through the end"
    if context:
        brief["context"] = context
    return {"animation_cut": cut, "action": brief["action"], "narration_anchor": beat, "visual_prompt": staging,
            "character_ids": people, "storyboard": brief}


def opening_prompt(brief, cut):
    parts = ["Original 2D cel-shaded film illustration.", f"Framing: {brief['framing']}, {brief['camera_angle']}.",
             f"Opening image: {brief['opening']}."]
    fields = ("location", "characters", "props")
    if brief["version"] == 1:
        parts.extend([f"Exact narration beat: {brief['beat']}.",
                      "Show the people and objects needed to establish this beat. Depict the opening state before movement."])
        fields += ("context",)
    elif brief.get("faces_out_of_frame"):
        parts.append("Keep faces out of frame. Show only the framed subject and props.")
    else:
        parts.append("Depict the opening state before movement, with the visible subjects and their positions clear.")
    for field in fields:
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
    if brief["version"] >= 2:
        visible_action = (action or brief["action"]).rstrip(" .")
        continuity = ("Keep faces out of frame and the props recognizable." if brief.get("faces_out_of_frame")
                      else "Keep the visible faces, props and setting geometry consistent with the opening image.")
        parts = [f"{visible_action}.", f"One continuous {brief['framing']}. Camera: {brief['camera_movement']}.",
                 f"Opening: {brief['opening'].rstrip(' .')}.", f"Ending: {brief['ending'].rstrip(' .')}.",
                 f"{continuity} Start the action early and sustain the planned movement through the beat."]
    if props := brief["props"]:
        parts.append(f"Required visible props: {', '.join(props)}.")
    if cut == "short":
        parts.append("Keep the essential action and subject in the center third throughout.")
    return " ".join(parts)
