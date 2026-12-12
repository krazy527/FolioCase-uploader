"""Share phrase timing between long-video SRT, Short captions, and visual cuts."""

import re
import textwrap
from dataclasses import dataclass


@dataclass(frozen=True)
class Caption:
    text: str
    start: float
    end: float


def speech_sentences(text):
    sentences = re.findall(
        r""".+?(?:(?:\.{3,}|…+|[।!?]+|\.(?=\s|[”’"')]|$))[”’"')]*|$)""",
        " ".join(text.split()),
    )
    return [sentence.strip() for sentence in sentences if any(char.isalnum() for char in sentence)]


def measured_sentence_start(sentences, index, duration, pauses):
    """Match a sentence boundary to an unambiguous measured pause in final speech time."""
    if not 0 <= index < len(sentences) or duration <= 0:
        return None
    leading = next((end for start, end in pauses if start <= .04 and end < duration / 2), 0.0)
    if index == 0:
        return leading
    trailing = next((start for start, end in reversed(pauses) if end >= duration - .04 and start > duration / 2), duration)
    internal = [(start, end) for start, end in pauses if leading < start < end < trailing]
    total = trailing - leading - sum(end - start for start, end in internal)
    if total <= 0:
        return None
    weights = [sum(max(2, sum(char.isalnum() for char in word)) for word in sentence.split()) for sentence in sentences]
    rate = total / sum(weights)
    expected = rate * sum(weights[:index])
    tolerance = min(1.1, max(.45, total * .035))
    candidates = []
    removed = 0.0
    for start, end in internal:
        distance = abs(start - leading - removed - expected)
        if distance <= tolerance:
            candidates.append((distance, end))
        removed += end - start
    candidates.sort()
    if not candidates or (len(candidates) > 1 and candidates[1][0] - candidates[0][0] < .16):
        return None
    return candidates[0][1]


def caption_phrases(text, *, short=False):
    word_limit, char_limit = (5, 42) if short else (9, 64)
    phrases = []
    for sentence in speech_sentences(text):
        words = sentence.split()
        chunk = []
        for index, word in enumerate(words):
            proposed = " ".join([*chunk, word])
            if chunk and (len(chunk) >= word_limit or len(proposed) > char_limit
                          or wrap_caption(proposed, short=short).count("\n") > 1):
                phrases.append(" ".join(chunk))
                chunk = []
            chunk.append(word)
            if len(chunk) >= 3 and word.endswith((",", ":", "—", "–")) and len(words) - index > 2:
                phrases.append(" ".join(chunk))
                chunk = []
        if chunk:
            phrases.append(" ".join(chunk))
    return phrases


def timed_captions(text, duration, pauses=(), *, short=False):
    phrases = caption_phrases(text, short=short)
    if not phrases or duration <= 0:
        return []

    silences = [(max(0.0, start), min(duration, end)) for start, end in pauses if start < duration and end > 0]
    start = next((end for left, end in silences if left <= .04 and end < duration / 2), 0.0)
    end = next((left for left, right in reversed(silences) if right >= duration - .04 and left > duration / 2), duration)
    internal = [(left, right) for left, right in silences if start < left < right < end]
    spoken = end - start - sum(right - left for left, right in internal)
    weights = [sum(max(2, sum(char.isalnum() for char in word)) for word in value.split()) for value in phrases]
    total_weight = sum(weights)
    min_span = min(.48, (end - start) / (len(phrases) + 1))
    current, progress = start, 0
    cues = []
    for index, (phrase, weight) in enumerate(zip(phrases[:-1], weights[:-1], strict=True), start=1):
        progress += weight
        estimate = start + spoken * progress / total_weight
        for left, right in internal:
            if left <= estimate:
                estimate += right - left
            else:
                break
        lower = current + min_span
        upper = end - (len(phrases) - index) * min_span
        boundary = max(lower, min(upper, estimate))
        pause = min(
            ((left, right) for left, right in internal if lower <= (left + right) / 2 <= upper
             and abs((left + right) / 2 - estimate) <= (.9 if phrase.endswith(("।", ".", "?", "!", ",")) else .36)),
            key=lambda span: abs(sum(span) / 2 - estimate), default=None,
        )
        if pause:
            left, right = pause
            boundary = (left + right) / 2
            if right - left >= .48 and lower <= left + .08 and right - .06 <= upper:
                cues.append(Caption(phrase, current, left + .08))
                current = right - .06
                continue
        cues.append(Caption(phrase, current, boundary))
        current = boundary
    cues.append(Caption(phrases[-1], current, end))
    return cues


def wrap_caption(text, *, short=False):
    width = 25 if short else 38
    lines = textwrap.wrap(text, width=width, break_long_words=False, break_on_hyphens=False)
    if len(lines) == 2:
        breaks = [index for index, char in enumerate(text)
                  if char == " " and max(index, len(text) - index - 1) <= width]
        if breaks:
            boundary = min(breaks, key=lambda index: abs(index - len(text) / 2))
            return text[:boundary] + "\n" + text[boundary + 1:]
    return "\n".join(lines)


def short_cut_points(duration, captions):
    """Place most reframes near a phrase boundary while leaving room for the last beat."""
    cuts = [0.0]
    while duration - cuts[-1] > 5.3:
        current = cuts[-1]
        target = min(current + 3.8, duration - 1.65)
        boundary = min(
            (cue.start for cue in captions if current + 2.25 <= cue.start <= min(current + 5, duration - 1.5)),
            key=lambda start: abs(start - target), default=target,
        )
        cuts.append(boundary)
    return [*cuts, duration]
