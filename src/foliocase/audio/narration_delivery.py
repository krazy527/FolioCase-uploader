"""Turn editorial delivery cues into bounded, provider-specific performances."""

import os
import re
from dataclasses import dataclass
from itertools import groupby

from foliocase.video.caption_timing import speech_sentences
from foliocase.artwork.scene_direction import scene_tension


@dataclass(frozen=True)
class Delivery:
    hint: str
    tag: str
    stability: float
    style: float
    speed: float


COLD_OPEN_TONE = "cold_open"
DELIVERY = {
    COLD_OPEN_TONE: Delivery(
        "Start immediately with a clearly projected, animated storyteller voice. "
        "Make the concrete stake and final question stand out, then return to a conversational level.",
        "[excited]", .30, .75, 1.06,
    ),
    "calm": Delivery("Explain this conversationally, with an even pace.", "", .49, .20, .99),
    "curious": Delivery("Sound distinctly curious, lifting the question and stressing the clue.", "[curious]", .38, .42, 1.00),
    "reveal": Delivery("Give the reveal a clear pause and make its turning detail noticeably land.", "[surprised]", .31, .58, .94),
    "tense": Delivery("Carry audible, controlled tension; sharpen emphasis without rushing the words.", "[tense]", .32, .54, .96),
    "reflective": Delivery("Soften the emphasis and give the thought room to land.", "[thoughtful]", .44, .36, .95),
    "tender": Delivery("Sound warmly and personally present, while keeping the delivery gentle.", "[gentle]", .44, .36, .96),
    "tearful": Delivery("Sound clearly moved, with a restrained catch in the voice and every word distinct.", "[sad]", .35, .50, .94),
    "firm": Delivery("Be unmistakably firm; give the decisive words weight without shouting.", "[firm]", .30, .60, 1.02),
    "urgent": Delivery("Make the urgency clearly audible through stronger emphasis and forward energy.", "[urgent]", .32, .52, 1.04),
    "chuckle": Delivery("Give the line a clearly audible but brief, lightly amused quality.", "[amused]", .38, .43, .99),
    "hmm": Delivery("Sound momentarily thoughtful, then carry on at the same pace.", "[thoughtful]", .44, .32, .96),
    "whisper": Delivery("Drop into a close, intentional whisper briefly, keeping every word distinct.", "[whispers]", .39, .41, .95),
    # Story tones: acting for fiction scenes, chosen from the scene mood when nothing more specific is set.
    "mystery": Delivery("Keep a slow, curious, controlled hush; let each clue hang before the next line.",
                        "[curious]", .42, .46, .93),
    "danger": Delivery("Sound close and urgent: short phrases, clipped emphasis, audible breath, never shouting.",
                       "[urgent]", .32, .56, 1.03),
    "horror": Delivery("Drop to a near whisper, slow and intimate, as if afraid of being overheard.",
                       "[whispers]", .40, .48, .91),
    "tragedy": Delivery("Sound tired and heavy with loss; slow, with long pauses and every word distinct.",
                        "[sad]", .45, .44, .90),
    "discovery": Delivery("Let genuine surprise lift the line, then settle as its meaning sinks in.",
                          "[surprised]", .34, .55, .97),
}
# Story Bible scene moods mapped to the narrator's acting tone.
MOOD_DELIVERY = {"suspenseful": "mystery", "eerie": "horror", "tense": "danger", "melancholic": "tragedy",
                 "warm": "tender", "hopeful": "tender", "reflective": "reflective", "relieved": "reflective"}
STORY_TONES = frozenset({"mystery", "danger", "horror", "tragedy", "discovery"})
# Slow tones breathe: longer gaps between sentences, and a short breath every few sentences. Only story scenes
# (a Story Bible mood or a story tone) are paced this way, so book episodes keep their existing voice requests.
PAUSE_SCALE = {"tragedy": 1.6, "reflective": 1.6, "horror": 1.4, "mystery": 1.25, "tender": 1.2}
BREATH_TONES = frozenset({"tragedy", "reflective", "horror"})
BREATH_MS, BREATH_EVERY = 500, 3
LINE_TONES = frozenset(DELIVERY) - {"calm", "hmm", COLD_OPEN_TONE}

