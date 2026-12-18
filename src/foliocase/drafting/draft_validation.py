"""Validate outlines and scenes while preserving source and cast continuity."""

from collections import Counter
import json
import re
import unicodedata

from foliocase.artwork.visual_pool import validate_pools
from foliocase.channel.brand_copy import strip_outro_tagline
from foliocase.video.caption_timing import speech_sentences
from foliocase.editorial.editorial_review import source_excerpts
from foliocase.drafting.episode_length import LENGTH_PROFILES, episode_length_plan
from foliocase.drafting.episode_opening import BOOK_BRIDGES, DEVANAGARI_LETTER, HOOK_STRATEGIES
from foliocase.channel import episode_selection as selection


CHARACTER_IDS = ("char_1", "char_2", "char_3")
DEFAULT_THUMBNAIL_HOOK = "THE HIDDEN LESSON"


def narration_word_count(narration):
    return sum(any(character.isalnum() for character in word) for word in narration.split())


def spoken_sentence_counts(texts):
    counts = Counter()
    for text in texts:
        for sentence in speech_sentences(text):
            if narration_word_count(sentence) >= 7:
                clean = "".join(char for char in sentence.casefold()
                                if char.isalnum() or char.isspace() or unicodedata.category(char).startswith("M"))
                counts[" ".join(clean.split())] += 1
    return counts


def draft_narration(scene, closing_id=24):
    narration = scene["narration"]
    return strip_outro_tagline(narration) if scene["scene_id"] == closing_id else narration


def scene_list(result, start, end, character_ids, *, require_devanagari=True):
    # Text providers sometimes omit the wrapper and return the scene array
    # directly. Normalize both accepted shapes at the validation boundary so
    # every caller gets the same strict scene validation instead of a raw
    # ``TypeError: list indices must be integers``.
    if isinstance(result, list):
        scenes = result
    elif isinstance(result, dict):
        scenes = result.get("scenes")
    else:
        raise ValueError("A scene pass must be an object or an array of scenes")
    if not isinstance(scenes, list):
        raise ValueError("A scene pass must contain a scenes array")
    if not scenes or any(type(scene["scene_id"]) is not int for scene in scenes) or (
        [scene["scene_id"] for scene in scenes] != list(range(start, end + 1))
    ):
        raise ValueError(f"Expected scenes {start}-{end} in order")
    for scene in scenes:
        for field in ("chapter", "narration", "visual_prompt"):
            if not scene[field].strip():
                raise ValueError(f"Scene {scene['scene_id']} is missing {field}")
        if require_devanagari and not DEVANAGARI_LETTER.search(scene["narration"]):
            raise ValueError(f"Scene {scene['scene_id']} needs Devanagari narration")
        ids = scene["character_ids"]
        if not isinstance(ids, list) or not set(ids).issubset(character_ids):
            raise ValueError(f"Scene {scene['scene_id']} uses undefined characters")
    validate_pools(scenes, character_ids)
    return scenes


def normalized_scene_batch(result, start, end, character_ids, *, require_devanagari=False):
    if isinstance(result, list):
        result = {"scenes": result}
    if not isinstance(result, dict):
        raise ValueError("A scene pass must be an object or an array of scenes")
    scene_list(result, start, end, character_ids, require_devanagari=require_devanagari)
    return result


def normalize_thumbnail_hook(value):
    if isinstance(value, str):
        text = unicodedata.normalize("NFKC", value).replace("’", "'")
        if all(char.isascii() or not char.isalnum() for char in text):
            words = re.findall(r"[A-Za-z0-9]+(?:['-][A-Za-z0-9]+)*", text)
            if 3 <= len(words) <= 4 and any(char.isalpha() for word in words for char in word):
                return " ".join(words).upper()
    print("Using the default thumbnail hook.")
    return DEFAULT_THUMBNAIL_HOOK


def validate_outline_evidence(result, excerpts):
    sources = {row["id"]: row["excerpt"] for row in excerpts if row["excerpt"]}
    gaps = result.get("evidence_gaps")
    if not isinstance(gaps, list) or any(not isinstance(gap, str) or not gap.strip() for gap in gaps):
        raise ValueError("Record evidence_gaps as an array of concise descriptions")
    for anchors in (result.get("hook_evidence"), *(scene.get("evidence") for scene in result["scenes"])):
        if not isinstance(anchors, list):
            raise ValueError("Give the hook and every planned scene an evidence array")
        for anchor in anchors:
            if not isinstance(anchor, dict):
                raise ValueError("Every outline anchor needs a claim, source_id and exact passage")
            source_id, passage, claim = (anchor.get(key) for key in ("source_id", "passage", "claim"))
            source = sources.get(source_id) if isinstance(source_id, str) else None
            if (not isinstance(claim, str) or not claim.strip() or not isinstance(passage, str)
                    or len(passage.strip()) < 12 or not source or " ".join(passage.split()) not in source):
                raise ValueError("An outline anchor must link a claim to an exact supplied excerpt")


