"""Attach or recover FolioCase captions for a saved long-video ID."""

import argparse
import re
from pathlib import Path
from tempfile import TemporaryDirectory

from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

from foliocase.channel.channel_profile import verify_youtube_channel
from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import channel_drive_root, download_file, find_folder, get_drive_service, get_youtube_service, list_files_in_folder, read_json, upsert_json


CAPTIONS_FILE = "captions.srt"


def attach_hinglish(youtube, receipt, srt_path, *, language="hi"):
    name = "Hinglish" if language == "hi" else language
    video_id = receipt["youtube_video_id"]
    captions = youtube.captions()
    try:
        tracks = captions.list(part="snippet", videoId=video_id).execute().get("items", [])
        for track in tracks:
            info = track["snippet"]
            if info.get("language") == language and info.get("name") == name:
                if info.get("status") == "failed" or info.get("isDraft"):
                    raise ValueError(f"Review the existing {name} track for {video_id} in YouTube Studio.")
                receipt["captions"] = {"status": "attached", "track_id": track["id"]}
                return
        track = captions.insert(
            part="snippet",
            body={"snippet": {"videoId": video_id, "language": language, "name": name, "isDraft": False}},
            media_body=MediaFileUpload(srt_path, mimetype="application/octet-stream"),
        ).execute()
        receipt["captions"] = {"status": "attached", "track_id": track["id"]}
    except HttpError as error:
        if error.resp.status == 403:
            raise RuntimeError("YouTube denied caption access. Check the channel token's youtube.force-ssl grant.") from None
        raise


def retry_episode_captions(episode_id):
    if not re.fullmatch(r"ep_[A-Za-z0-9_-]+", episode_id):
        raise ValueError("Enter the saved FolioCase episode ID, for example ep_book_005_p1.")
    drive = get_drive_service()
    root = channel_drive_root(drive, find_folder)
    parents = [find_folder(drive, name, root) for name in ("buffer", "archive")] if root else []
    folders = [folder for parent in parents if parent and (folder := find_folder(drive, episode_id, parent))]
    if len(folders) != 1:
        raise ValueError(f"Expected one buffer or archive folder for {episode_id}.")
    folder = folders[0]
    episode = read_json(drive, "episode.json", folder)
    receipt = episode.get("youtube_upload") or {}
    if episode.get("episode_id") != episode_id or not receipt.get("youtube_video_id"):
        raise ValueError(f"{episode_id} has no saved long-video YouTube ID.")
    cost.bind(episode_id, drive, folder)
    file_id = list_files_in_folder(drive, folder).get(CAPTIONS_FILE)
    if not file_id:
        raise FileNotFoundError(f"{episode_id} has no saved {CAPTIONS_FILE} from its original render.")
    with TemporaryDirectory(prefix="foliocase_captions_") as work_dir:
        srt = str(Path(work_dir) / CAPTIONS_FILE)
        download_file(drive, file_id, srt)
        youtube = get_youtube_service()
        profile = episode.get("content_profile") or {}
        if profile or receipt.get("youtube_channel_id"):
            state = find_folder(drive, "state", root)
            brand = read_json(drive, "brand.json", state)
            verify_youtube_channel(youtube, brand, receipt.get("youtube_channel_id"))
        language = profile.get("youtube_language", "hi")
        attach_hinglish(youtube, receipt, srt, **({"language": language} if language != "hi" else {}))
    upsert_json(drive, "episode.json", episode, folder)
    print(f"Hinglish captions attached to saved video {receipt['youtube_video_id']}.", flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("episode_id")
    cost.start("m2", "prod")
    retry_episode_captions(parser.parse_args().episode_id.strip())
