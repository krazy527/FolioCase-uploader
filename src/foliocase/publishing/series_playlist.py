"""Add released series videos to YouTube playlists in episode order, and link the cuts to each other.

Longs always go to the series playlist. Shorts go to a separate ``· Shorts`` playlist only when the series record
sets ``shorts_playlist``. The receipt records each result so retries never add a video twice, and M3 retries any
series episode whose insert failed or happened before this feature existed.
"""

from googleapiclient.errors import HttpError

from foliocase.channel.series import empty_series, load_series, save_series, title_from_id


def series_title(profile, series):
    return (profile.get("series_title") or (series or {}).get("title") or title_from_id(profile["series_id"]))


def find_or_create_playlist(youtube, title, description):
    """Exact-title lookup. Category playlist aliases never apply to a series."""
    page_token = None
    while True:
        options = {"pageToken": page_token} if page_token else {}
        page = youtube.playlists().list(part="snippet", mine=True, maxResults=50, **options).execute()
        for item in page.get("items", []):
            if item["snippet"]["title"].casefold() == title.casefold():
                return item["id"]
        page_token = page.get("nextPageToken")
        if not page_token:
            break
    created = youtube.playlists().insert(
        part="snippet,status",
        body={"snippet": {"title": title, "description": description}, "status": {"privacyStatus": "public"}},
    ).execute()
    return created["id"]


def playlist_position(series, number, status_field="playlist_status"):
    """Place an episode after every earlier episode already in the playlist."""
    if not number:
        return None
    return sum(1 for row in (series.get("episodes") or {}).values()
               if row.get(status_field) == "added" and (row.get("episode_number") or 0) < number)


CUTS = {
    # receipt video field, receipt result field, series playlist field, episode status field, title suffix
    "long": ("youtube_video_id", "series_playlist", "playlist_id", "playlist_status", ""),
    "short": ("short_video_id", "series_shorts_playlist", "shorts_playlist_id", "shorts_playlist_status", " · Shorts"),
}


def add_to_series_playlist(youtube, drive, receipt, profile, episode_id, *, cut="long"):
    """Insert the uploaded cut into its series playlist. Failures are recorded, never raised."""
    video_field, result_field, playlist_field, status_field, suffix = CUTS[cut]
    series_id = (profile or {}).get("series_id")
    video_id = receipt.get(video_field)
    if not series_id or not video_id or (receipt.get(result_field) or {}).get("status") == "added":
        return receipt.get(result_field)
    number = profile.get("episode_number")
    try:
        series = load_series(drive, series_id) or empty_series(series_id, profile.get("series_title", ""))
        if cut == "short" and not series.get("shorts_playlist"):
            return None
        title = series_title(profile, series) + suffix
        channel = profile.get("channel_name") or "FolioCase"
        playlist = series.get(playlist_field) or find_or_create_playlist(
            youtube, f"{channel} — {title}", f"{title} · {channel}")
        key = str(number) if number else episode_id
        saved = (series.get("episodes") or {}).get(key, {})
        if saved.get(status_field) == "added" and saved.get(video_field) == video_id or \
                youtube.playlistItems().list(part="id", playlistId=playlist, videoId=video_id).execute().get("items"):
            # Already inserted by an earlier attempt whose receipt was not saved.
            receipt[result_field] = {"playlist_id": playlist, "status": "added"}
            return receipt[result_field]
        snippet = {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video_id}}
        position = playlist_position(series, number, status_field)
        try:
            youtube.playlistItems().insert(part="snippet", body={"snippet": {
                **snippet, **({"position": position} if position is not None else {})}}).execute()
        except HttpError as error:
            # A playlist sorted automatically in Studio rejects explicit positions; append instead.
            if position is None or error.resp.status != 400:
                raise
            youtube.playlistItems().insert(part="snippet", body={"snippet": snippet}).execute()
            position = None
        # Record success before the Drive write so a failed save never causes a second insert.
        receipt[result_field] = {"playlist_id": playlist, "status": "added",
                                 **({"position": position} if position is not None else {})}
        series.setdefault("episodes", {})[key] = {**series["episodes"].get(key, {}), "episode_id": episode_id,
                                                  **({"episode_number": number} if number else {}),
                                                  video_field: video_id, status_field: "added"}
        series[playlist_field] = playlist
        print(f"Added {video_id} to the {title} series playlist.", flush=True)
        try:
            save_series(drive, series)
        except Exception as error:
            print(f"[Warn] Series record not updated after the playlist insert ({type(error).__name__}).", flush=True)
    except Exception as error:
        receipt[result_field] = {"status": "failed", "reason": type(error).__name__}
        print(f"[Warn] Series playlist insert skipped ({type(error).__name__}). M3 will retry.", flush=True)
    return receipt[result_field]


def backfill_series_playlists(youtube, drive, history):
    """M3: retry series Longs whose playlist insert failed or predates this feature."""
    added = 0
    for entry in history.get("uploaded", []):
        profile = entry.get("content_profile") or {}
        if not profile.get("series_id") or not entry.get("youtube_video_id"):
            continue
        for cut, (video_field, result_field, *_) in CUTS.items():
            if not entry.get(video_field) or (entry.get(result_field) or {}).get("status") == "added":
                continue
            result = add_to_series_playlist(youtube, drive, entry, profile, entry.get("episode_id"), cut=cut)
            added += (result or {}).get("status") == "added"
    return added


LINK_LABELS = {"hi": ("पूरा एपिसोड", "पिछला एपिसोड"), "en": ("Full episode", "Previous episode")}


def series_links(drive, profile, receipt, cut, *, link_short=False):
    """Description lines that join a Short to its Long (series, or every episode when the channel asks) and a
    series Long to the previous episode."""
    profile = profile or {}
    series_id = profile.get("series_id")
    if not series_id and not (link_short and cut == "short"):
        return ""
    full, previous = LINK_LABELS["hi" if (profile.get("youtube_language") or "hi").lower().startswith("hi") else "en"]
    if cut == "short":
        long_id = receipt.get("youtube_video_id")
        return f"{full}: https://youtu.be/{long_id}" if long_id else ""
    number = profile.get("episode_number")
    if not isinstance(number, int) or number <= 1:
        return ""
    try:
        series = load_series(drive, series_id) or {}
    except Exception as error:
        print(f"[Warn] Previous-episode link skipped ({type(error).__name__}).", flush=True)
        return ""
    earlier = ((series.get("episodes") or {}).get(str(number - 1)) or {}).get("youtube_video_id")
    return f"{previous}: https://youtu.be/{earlier}" if earlier else ""


def with_series_links(metadata, drive, profile, receipt, cut, *, link_short=False):
    """Upload metadata with the series link appended; the approved text itself is unchanged."""
    line = series_links(drive, profile, receipt, cut, link_short=link_short)
    if not line:
        return metadata
    return {**metadata, "description": f"{metadata['description'].rstrip()}\n\n{line}"}


def link_short_to_long(brand):
    """Channel setting: add the full-episode link to every Short, not only series Shorts."""
    return ((brand or {}).get("content") or {}).get("link_short_to_long") is True
