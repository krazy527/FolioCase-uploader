"""Plan editorial cuts in measured narration time and map them to the finished edit."""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from itertools import combinations

from foliocase.artwork.visual_pool import image_limit
from foliocase.video.caption_timing import Caption, caption_phrases, measured_sentence_start, speech_sentences, timed_captions
from foliocase.video.documentary_cards import card_window
from foliocase.artwork.scene_direction import SHOT_FRAMING, cue_value, scene_anchor, scene_shot_intent, scene_tension, sentence_anchor_index


STORYBOARD_FILE = "timed_storyboard.json"
AUDIO_FIRST_VERSION = 1
MIN_SHOT_SECONDS = 4
MAX_SHOT_SECONDS = 15
VOICE_TAG = re.compile(r"\[[a-z][a-z -]{0,35}\]", re.IGNORECASE)


def timing_filename(track):
    return f"{track.rsplit('.', 1)[0]}.timing.json"


def spoken_tokens(text):
    """Match Hindi vowel marks and Roman words without depending on display punctuation."""
    for match in re.finditer(r"[^\s।!?…]+", text):
        token = unicodedata.normalize("NFC", match.group()).casefold()
        key = "".join(char for char in token if unicodedata.category(char)[0] in "LMN")
        if key:
            yield key, match.start(), match.end()


def provider_words(alignment):
    """Convert the provider's character offsets to word ranges, dropping performance tags."""
    if not isinstance(alignment, dict):
        return []
    characters = alignment.get("characters")
    starts = alignment.get("character_start_times_seconds")
    ends = alignment.get("character_end_times_seconds")
    if not all(isinstance(item, list) for item in (characters, starts, ends)):
        return []
    if not len(characters) == len(starts) == len(ends) or not all(
        isinstance(char, str) and len(char) == 1 for char in characters
    ):
        return []
    if not all(type(start) in (float, int) and type(end) in (float, int) and 0 <= start <= end < math.inf
               for start, end in zip(starts, ends, strict=True)):
        return []
    text = VOICE_TAG.sub(lambda match: " " * len(match[0]), "".join(characters))
    return [(word, starts[left], ends[right - 1]) for word, left, right in spoken_tokens(text)]


@dataclass(frozen=True)
class SpeechTiming:
    sentences: list
    starts: dict
    pauses: list
    duration: float
    words: list
    provider_sentences: frozenset

    def anchor_time(self, scene):
        index = sentence_anchor_index(scene["narration"], self.sentences, scene_anchor(scene))
        return self.starts.get(index)

    def captions(self, first, last, start, end):
        if self.words:
            index = sum(len(list(spoken_tokens(sentence))) for sentence in self.sentences[:first])
            for phrase in caption_phrases(" ".join(self.sentences[first:last])):
                count = len(list(spoken_tokens(phrase)))
                if count:
                    cue_start = max(start, self.words[index][1])
                    cue_end = min(end, self.words[index + count - 1][2])
                    if index + count < len(self.words):
                        cue_end = min(cue_end, self.words[index + count][1])
                    if cue_start < cue_end:
                        yield Caption(phrase, cue_start, cue_end)
                index += count
            return
        # Anchor each caption group to trusted sentence starts. Phrase timing inside an
        # unaligned run is still estimated. It cannot introduce a hard picture or sound cut.
        boundaries = [(first, start)]
        boundaries.extend(
            (index, seconds) for index, seconds in sorted(self.starts.items())
            if first < index < last and start < seconds < end
        )
        boundaries.append((last, end))
        for (index, left), (next_index, right) in zip(boundaries, boundaries[1:]):
            pauses = [(max(0, a - left), min(right, b) - left)
                      for a, b in self.pauses if a < right and b > left]
            text = " ".join(self.sentences[index:next_index])
            for cue in timed_captions(text, right - left, pauses):
                yield Caption(cue.text, left + cue.start, left + cue.end)


