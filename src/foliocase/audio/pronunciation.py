"""One spoken token per correction keeps the caption-to-voice mapping reversible."""

from collections import Counter
import unicodedata

from foliocase.video.visual_pacing import spoken_tokens


def _letter(char):
    return unicodedata.category(char)[0] in "LMN"


def voice_text(scene):
    text = scene["narration"]
    changes = scene.get("pronunciations", [])
    if not isinstance(changes, list) or len(changes) > 40:
        raise ValueError("Invalid pronunciation list")
    if not changes:
        return text
    replacements = {}
    for item in changes:
        if (not isinstance(item, dict) or set(item) != {"anchor", "occurrence", "say"}
                or not isinstance(item["anchor"], str) or type(item["occurrence"]) is not int
                or not isinstance(item["say"], str) or not 1 <= len(item["say"]) <= 60
                or not all(_letter(c) for c in item["say"]) or not any(c.isalnum() for c in item["say"])):
            raise ValueError("Use one spoken word for a pronunciation correction")
        key = item["anchor"], item["occurrence"]
        if key in replacements:
            raise ValueError("Duplicate pronunciation correction")
        replacements[key] = item["say"]
    counts, parts, cursor = Counter(), [], 0
    for word, left, right in spoken_tokens(text):
        counts[word] += 1
        replacement = replacements.pop((word, counts[word]), None)
        if replacement:
            while not _letter(text[left]):
                left += 1
            while not _letter(text[right - 1]):
                right -= 1
            parts.extend([text[cursor:left], replacement])
            cursor = right
    if replacements:
        raise ValueError("A pronunciation no longer matches the spoken script")
    return "".join([*parts, text[cursor:]])


def caption_words(scene, timing):
    if not timing or not scene.get("pronunciations"):
        return timing
    spoken = [word for word, *_ in spoken_tokens(voice_text(scene))]
    original = [word for word, *_ in spoken_tokens(scene["narration"])]
    if len(original) != len(spoken) or spoken != [row[0] for row in timing]:
        return []
    return [(word, start, end) for word, (_, start, end) in zip(original, timing, strict=True)]