# The hook takes its manner from the scene: a hyped "excited" read suits an upbeat book recap but breaks the spell of
# a mystery or a family drama. Each variant replaces the generic cold open for ElevenLabs narration.
COLD_OPEN_VARIANTS = {
    "suspense": Delivery(
        "Open low and close, as if sharing a secret: an unhurried pace, weight on the concrete detail, "
        "and let the final question hang before moving on.", "[curious]", .40, .55, .97),
    "warm": Delivery(
        "Open warmly and personally, as if speaking to one listener; gentle emphasis on what is at stake.",
        "[thoughtful]", .44, .45, .98),
    "energetic": DELIVERY[COLD_OPEN_TONE],
}
SUSPENSE_MOODS = {"subtle_suspense", "tension", "investigative", "suspenseful", "eerie", "tense"}
WARM_MOODS = {"reflective", "quiet", "melancholic", "warm", "hopeful", "tender", "relieved"}
HOOK_PAUSE_MS = 380


def cold_open_variant(scene):
    """Suspense for tense or investigative openings, warm for reflective ones, otherwise the energetic default."""
    moods = {str(scene.get(key)) for key in ("music_mood", "mood", "emotion", "chapter_delivery", "delivery")}
    if moods & SUSPENSE_MOODS or scene_tension(scene) >= 4:
        return "suspense"
    if moods & WARM_MOODS:
        return "warm"
    return "energetic"


def delivery_for(tone, scene):
    return COLD_OPEN_VARIANTS[cold_open_variant(scene)] if tone == COLD_OPEN_TONE else DELIVERY[tone]
ELEVEN_FLASH = "eleven_flash_v2_5"
ELEVEN_MULTILINGUAL = "eleven_multilingual_v2"
ELEVEN_V3 = "eleven_v3"
ELEVEN_MODELS = frozenset({ELEVEN_FLASH, ELEVEN_MULTILINGUAL, ELEVEN_V3})


def configured_elevenlabs_model():
    # Repository variables can retain zero-width spaces or a BOM from pasted text.
    value = os.environ.get("FOLIOCASE_ELEVENLABS_MODEL", "")
    return value.translate(str.maketrans("", "", "\u200b\u200c\u200d\u2060\ufeff")).strip() or "auto"


def scene_delivery(scene):
    explicit = scene.get("delivery")
    if isinstance(explicit, str) and explicit in DELIVERY:
        return explicit
    mood = MOOD_DELIVERY.get(scene.get("mood")) if isinstance(scene.get("mood"), str) else None
    emotion = scene.get("emotion")
    if isinstance(emotion, str) and emotion in DELIVERY:
        if emotion in {"tense", "reveal", "urgent", "firm"} and scene_tension(scene) < 4:
            return mood or "curious"
        # A story scene's mood says more about the acting than a generic calm or curious emotion.
        return mood if mood and emotion in {"calm", "curious"} else emotion
    if mood:
        return mood
    chapter = scene.get("chapter_delivery")
    return chapter if isinstance(chapter, str) and chapter in DELIVERY else "calm"


def pacing_tone(scene):
    """The tone whose pauses and breaths apply, or None outside story scenes."""
    tone = scene_delivery(scene)
    story = isinstance(scene.get("mood"), str) and scene["mood"] in MOOD_DELIVERY
    return tone if story or tone in STORY_TONES else None


def marked_line_tones(narration, cues, *, allowed=LINE_TONES):
    sentences = [sentence.split() for sentence in speech_sentences(narration)]
    result = [""] * len(sentences)
    accepted = 0
    if not isinstance(cues, list):
        return result
    for cue in cues:
        if not isinstance(cue, dict):
            continue
        start, tone, length = cue.get("start"), cue.get("tone"), cue.get("sentences", 1)
        if not isinstance(start, str) or not isinstance(tone, str) or tone not in allowed:
            continue
        anchor = start.split()
        if not 4 <= len(anchor) <= 8 or type(length) is not int or not 1 <= length <= 3:
            continue
        matches = [index for index, words in enumerate(sentences) if words[:len(anchor)] == anchor]
        if len(matches) != 1:
            continue
        first = matches[0]
        if first + length > len(result) or any(result[first:first + length]):
            continue
        result[first:first + length] = [tone] * length
        accepted += 1
        if accepted == 2:
            break
    return result