def measure_speech(text, duration, pauses, *, aligned_words=(), tempo=1, performance=()):
    sentences = speech_sentences(text)
    candidates = {index: measured_sentence_start(sentences, index, duration, pauses)
                  for index in range(len(sentences))}
    counts = Counter(seconds for seconds in candidates.values() if seconds is not None)
    # A single pause cannot account for two sentence starts. Discard conflicting
    # matches instead of allowing a later title, cut or effect to fire early.
    valid = [(index, seconds) for index, seconds in candidates.items()
             if seconds is not None and counts[seconds] == 1]
    starts = {
        index: seconds for index, seconds in valid
        if all((other_index < index) == (other_start < seconds)
               for other_index, other_start in valid if other_index != index)
    }
    # A turn boundary comes from joined sample offsets. Use it for captions and
    # labels when that turn also begins a unique sentence in the clean script.
    for turn in performance:
        turn_sentences = speech_sentences(turn["text"])
        if turn_sentences and sentences.count(turn_sentences[0]) == 1:
            index = sentences.index(turn_sentences[0])
            at = turn["start_seconds"]
            if not index or 0 <= at < duration:
                starts[index] = at
    starts = {index: at for index, at in starts.items() if all((other < index) == (other_at < at)
              for other, other_at in starts.items() if other != index)}
    keys = [word for sentence in sentences for word, _, _ in spoken_tokens(sentence)]
    words = []
    if len(keys) == len(aligned_words) and all(
        isinstance(row, (tuple, list)) and len(row) == 3 and row[0] == key
        and all(type(value) in (float, int) and math.isfinite(value) for value in row[1:])
        and 0 <= row[1] < row[2] <= duration * tempo + .10
        for row, key in zip(aligned_words, keys, strict=True)
    ) and all(left[2] <= right[1] + .015 for left, right in zip(aligned_words, aligned_words[1:])):
        words = [(key, start / tempo, min(end / tempo, duration)) for key, start, end in aligned_words]
        if any(start >= end for _, start, end in words):
            words = []
    provider_sentences = set()
    if words:
        index = 0
        for sentence_index, sentence in enumerate(sentences):
            count = len(list(spoken_tokens(sentence)))
            if count:
                starts[sentence_index] = words[index][1]
                provider_sentences.add(sentence_index)
            index += count
    return SpeechTiming(sentences, starts, pauses, duration, words, frozenset(provider_sentences))


@dataclass(frozen=True)
class VisualShot:
    number: int
    start_frame: int
    end_frame: int
    framing: str
    sentence_index: int | None = None
    anchor: str = ""
    intent: dict | None = None
    alignment: str = "scene_start"
    card: dict | None = None
    reframe_base: bool = False

    @property
    def frames(self):
        return self.end_frame - self.start_frame


def shot_target(scene, opening):
    phase = scene.get("emotion_phase")
    if opening or phase == "peak":
        return 5.5
    if phase == "relief":
        return 11.5
    if phase == "rising_pressure":
        return 7
    if scene_tension(scene) >= 4:
        return 5.5
    if scene_tension(scene) <= 2:
        return 11.5
    return 8.5