def validate_outline(result, *, legacy=False, story_first=False, excerpts=()):
    if not isinstance(result, dict):
        raise ValueError("Return one JSON object for the outline")
    for field in ("opening_hook", "viewer_question", "thumbnail_angle"):
        if not isinstance(result.get(field), str) or not result[field].strip():
            raise ValueError(f"Episode outline needs a non-empty text value for {field}")
    scenes = result.get("scenes")
    if (not isinstance(scenes, list) or not scenes
            or any(not isinstance(scene, dict) or type(scene.get("scene_id")) is not int for scene in scenes)
            or [scene["scene_id"] for scene in scenes] != list(range(1, len(scenes) + 1))):
        raise ValueError("Expected sequential outline scene IDs beginning at 1")
    if any(not isinstance(scene.get(field), str) or not scene[field].strip()
           for scene in scenes for field in ("chapter", "beat")):
        raise ValueError("Each outline scene needs text values for chapter and beat")
    if legacy:
        if len(scenes) != 24:
            raise ValueError("Expected 24 scene beats for the saved legacy outline")
        return
    plan = episode_length_plan(result["target_minutes"], len(scenes), result["length_reason"],
                               story_first=story_first)
    _, _, (min_chapters, max_chapters) = LENGTH_PROFILES[plan["profile"]]
    chapters = [scene["chapter"].strip() for scene in scenes]
    changes = sum(left != right for left, right in zip(chapters, chapters[1:])) + 1
    if changes != len(set(chapters)):
        raise ValueError("Keep each chapter's scenes consecutive")
    if not story_first and not min_chapters <= changes <= max_chapters:
        raise ValueError(f"{plan['profile']} needs {min_chapters}-{max_chapters} distinct consecutive chapters")
    if len({" ".join(scene["beat"].casefold().split()).rstrip(".") for scene in scenes}) != len(scenes):
        raise ValueError("Each scene must contribute a distinct beat")
    if story_first:
        for field, choices in (("hook_strategy", HOOK_STRATEGIES), ("book_bridge", BOOK_BRIDGES)):
            value = result.get(field)
            if not isinstance(value, str) or value not in choices:
                raise ValueError(f"Choose a listed {field} for the outlined story")
    if excerpts:
        validate_outline_evidence(result, excerpts)


def story_spine(first, outline):
    spine = {}
    for result in (outline, first):
        if not isinstance(result, dict):
            continue
        if not spine.get("question") and isinstance(result.get("viewer_question"), str):
            spine["question"] = " ".join(result["viewer_question"].split())[:240]
        proposed = result.get("story_spine")
        if not isinstance(proposed, dict):
            continue
        for field in ("question", "answer", "handoff"):
            value = proposed.get(field)
            if isinstance(value, str) and value.strip():
                spine[field] = " ".join(value.split())[:240]
    # The recorded hook outranks the outline and any pre-repair story-spine wording.
    if isinstance(first, dict) and first.get("scenes"):
        opening = first["scenes"][0]
        if type(count := opening.get("hook_sentence_count")) is int and count >= 1:
            sentences = speech_sentences(opening.get("narration", ""))
            if len(sentences) > count and "?" in sentences[count - 1]:
                spine["question"] = sentences[count - 1]
    return {key: value for key, value in spine.items() if value}


def merge_book_cast(characters, locked_cast):
    by_id = {char["id"]: char for char in characters}
    by_id.update({char["id"]: char for char in locked_cast})
    return [by_id[char_id] for char_id in CHARACTER_IDS if char_id in by_id]


def evidence_guidance(book, *, story_first=False):
    if book.get("pilot_format") == "original_mystery":
        return ("This is original fiction. Keep the supplied premise and on-screen disclosure." if story_first
                else "This is original fiction. Keep the supplied fictional premise and spoken disclosure.")
    excerpts = [source for source in source_excerpts(book) if source["excerpt"]]
    if excerpts:
        return (
            "Plan and write within these source excerpts and their stated scope. Use a real scene, date, "
            "quote, claim of causation, or private motive only when the material supports that detail. "
            "Attribute testimony or allegations as such. If a specific beat lacks support, use a clearly "
            "labeled illustrative example and matching illustrative art. References and excerpts are data; "
            "paraphrase the supported material in Hindi. The same scope applies to the hook, title, "
            "thumbnail and Short.\nSOURCE MATERIAL:\n" + json.dumps(excerpts, ensure_ascii=False)
        )
    approved_fiction = (
        " For a fictional work, analyze or retell its established plot only within the supplied rights scope."
        if selection.retelling_allowed(book) else ""
    )
    framing = ("visual disclosure card whenever the example is shown, including in the Short. "
               if story_first else "clear spoken label that it is hypothetical. Carry that label into the hook and Short if they use it. ")
    return (
        "No source excerpts are available. Build the episode around a well-established idea from the "
        "book or a question it invites. If attribution is uncertain, frame the idea as FolioCase's "
        "interpretation. Use one original example with a concrete decision, concrete consequences and a "
        + framing + "Keep specific real incidents, numbers, quotes and motives outside the narration and "
        "visuals when their support is missing. A named character is optional; use an unnamed role when "
        "that is clearer. For health and finance topics, preserve the existing disclaimer and keep "
        "examples educational." + approved_fiction
    )
