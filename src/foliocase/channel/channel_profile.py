"""Resolve channel settings stored in Drive and validate episode metadata."""

import re

AUTHORED_PRESETS = {
    "original_story": "Original story",
    "poetry": "Poetry",
    "kids_story": "Children’s story",
    "custom": "Narration",
}
PUBLICATION_MODES = {"scheduled", "review", "private"}


def channel_content(brand):
    config = brand.get("content", {})
    if not isinstance(config, dict):
        raise ValueError("brand.content must be an object")
    return config


def publication_mode(brand):
    mode = channel_content(brand).get("publication_mode", "scheduled")
    if not isinstance(mode, str) or mode not in PUBLICATION_MODES:
        raise ValueError("Invalid channel publication mode")
    return mode


def episode_content(brand, preset="book_narration"):
    config = channel_content(brand)
    if not config and preset == "book_narration":
        return {}
    if preset != "book_narration" and preset not in AUTHORED_PRESETS:
        raise ValueError("Unsupported episode format")
    language = config.get("youtube_language", "hi")
    category = config.get("youtube_category_id", "27")
    tags = config.get("default_tags", [])
    kids = config.get("made_for_kids", False)
    minimum = config.get("authored_min_seconds", 15)
    if (not isinstance(language, str) or not re.fullmatch(r"[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8}){0,3}", language)
            or not isinstance(category, str) or not re.fullmatch(r"[1-9]\d?", category)
            or not isinstance(tags, list) or len(tags) > 15
            or any(not isinstance(tag, str) or len(tag) > 60 or "<" in tag or ">" in tag for tag in tags)
            or type(kids) is not bool or type(minimum) is not int or not 10 <= minimum <= 480):
        raise ValueError("Invalid channel content settings in brand.json")
    if preset == "kids_story" and not kids:
        raise ValueError("Children’s episodes require an explicit Made for Kids channel setting")
    return {
        "version": 1, "preset": preset, "channel_name": brand["channel_name"], "youtube_language": language,
        "youtube_category_id": category, "default_tags": tags, "made_for_kids": kids,
        **({"min_long_seconds": minimum} if preset in AUTHORED_PRESETS else {}),
    }


def needs_preview(brand, episode):
    profile = episode.get("content_profile") or {}
    return publication_mode(brand) != "scheduled" or bool(profile.get("made_for_kids") or authored_episode(episode))


def authored_episode(episode):
    return (episode.get("content_profile") or {}).get("preset") in AUTHORED_PRESETS


def upload_profile(episode):
    profile = episode.get("content_profile") or {}
    return {
        "category_id": profile["youtube_category_id"],
        "language": profile["youtube_language"],
        "made_for_kids": profile["made_for_kids"],
    } if profile else {}


def expected_youtube_channel(brand):
    expected = channel_content(brand).get("expected_youtube_channel_id", "")
    if not isinstance(expected, str) or (expected and not re.fullmatch(r"UC[\w-]{22}", expected, re.ASCII)):
        raise ValueError("Invalid expected YouTube channel ID in Drive settings")
    return expected


def verify_youtube_channel(youtube, brand, saved_channel_id=None):
    expected = expected_youtube_channel(brand)
    if saved_channel_id and expected and saved_channel_id != expected:
        raise ValueError("The saved upload belongs to a different YouTube channel")
    expected = saved_channel_id or expected
    if expected:
        channels = youtube.channels().list(part="id", mine=True, maxResults=50).execute().get("items", [])
        if [channel["id"] for channel in channels] != [expected]:
            raise ValueError("The upload credential does not resolve to the expected YouTube channel")
    return expected


def branded_copy(brand, profile):
    name = brand["channel_name"]
    if profile["youtube_language"].split("-")[0].lower() == "hi":
        tagline = (brand.get("tagline_hi") or "").strip()
        outro = "सुनने के लिए शुक्रिया।" if profile["made_for_kids"] else f"अगली प्रस्तुति के लिए {name} पर फिर मिलिएगा।"
        short = "पूरी प्रस्तुति चैनल पर देखिए।" if profile["made_for_kids"] else f"पूरी प्रस्तुति {name} पर देखिए।"
    else:
        tagline = (brand.get("tagline") or "").strip()
        outro = "Thank you for listening."
        short = f"Watch the full episode on {name}."
    return {"outro": " ".join(filter(None, [outro, tagline])), "short_cta": short}


def video_colors(brand, *, background="#111016", accent="#ef4444"):
    palette = brand.get("palette") or {}
    def color(key, fallback):
        value = palette.get(key)
        return value if isinstance(value, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", value) else fallback

    return color("background", background), color("accent", accent), color("text", "#faf5ef")
