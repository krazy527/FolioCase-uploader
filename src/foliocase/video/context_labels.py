"""Small, narration-grounded time and place labels for artwork shots."""

import hashlib
import json
import math
import random
import re
import unicodedata
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path

from PIL import ImageFont

from foliocase.video.documentary_cards import DATE, DEVANAGARI, ISO_DATE, card_font, clean, date_keys
from foliocase.drafting.episode_opening import DISCLOSURE_COPY
from foliocase.artwork.scene_direction import anchor_offset
from foliocase.video.visual_pacing import spoken_tokens


CONTEXT_LABEL_VERSION = 3
CONTEXT_LABEL_GUIDANCE = """
Add context_labels to a scene when a small on-screen note would help viewers locate an event or
follow a jump in time or place. Each item has anchor (3-9 consecutive words copied uniquely from
the spoken sentence) and time and/or place. Copy each supplied value verbatim from that same
sentence, with its time relationship intact. A date, year, era, relative jump, city, or country
can work. If both are significant and spoken together, include both in one item. Keep names
and dates in the script in which the narrator speaks them. A repeated detail, a passing mention
or a number that measures something else does not need a label. Add at most two useful items
per scene. Omit the field when a note would add no context. Use fictional context only inside
the clearly identified story or example; do not infer unstated dates or locations.
""".strip()

MAX_LONG_LABELS = 24
MAX_SHORT_LABELS = 5
CORNER = {"disclaimer": "top_left", "character": "bottom_left", "source": "bottom_left",
          "stat": "top_right", "time_place": "bottom_left"}
PRIORITY = {"disclaimer": 0, "character": 1, "source": 2, "stat": 3, "time_place": 4}
OPPOSITE_CORNERS = {"bottom_left", "top_right"}
LABEL_LEAD = .08
MIN_HOLD = 1.55
# Time and place labels type in key by key, each key with its own typewriter tap.
TYPE_DELAY = .14  # the strip appears first, then typing starts
TYPE_STEP = .085  # seconds per typed letter (a Devanagari akshara counts as one key)
TYPE_MAX = 1.5  # long labels type faster rather than longer
TYPE_MIN_HOLD = 1.0  # the finished label stays readable at least this long
ABSOLUTE_DATE = re.compile(DATE.pattern, re.I)
RELATIVE = re.compile(
    r"(?<!\w)(?:\d{1,3}|a|one|two|three|four|five|six|seven|eight|nine|ten|twenty|"
    r"एक|दो|तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस|बीस)\s+"
    r"(?:years?|months?|days?|weeks?|decades?|साल|वर्ष|दशक|महीने|महीना|दिन|हफ़्ते|हफ्ते)\s+"
    r"(?:ago|earlier|later|पहले|बाद)(?!\w)", re.I,
)
ERA_YEAR = re.compile(
    r"(?<!\w)(?:(?:before|after|around|since|by|year|from|between|the early|the late|early|late|सन|सन्|वर्ष)\s+)?"
    r"(?:1[5-9]|20|21)\d{2}(?:s|(?:\s*(?:-|—|-|से|\bto\b|\band\b)\s*(?:1[5-9]|20|21)\d{2}(?:\s+तक)?)|"
    r"(?:\s+(?:से पहले|के बाद|के आसपास|तक|का दशक|के दशक में)))?(?!\w)", re.I,
)
YEAR_CONTEXT = re.compile(r"(?:\b(?:in|during|since|before|after|by|year|from)\s*|(?:सन|सन्|वर्ष)\s*)$", re.I)
HINDI_YEAR_CONTEXT = re.compile(r"^\s*(?:में|को|से|तक|के दौरान)(?:\s|।|,|$)")
COUNT_FOLLOWING = re.compile(
    r"^\s*(?:%|dollars?\b|people\b|units?\b|tests?\b|copies\b|employees?\b|votes?\b|"
    r"samples?\b|patients?\b|रुपये|रुपए|लोग|कर्मचारी|नमूने|प्रतिशत|जाँचें)", re.I,
)
KNOWN_PLACES = (
    "the United States", "United States", "United Kingdom", "New York", "Silicon Valley", "Palo Alto",
    "San Francisco", "California", "Arizona", "Washington", "New Delhi", "New Jersey", "Los Angeles",
    "London", "Paris", "Tokyo", "Mumbai", "Delhi", "Bengaluru", "Kolkata", "Chennai", "Hyderabad",
    "India", "USA", "UK", "France", "Germany", "Japan", "Russia", "China", "Singapore", "Canada",
    "Australia", "अमेरिका", "भारत", "नई दिल्ली", "दिल्ली", "मुंबई", "बेंगलुरु", "लंदन", "पेरिस",
    "टोक्यो", "जापान", "चीन", "रूस", "पालो आल्टो", "कैलिफ़ोर्निया", "कैलिफोर्निया",
)
PLACE = re.compile(r"(?<!\w)(?:" + "|".join(map(re.escape, sorted(KNOWN_PLACES, key=len, reverse=True))) + r")(?!\w)",
                   re.I)
