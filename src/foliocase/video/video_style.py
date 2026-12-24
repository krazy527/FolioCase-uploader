"""Which way an episode's picture is made: ``image`` (stills with a camera move) or ``2.5d``.

Two channel defaults in brand.json content: ``video_style_books`` for episodes without a Story Bible (default 2.5d,
depth parallax needs no new art) and ``video_style_fiction`` for Story Bible episodes (default image until layered
characters are turned on). An episode can override with ``video_style`` in episode.json.

The style is pinned into episode.json before the episode's first preview, so a later change of a channel default
never invalidates an approved preview. An episode that already had a preview before this feature and carries no
pinned value stays ``image``: its preview fingerprint is unchanged. See docs/VIDEO_STYLE.md.
"""

STYLES = ("image", "2.5d")
FUTURE_STYLES = ("video",)
DEFAULTS = {"books": "2.5d", "fiction": "image"}
# Bump when 2.5D clips would look different, so a 2.5D preview is rebuilt (image previews are unaffected).
MOTION_ENGINE_VERSION = 1


def episode_kind(episode):
    script = (episode or {}).get("script") or {}
    return "fiction" if script.get("story_bible") else "books"


def channel_default(episode, brand):
    kind = episode_kind(episode)
    value = ((brand or {}).get("content") or {}).get(f"video_style_{kind}")
    return value if value in STYLES else DEFAULTS[kind]


def video_style(episode, brand=None):
    """The episode's pinned or chosen style; an unpinned episode keeps the still-image style."""
    value = (episode or {}).get("video_style")
    return value if value in STYLES else "image"


def releasing(episode):
    receipt = (episode or {}).get("youtube_upload") or {}
    return bool(receipt.get("youtube_video_id") or receipt.get("approved_preview_sha256") or receipt.get("short_status"))


def pin_video_style(episode, brand, *, has_preview):
    """Pin the channel default before an episode's first preview. Returns True when episode.json changed.

    Nothing is pinned once a preview exists or a release has started, so their fingerprints never move.
    """
    if episode.get("video_style") in STYLES or has_preview or releasing(episode):
        return False
    episode["video_style"] = channel_default(episode, brand)
    return True


def planned_style(episode, brand, *, has_preview):
    """The style the render job will use, without changing episode.json (for the read-only motion plan)."""
    if episode.get("video_style") in STYLES or has_preview or releasing(episode):
        return video_style(episode, brand)
    return channel_default(episode, brand)


def motion_wanted(episode, brand=None):
    return video_style(episode, brand) == "2.5d"
