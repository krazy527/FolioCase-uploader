"""Twelve thumbnail layouts that carry one short line in the episode's language, never the full title or tagline.

The text comes from the episode (a writer or creator hook) in the language set on the video or the channel. A
layout is pinned in Channel settings, or chosen per episode so consecutive uploads do not repeat a look.
"""

from hashlib import sha256
import os
import re

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont, ImageOps

from foliocase.channel.channel_profile import video_colors
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER
from foliocase.video.render_settings import FONT_BOLD_PATH, FONT_HINDI_PATH

SIZE = (1280, 720)
STYLES = (
    "spotlight", "bottom_band", "stacked", "diagonal", "ring", "ribbon",
    "frame", "question", "highlight", "cinema", "glow", "duotone",
)
STYLE_LABELS = {
    "spotlight": "Spotlight · dark side panel", "bottom_band": "Bottom band", "stacked": "Stacked words",
    "diagonal": "Diagonal colour panel", "ring": "Focus ring", "ribbon": "Angled ribbon", "frame": "Accent frame",
    "question": "Big question mark", "highlight": "Highlighted word", "cinema": "Cinema bars", "glow": "Glow title",
    "duotone": "Duotone",
}
RECENT_STYLES = 3
MAX_WORDS, MAX_CHARS = 6, 34
DEFAULT_TEXT = {
    "hi": ("आगे क्या हुआ?", "सच कुछ और था", "एक आख़िरी मौका", "किसने किया?", "ये कहानी अलग है", "राज़ खुला"),
    "en": ("WHAT HAPPENED NEXT?", "THE REAL STORY", "ONE LAST CHANCE", "WHO DID IT?", "NOT WHAT IT SEEMS"),
}


def language_of(episode, brand):
    """The video's language, else the channel's; Hindi unless either says otherwise."""
    code = ((episode or {}).get("content_profile") or {}).get("youtube_language") \
        or ((brand or {}).get("content") or {}).get("youtube_language") or "hi"
    return "hi" if str(code).lower().startswith("hi") else "en"


def usable(text, language):
    """A short line in the right script, or None."""
    if not isinstance(text, str):
        return None
    words = " ".join(text.replace("\n", " ").split())
    if not words or len(words) > MAX_CHARS or len(words.split()) > MAX_WORDS:
        return None
    hindi = bool(DEVANAGARI_LETTER.search(words))
    if language == "hi" and not hindi:
        return None
    if language == "en" and (hindi or not re.search(r"[A-Za-z]", words)):
        return None
    return words if language == "hi" else words.upper()


def thumbnail_text(episode, brand):
    """The first usable short line: creator text, writer hooks, the mystery question, then a varied default."""
    episode = episode or {}
    script = episode.get("script") or {}
    language = language_of(episode, brand)
    bible = script.get("story_bible") or {}
    candidates = [script.get("thumbnail_text"), script.get("thumbnail_hook_hi"), script.get("youtube_title_hindi_hook"),
                  (bible.get("mystery") or {}).get("central_question"), (script.get("short_plan") or {}).get("title"),
                  script.get("short_title"), script.get("thumbnail_hook")]
    for candidate in candidates:
        if text := usable(candidate, language):
            return text
    options = DEFAULT_TEXT[language]
    return options[int(sha256(str(episode.get("episode_id", "")).encode()).hexdigest(), 16) % len(options)]


def choose_style(episode_id, *, pinned="auto", recent=()):
    """A pinned style, or one picked from the episode ID that avoids the last few uploads' styles."""
    if pinned in STYLES:
        return pinned
    avoid = set(list(recent)[-RECENT_STYLES:])
    options = [style for style in STYLES if style not in avoid] or list(STYLES)
    return options[int(sha256(str(episode_id).encode()).hexdigest(), 16) % len(options)]


def recent_styles(history):
    return [((row.get("packaging") or {}).get("thumbnail_style")) for row in (history or {}).get("uploaded", [])
            if (row.get("packaging") or {}).get("thumbnail_style")]


HINDI_FONTS = (FONT_HINDI_PATH, "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Regular.ttf",
               "/usr/share/fonts/truetype/lohit-devanagari/Lohit-Devanagari.ttf")


def _font(text, size):
    paths = HINDI_FONTS if DEVANAGARI_LETTER.search(text) else (FONT_BOLD_PATH,)
    path = next((path for path in paths if os.path.isfile(path)), None)
    return ImageFont.truetype(path, size) if path else ImageFont.load_default(size=size)