def sentence_delivery(narration, scene, *, excerpt=False, opening=False):
    base = scene_delivery(scene)
    original = scene.get("narration", narration)
    marks = marked_line_tones(original, scene.get("line_delivery"))
    sentences = speech_sentences(narration)
    if excerpt:
        original_sentences = speech_sentences(original)
        positions = [
            index for index in range(len(original_sentences))
            if original_sentences[index:index + len(sentences)] == sentences
        ]
        marks = marks[positions[0]:positions[0] + len(sentences)] if len(positions) == 1 else [""] * len(sentences)
    if not any(marks) and base in {"calm", "curious"}:
        # A genuine question deserves a lift, but many questions do not need many tone changes.
        for index, sentence in enumerate(sentences):
            if "?" in sentence and len(sentence.split()) >= 5:
                marks[index] = "curious"
                break
    if opening:
        count = len(sentences) if excerpt else scene.get("hook_sentence_count")
        count = min(len(sentences), count if type(count) is int and count in (1, 2) else 1)
        marks[:count] = [COLD_OPEN_TONE] * count
    return base, list(zip(sentences, marks, strict=True))


def sentence_pause(text, tone=None):
    ending = text.rstrip("""”’"')""")
    if ending.endswith(("...", "…")):
        pause = 270
    else:
        pause = 210 if re.search(r"\?[!?]*$", ending) else 125
    return round(pause * PAUSE_SCALE.get(tone, 1))


def breathing_groups(groups, base):
    """Split long same-tone groups of a slow scene so the narrator takes a breath every few sentences."""
    if base not in BREATH_TONES:
        return [(tone, text, 0) for tone, text in groups]
    output = []
    for tone, text in groups:
        sentences = speech_sentences(text)
        chunks = [" ".join(sentences[i:i + BREATH_EVERY]) for i in range(0, len(sentences), BREATH_EVERY)]
        if len(chunks) > 1 and len(chunks[-1].split()) < 7:
            chunks[-2:] = [f"{chunks[-2]} {chunks[-1]}"]
        output.extend((tone, chunk, BREATH_MS if index + 1 < len(chunks) else 0) for index, chunk in enumerate(chunks))
    return output


def multilingual_settings(base, tone, scene=None):
    foundation, cue = DELIVERY[base], delivery_for(tone, scene or {})
    return {
        "stability": round(.30 * foundation.stability + .70 * cue.stability, 2),
        "style": round(.30 * foundation.style + .70 * cue.style, 2),
        "speed": round(.30 * foundation.speed + .70 * cue.speed, 2),
        "similarity_boost": .75,
    }


def elevenlabs_performance(narration, scene, model, *, excerpt=False, before="", after="", opening=False, holds=None):
    """Produce speech payloads and join pauses without modifying the script or captions."""
    base, lines = sentence_delivery(narration, scene, excerpt=excerpt, opening=opening)
    if not lines:
        raise ValueError("Narration is empty")
    if holds:
        # Holds are given relative to this text: a Long scene's own, or a Short beat's remapped ones.
        return held_performance(base, lines, scene, model, holds, before=before, after=after)
    if model == ELEVEN_V3:
        parts = []
        active = "calm"
        tags = 0
        stability = min(delivery_for(tone or base, scene).stability for _, tone in lines)
        for sentence, tone in lines:
            current = tone or base
            if current != active and tags < 5:
                parts.append(delivery_for(current, scene).tag or "[calm]")
                active = current
                tags += 1
            parts.append(sentence)
        return [({"text": " ".join(parts), "voice_settings": {
            "stability": stability, "similarity_boost": .75,
        }}, 0)]

    groups = [(tone, " ".join(sentence for sentence, _ in rows))
              for tone, rows in groupby(lines, key=lambda row: row[1] or base)]
    # Keep a very short interjection attached to nearby speech so it cannot create a sharp join.
    for index in range(len(groups) - 1, -1, -1):
        tone, text = groups[index]
        if len(groups) == 1 or len(text.split()) >= 7 or tone == COLD_OPEN_TONE:
            continue
        if index:
            previous_tone, previous = groups[index - 1]
            groups[index - 1:index + 1] = [(previous_tone, f"{previous} {text}")]
        else:
            next_tone, following = groups[1]
            groups[:2] = [(next_tone, f"{text} {following}")]

    pace = pacing_tone(scene)
    groups = breathing_groups(groups, pace)
    performance = []
    for index, (tone, text, breath) in enumerate(groups):
        payload = {"text": text, "voice_settings": multilingual_settings(base, tone, scene)}
        if model == ELEVEN_FLASH:
            payload["voice_settings"].pop("style")
        previous = groups[index - 1][1] if index else before
        following = groups[index + 1][1] if index + 1 < len(groups) else after
        if previous and model != ELEVEN_FLASH:
            payload["previous_text"] = " ".join(previous.split()[-24:])
        if following and model != ELEVEN_FLASH:
            payload["next_text"] = " ".join(following.split()[:24])
        pause = max(breath, sentence_pause(text, pace)) if index + 1 < len(groups) else 0
        if pause and tone == COLD_OPEN_TONE:
            pause = max(pause, HOOK_PAUSE_MS)  # Let the hook land before the story continues.
        performance.append((payload, pause))
    return performance


