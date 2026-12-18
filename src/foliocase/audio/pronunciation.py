"""One spoken token per correction keeps the caption-to-voice mapping reversible."""

from collections import Counter
import re
import unicodedata

from foliocase.video.visual_pacing import spoken_tokens


def _letter(char):
    return unicodedata.category(char)[0] in "LMN"


def _word(value):
    return (isinstance(value, str) and 1 <= len(value) <= 60
            and all(_letter(c) for c in value) and any(c.isalnum() for c in value))


def channel_dictionary(content, language):
    rows = content.get("pronunciation_dictionary", [])
    if not isinstance(language, str):
        raise ValueError("Invalid channel language")
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError("Use up to 100 channel pronunciations")
    entries = {}
    for row in rows:
        if (not isinstance(row, dict) or set(row) != {"language", "word", "say"}
                or not isinstance(row["language"], str)
                or not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,3}", row["language"])
                or not _word(row["word"]) or not _word(row["say"])):
            raise ValueError("Enter a language, one original word and one spoken word for each pronunciation")
        key = row["language"].lower(), unicodedata.normalize("NFC", row["word"]).casefold()
        if key in entries:
            raise ValueError("Duplicate channel pronunciation for this language")
        entries[key] = row["say"]
    return {word: say for (lang, word), say in entries.items() if lang == language.lower()}


def _spans(text):
    for key, left, right in spoken_tokens(text):
        while not _letter(text[left]):
            left += 1
        while not _letter(text[right - 1]):
            right -= 1
        # Timing anchors discard punctuation. A reading for 10 must never turn 1.0 into ten.
        yield key, left, right, all(_letter(char) for char in text[left:right])


def pin_pronunciations(scenes, dictionary, *, field="narration"):
    """Freeze only matched words when drafting. Rendering never reads the current channel rules."""
    if dictionary:
        for scene in scenes:
            matches = {key: dictionary[key] for key, _, _, exact in _spans(scene[field]) if exact and key in dictionary}
            if matches:
                scene["voice_dictionary"] = matches


def voice_text(scene):
    text = scene["narration"]
    changes = scene.get("pronunciations", [])
    if not isinstance(changes, list) or len(changes) > 40:
        raise ValueError("Invalid pronunciation list")
    defaults = scene.get("voice_dictionary", {})
    if (not isinstance(defaults, dict) or len(defaults) > 100
            or any(not _word(value) for value in defaults.values())):
        raise ValueError("Invalid scene pronunciation dictionary")
    if not changes and not defaults:
        return text
    replacements = {}
    for item in changes:
        if (not isinstance(item, dict) or set(item) != {"anchor", "occurrence", "say"}
                or not isinstance(item["anchor"], str) or type(item["occurrence"]) is not int
                or not _word(item["say"])):
            raise ValueError("Use one spoken word for a pronunciation correction")
        key = item["anchor"], item["occurrence"]
        if key in replacements:
            raise ValueError("Duplicate pronunciation correction")
        replacements[key] = item["say"]
    counts, parts, cursor = Counter(), [], 0
    for word, left, right, exact in _spans(text):
        counts[word] += 1
        replacement = replacements.pop((word, counts[word]), defaults.get(word) if exact else None)
        if replacement:
            parts.extend([text[cursor:left], replacement])
            cursor = right
    if replacements:
        raise ValueError("A pronunciation no longer matches the spoken script")
    return "".join([*parts, text[cursor:]])


def caption_words(scene, timing):
    if not timing or not (scene.get("pronunciations") or scene.get("voice_dictionary")):
        return timing
    spoken = [word for word, *_ in spoken_tokens(voice_text(scene))]
    original = [word for word, *_ in spoken_tokens(scene["narration"])]
    if len(original) != len(spoken) or spoken != [row[0] for row in timing]:
        return []
    return [(word, start, end) for word, (_, start, end) in zip(original, timing, strict=True)]