def _fit(draw, text, width, max_lines, largest, smallest=40):
    """Wrap and shrink until the line fits the box."""
    words = text.split()
    for size in range(largest, smallest - 1, -4):
        font = _font(text, size)
        lines = [""]
        for word in words:
            trial = f"{lines[-1]} {word}".strip()
            if lines[-1] and draw.textlength(trial, font=font) > width:
                lines.append(word)
            else:
                lines[-1] = trial
        if len(lines) <= max_lines and all(draw.textlength(line, font=font) <= width for line in lines):
            return lines, font
    return lines[:max_lines], font


def _write(draw, lines, font, xy, fill, *, anchor="la", spacing=1.08, stroke=0, stroke_fill="#000000", align="left"):
    x, y = xy
    height = font.size * spacing
    for index, line in enumerate(lines):
        draw.text((x, y + index * height), line, font=font, fill=fill, anchor=anchor, stroke_width=stroke,
                  stroke_fill=stroke_fill, align=align)
    return y + len(lines) * height


def _mark(draw, channel, cream, inset=36):
    if channel:
        font = _font(channel, 24)
        draw.text((SIZE[0] - inset, SIZE[1] - inset + 6), channel.upper()[:28], font=font, fill=cream, anchor="rs")


def _base(base_path):
    with Image.open(base_path) as source:
        return ImageOps.fit(source.convert("RGB"), SIZE, Image.Resampling.LANCZOS)


def _gradient(width, height, direction, strength=235):
    mask = Image.new("L", (width, height))
    pixels = [round(strength * max(0.0, 1 - i / (width if direction == "x" else height)) ** 1.4)
              for i in range(width if direction == "x" else height)]
    strip = Image.new("L", (width, 1) if direction == "x" else (1, height))
    strip.putdata(pixels)
    return strip.resize((width, height)) if direction == "x" else strip.resize((width, height))


