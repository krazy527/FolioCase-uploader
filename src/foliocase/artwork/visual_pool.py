"""Validate shared scene frames and reserve the episode's artwork budget."""

import re

from foliocase.artwork.scene_direction import SHOT_FRAMING


IDENTIFIER = re.compile(r"[a-zA-Z][a-zA-Z0-9_-]{0,63}")


def image_limit(brand, scene_count):
    """Shared allowance. Only requested assets consume the optional reserve."""
    content = brand.get("content", {})
    base = content.get("max_long_images", "auto")
    if base == "auto":
        base = scene_count * 5
    elif type(base) is not int or not 1 <= base <= 120:
        raise ValueError("Choose auto or a Long image budget between 1 and 120")
    percent = content.get("image_headroom_percent", 20)
    if type(percent) is not int or percent not in (0, 10, 15, 20):
        raise ValueError("Image headroom must be 0, 10, 15 or 20 percent")
    return base + base * percent // 100


def validate_pools(scenes, characters=None):
    seen = set()
    for scene in scenes:
        pool = scene.get("visual_pool", [])
        label = f"Scene {scene['scene_id']}"
        if not isinstance(pool, list):
            raise ValueError(f"{label} needs a visual_pool array")
        shots = scene.get("shots", [])
        if not pool:
            if isinstance(shots, list) and any(isinstance(s, dict) and "visual_id" in s for s in shots):
                raise ValueError(f"{label} references a visual_id without a visual_pool")
            continue
        local = set()
        for item in pool:
            if not isinstance(item, dict):
                raise ValueError(f"{label} needs visual objects")
            key = item.get("visual_id")
            if not isinstance(key, str) or not IDENTIFIER.fullmatch(key) or key in seen:
                raise ValueError(f"{label} needs a unique visual_id for each frame")
            seen.add(key)
            local.add(key)
            ids = item.get("character_ids", [])
            if (not isinstance(ids, list) or not all(isinstance(i, str) for i in ids)
                    or characters is not None and not set(ids).issubset(characters)):
                raise ValueError(f"{label} visual {key} has invalid character_ids")
            if (not isinstance(item.get("visual_prompt"), str) or not item["visual_prompt"].strip()
                    or str(item.get("framing")) not in SHOT_FRAMING
                    or not isinstance(item.get("speaker", ""), str)):
                raise ValueError(f"{label} visual {key} needs a prompt, framing and valid speaker")
            name = item.get("image_file", "")
            if not isinstance(name, str) or name and not re.fullmatch(r"[^/\\\x00]+\.(?:jpe?g|png|webp)", name, re.I):
                raise ValueError(f"{label} visual {key} has an invalid image_file")
        if not isinstance(shots, list) or not isinstance(scene.get("beats", []), list):
            raise ValueError(f"{label} needs beats and shots arrays")
        beats = {}
        for beat in scene.get("beats", []):
            if (not isinstance(beat, dict) or not isinstance(beat.get("beat_id"), str)
                    or beat["beat_id"] in beats or not isinstance(beat.get("text"), str)
                    or not isinstance(beat.get("speaker", "narrator"), str)):
                raise ValueError(f"{label} needs distinct beat IDs and text")
            beats[beat["beat_id"]] = beat["text"]
        for shot in shots:
            if not isinstance(shot, dict) or not isinstance(shot.get("visual_id"), str) or shot["visual_id"] not in local:
                raise ValueError(f"{label} shot references an unknown visual_id")
            anchor, beat = shot.get("anchor"), shot.get("beat_id")
            if (not isinstance(anchor, str) or not anchor.strip() or not isinstance(beat, str)
                    or len(re.findall(r"(?<!\w)" + re.escape(anchor) + r"(?!\w)", beats.get(beat, ""))) != 1):
                raise ValueError(f"{label} shot anchor must occur once in its beat")


def ordered_pool(scene):
    return sorted(scene.get("visual_pool", []), key=lambda item: item.get("role") != "establishing")


def allocated_frames(scenes, limit):
    """Reserve one base per scene, then spread additional frames across scenes."""
    if len(scenes) > limit:
        raise ValueError(f"max_long_images must allow at least {len(scenes)} scene bases")
    pools = [ordered_pool(scene) for scene in scenes if scene.get("visual_pool")]
    selected = {pool[0]["visual_id"] for pool in pools}
    spare = limit - len(scenes)
    for depth in range(1, max(map(len, pools), default=0)):
        if not spare:
            break
        for pool in pools:
            if spare and depth < len(pool):
                selected.add(pool[depth]["visual_id"])
                spare -= 1
    return selected


def pool_visual(scene, item):
    return {**scene, "character_ids": item.get("character_ids", []),
            "visual_prompt": item["visual_prompt"], "shot_type": item["framing"]}