PLACE_PREFIX = re.compile(r"\b(?:in|at|to|across|outside|inside|from|near|back in)\s*$", re.I)
PLACE_SUFFIX = re.compile(r"^\s+(?:में|की|के|से|तक|पहुँचे|पहुंचे|जाएँ|गए)(?:\s|।|,|$)")
DATE_PREFIX = re.compile(r"\b(?:before|after|around|by|since)\s+$", re.I)
DATE_SUFFIX = re.compile(r"^\s+(?:से पहले|के बाद|के आसपास|तक)(?=\s|[।,.!?]|$)")
PLACE_DATE = re.compile(r"^\s*,\s*(?:1[5-9]|20|21)\d{2}\b")


def folded(text):
    return unicodedata.normalize("NFC", text).casefold()


def phrase_positions(sentence, phrase):
    return list(re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", sentence))


def time_phrases(sentence):
    occupied = []
    for matcher in (RELATIVE, ISO_DATE, ABSOLUTE_DATE, ERA_YEAR):
        for match in matcher.finditer(sentence):
            left, right = match.span()
            if matcher in (ABSOLUTE_DATE, ISO_DATE):
                if not date_keys(match[0]):
                    continue
                if prefix := DATE_PREFIX.search(sentence[:left]):
                    left = prefix.start()
                if suffix := DATE_SUFFIX.match(sentence[right:]):
                    right += suffix.end()
            if any(left < end and right > start for start, end in occupied):
                continue
            value = sentence[left:right]
            if matcher is ERA_YEAR:
                bare = value.isdecimal()
                before, after = sentence[:left], sentence[right:]
                if COUNT_FOLLOWING.match(after) and (bare or folded(value).startswith("around ")):
                    continue
                place_year = any(PLACE_DATE.match(sentence[place.end():]) for place in PLACE.finditer(before))
                if bare and not (YEAR_CONTEXT.search(before) or HINDI_YEAR_CONTEXT.match(after) or place_year):
                    continue
            occupied.append((left, right))
            yield value, left


def place_phrases(sentence):
    for match in PLACE.finditer(sentence):
        left, right = match.span()
        if (PLACE_PREFIX.search(sentence[:left]) or PLACE_SUFFIX.match(sentence[right:])
                or PLACE_DATE.match(sentence[right:])):
            yield match[0], left


@dataclass(frozen=True)
class ContextCue:
    sentence: int
    offset: int
    time: str = ""
    place: str = ""
    origin: str = "script"

    @property
    def text(self):
        result = ", ".join(filter(None, (self.place, self.time)))
        return result[:1].upper() + result[1:]


def authored_context(scene, sentences):
    """Return exact matches in the final narration. Invalid author cues leave inference available."""
    cues = scene.get("context_labels")
    if not isinstance(cues, list):
        return []
    results = []
    for raw in cues[:2]:
        if not isinstance(raw, dict):
            continue
        anchor = clean(raw.get("anchor"), 120)
        if anchor_offset(scene["narration"], anchor) is None:
            continue
        for index, sentence in enumerate(sentences):
            if anchor_offset(sentence, anchor) is None:
                continue
            time, place = clean(raw.get("time"), 38), clean(raw.get("place"), 34)
            supported_times = [value for value, _ in time_phrases(sentence)]
            # A bare year may be selected from an explicitly temporal phrase, but
            # a qualified date or era must keep the qualifier in the label.
            if time and time not in supported_times:
                reason = re.fullmatch(r"(?:year|सन|सन्|वर्ष)\s+(\d{4})", time, flags=re.I)
                if not reason or reason[1] not in supported_times:
                    time = ""
            if place and not any(char.isalpha() for char in place):
                place = ""
            matches = [phrase_positions(sentence, value) for value in (time, place) if value]
            if not matches or any(len(found) != 1 for found in matches) or len(time) + len(place) > 59:
                continue
            results.append(ContextCue(index, max(found[0].start() for found in matches), time, place))
            break
    return results


def context_candidates(scene, sentences):
    authored = authored_context(scene, sentences)
    authored_indices = {cue.sentence for cue in authored}
    automatic = []
    for index, sentence in enumerate(sentences):
        if index in authored_indices:
            continue
        times, places = list(time_phrases(sentence)), list(place_phrases(sentence))
        if len(times) > 1 or len(places) > 1 or not (times or places):
            # Multiple dates or places in one sentence need an explicit editorial cue.
            continue
        time, time_offset = times[0] if times else ("", 0)
        place, place_offset = places[0] if places else ("", 0)
        if len(time) + len(place) <= 59:
            automatic.append(ContextCue(index, max(time_offset, place_offset), time, place, "inferred"))
    return sorted([*authored, *automatic], key=lambda cue: (cue.sentence, cue.offset))


def cue_start(cue, speech):
    tokens = [list(spoken_tokens(line)) for line in speech.sentences]
    index_in_sentence = sum(end <= cue.offset for _, _, end in tokens[cue.sentence])
    index = sum(len(row) for row in tokens[:cue.sentence]) + index_in_sentence
    if speech.words and index < len(speech.words):
        return speech.words[index][1], "word_alignment"
    if not index_in_sentence and cue.sentence in speech.starts:
        return speech.starts[cue.sentence], "measured_sentence"
    for caption in speech.captions(0, len(speech.sentences), 0, speech.duration):
        count = len(list(spoken_tokens(caption.text)))
        if index < count:
            return caption.start + (caption.end - caption.start) * index / count, "estimated_phrase"
        index -= count
    return None, None


def badges_can_share(first, second):
    return ({first["corner"], second["corner"]} == OPPOSITE_CORNERS and first["kind"] != second["kind"]
            and not any(first.get(key) and first[key] == second.get(key) for key in ("source_id", "reference")))


def overlapping(left, right, row):
    return left < row["end_seconds"] and row["start_seconds"] < right


def plan_context_labels(scene, speech, *, start, previous, limit, blocked=(), cut=None, frame_rate=25,
                        editorial=(), disclosure=None):
    """Select small captions over artwork, with one corner by default and at most one opposite pair."""
    labels = []
    if disclosure:
        end = min(speech.duration, cut if cut is not None else speech.duration, 3.4)
        labels.append({"kind": "disclaimer", "origin": "story_disclosure", "disclosure": disclosure,
                       "text": DISCLOSURE_COPY[disclosure], "language": "hi", "corner": "top_left",
                       "alignment": "scene_start", "scene_id": scene["scene_id"],
                       "start_seconds": 0.0, "end_seconds": round(end, 6)})
    candidates = [
        (cue, {"kind": "time_place", "origin": cue.origin, "time": cue.time, "place": cue.place})
        for cue in context_candidates(scene, speech.sentences)
    ]
    candidates.extend((cue, cue.details) for cue in editorial)
    candidates.sort(key=lambda entry: (PRIORITY[entry[1]["kind"]], entry[0].sentence, entry[0].offset))
    for cue, data in candidates:
        if len(labels) >= 4 or len(previous) + len(labels) >= limit:
            break
        kind = data["kind"]
        art_start, art_end = getattr(cue, "artwork_start", None), getattr(cue, "artwork_end", None)
        if art_start is None:
            seconds, timing = cue_start(cue, speech)
        else:
            seconds, timing = art_start, "artwork"
        if seconds is None:
            continue
        begin = max(0, math.floor((seconds - LABEL_LEAD) * frame_rate) / frame_rate)
        if art_start is not None:
            begin = art_start
        # Close to a bumper, prefer the clean first frame of the resumed artwork.
        if cut is not None and seconds >= cut > begin:
            begin = cut
        end = min(speech.duration, begin + max(2.85, min(4.25, 1.55 + len(cue.text) / 18)))
        if art_end is not None:
            end = min(end, art_end)
        if cut is not None and begin < cut:
            end = min(end, cut)
        for left, right in blocked:
            if left <= begin < right:
                end = begin
                break
            if begin < left < end:
                end = left
        end = math.floor(end * frame_rate) / frame_rate
        if end - begin < max(MIN_HOLD, len(cue.text) / 25 + .55):
            continue
        same_kind = [(row, row["end_seconds"]) for row in previous if row.get("kind", "time_place") == kind]
        same_kind.extend((row, start + row["end_seconds"]) for row in labels if row["kind"] == kind)
        if kind == "character" and any(row.get("identity") == data["identity"] for row, _ in same_kind):
            continue
        if kind in ("source", "time_place") and any(
            folded(cue.text) in folded(row["text"]) and 0 <= start + begin - finish < 75
            for row, finish in same_kind
        ):
            continue
        if kind == "time_place" and any(abs(start + begin - finish) < 3.2 for _, finish in same_kind):
            continue
        row = {**data, "scene_id": scene["scene_id"], "text": cue.text, "corner": CORNER[kind],
               "language": "hi" if DEVANAGARI.search(cue.text) else "en", "alignment": timing,
               "start_seconds": round(begin, 6), "end_seconds": round(end, 6)}
        active = [existing for existing in labels if overlapping(begin, end, existing)]
        if any(not badges_can_share(row, existing) for existing in active):
            continue
        labels.append(row)
    return sorted(labels, key=lambda label: (label["start_seconds"], PRIORITY[label["kind"]]))


def chapter_overlay_window(duration, labels, *, blocked=(), cut=None):
    """Fit the existing chapter lower-third around higher-priority spoken badges."""
    chapter = {"corner": "bottom_left", "kind": "chapter"}
    occupied = [(row["start_seconds"], row["end_seconds"]) for row in labels if not badges_can_share(chapter, row)]
    occupied.extend(blocked)
    # Keep the lower-third out of the bumper gap and off full-frame inserts.
    starts = [0.0, *(right + .12 for _, right in occupied)]
    if cut is not None:
        starts.append(cut + .08)
    for begin in sorted(starts):
        if begin > 8 or any(left <= begin < right for left, right in occupied):
            continue
        end = min(duration, begin + 3.5, *(left for left, _ in occupied if left > begin))
        if cut is not None and begin < cut:
            end = min(end, cut)
        if end - begin >= min(1.75, duration):
            return begin, end
    return None


def typing_units(text):
    """Keys of a typed label: a letter or space, with Devanagari vowel signs and conjuncts kept on their letter."""
    units = []
    for char in text:
        joins = units and (unicodedata.category(char) in ("Mn", "Mc") or char in "\u200c\u200d"
                           or units[-1].endswith("\u094d"))
        if joins:
            units[-1] += char
        else:
            units.append(char)
    return units


def typing_times(label):
    """Seconds after the label's start at which each key lands, shared by the animation and its taps."""
    units = typing_units(label["text"])
    available = label["end_seconds"] - label["start_seconds"] - TYPE_DELAY - TYPE_MIN_HOLD
    total = max(.2, min(TYPE_MAX, len(units) * TYPE_STEP, available))
    step = total / max(1, len(units))
    return [round(TYPE_DELAY + step * index, 3) for index in range(len(units))]


def ass_clock(seconds):
    units = round(seconds * 100)
    minutes, within = divmod(units, 6000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours}:{minutes:02d}:{within // 100:02d}.{within % 100:02d}"


def write_context_ass(path, labels, *, short=False):
    width, height = (720, 1280) if short else (1280, 720)
    size, strip_height = (32, 52) if short else (34, 54)
    header = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {width}
PlayResY: {height}
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Label,DejaVu Sans,{size},&H00E9F1FA,&H00E9F1FA,&H001C1820,&H001C1820,-1,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    events = []

    def add(layer, start, stop, markup):
        if stop > start:
            events.append(f"Dialogue: {layer},{ass_clock(start)},{ass_clock(stop)},Label,,0,0,0,,{markup}")

    for label in labels:
        start, end = label["start_seconds"], label["end_seconds"]
        message = label["text"].replace("{", "(").replace("}", ")").replace("\\", "／")
        hindi = label["language"] == "hi"
        # Estimate the starting size, then scale exceptionally long labels into a one-line safe area.
        try:
            # libass sizes glyphs to its line box. Keep some extra room for font fallback.
            text_width = math.ceil(.90 * card_font(size, True, hindi).getlength(message))
        except (OSError, ValueError):
            text_width = math.ceil(ImageFont.truetype("DejaVuSans-Bold.ttf", size).getlength(message) * 1.12)
        corner = label.get("corner", "bottom_left")
        safe_width = (165 if short else 260) if corner == "speaker_right" else (420 if short else 520)
        ratio = min(100, math.floor(100 * safe_width / max(1, text_width)))
        panel_width = min(safe_width, round(text_width * ratio / 100)) + 40
        edge = 48 if short else 74
        right = width - (91 if short else edge)
        left = right - panel_width if corner in {"top_right", "speaker_right", "watermark"} else edge
        if corner == "watermark":
            top = 23
        elif corner == "speaker_right":
            # Just above the portrait: Short 655 px from the top, Long on the bottom edge at 414 px.
            top = 597 if short else 343
        else:
            top = (178 if short else 76) if corner.startswith("top") else (980 if short else 560)
        pos = rf"\an7\pos({left},{top})"
        add(0, start, end, "{" + pos + r"\fad(65,160)\1c&H251B21&\1a&H16&\p1}"
            + f"m 0 0 l {panel_width} 0 {panel_width} {strip_height} 0 {strip_height}" + r"{\p0}")
        add(1, start, end, "{" + pos + r"\fad(65,160)\1c&H6952E9&\p1}"
            + f"m 0 0 l 4 0 4 {strip_height} 0 {strip_height}" + r"{\p0}")
        font = "Noto Sans Devanagari" if hindi else "DejaVu Sans"
        x, y = left + 20, top + (8 if hindi else 7)
        text_style = rf"\an7\pos({x},{y})\fn{font}\fscx{ratio}"
        if label.get("kind", "time_place") != "time_place":
            add(2, start, end, "{" + text_style + r"\fad(90,160)}" + message)
            continue
        # Typewriter: each key reveals the shaped line up to that letter, so Hindi vowel marks stay attached, and a
        # cursor sits at the typing edge until the line is complete.
        units = typing_units(message)
        times = [start + at for at in typing_times({**label, "text": message})]
        try:
            measure = card_font(size, True, hindi).getlength
        except (OSError, ValueError):
            measure = ImageFont.truetype("DejaVuSans-Bold.ttf", size).getlength
        edges, typed = [], ""
        for unit in units:
            typed += unit
            edges.append(x + math.ceil(.90 * measure(typed) * ratio / 100) + 2)
        cursor_top, cursor_height = top + 11, strip_height - 22
        for index, at in enumerate(times):
            stop = times[index + 1] if index + 1 < len(times) else at + .16
            markup = "{" + text_style + rf"\clip({x - 2},{top},{edges[index]},{top + strip_height})" + "}" + message
            add(2, at, stop, markup)
            add(3, at, stop, "{" + rf"\an7\pos({edges[index] + 2},{cursor_top})" + r"\1c&HE9F1FA&\p1}"
                + f"m 0 0 l 3 0 3 {cursor_height} 0 {cursor_height}" + r"{\p0}")
        add(2, times[-1] + .16 if times else start, end, "{" + text_style + r"\fad(0,150)}" + message)
    Path(path).write_text(header + "\n".join(events) + "\n", encoding="utf-8")


def label_sound(path, kind, rate, *, keys=None, text=""):
    """Quiet local foley: typewriter key taps at ``keys`` (seconds), or a pencil stroke."""
    if kind == "typewriter":
        write_typewriter(path, rate, keys or [.025, .117, .219, .343], typing_units(text) if text else ())
        return
    rng = random.Random(kind)
    samples = array("h")
    filtered = 0.0
    for index in range(round(rate * .43)):
        seconds = index / rate
        noise = rng.uniform(-1, 1)
        filtered = .7 * filtered + .3 * noise
        stroke = (seconds * 9.4) % 1
        level = .75 * (noise - filtered) * math.sin(math.pi * stroke) ** 2
        envelope = min(1, seconds / .016, (.43 - seconds) / .052)
        samples.append(round(820 * envelope * level))
    with wave.open(str(path), "wb") as track:
        track.setparams((1, 2, rate, 0, "NONE", ""))
        track.writeframes(samples.tobytes())


def write_typewriter(path, rate, keys, units=()):
    """One mechanical tap per key: a short click, a type-bar ping and a body thud; a space is a softer thud."""
    rng = random.Random("|".join(units) or "typewriter")
    length = (keys[-1] if keys else 0) + .12
    frames = [0.0] * round(rate * length)
    for index, at in enumerate(keys):
        space = index < len(units) and not units[index].strip()
        ping = rng.uniform(1700, 2600)
        level = rng.uniform(.82, 1.0) * (.45 if space else 1.0)
        filtered = 0.0
        begin = round(at * rate)
        for offset in range(min(round(.07 * rate), len(frames) - begin)):
            seconds = offset / rate
            noise = rng.uniform(-1, 1)
            filtered = .6 * filtered + .4 * noise
            click = filtered * math.exp(-seconds / .0035)
            bar = .0 if space else .42 * math.sin(math.tau * ping * seconds) * math.exp(-seconds / .012)
            thud = .55 * math.sin(math.tau * (130 if space else 175) * seconds) * math.exp(-seconds / .022)
            frames[begin + offset] += level * (click + bar + thud)
    samples = array("h", (round(max(-1., min(1., value)) * 1100) for value in frames))
    with wave.open(str(path), "wb") as track:
        track.setparams((1, 2, rate, 0, "NONE", ""))
        track.writeframes(samples.tobytes())


def schedule_label_sounds(labels, work_dir, rate, *, limit, occupied=()):
    """A typewriter tap for every typed key of a time or place label, in sync with its animation."""
    effects = []
    for label in labels:
        start = label["start_seconds"]
        if label.get("kind", "time_place") != "time_place":
            continue
        if len(effects) >= limit or any(left - .65 <= start <= right + .65 for left, right in occupied):
            continue
        if effects and start - effects[-1][1] < 7:
            continue
        keys = typing_times(label) if "end_seconds" in label and label.get("text") else None
        name = "context_typewriter.wav" if keys is None else "context_typewriter_" + hashlib.sha256(
            json.dumps([label["text"], keys], ensure_ascii=False).encode()).hexdigest()[:12] + ".wav"
        path = Path(work_dir, name)
        try:
            if not path.is_file():
                label_sound(path, "typewriter", rate, keys=keys, text=label.get("text", ""))
            with wave.open(str(path), "rb") as track:
                length = track.getnframes() / track.getframerate()
        except (OSError, wave.Error):
            continue
        effects.append((str(path), start, round(length, 3)))
        label["sound"] = "typewriter"
    return effects