def held_pieces(lines, holds):
    """Sentences as (tone, text, hold_ms) pieces, split after each story-sound anchor."""
    from foliocase.audio.story_sounds import ATTACHED, token_index
    from foliocase.video.visual_pacing import spoken_tokens

    joined = " ".join(sentence for sentence, _ in lines)
    marks = {}
    for hold in holds:
        index = token_index(joined, hold["anchor"], hold["occurrence"])
        if index is not None:
            marks[index] = max(marks.get(index, 0), hold["hold_ms"])
    pieces, first = [], 0
    for sentence, tone in lines:
        tokens = list(spoken_tokens(sentence))
        left = 0
        for position, (_, _, end) in enumerate(tokens):
            ms = marks.get(first + position)
            if not ms:
                continue
            while end < len(sentence) and sentence[end] in ATTACHED:
                end += 1
            pieces.append((tone, sentence[left:end].strip(), ms))
            left = end
        if sentence[left:].strip():
            pieces.append((tone, sentence[left:].strip(), 0))
        first += len(tokens)
    return pieces


def held_performance(base, lines, scene, model, holds, *, before="", after=""):
    """Payloads that stop for story sounds: each hold ends a request and becomes the pause before the next."""
    pieces = held_pieces(lines, holds)
    groups = []  # (tone or None for v3, text, pause_ms)
    if model == ELEVEN_V3:
        parts, active = [], "calm"
        for tone, text, ms in pieces:
            current = tone or base
            if current != active:
                parts.append(delivery_for(current, scene).tag or "[calm]")
                active = current
            parts.append(text)
            if ms:
                groups.append((None, " ".join(parts), ms))
                parts, active = [], "calm"
        if parts:
            groups.append((None, " ".join(parts), 0))
        stability = min(delivery_for(tone or base, scene).stability for _, tone in lines)
        return [({"text": text, "voice_settings": {"stability": stability, "similarity_boost": .75}}, pause)
                for _, text, pause in groups]
    for tone, text, ms in pieces:
        current = tone or base
        if groups and groups[-1][0] == current and not groups[-1][2]:
            groups[-1] = (current, f"{groups[-1][1]} {text}", ms)
        else:
            groups.append((current, text, ms))
    performance = []
    for index, (tone, text, ms) in enumerate(groups):
        payload = {"text": text, "voice_settings": multilingual_settings(base, tone, scene)}
        if model == ELEVEN_FLASH:
            payload["voice_settings"].pop("style")
        previous = groups[index - 1][1] if index else before
        following = groups[index + 1][1] if index + 1 < len(groups) else after
        if previous and model != ELEVEN_FLASH:
            payload["previous_text"] = " ".join(previous.split()[-24:])
        if following and model != ELEVEN_FLASH:
            payload["next_text"] = " ".join(following.split()[:24])
        last = index + 1 == len(groups)
        pause = ms or (0 if last else sentence_pause(text, pacing_tone(scene)))
        if pause and not ms and tone == COLD_OPEN_TONE:
            pause = max(pause, HOOK_PAUSE_MS)
        performance.append((payload, 0 if last and not ms else pause))
    return performance
