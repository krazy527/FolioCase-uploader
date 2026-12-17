"""Validate source-backed inserts and render their typography locally."""

import hashlib
import json
import math
import re
import unicodedata
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont, features

from foliocase.video.caption_timing import speech_sentences
from foliocase.artwork.scene_direction import sentence_anchor_index


CARD_GUIDANCE = """
For a few especially clear sourced narration beats, optionally add one documentary_card to the
scene JSON. Use at most three per writing pass. Fields: type (stat, quote, timeline, comparison),
anchor (3-9 exact words copied from the start of the spoken sentence), sentences (1-3 consecutive
spoken sentences starting at the anchor), and rows. Each row needs source_id and passage, one
entire short source excerpt or a complete sentence from it copied verbatim. Check its scope.
Use one row for stat or quote, 1-3 chronological rows for timeline, and two separately sourced
rows for comparison. Stat: label (exact words from passage) and value (number with its currency,
unit and qualifier together as written). Quote: quote (exact short quote in passage; the production
renderer uses the supplied source reference for attribution). Timeline: value (date as written)
and label (exact event words from passage). Comparison: label (exact and distinct words for what
each side measures); optionally value (number and units as written); use a passage that supports
that side. Use only material that matters to this book and the same spoken beat. Say the actual
figures with units, dates, or short quote in the selected narration, followed by a Hindi explanation
when useful. Use digits for figures and dates. Figures for both sides need independent support even
if the same source covers both. Keep how a figure was reported, estimated or qualified. Omit the
card if evidence is incomplete, outside scope, or the planned beat is an illustrative example.
""".strip()

TEMPLATE_VERSION = 1
SHORT_STORYBOARD_FILE = "short_timed_storyboard.json"
MAX_LONG_CARDS = 6
MAX_SHORT_CARDS = 2
FRAME_SIZES = {"wide": (1280, 720), "vertical": (720, 1280)}
HEADINGS = {
    "stat": ("THE FIGURE", "आँकड़ा"), "quote": ("SOURCE QUOTE", "स्रोत से उद्धरण"),
    "timeline": ("TIMELINE", "घटनाक्रम"), "comparison": ("THE COMPARISON", "तुलना"),
}
NO_CARD_BASIS = {"illustrative", "metaphor", "fictional_scene"}
NUMBER = re.compile(r"(?<![\w.])(?:\d[\d,]*\d|\d)(?:\.\d+)?(?!\w)")
MONTHS = {
    name: month for month, names in enumerate((
        ("january", "jan", "जनवरी"), ("february", "feb", "फ़रवरी", "फरवरी"), ("march", "mar", "मार्च"),
        ("april", "apr", "अप्रैल"), ("may", "मई"), ("june", "jun", "जून"), ("july", "jul", "जुलाई"),
        ("august", "aug", "अगस्त"), ("september", "sep", "sept", "सितंबर", "सितम्बर"),
        ("october", "oct", "अक्टूबर"), ("november", "nov", "नवंबर", "नवम्बर"),
        ("december", "dec", "दिसंबर", "दिसम्बर"),
    ), 1) for name in names
}
MONTH_PATTERN = "|".join(sorted(MONTHS, key=len, reverse=True))
DATE = re.compile(rf"(?<!\w)(?:\d{{1,2}}\s+)?(?:{MONTH_PATTERN})(?!\w)\s+(?:\d{{1,2}},?\s+)?[12]\d{{3}}")
ISO_DATE = re.compile(r"(?<!\w)([12]\d{3})-(\d{2})-(\d{2})(?!\w)")
QUALIFIERS = re.compile(
    r"\b(?:almost|around|about|approximately|circa|roughly|at least|at most|more than|less than|"
    r"over|under|up to|nearly|at a reported|estimated at|reported at|between)\s*$"
    r"|(?:लगभग|करीब|क़रीब|कम से कम|अधिकतम)\s*$",
    re.IGNORECASE,
)
NEGATED_FIGURE = re.compile(r"\b(?:not|never|incorrect|false|denied|unverified)\b|n['’]t\b|नहीं", re.IGNORECASE)
QUALIFIER_EQUIVALENTS = (
    ("about", "around", "approximately", "roughly", "circa", "लगभग", "करीब", "क़रीब"),
    ("almost", "nearly", "लगभग", "करीब", "क़रीब"),
    ("at least", "कम से कम"), ("at most", "up to", "अधिकतम", "तक"),
    ("more than", "over", "से अधिक", "से ज़्यादा", "से ज्यादा"),
    ("less than", "under", "से कम"), ("between", "के बीच"),
    ("at a reported", "reported at", "estimated at", "reportedly", "बताई", "बताया", "अनुमान"),
)
NUMERIC_UNIT = re.compile(r"[%$€£₹]|[^\W\d_]", re.UNICODE)
UNIT_GROUPS = (
    ("billion", "अरब"), ("million", "मिलियन"), ("crore", "करोड़", "करोड"), ("lakh", "लाख"),
    ("percent", "percentage", "प्रतिशत", "फ़ीसदी", "फीसदी", "%"),
    ("dollars", "dollar", "usd", "डॉलर", "$"), ("rupees", "rupee", "inr", "रुपये", "रुपए", "रुपया", "₹"),
    ("tests", "test", "जाँचें", "जाँच", "जांच"), ("samples", "sample", "नमूने", "नमूना"),
    ("milliliters", "millilitres", "ml", "मिलीलीटर"), ("patients", "patient", "मरीज़ों", "मरीज़", "मरीज"),
    ("people", "persons", "लोग"), ("years", "year", "साल", "वर्ष"), ("days", "day", "दिन"),
    ("stores", "store", "दुकानें", "दुकान"), ("times", "time", "गुना", "बार"),
)
UNIT_CANON = {alias: names[0] for names in UNIT_GROUPS for alias in names}
DEVANAGARI = re.compile(r"[\u0904-\u0939]")


