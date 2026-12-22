"""Add released series Longs to one YouTube playlist per series, in episode order.

Only Longs are added; Shorts stay in the Shorts feed. The receipt records the result so retries never add a
video twice, and M3 retries any series episode whose insert failed or happened before this feature existed.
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


def playlist_position(series, number):
    """Place an episode after every earlier episode already in the playlist."""
    if not number:
        return None
    return sum(1 for row in (series.get("episodes") or {}).values()
               if row.get("playlist_status") == "added" and (row.get("episode_number") or 0) < number)


def add_to_series_playlist(youtube, drive, receipt, profile, episode_id):
    """Insert the uploaded Long into its series playlist. Failures are recorded, never raised."""
    series_id = (profile or {}).get("series_id")
    video_id = receipt.get("youtube_video_id")
    if not series_id or not video_id or (receipt.get("series_playlist") or {}).get("status") == "added":
        return receipt.get("series_playlist")
    number = profile.get("episode_number")
    try:
        series = load_series(drive, series_id) or empty_series(series_id, profile.get("series_title", ""))
        title = series_title(profile, series)
        channel = profile.get("channel_name") or "FolioCase"
        playlist = series.get("playlist_id") or find_or_create_playlist(
            youtube, f"{channel} — {title}", f"{title} · {channel}")
        key = str(number) if number else episode_id
        saved = (series.get("episodes") or {}).get(key, {})
        if saved.get("playlist_status") == "added" and saved.get("youtube_video_id") == video_id or \
                youtube.playlistItems().list(part="id", playlistId=playlist, videoId=video_id).execute().get("items"):
            # Already inserted by an earlier attempt whose receipt was not saved.
            receipt["series_playlist"] = {"playlist_id": playlist, "status": "added"}
            return receipt["series_playlist"]
        snippet = {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video_id}}
        position = playlist_position(series, number)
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
        receipt["series_playlist"] = {"playlist_id": playlist, "status": "added",
                                      **({"position": position} if position is not None else {})}
        series.setdefault("episodes", {})[key] = {**series["episodes"].get(key, {}), "episode_id": episode_id,
                                                  **({"episode_number": number} if number else {}),
                                                  "youtube_video_id": video_id, "playlist_status": "added"}
        series["playlist_id"] = playlist
        print(f"Added {video_id} to the {title} series playlist.", flush=True)
        try:
            save_series(drive, series)
        except Exception as error:
            print(f"[Warn] Series record not updated after the playlist insert ({type(error).__name__}).", flush=True)
    except Exception as error:
        receipt["series_playlist"] = {"status": "failed", "reason": type(error).__name__}
        print(f"[Warn] Series playlist insert skipped ({type(error).__name__}). M3 will retry.", flush=True)
    return receipt["series_playlist"]


def backfill_series_playlists(youtube, drive, history):
    """M3: retry series Longs whose playlist insert failed or predates this feature."""
    added = 0
    for entry in history.get("uploaded", []):
        profile = entry.get("content_profile") or {}
        if not profile.get("series_id") or not entry.get("youtube_video_id"):
            continue
        if (entry.get("series_playlist") or {}).get("status") == "added":
            continue
        result = add_to_series_playlist(youtube, drive, entry, profile, entry.get("episode_id"))
        added += (result or {}).get("status") == "added"
    return added
