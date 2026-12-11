"""Keep scene content, continuity, and cinematography separate in image prompts."""

import re

from scene_direction import SHOT_FRAMING, cue_value


CATEGORY_CINEMATOGRAPHY = {
    "entrepreneurship": "35 mm film look, shallow depth of field, warm amber highlights and deep navy shadows",
    "productivity": "crisp editorial framing, soft directional light, muted slate and warm orange highlights",
    "critical thinking": "tight contrast, sharp chiaroscuro, cold cyan highlights and charcoal shadows",
    "personal finance": "precise framing, high contrast, muted emerald and matte black with subtle gold rim light",
    "psychology": "low-key side lighting, deep indigo shadows and subdued crimson accents",
    "philosophical fiction": "soft painterly contrast, restrained twilight gold and deep twilight shadows",
    "fiction": "anamorphic lens feel, directional light, subtle film grain and natural shadow falloff",
}
DEFAULT_CINEMATOGRAPHY = "cinematic directional light, controlled contrast and subtle depth of field"
VISUAL_BASES = {
    "book_event": "Reconstruction of the scene as described in the book. Keep details appropriate to the time and place.",
    "book_case": "Illustrated reconstruction of a documented case discussed in the book.",
    "character_portrait": "Representative portrait on a neutral background, without depicting a specific event.",
    "fictional_scene": "Depict this scene from the original fictional story with its established cast and setting.",
    "illustrative": "Original illustrative example with an appropriate setting for this example.",
    "metaphor": "Conceptual illustration with a single clear visual metaphor.",
}

VISUAL_GROUNDING = """
For each scene and any vertical Short visual in this response, include visual_basis (book_event, book_case, illustrative, or metaphor)
and setting_id (a known setting ID, or null). Choose the visible action, subject, props, era and location from
the spoken beat and the book. Use book_event for supported plot or biography moments and book_case only for
a real case actually discussed by the book. Use illustrative for an original example or when you cannot
verify where or how an event happened. Clearly frame original examples as examples in the narration.
Use metaphor for abstract ideas when a real scene would be misleading. Use null for metaphors and original
examples, and do not place a recurring book character inside either. Never retrofit a generic business,
chessboard, suit or office into a scene because of the category. Only include period details that you can
support. Show the scene's action first, then its immediate surroundings. Vary wide establishing shots,
human interaction and detail shots where they tell the story; use center or balanced framing when it serves
the main subject. Keep related scenes consistent, and leave lighting and color grading to the image builder.
""".strip()

VISUAL_BIBLE_GUIDANCE = """
Return a visual_bible object with era_and_setting (a brief, factual English overview, or an empty string)
and settings (up to six objects with id and description). Each setting deserves a stable lowercase
snake_case ID; give a short period and location description with only the recognizable details needed
for continuity. Add distinct settings when the book changes place or era. Keep the cast in the existing
characters list: lock its face, hair, build and everyday clothing; describe a scene-specific wardrobe
change in that scene. Plan the Bible for both halves of the episode. Its purpose is continuity, so do
not invent landmarks, years, outfits or a setting for an abstract non-fiction concept.
Also return thumbnail_visual_basis and thumbnail_setting_id using the same rules. Tie the thumbnail
to a recognizable story detail or a clearly symbolic object. Preserve the book's editorial analysis
and any existing rules about how much of the story to retell.
""".strip()

CHARACTER_PORTRAIT_GUIDANCE = """
Use character_portrait as an additional visual_basis for a representative shot of one established
cast member when the narration introduces or discusses them and no specific event is being shown.
Give it exactly one character ID and a null setting_id. This applies to scene art, Short art and
thumbnail art. Keep real people out of invented examples and metaphors. A neutral portrait of a
person named by the narration belongs in character_portrait, with their locked appearance.
""".strip()

PREVIOUS_FRAME_GUIDANCE = """
Set reuse_previous_frame to true only if this long-video scene continues the immediately previous
scene's physical action in the same named setting, chapter, and time. Use the same setting_id
for both. This is useful for keeping a room, layout, or important object consistent while changing
the camera angle. Omit it for the first scene, a new location or time, an illustrative example,
a metaphor, or when an earlier composition would distract from the new action.
""".strip()


def continues_previous_frame(previous, current):
    if previous is None or current.get("reuse_previous_frame") is not True:
        return False
    if previous["scene_id"] + 1 != current["scene_id"] or previous["chapter"].strip() != current["chapter"].strip():
        return False
    setting_id = current.get("setting_id")
    basis = current.get("visual_basis")
    return (isinstance(setting_id, str) and bool(setting_id.strip())
            and setting_id == previous.get("setting_id")
            and basis in ("book_event", "book_case", "fictional_scene") and basis == previous.get("visual_basis"))


def compact_text(value, limit):
    if not isinstance(value, str):
        return ""
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    return value[:limit].rsplit(" ", 1)[0] or value[:limit]


def normalize_visual_bible(value):
    if not isinstance(value, dict):
        return {}
    era = compact_text(value.get("era_and_setting"), 200)
    settings = {}
    entries = value.get("settings")
    if isinstance(entries, list):
        for entry in entries[:6]:
            if not isinstance(entry, dict):
                continue
            setting_id = entry.get("id")
            description = compact_text(entry.get("description"), 200)
            if isinstance(setting_id, str) and re.fullmatch(r"[a-z][a-z0-9_]{0,31}", setting_id) and description:
                settings.setdefault(setting_id, description)
    if not (era or settings):
        return {}
    return {
        "era_and_setting": era,
        "settings": [{"id": setting_id, "description": description} for setting_id, description in settings.items()],
    }


def category_cinematography(category):
    key = " ".join((category or "").casefold().split())
    return CATEGORY_CINEMATOGRAPHY.get(key, DEFAULT_CINEMATOGRAPHY)


def scene_image_prompt(visual, bible, characters):
    parts = [visual["visual_prompt"].strip().rstrip(" .") + "."]
    shot_type = cue_value(visual, "shot_type", SHOT_FRAMING)
    if shot_type:
        parts.append(SHOT_FRAMING[shot_type])
    basis = visual.get("visual_basis")
    if isinstance(basis, str) and basis in VISUAL_BASES:
        parts.append(VISUAL_BASES[basis])
    if basis in ("book_event", "book_case", "fictional_scene"):
        setting_id = visual.get("setting_id")
        settings = bible.get("settings", [])
        setting = next((row["description"] for row in settings if row["id"] == setting_id), "")
        if not setting_id and not settings:
            setting = bible.get("era_and_setting", "")
        if setting:
            parts.append("Setting continuity: " + setting.rstrip(" .") + ".")
    if basis not in ("illustrative", "metaphor"):
        character_ids = (char_id for char_id in (visual.get("character_ids") or []) if isinstance(char_id, str))
        descriptions = []
        for char_id in dict.fromkeys(character_ids):
            if char_id in characters:
                descriptions.append(f"{char_id} appearance: {characters[char_id].rstrip(' .')}.")
        if descriptions:
            parts.extend(descriptions)
            parts.append("Preserve the character's face and build; clothing specified for this shot takes priority.")
    return " ".join(parts)
