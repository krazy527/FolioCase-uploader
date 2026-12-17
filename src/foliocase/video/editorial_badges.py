"""Editorial data for corner badges, kept separate from image-generation prompts."""

import re
from dataclasses import dataclass

from foliocase.video.documentary_cards import (
    DEVANAGARI, NUMBER, clean, contains, normalized, source_attribution, source_passage, spoken_value, value_parts,
)
from foliocase.video.context_labels import time_phrases
from foliocase.artwork.scene_direction import anchor_offset


BADGE_GUIDANCE = """
Add editorial_badges only where a small note would help the viewer. Each cue uses anchor, 3-9
consecutive words copied uniquely from its spoken sentence. For the first introduction of a
key person, use type "character" and copy name and role exactly as spoken in that sentence.
Keep the role they had at that point in the story. For a claim the narration explicitly
attributes to a report or publisher, use type "source", citation (exact spoken name), source_id,
and passage (an entire supplied excerpt or complete sentence from it). The passage must
support that very claim. Use at most two cues per scene. Render-time overlays add the text;
do not put badge wording in the artwork prompts. Illustrative and metaphor artwork gets its
context flag automatically.
""".strip()

STAT_PILL_GUIDANCE = """
For a documentary_card of type stat only, optionally set presentation to "pill" when the
verified label and complete figure, with units and qualifiers, fit on a short single line.
Keep the regular documentary card when readers need the explanatory passage to make sense
of the number. Use the pill sparingly at the spoken turning point.
""".strip()

ILLUSTRATIVE_BASIS = ("illustrative", "metaphor")
EXAMPLE_CUE = re.compile(
    r"\b(?:imagine|suppose|hypothetical example|fictional example|for illustration)\b|"
    r"कल्पना|मान लीजिए|काल्पनिक|एक मिसाल|एक उदाहरण", re.I,
)
NEGATED_ROLE = re.compile(r"\b(?:never|not|wasn't|isn't|no longer)\b|नहीं", re.I)
ATTRIBUTION = re.compile(
    r"\b(?:according to|reported|reports?|filing|complaint|testimony|wrote|published|cited)\b|"
    r"के मुताबिक|के अनुसार|की रिपोर्ट|की शिकायत|दर्ज|में लिखा|का कहना", re.I,
)
SOURCE_STOP_WORDS = {"and", "of", "the", "for", "on", "in", "a"}


@dataclass(frozen=True)
class EditorialCue:
    sentence: int
    offset: int
    text: str
    details: dict
    artwork_start: float | None = None
    artwork_end: float | None = None