def plan_visual_shots(scene, speech, frames, frame_rate, *, opening=False, bumper_cut=None, card=None,
                      cinematic_cuts=()):
    """Select up to five measured sentence cuts. Prefer a hold to a guessed alignment."""
    pooled = bool(scene.get("visual_pool"))
    minimum_seconds = 1.8 if pooled else 2.5 if cinematic_cuts and card is None else MIN_SHOT_SECONDS
    minimum = minimum_seconds * frame_rate
    total = frames / frame_rate
    base_framing = cue_value(scene, "shot_type", SHOT_FRAMING) or "wide"
    framing_at_cut = {
        "wide": ("interaction", "detail", "wide"),
        "interaction": ("close_up", "wide", "interaction"),
        "close_up": ("wide", "interaction", "detail"),
        "detail": ("interaction", "wide", "detail"),
    }[base_framing]
    anchor = scene_anchor(scene)
    anchor_index = sentence_anchor_index(scene["narration"], speech.sentences, anchor)
    intent = scene_shot_intent(scene, speech.sentences)
    card_range = (
        card_window(card, speech.starts, frames, frame_rate, minimum_edge=MIN_SHOT_SECONDS, bumper_frame=bumper_cut)
        if card is not None else None
    )
    candidates = []
    for index, seconds in (() if pooled else speech.starts.items()):
        if not index:
            continue
        frame = math.floor(seconds * frame_rate + 1e-7)
        if frame < minimum or frames - frame < minimum:
            continue
        if bumper_cut is not None and 0 < abs(frame - bumper_cut) < 2 * frame_rate:
            # A sentence start can land just after the actual bumper splice (mid-pause).
            # Absorb that picture change into the splice rather than cut again on return.
            if abs(frame - bumper_cut) > round(.45 * frame_rate):
                continue
            frame = bumper_cut
            if frame < minimum or frames - frame < minimum:
                continue
        weight = 2.5 if intent and index == intent[0] else 1.4 if index == anchor_index else 0
        candidates.append((frame, index, weight))
    # More than one sentence can collapse onto the same edit frame after snapping.
    by_frame = {}
    for candidate in candidates:
        if candidate[0] not in by_frame or candidate[2] > by_frame[candidate[0]][2]:
            by_frame[candidate[0]] = candidate
    authored = {}
    for seconds, alignment, detail in cinematic_cuts:
        if alignment == "estimated_turn" and not pooled:
            continue
        frame = math.floor(seconds * frame_rate + 1e-7)
        if frame < minimum:
            if frame <= frame_rate:
                authored.setdefault(0, (alignment, detail))
            continue
        if frames - frame < minimum:
            continue
        if bumper_cut is not None and abs(frame - bumper_cut) < 2 * frame_rate:
            if abs(frame - bumper_cut) > round(.45 * frame_rate):
                continue
            frame = bumper_cut
        authored.setdefault(frame, (alignment, detail))
        by_frame[frame] = (frame, None, 8)
    required = set()
    if card_range:
        left, right = card_range
        by_frame = {frame: candidate for frame, candidate in by_frame.items() if not left < frame < right}
        for frame, sentence in ((left, card.sentence), (right, None)):
            if 0 < frame < frames:
                required.add(frame)
                by_frame.setdefault(frame, (frame, sentence, 0))
    candidates = sorted(by_frame.values())
    best, best_score = (), (math.inf, math.inf)
    if pooled:
        # Pool cuts are already anchored. Keep all spaced cuts in linear time,
        # reserving both edges of a documentary card before nearby inserts.
        best = []
        previous = 0
        for candidate in candidates:
            frame = candidate[0]
            if frame - previous < minimum or frames - frame < minimum:
                continue
            if frame not in required and any(abs(edge - frame) < minimum for edge in required):
                continue
            best.append(candidate)
            previous = frame
        if required.issubset(row[0] for row in best):
            best_score = (0, 0)
    for count in range(0 if pooled else min(5, len(candidates)) + 1):
        for selected in combinations(candidates, count):
            stops = [0, *(item[0] for item in selected), frames]
            if not required.issubset(stops):
                continue
            lengths = [(end - start) / frame_rate for start, end in zip(stops, stops[1:])]
            if any(seconds < minimum_seconds for seconds in lengths):
                continue
            targets = [shot_target(scene, opening and (bumper_cut is None or start < bumper_cut))
                       for start in stops[:-1]]
            cost = sum(((seconds - target) / target) ** 2 + ((max(0, seconds - MAX_SHOT_SECONDS)) / 5) ** 2
                       for seconds, target in zip(lengths, targets, strict=True))
            # For a full-length scene, seek at least one cut if trustworthy speech allows it.
            cost += 1.0 if not count and total >= 2 * MIN_SHOT_SECONDS else count * .10
            cost -= sum(item[2] for item in selected) * .12
            # The pacing estimate breaks ties after preserving measured story cuts.
            authored_count = sum(frame in authored and (not card_range or frame != card_range[0])
                                 for frame, _, _ in selected)
            score = (-authored_count, cost)
            if score < best_score:
                best, best_score = selected, score
    if card_range and best_score[1] == math.inf:
        return plan_visual_shots(scene, speech, frames, frame_rate, opening=opening, bumper_cut=bumper_cut,
                                 cinematic_cuts=cinematic_cuts)
    framing = base_framing
    shots = []
    choices = [(0, 0, 0), *best]
    for sequence, (frame, sentence, _) in enumerate(choices):
        last = choices[sequence + 1][0] if sequence + 1 < len(choices) else frames
        insert = card if card_range == (frame, last) else None
        detail = intent[1] if sequence and intent and sentence == intent[0] else None
        if insert:
            shots.append(VisualShot(sequence + 1, frame, last, "fixed", insert.sentence, insert.data["anchor"],
                                    alignment="provider" if insert.sentence in speech.provider_sentences else "measured_pause",
                                    card=insert.data))
            continue
        if frame in authored:
            alignment, detail = authored[frame]
            shots.append(VisualShot(sequence + 1, frame, last, detail["shot_type"], anchor=detail["anchor"],
                                    intent=detail, alignment=alignment))
            continue
        if sequence:
            framing = framing_at_cut[(sequence - 1) % len(framing_at_cut)]
        shots.append(VisualShot(sequence + 1, frame, last, framing, sentence or None,
                                detail["anchor"] if detail else anchor if sentence == anchor_index else "",
                                detail, "provider" if sequence and sentence in speech.provider_sentences else
                                "measured_pause" if sequence else "scene_hold" if not best else "scene_start"))
    return shots


