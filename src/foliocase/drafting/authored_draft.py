"""Package creator-supplied narration without asking a writing model to rewrite it."""

from foliocase.channel.channel_profile import AUTHORED_PRESETS, branded_copy, episode_content
from foliocase.channel.content_formats import FORMATS


def authored_draft(entry, brand):
    submission = entry.get("content_submission")
    if not isinstance(submission, dict):
        raise ValueError("Add an authored submission to the queue entry")
    preset = submission.get("preset")
    if not isinstance(preset, str) or preset not in AUTHORED_PRESETS:
        raise ValueError("Choose a supported authored format")
    profile = episode_content(brand, preset)
    rights = submission.get("rights_reference")
    if not isinstance(rights, str) or not rights.strip() or len(rights.strip()) > 1000:
        raise ValueError("An authored script needs a rights reference")
    source = submission.get("scenes")
    if not isinstance(source, list) or not 2 <= len(source) <= 24:
        raise ValueError("An authored script needs 2 to 24 scenes")
    scenes, settings = [], {}
    for number, row in enumerate(source, start=1):
        if not isinstance(row, dict):
            raise ValueError(f"Scene {number} must be an object")
        for key, maximum in (("chapter", 50), ("narration", 4000), ("visual_prompt", 600)):
            text = row.get(key)
            if not isinstance(text, str) or not text.strip() or len(text) > maximum:
                raise ValueError(f"Enter {key} for authored scene {number}")
        if not any(char.isalnum() for char in row["narration"]):
            raise ValueError(f"Scene {number} has no spoken words")
        scenes.append({"scene_id": number, **{key: row[key].strip() for key in (
            "chapter", "narration", "visual_prompt",
        )}, "character_ids": [], "visual_basis": "illustrative"})
        note = row.get("continuity", "")
        if not isinstance(note, str) or len(note) > 200:
            raise ValueError("Keep the continuity note within 200 characters")
        if note.strip():
            key = " ".join(note.split())
            setting = settings.setdefault(key, f"place_{len(settings) + 1}")
            if len(settings) > 6:
                raise ValueError("Use at most six recurring settings")
            current = scenes[-1]
            current.update(setting_id=setting, creator_setting=True)
            if FORMATS[preset].opening == "fiction":
                current["visual_basis"] = "fictional_scene"
                if number > 1 and scenes[-2].get("setting_id") == setting and row.get("continue_frame") is True:
                    current["reuse_previous_frame"] = True
    visuals = [{key: scene[key] for key in ("visual_prompt", "character_ids", "visual_basis", "setting_id", "creator_setting")
                if key in scene} for scene in (scenes[index % len(scenes)] for index in range(3))]
    script = {
        "scenes": scenes, "characters": [], "story_first": True, "opening_mode": FORMATS[preset].opening,
        "thumbnail_prompt": scenes[0]["visual_prompt"], "thumbnail_visual_basis": scenes[0]["visual_basis"],
        "short_visuals": visuals, "youtube_title": entry["title"], "short_title": entry["title"],
        "youtube_description": (entry.get("editorial_notes") or "").strip(),
        "tags": [], "channel_copy": branded_copy(brand, profile),
    }
    if settings:
        script["visual_bible"] = {"settings": [{"id": setting, "description": note} for note, setting in settings.items()]}
        if scenes[0].get("setting_id"):
            script["thumbnail_setting_id"] = scenes[0]["setting_id"]
    return script, {**profile, "rights_reference": rights.strip()}
