"""Package creator-supplied narration without asking a writing model to rewrite it."""

from foliocase.channel.channel_profile import AUTHORED_PRESETS, branded_copy, episode_content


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
    scenes = []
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
    visuals = [{"visual_prompt": scenes[index % len(scenes)]["visual_prompt"],
                "character_ids": [], "visual_basis": "illustrative"} for index in range(3)]
    script = {
        "scenes": scenes, "characters": [], "story_first": True, "opening_mode": "fiction",
        "thumbnail_prompt": scenes[0]["visual_prompt"], "thumbnail_visual_basis": "illustrative",
        "short_visuals": visuals, "youtube_title": entry["title"], "short_title": entry["title"],
        "youtube_description": (entry.get("editorial_notes") or "").strip(),
        "tags": [], "channel_copy": branded_copy(brand, profile),
    }
    return script, {**profile, "rights_reference": rights.strip()}