def additional_art(scenes, shot_plans, *, limit=None):
    """Reserve shared frames before allocating ordinary timed details."""
    reserved = sum(max(1, len(scene.get("visual_pool", []))) for scene in scenes)
    spare = max(0, (image_limit({}, len(scenes)) if limit is None else limit) - reserved)
    by_scene = {}
    for scene, shots in zip(scenes, shot_plans, strict=True):
        candidates = [
            shot for shot in shots
            if shot.intent and not scene.get("visual_pool") and not (shot.number == 1 and "asset_key" in shot.intent)
        ]
        if candidates:
            by_scene[scene["scene_id"]] = (scene, sorted(candidates, key=lambda shot: shot.number))
    ranked_scenes = sorted(by_scene.values(), key=lambda row: (-scene_tension(row[0]), row[0]["scene_id"]))
    ranked = []
    depth = 0
    while len(ranked) < spare:
        round_candidates = [
            (scene, shots[depth]) for scene, shots in ranked_scenes if depth < len(shots)
        ]
        if not round_candidates:
            break
        ranked.extend(round_candidates[:spare - len(ranked)])
        depth += 1
    return {
        shot.intent.get("asset_key", scene["scene_id"]): shot.intent
        for scene, shot in ranked[:spare]
    }


def card_only_scenes(scenes, plans):
    return {scene["scene_id"] for scene, shots in zip(scenes, plans)
            if shots and all(shot.card for shot in shots)}


def storyboard_shots(scene_id, pictures, frame_rate, *, source_start, source_end, start, duration, resumed=False):
    """Place one rendered scene segment. A bumper can split a shot into two segments."""
    for shot, path, framing in pictures:
        left = max(source_start, shot.start_frame / frame_rate)
        right = min(source_end, shot.end_frame / frame_rate)
        if left >= right:
            continue
        end = start + (duration if right == source_end else min(duration, right - source_start))
        playback_start = start + min(duration, left - source_start)
        if playback_start >= end:
            continue
        yield {
            "scene_id": scene_id, "shot_id": f"s{scene_id:03d}_sh{shot.number:02d}",
            "segment": 2 if resumed and shot.start_frame / frame_rate < source_start else 1,
            "start_seconds": round(playback_start, 6), "end_seconds": round(end, 6),
            "scene_start_seconds": round(left, 6), "frames": round((right - left) * frame_rate),
            "asset": path.name, "framing": framing,
            **({"visual_id": shot.intent["visual_id"]} if shot.intent and "visual_id" in shot.intent else {}),
            "visual_type": shot.card["type"] if shot.card else "artwork",
            **({"evidence": [row["evidence"] for row in shot.card["rows"]]} if shot.card else {}),
            "timing": shot.alignment,
            **({"sentence": shot.sentence_index + 1} if shot.sentence_index is not None else {}),
            **({"anchor": shot.anchor} if shot.anchor else {}),
            **({"intent_id": shot.intent["shot_id"], "beat_id": shot.intent["beat_id"]}
               if shot.intent and "beat_id" in shot.intent else {}),
        }