def exact_match(sentence, phrase):
    if not phrase:
        return None
    matches = list(re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", sentence))
    return matches[0] if len(matches) == 1 else None


def anchored_sentence(scene, sentences, entry):
    anchor = clean(entry.get("anchor"), 130)
    if anchor_offset(scene["narration"], anchor) is None:
        return None
    return next((index for index, sentence in enumerate(sentences) if anchor_offset(sentence, anchor) is not None), None)


def source_matches(citation, reference):
    if contains(normalized(reference), normalized(citation)):
        return True
    # Compact spoken initials such as WSJ can name the long source record.
    if not re.fullmatch(r"[A-Z]{2,5}", citation):
        return False
    words = [word for word in re.findall(r"[A-Za-z]+", reference) if word.casefold() not in SOURCE_STOP_WORDS]
    initials = "".join(word[0].upper() for word in words)
    return citation in initials


def character_badge(entry, sentence, index):
    name, role = clean(entry.get("name"), 32), clean(entry.get("role"), 32)
    person, position = exact_match(sentence, name), exact_match(sentence, role)
    if not person or not position or name == role or not any(char.isalpha() for char in role):
        return None
    first, last = sorted((person, position), key=lambda item: item.start())
    if first.end() > last.start() or last.start() - first.end() > 40:
        return None
    relationship = sentence[max(0, first.start() - 20):last.end() + 42]
    if NEGATED_ROLE.search(relationship):
        return None
    return EditorialCue(index, last.start(), f"{name} • {role}", {
        "kind": "character", "origin": "script", "identity": " ".join(normalized(name).split()),
    })


def source_badge(entry, sentence, index, sources):
    citation = clean(entry.get("citation"), 38)
    spoken = exact_match(sentence, citation)
    source = sources.get(clean(entry.get("source_id"), 60))
    passage = clean(entry.get("passage"), 235)
    if not spoken or not ATTRIBUTION.search(sentence) or not source or len(passage) < 12 or not source_passage(source, passage):
        return None
    reference = clean(source.get("reference"), 300)
    if not reference or not source_matches(citation, source_attribution(reference)):
        return None
    # A badge must never lend a source to an unrelated number spoken on the beat.
    cited_numbers = set(value_parts(sentence))
    reference_dates = {number for phrase, _ in time_phrases(sentence) for number in value_parts(phrase)}
    allowed_numbers = set(value_parts(passage)) | (reference_dates & set(value_parts(reference)))
    if not cited_numbers <= allowed_numbers:
        return None
    label = "स्रोत" if DEVANAGARI.search(sentence) else "SOURCE"
    return EditorialCue(index, spoken.start(), f"{label} · {citation}", {
        "kind": "source", "origin": "script", "source_id": source["id"], "reference": reference, "passage": passage,
    })


def stat_pill_requested(scene):
    card = scene.get("documentary_card")
    return isinstance(card, dict) and card.get("type") == "stat" and card.get("presentation") == "pill"


def key_stat_badge(card, sentences):
    if not card:
        return None
    row = card.data["rows"][0]
    text = f"{row['label']} · {row['value']}"
    if len(text) > 55:
        return None
    numbers = value_parts(row["value"])
    if len(numbers) != 1:
        return None
    first = card.sentence
    for index in range(first, first + card.sentence_count):
        sentence = sentences[index]
        decimal = "".join(str(int(char)) if char.isdecimal() else char for char in sentence)
        mentions = list(NUMBER.finditer(decimal))
        for position, match in enumerate(mentions):
            left = mentions[position - 1].end() if position else 0
            right = mentions[position + 1].start() if position + 1 < len(mentions) else len(sentence)
            if match[0].replace(",", "") == numbers[0] and spoken_value(row["value"], sentence[left:right]):
                return EditorialCue(index, match.start(), text, {"kind": "stat", "origin": "script", **row["evidence"]})
    return None


def context_flags(sentences, artwork):
    flags = []
    for left, right, basis in artwork:
        if basis not in ILLUSTRATIVE_BASIS:
            continue
        hindi = any(DEVANAGARI.search(sentence) for sentence in sentences)
        example = basis == "illustrative" and any(EXAMPLE_CUE.search(sentence) for sentence in sentences)
        if basis == "metaphor":
            text = "रूपक दृश्य" if hindi else "VISUAL METAPHOR"
        elif example:
            text = "काल्पनिक उदाहरण" if hindi else "ILLUSTRATIVE EXAMPLE"
        else:
            text = "सांकेतिक दृश्य" if hindi else "ILLUSTRATIVE VISUAL"
        flags.append(EditorialCue(0, 0, text, {
            "kind": "disclaimer", "origin": "visual_basis", "visual_basis": basis,
        }, left, right))
    return flags


def artwork_transitions(pieces, previous_basis=None, *, cut=None):
    """Track the actual visual basis across adjacent shots, including replacement cards."""
    changes = []
    for left, right, basis in pieces:
        if changes and changes[-1][2] == basis and left == changes[-1][1]:
            changes[-1] = (changes[-1][0], right, basis)
        else:
            changes.append((left, right, basis))
    result = []
    for left, right, basis in changes:
        if basis in ILLUSTRATIVE_BASIS and basis != previous_basis:
            if cut is not None and left < cut < right and cut - left < 1.75:
                left = cut
            result.append((left, right, basis))
        previous_basis = basis
    return result, previous_basis


def editorial_candidates(scene, sentences, sources, *, art_changes=(), stat_card=None):
    flags = context_flags(sentences, art_changes)
    by_id = {source["id"]: source for source in sources if isinstance(source, dict) and source.get("id")}
    entries = scene.get("editorial_badges")
    if isinstance(entries, list):
        for entry in entries[:2]:
            if not isinstance(entry, dict):
                continue
            index = anchored_sentence(scene, sentences, entry)
            if index is None:
                continue
            if entry.get("type") == "character":
                cue = character_badge(entry, sentences[index], index)
            elif entry.get("type") == "source" and scene.get("visual_basis") not in ILLUSTRATIVE_BASIS:
                cue = source_badge(entry, sentences[index], index, by_id)
            else:
                continue
            if cue:
                flags.append(cue)
    if stat_card and (cue := key_stat_badge(stat_card, sentences)):
        flags.append(cue)
    return flags
