"""Build YouTube packaging, thumbnails and category playlists."""

import json
import os
import re

from PIL import Image, ImageDraw, ImageFont, ImageOps

from foliocase.video.caption_timing import speech_sentences
from foliocase.channel.categories import category_key, known_category
from foliocase.channel.channel_profile import AUTHORED_PRESETS, authored_episode, video_colors
from foliocase.drafting.draft_validation import normalize_thumbnail_hook
from foliocase.services.drive_utils import read_json
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER
from foliocase.editorial.episode_packaging import TITLE_PACKAGING_FILE, current_title_variants, title_key, title_review_input
from foliocase.drafting.short_story import short_call_to_action
from foliocase.video.render_settings import FONT_BOLD_PATH


ELEVENLABS_TITLE_CREDIT = " | 11.ai"
UPLOAD_TITLE_LIMIT = 98


def fit_thumbnail_text(draw, text, width, max_lines, max_size, min_size):
    font_paths = [FONT_BOLD_PATH]
    if DEVANAGARI_LETTER.search(text):
        font_paths.insert(0, "/usr/share/fonts/truetype/noto/NotoSansDevanagari-Bold.ttf")
    font_path = next((path for path in font_paths if os.path.isfile(path)), None)
    words = text.split()

    for size in range(max_size, min_size - 1, -2):
        font = ImageFont.truetype(font_path, size) if font_path else ImageFont.load_default(size=size)
        lines = [""]
        for word in words:
            candidate = f"{lines[-1]} {word}".strip()
            if lines[-1] and draw.textlength(candidate, font=font) > width:
                lines.append(word)
            else:
                lines[-1] = candidate
        if len(lines) <= max_lines and all(draw.textlength(line, font=font) <= width for line in lines):
            return "\n".join(lines), font

    trimmed = lines[:max_lines]
    for index, line in enumerate(trimmed):
        if draw.textlength(line, font=font) > width or (index == max_lines - 1 and len(lines) > max_lines):
            while line and draw.textlength(line + "…", font=font) > width:
                line = line[:-1].rstrip()
            trimmed[index] = line + "…"
    return "\n".join(trimmed), font


def build_noir_thumbnail(base_path, out_path, book_title, category, thumbnail_hook=None, *, brand=None):
    with Image.open(base_path) as source:
        img = ImageOps.fit(source.convert("RGB"), (1280, 720), Image.Resampling.LANCZOS)

    # Darken the headline area and fade into the focal subject on the right.
    shade = Image.new("L", (img.width, 1))
    shade.putdata([round(228 * (1 - min(1, max(0, (x - 330) / 550))) ** 1.5) for x in range(img.width)])
    background, accent, cream = video_colors(brand or {}, background="#08090e", accent="#ec4c58")
    img = Image.composite(Image.new("RGB", img.size, background), img, shade.resize(img.size))
    draw = ImageDraw.Draw(img)

    crimson = accent if brand else "#a31d37"
    channel = (brand or {}).get("channel_name", "FolioCase").upper()
    label = channel if thumbnail_hook or not category else f"{channel}  /  {category.upper()}"
    label, label_font = fit_thumbnail_text(draw, label, 475, max_lines=1, max_size=28, min_size=20)
    draw.rectangle((80, 150, 117, 155), fill=accent)
    draw.text((132, 154), label, font=label_font, fill=cream, anchor="lm")

    hook = normalize_thumbnail_hook(thumbnail_hook)
    hook, hook_font = fit_thumbnail_text(draw, hook, 490, max_lines=2, max_size=86, min_size=48)
    left, top, right, bottom = draw.multiline_textbbox((0, 0), hook, font=hook_font, spacing=3)
    x, y = 80, 219
    padding_x, padding_y = 25, 20
    badge_width = right - left + 2 * padding_x
    badge_height = bottom - top + 2 * padding_y
    draw.rounded_rectangle((x, y, x + badge_width, y + badge_height), radius=10, fill=crimson)
    draw.multiline_text((x + padding_x - left, y + padding_y - top), hook, font=hook_font, fill=cream, spacing=3)

    title, title_font = fit_thumbnail_text(draw, book_title, 470, max_lines=3, max_size=48, min_size=26)
    _, title_top, _, _ = draw.multiline_textbbox((0, 0), title, font=title_font, spacing=6)
    draw.multiline_text((x, y + badge_height + 32 - title_top), title, font=title_font, fill=cream, spacing=6)
    img.save(out_path, format="JPEG", quality=91, optimize=True)


