"""Keep the Short's three spoken beats traceable to the final long script."""

from caption_timing import speech_sentences


def validated_short_story(script):
    beats = script.get("short_story")
    if not isinstance(beats, list) or len(beats) != 3:
        return []
    scenes = {scene["scene_id"]: scene["narration"] for scene in script["scenes"]}
    result = []
    previous_id = 0
    for beat in beats:
        if not isinstance(beat, dict):
            return []
        scene_id, narration = beat.get("scene_id"), beat.get("narration")
        if type(scene_id) is not int or scene_id <= previous_id or scene_id not in scenes or not isinstance(narration, str):
            return []
        sentence_spans = speech_sentences(scenes[scene_id])
        selected = speech_sentences(narration)
        clean = " ".join(narration.split())
        if (not 1 <= len(selected) <= 2 or " ".join(selected) != clean or not any(
            selected == sentence_spans[start:start + len(selected)] for start in range(len(sentence_spans))
        )):
            return []
        if not 6 <= len(clean.split()) <= 34 or not any("\u0904" <= char <= "\u0939" for char in clean):
            return []
        result.append({"scene_id": scene_id, "narration": clean})
        previous_id = scene_id
    words = sum(len(beat["narration"].split()) for beat in result)
    return result if 36 <= words <= 78 else []