def clean(value, maximum):
    if not isinstance(value, str):
        return ""
    stripped = " ".join(value.split())
    if len(stripped) > maximum or any(unicodedata.category(char) in {"Cc", "Cf"} and char not in "\u200c\u200d"
                                       for char in stripped):
        return ""
    return stripped


def normalized(value):
    value = unicodedata.normalize("NFC", value).casefold()
    return "".join(str(unicodedata.decimal(char)) if char.isdecimal() else char for char in value)


def contains(text, phrase):
    return bool(phrase and re.search(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", text))


def source_passage(source, passage):
    excerpt = clean(source.get("excerpt"), 1000)
    sentences = speech_sentences(excerpt)
    return passage == excerpt or any(passage == " ".join(sentences[start:stop])
                                     for start in range(len(sentences)) for stop in range(start + 1, len(sentences) + 1))


def source_attribution(reference):
    label = reference.split("https://", 1)[0].split("http://", 1)[0].strip(" —-;-")
    return label or reference


def date_keys(value):
    value = normalized(value)
    dates = []
    for match in DATE.finditer(value):
        phrase = match[0]
        month = next((MONTHS[token] for token in phrase.split() if token in MONTHS), None)
        numbers = [int(item) for item in re.findall(r"\d+", phrase)]
        day, year = (numbers[0], numbers[-1]) if len(numbers) == 2 else (0, numbers[-1])
        if (len(numbers) < 2 or day > 0) and month and 0 <= day <= 31:
            # Reject impossible dates without interpreting month-only dates as the first day.
            try:
                date(year, month, day or 1)
            except ValueError:
                continue
            dates.append((year, month, day))
    for match in ISO_DATE.finditer(value):
        parts = tuple(map(int, match.groups()))
        try:
            date(*parts)
        except ValueError:
            continue
        dates.append(parts)
    remainder = ISO_DATE.sub(" ", DATE.sub(" ", value))
    dates.extend((int(year), 0, 0) for year in re.findall(r"(?<!\w)[12]\d{3}(?!\w)", remainder))
    return dates


def value_parts(text):
    return [item[0].replace(",", "") for item in NUMBER.finditer(normalized(text))]


def dates_event(passage, value):
    for match in re.finditer(r"(?<!\w)" + re.escape(value) + r"(?!\w)", passage):
        before, after = passage[:match.start()], passage[match.end():]
        if (re.search(r"\b(?:in|on|during)\s+$", before) or
                re.match(r"\s+(?:में|को|के दौरान)(?=\W|$)", after) or
                not before.strip() and re.match(r"\s*[:—-]", after)):
            return True
    return False


def units(token_text):
    words = re.findall(r"[\w\u0900-\u097f]+|[%$€£₹]", normalized(token_text))
    return {UNIT_CANON.get(word, word) for word in words if NUMERIC_UNIT.search(word)}


def spoken_value(value, spoken):
    """Match the whole figure, including nearby units, to prevent 12 and 120 from sharing a card."""
    wanted = value_parts(value)
    if not wanted:
        return False
    value = normalized(value)
    value_numbers = list(NUMBER.finditer(value))
    prefix = value[:value_numbers[0].start()]
    expected = units(value[value_numbers[0].end():]) | (units(prefix) & {"dollars", "rupees", "€", "£"})
    if not expected:
        return False
    expected -= {"and", "to", "और", "से", "तक"}
    qualifiers = [aliases for aliases in QUALIFIER_EQUIVALENTS if any(contains(prefix, word) for word in aliases)]
    for sentence in speech_sentences(spoken):
        sentence = normalized(sentence)
        candidates = list(NUMBER.finditer(sentence))
        for index in range(len(candidates) - len(wanted) + 1):
            group = candidates[index:index + len(wanted)]
            if [part[0].replace(",", "") for part in group] != wanted:
                continue
            next_start = candidates[index + len(wanted)].start() if index + len(wanted) < len(candidates) else len(sentence)
            nearby = sentence[max(0, group[0].start() - 1):min(next_start, group[-1].end() + 36)]
            context = sentence[max(0, group[0].start() - 30):min(next_start, group[-1].end() + 20)]
            if expected <= units(nearby) and all(any(contains(context, alias) for alias in aliases) for aliases in qualifiers):
                return True
    return False


def checked_row(row, kind, sources, spoken):
    if not isinstance(row, dict):
        return None
    source_id = clean(row.get("source_id"), 60)
    source = sources.get(source_id)
    passage = clean(row.get("passage"), 235)
    if source is None or len(passage) < 12 or not source_passage(source, passage):
        return None
    reference = clean(source.get("reference"), 300)
    if not reference:
        return None
    evidence = {"source_id": source_id, "reference": reference, "passage": passage}
    if scope := clean(source.get("scope"), 450):
        evidence["scope"] = scope
    value, label, quote = (clean(row.get(field), size) for field, size in
                           (("value", 48), ("label", 72), ("quote", 175)))
    source_text = normalized(passage)
    spoken_text = normalized(spoken)
    source_sentences = speech_sentences(source_text)
    if kind == "quote":
        if len(quote.split()) < 3 or not contains(passage, quote) or not contains(spoken_text, normalized(quote)):
            return None
        return {"quote": quote, "attribution": source_attribution(reference), "evidence": evidence}
    if label == value or not contains(source_text, normalized(label)):
        return None
    item = {"label": label, "evidence": evidence}
    if kind == "timeline":
        dates = date_keys(value)
        dated_claim = any(dates_event(sentence, normalized(value)) and contains(sentence, normalized(label))
                          for sentence in source_sentences)
        if len(dates) != 1 or not dated_claim or dates[0] not in date_keys(spoken):
            return None
        item.update(value=value, date=dates[0])
    elif value:
        match = re.search(r"(?<!\w)" + re.escape(normalized(value)) + r"(?!\w)", source_text)
        # Each displayed figure must have its own evidence clause. This keeps a
        # side labeled "independently verified" from borrowing the reported count.
        if (not match or not spoken_value(value, spoken) or QUALIFIERS.search(source_text[:match.start()])
                or NEGATED_FIGURE.search(source_text)
                or value_parts(ISO_DATE.sub(" ", DATE.sub(" ", source_text))) != value_parts(value)
                or not any(contains(sentence, normalized(label)) and contains(sentence, normalized(value))
                           for sentence in source_sentences)):
            return None
        item["value"] = value
    elif kind != "comparison" or not contains(spoken_text, normalized(label)):
        return None
    return item


@dataclass(frozen=True)
class DocumentaryCue:
    data: dict
    sentence: int
    sentence_count: int
    hold_seconds: float


def qualify_card(scene, sources, *, narration=None):
    """Return a renderable claim only if the same evidence-backed beat is still spoken."""
    raw = scene.get("documentary_card")
    if not isinstance(raw, dict) or scene.get("visual_basis") in tuple(NO_CARD_BASIS):
        return None
    kind = raw.get("type")
    if not isinstance(kind, str) or kind not in HEADINGS:
        return None
    full = scene["narration"]
    text = full if narration is None else narration
    anchor = clean(raw.get("anchor"), 180)
    # Check uniqueness against the final long script even for a Short excerpt.
    if sentence_anchor_index(full, speech_sentences(full), anchor) is None:
        return None
    sentences = speech_sentences(text)
    index = sentence_anchor_index(text, sentences, anchor)
    count = raw.get("sentences", 1)
    rows = raw.get("rows")
    if (index is None or type(count) is not int or not 1 <= count <= 3 or index + count > len(sentences)
            or not isinstance(rows, list) or len(rows) not in (
                (1, 2, 3) if kind == "timeline" else (2,) if kind == "comparison" else (1,)
            )):
        return None
    spoken = " ".join(sentences[index:index + count])
    by_id = {source["id"]: source for source in sources if isinstance(source, dict)
             and isinstance(source.get("id"), str)}
    checked = [checked_row(row, kind, by_id, spoken) for row in rows]
    if any(row is None for row in checked):
        return None
    if kind == "comparison":
        a, b = checked
        if (normalized(a["label"]) == normalized(b["label"]) or
                a["evidence"]["passage"] == b["evidence"]["passage"]):
            return None
        # Demand a distinctly spoken numeric signature for each numeric side.
        if (a.get("value") and b.get("value") and value_parts(a["value"]) == value_parts(b["value"])
                and units(a["value"]) == units(b["value"])):
            return None
    if kind == "timeline":
        dates = [row.pop("date") for row in checked]
        if dates != sorted(set(dates)):
            return None
    data = {"type": kind, "anchor": anchor, "language": "hi" if DEVANAGARI.search(anchor) else "en", "rows": checked}
    words = sum(len((" ".join(row.get(field, "") for field in ("label", "value", "quote")).strip()
                     + " " + row["evidence"]["passage"]).split()) for row in checked)
    minimum = {"stat": 4.5, "quote": 5, "timeline": 5.5, "comparison": 6}[kind]
    return DocumentaryCue(data, index, count, max(minimum, words / 3.2 + .8))


def card_window(cue, starts, frames, fps, *, minimum_edge, bumper_frame=None):
    """Get a frame-level insert bounded by trustworthy speech and sufficient reading time."""
    needed = range(cue.sentence, cue.sentence + cue.sentence_count)
    if any(index not in starts for index in needed):
        return None
    start = math.floor(starts[cue.sentence] * fps + 1e-7)
    if cue.sentence == 0 and start <= round(.4 * fps):
        start = 0
    if bumper_frame is not None and 0 < abs(start - bumper_frame) < 2 * fps:
        if abs(start - bumper_frame) > round(.45 * fps):
            return None
        start = bumper_frame
    edge = round(minimum_edge * fps)
    if start and start < edge:
        return None
    latest = min(frames, start + round(15 * fps))
    if bumper_frame is not None and start < bumper_frame:
        latest = min(latest, bumper_frame)
    earliest = max(start + math.ceil((cue.hold_seconds + .25) * fps),
                   math.ceil((starts[needed[-1]] + 1.1) * fps))
    options = {frames, *(math.floor(seconds * fps + 1e-7) for seconds in starts.values())}
    if bumper_frame is not None and start < bumper_frame:
        options.add(bumper_frame)
    ends = [end for end in options if earliest <= end <= latest and (end == frames or frames - end >= edge)
            and (bumper_frame is None or end == bumper_frame or abs(end - bumper_frame) >= 2 * fps)]
    return (start, min(ends)) if ends else None


CREAM = "#faf1df"
MUTED = "#d5c4b5"
CRIMSON = "#ed6173"
HINDI_FONT_DIR = Path("/usr/share/fonts/truetype/noto")


@lru_cache(maxsize=256)
def card_font(size, bold, hindi):
    if hindi:
        if not features.check_feature("raqm"):
            raise ValueError("Hindi cards require Pillow with RAQM shaping.")
        fonts = (
            HINDI_FONT_DIR / f"NotoSansDevanagari-{'Bold' if bold else 'Regular'}.ttf",
            HINDI_FONT_DIR / "NotoSansDevanagari-Regular.ttf",
        )
        for path in fonts:
            if path.is_file():
                return ImageFont.truetype(str(path), size, layout_engine=ImageFont.Layout.RAQM)
        raise ValueError("Noto Sans Devanagari is unavailable.")
    return ImageFont.truetype(f"DejaVuSans{'-Bold' if bold else ''}.ttf", size)


def text_lines(draw, text, font, width):
    lines = []
    for word in text.split():
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(candidate, font=font) <= width:
            lines[-1] = candidate
        elif draw.textlength(word, font=font) <= width:
            lines.append(word)
        else:
            return None
    return lines


def text_block(draw, text, box, sizes, *, bold=False, color=CREAM):
    left, top, right, bottom = box
    for size in range(sizes[0], sizes[1] - 1, -2):
        font = card_font(size, bold, bool(DEVANAGARI.search(text)))
        lines = text_lines(draw, text, font, right - left)
        if not lines:
            continue
        ascent, descent = font.getmetrics()
        leading = max(3, size // 7)
        step = ascent + descent + leading
        if step * len(lines) - leading > bottom - top:
            continue
        for index, line in enumerate(lines):
            draw.text((left, top + index * step), line, font=font, fill=color, anchor="lt")
        return True
    return False


def card_image(data, frame):
    """Draw fixed safe areas above captions and left of the long-video overlays."""
    width, height = FRAME_SIZES[frame]
    vertical = frame == "vertical"
    image = Image.new("RGB", (width, height), "#17161c")
    draw = ImageDraw.Draw(image)
    for y in range(height):
        shade = 18 + round(12 * y / height)
        draw.line((0, y, width, y), fill=(shade + 3, shade, shade + 6))
    left, top, right, bottom = (56, 140, 620, 628) if vertical else (104, 106, 918, 524)
    draw.rounded_rectangle((left - 20, top - 20, right + 20, bottom + 14),
                           radius=18, fill="#222029", outline="#544049", width=2)
    draw.rectangle((left, top + 2, left + 40, top + 6), fill=CRIMSON)
    heading = HEADINGS[data["type"]][data["language"] == "hi"]
    fits = [text_block(draw, heading, (left, top + 22, right, top + 68), (26, 22), bold=True, color=CRIMSON)]
    start = top + 82
    rows = data["rows"]
    kind = data["type"]
    if kind == "stat":
        row = rows[0]
        fits += [text_block(draw, row["value"], (left, start, right, start + 116), (76, 40), bold=True),
                 text_block(draw, row["label"], (left, start + 118, right, start + 186), (32, 24), bold=True),
                 text_block(draw, row["evidence"]["passage"], (left, start + 197, right, bottom - 8),
                            (27, 23), color=MUTED)]
    elif kind == "quote":
        row = rows[0]
        fits += [text_block(draw, f'“{row["quote"]}”', (left, start + 15, right, bottom - 120), (50, 27), bold=True),
                 text_block(draw, row["attribution"], (left, bottom - 104, right, bottom - 5), (25, 20), color=MUTED)]
    elif kind == "timeline":
        row_height = (bottom - start) // len(rows)
        for index, row in enumerate(rows):
            y = start + index * row_height
            draw.line((left + 5, y + 9, left + 5, y + row_height - 9), fill="#69424e", width=3)
            draw.ellipse((left, y + 8, left + 10, y + 18), fill=CRIMSON)
            fits += [text_block(draw, row["value"], (left + 24, y + 5, right, y + 55), (34, 22),
                                bold=True, color=CRIMSON),
                     text_block(draw, row["label"], (left + 24, y + 54, right, y + row_height - 7),
                                (31, 24), bold=True)]
    else:
        center = (left + right) // 2
        draw.line((center, start, center, bottom), fill="#69424e", width=2)
        for row, (x1, x2) in zip(rows, ((left, center - 20), (center + 20, right)), strict=True):
            fits.append(text_block(draw, row["label"], (x1, start + 5, x2, start + 110), (30, 22), bold=True))
            y = start + 120
            if value := row.get("value"):
                fits.append(text_block(draw, value, (x1, y, x2, y + 88), (43, 26), bold=True, color=CRIMSON))
                y += 96
            fits.append(text_block(draw, row["evidence"]["passage"], (x1, y, x2, bottom - 4),
                                   (26, 21), color=MUTED))
    if not all(fits):
        raise ValueError("Documentary card text exceeds its readable safe area.")
    return image


class CardCache:
    """Share the same PNG with retries while allowing a local render if Drive is unavailable."""

    def __init__(self, directory, *, restore=None, save=None):
        self.directory = Path(directory)
        self.restore = restore
        self.save = save

    def materialize(self, data, frame):
        signature = json.dumps([TEMPLATE_VERSION, frame, FRAME_SIZES[frame], data],
                               ensure_ascii=False, sort_keys=True).encode()
        name = f"card_{frame}_{hashlib.sha256(signature).hexdigest()[:24]}.png"
        path = self.directory / name
        try:
            if not path.is_file() and self.restore:
                self.restore(name, path)
            if path.is_file():
                try:
                    with Image.open(path) as image:
                        if image.format == "PNG" and image.size == FRAME_SIZES[frame]:
                            image.verify()
                            return path
                except (OSError, SyntaxError):
                    pass
            card_image(data, frame).save(path, "PNG")
            if self.save:
                self.save(name, path)
            return path
        except (ValueError, OSError) as error:
            print(f"[Warn] {data['type']} card unavailable in {frame} ({error}). Using scene artwork.", flush=True)
            return None