def get_or_create_playlist(youtube, title, *, channel_name="FolioCase"):
    prefix = f"{channel_name} — "
    aliases = []
    page_token = None
    while True:
        options = {"pageToken": page_token} if page_token else {}
        page = youtube.playlists().list(part="snippet", mine=True, maxResults=50, **options).execute()
        for item in page.get("items", []):
            name = item["snippet"]["title"]
            if name.casefold() == title.casefold():
                return item["id"]
            if (title.startswith(prefix) and name.startswith(prefix)
                    and category_key(title.removeprefix(prefix)) == known_category(name.removeprefix(prefix))):
                aliases.append((name.casefold(), item["id"]))
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    if aliases:
        return min(aliases)[1]

    created = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title,
                "description": (f"{title} — Movie-recap style Hinglish book breakdowns by FolioCase."
                                if channel_name == "FolioCase" else f"{title} · {channel_name}"),
            },
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    return created["id"]


def english_metadata(text):
    if not isinstance(text, str) or not re.search(r"[A-Za-z]", text):
        return ""
    if any(char.isalpha() and not char.isascii() for char in text):
        return ""
    return text.strip()


def hindi_metadata(text):
    if not isinstance(text, str) or not DEVANAGARI_LETTER.search(text):
        return ""
    if any(char.isalpha() and not "\u0900" <= char <= "\u097f" for char in text):
        return ""
    return text.strip()


def description_opening(episode):
    script = episode["script"]
    legacy = script.get("youtube_description")
    hindi = hindi_metadata(script.get("youtube_description_hi")) or hindi_metadata(legacy)
    english = english_metadata(script.get("youtube_description_en"))
    if not hindi:
        hindi = (
            "इस कड़ी में हम किताब के एक अहम मोड़ को समझेंगे।\n"
            "देखेंगे कि उस मोड़ से हमें क्या सीख मिलती है।"
        )
    if not english:
        book = english_metadata(episode["book_title"])
        subject = f"in {book}" if book else "in the book"
        english = (
            f"We explore a turning point {subject}.\n"
            "See what that moment reveals and what we can learn from it."
        )

    def opening_lines(text):
        lines = [line.strip() for line in text.splitlines() if line.strip()]
        if len(lines) == 1:
            lines = speech_sentences(lines[0]) or lines
        return "\n".join(lines[:2])

    return f"{opening_lines(hindi)}\n\n{opening_lines(english)}"


def short_upload_title(episode, title_credit="", *, standalone=False):
    script = episode["script"]
    if authored_episode(episode):
        title = script.get("short_title") or script.get("youtube_title") or episode["book_title"]
        base = " ".join(re.sub(r"(?i)(?:^|\s)#shorts\b", "", title).split()) or episode["book_title"]
        suffix = f" #Shorts{title_credit}"
        return base[:UPLOAD_TITLE_LIMIT - len(suffix)].rstrip() + suffix
    base = english_metadata(script.get("short_story_title_en")) if standalone else ""
    base = base or english_metadata(script.get("short_title_en"))
    base = " ".join(re.sub(r"(?i)(?:^|\s)#shorts\b", "", base).split())
    if not base:
        book = english_metadata(episode["book_title"])
        base = f"What {book} Reveals" if book else "The Moment That Changes Everything"
    return f"{base[:84 - len(title_credit)].rstrip()} #Shorts{title_credit}"


def long_title_suffix(brand, title_credit):
    return f" | {brand['channel_name']}{title_credit}"