def render_thumbnail(base_path, out_path, text, *, style, brand=None, channel=""):
    background, accent, cream = video_colors(brand or {}, background="#08090e", accent="#ec4c58")
    picture = _base(base_path)
    W, H = SIZE
    draw = ImageDraw.Draw(picture)
    if style == "spotlight":
        picture = Image.composite(Image.new("RGB", SIZE, background), picture, _gradient(W, H, "x").resize(SIZE))
        draw = ImageDraw.Draw(picture)
        lines, font = _fit(draw, text, 520, 3, 120)
        draw.rectangle((70, 210, 84, 210 + len(lines) * font.size * 1.08), fill=accent)
        _write(draw, lines, font, (110, 200), cream, stroke=3, stroke_fill=background)
    elif style == "bottom_band":
        band = Image.new("RGB", SIZE, background)
        mask = Image.new("L", SIZE, 0)
        ImageDraw.Draw(mask).rectangle((0, H - 250, W, H), fill=225)
        picture = Image.composite(band, picture, mask.filter(ImageFilter.GaussianBlur(40)))
        draw = ImageDraw.Draw(picture)
        lines, font = _fit(draw, text, W - 140, 2, 112)
        _write(draw, lines, font, (W // 2, H - 60 - len(lines) * font.size * 1.08), cream, anchor="ma",
               stroke=4, stroke_fill=background)
        draw.rectangle((W // 2 - 70, H - 40, W // 2 + 70, H - 32), fill=accent)
    elif style == "stacked":
        picture = ImageEnhance.Brightness(picture).enhance(.72)
        draw = ImageDraw.Draw(picture)
        words = text.split()
        y = 90
        for index, word in enumerate(words[:4]):
            lines, font = _fit(draw, word, 560, 1, 150, 60)
            color = accent if index == len(words[:4]) - 1 else cream
            draw.text((70, y), lines[0], font=font, fill=color, stroke_width=6, stroke_fill=background)
            y += font.size * 1.02
    elif style == "diagonal":
        panel = Image.new("L", SIZE, 0)
        ImageDraw.Draw(panel).polygon([(0, 0), (620, 0), (470, H), (0, H)], fill=255)
        picture = Image.composite(Image.new("RGB", SIZE, accent), picture, panel)
        draw = ImageDraw.Draw(picture)
        draw.line([(620, 0), (470, H)], fill=cream, width=10)
        lines, font = _fit(draw, text, 400, 4, 104)
        _write(draw, lines, font, (60, (H - len(lines) * font.size * 1.08) / 2), cream, stroke=2, stroke_fill=background)
    elif style == "ring":
        dim = ImageEnhance.Brightness(picture).enhance(.45)
        mask = Image.new("L", SIZE, 0)
        ImageDraw.Draw(mask).ellipse((W - 560, 70, W - 60, 570), fill=255)
        picture = Image.composite(picture, dim, mask.filter(ImageFilter.GaussianBlur(6)))
        draw = ImageDraw.Draw(picture)
        draw.ellipse((W - 566, 64, W - 54, 576), outline=accent, width=12)
        lines, font = _fit(draw, text, 560, 3, 108)
        _write(draw, lines, font, (60, (H - len(lines) * font.size * 1.08) / 2), cream, stroke=4, stroke_fill=background)
    elif style == "ribbon":
        lines, font = _fit(draw, text, 760, 2, 100)
        tag = Image.new("RGBA", (W, 460), (0, 0, 0, 0))
        tag_draw = ImageDraw.Draw(tag)
        tag_draw.rectangle((0, 90, W, 90 + len(lines) * font.size * 1.12 + 60), fill=accent)
        _write(tag_draw, lines, font, (W // 2, 120), cream, anchor="ma", stroke=2, stroke_fill=background)
        tag = tag.rotate(-6, resample=Image.Resampling.BICUBIC, expand=False)
        picture.paste(tag, (0, H - 460), tag)
        draw = ImageDraw.Draw(picture)
    elif style == "frame":
        draw.rectangle((0, 0, W - 1, H - 1), outline=accent, width=26)
        draw.rectangle((40, 40, W - 41, H - 41), outline=cream, width=3)
        lines, font = _fit(draw, text, W - 220, 2, 108)
        box_h = len(lines) * font.size * 1.1 + 40
        draw.rectangle((70, H - 80 - box_h, 70 + max(draw.textlength(line, font=font) for line in lines) + 60, H - 80),
                       fill=background)
        _write(draw, lines, font, (100, H - 60 - box_h), cream)
    elif style == "question":
        picture = Image.composite(Image.new("RGB", SIZE, background), picture, _gradient(W, H, "x", 200).resize(SIZE))
        draw = ImageDraw.Draw(picture)
        mark = _font("?", 560)
        draw.text((W - 320, H // 2), "?", font=mark, fill=accent, anchor="mm", stroke_width=8, stroke_fill=background)
        lines, font = _fit(draw, text, 620, 3, 112)
        _write(draw, lines, font, (70, (H - len(lines) * font.size * 1.08) / 2), cream, stroke=4, stroke_fill=background)
    elif style == "highlight":
        picture = ImageEnhance.Brightness(picture).enhance(.7)
        draw = ImageDraw.Draw(picture)
        words = text.split()
        lines, font = _fit(draw, text, 760, 3, 116)
        y = H - 90 - len(lines) * font.size * 1.14
        last = words[-1]
        for line in lines:
            x = 70
            for word in line.split():
                width = draw.textlength(word, font=font)
                if word == last:
                    draw.rectangle((x - 12, y - 6, x + width + 12, y + font.size * 1.1), fill=accent)
                draw.text((x, y), word, font=font, fill=cream, stroke_width=0 if word == last else 4, stroke_fill=background)
                x += width + draw.textlength(" ", font=font)
            y += font.size * 1.14
    elif style == "cinema":
        draw.rectangle((0, 0, W, 110), fill="#000000")
        draw.rectangle((0, H - 190, W, H), fill="#000000")
        lines, font = _fit(draw, text, W - 160, 2, 84, 40)
        _write(draw, lines, font, (W // 2, H - 170 + (2 - len(lines)) * font.size * .5), cream, anchor="ma")
        draw.rectangle((W // 2 - 50, 68, W // 2 + 50, 74), fill=accent)
    elif style == "glow":
        picture = ImageEnhance.Brightness(picture).enhance(.6)
        lines, font = _fit(ImageDraw.Draw(picture), text, W - 220, 2, 124)
        glow = Image.new("RGBA", SIZE, (0, 0, 0, 0))
        top = (H - len(lines) * font.size * 1.08) / 2
        _write(ImageDraw.Draw(glow), lines, font, (W // 2, top), accent, anchor="ma", stroke=14, stroke_fill=accent)
        picture.paste(glow.filter(ImageFilter.GaussianBlur(22)), (0, 0), glow.filter(ImageFilter.GaussianBlur(22)))
        draw = ImageDraw.Draw(picture)
        _write(draw, lines, font, (W // 2, top), cream, anchor="ma", stroke=3, stroke_fill=background)
    elif style == "duotone":
        grey = ImageOps.grayscale(picture)
        picture = ImageOps.colorize(grey, black=background, white=accent).convert("RGB")
        draw = ImageDraw.Draw(picture)
        lines, font = _fit(draw, text, 640, 3, 116)
        _write(draw, lines, font, (70, (H - len(lines) * font.size * 1.08) / 2), cream, stroke=5, stroke_fill=background)
    else:
        raise ValueError(f"Unknown thumbnail style {style!r}")
    _mark(draw, channel, cream, inset=64 if style == "frame" else 36)
    picture.save(out_path, format="JPEG", quality=91, optimize=True)
    return style