def episode_tags(episode, *, short=False):
    script = episode["script"]
    profile = episode.get("content_profile")
    if not profile:
        return script.get("tags", []) + ["Shorts", "FolioCase"] if short else script.get(
            "tags", ["FolioCase", "Book Summary Hindi"],
        )
    sources = [*(["Shorts"] if short else []), *profile["default_tags"], *script.get("tags", []), profile["channel_name"]]
    tags = []
    for tag in dict.fromkeys(tag.strip() for tag in sources if isinstance(tag, str) and tag.strip()):
        if "<" not in tag and ">" not in tag and len(",".join([*tags, tag])) + 2 * len(tags) <= 480:
            tags.append(tag)
    return tags[:15]


def content_credit(episode):
    profile = episode.get("content_profile") or {}
    label = profile.get("creative_preset_name") or AUTHORED_PRESETS.get(profile.get("preset"), "Book")
    return f"{label}: {episode['book_title']} by {episode['author']}"


def short_upload_description(episode, brand, bridge):
    script = episode["script"]
    if episode.get("content_profile"):
        return f"{short_call_to_action(bridge, script)}\n\n{content_credit(episode)}\nChannel: {brand['channel_name']}\n#Shorts"
    return (
        f"{short_call_to_action(bridge, script)}\n\n{content_credit(episode)}\n"
        f"#Shorts #FolioCase #BookSummaryHindi #{episode['category'].replace(' ', '')}"
    )


def long_upload_metadata(episode, brand, chapter_lines, *, title_credit=""):
    script = episode["script"]
    channel_name = brand["channel_name"]
    channel_suffix = f" | {channel_name}"
    suffix = long_title_suffix(brand, title_credit)
    title_room = UPLOAD_TITLE_LIMIT - len(suffix)
    base_title = " ".join((script.get("youtube_title") or episode["book_title"]).split())
    base_title = re.sub(rf"(?:\s*\|\s*{re.escape(channel_name)})+$", "", base_title, flags=re.IGNORECASE).strip()
    base_title = base_title or episode["book_title"]
    raw_hook = script.get("youtube_title_hindi_hook")
    hook = " ".join(raw_hook.split()) if isinstance(raw_hook, str) else ""
    if not DEVANAGARI_LETTER.search(hook) or len(hook) > 30 or any(char in hook for char in "|()"):
        hook = "" if DEVANAGARI_LETTER.search(base_title[:title_room]) else "हिंदी में"
    if authored_episode(episode) and episode["content_profile"].get("youtube_language", "hi").split("-")[0].lower() != "hi":
        hook = ""
    hindi_suffix = f" ({hook})" if hook else ""
    if hindi_suffix and base_title.endswith(hindi_suffix):
        base_title = base_title[:-len(hindi_suffix)].rstrip()
    title = base_title[:title_room - len(hindi_suffix)].rstrip(" :-—|-") + hindi_suffix + suffix

    opening = ((script.get("youtube_description") or episode["book_title"])
               if authored_episode(episode) else description_opening(episode))
    description = (
        f"{opening}\n\nChapters:\n"
        + "\n".join(chapter_lines)
        + f"\n\n{content_credit(episode)}\n"
        f"Channel: {channel_name} — {brand['tagline']}"
    )
    return title, description


def preview_packaging(drive, episode_folder, episode, brand, default_title, title_credit):
    try:
        saved = read_json(drive, TITLE_PACKAGING_FILE, episode_folder)
    except (FileNotFoundError, json.JSONDecodeError):
        saved = None
    variants = current_title_variants(saved, title_review_input(episode, brand["channel_name"])) if saved else []
    suffix = long_title_suffix(brand, title_credit)
    options = []
    for row in variants:
        title = row["headline"] + suffix
        if len(title) <= UPLOAD_TITLE_LIMIT and title_key(title) != title_key(default_title):
            options.append({
                "id": row["id"], "title": title,
                "hook_excerpt": row["hook_excerpt"],
                "payoff_scene_id": row["payoff_scene_id"], "payoff_excerpt": row["payoff_excerpt"],
            })
    return {"selected_title_id": "default", "title_options": options}
