"""Select the buffered episode eligible for rendering."""

from datetime import datetime, timezone

from brand_copy import ending_invitation
from claim_trace import current_claim_trace
import cost_receipt as cost
from drive_utils import channel_drive_root, list_file_metadata, read_json
from episode_length import length_plan
from episode_queue import archive_records, episode_matches, list_episode_folders, normalize_title
import production_review as review
from publishing_schedule import scheduled_slot_due
from render_settings import FRAME_RATE, INTRO_DURATION, OPENING_STING_SECONDS, OUTRO_DURATION, SCENE_PAD
from speech_tracks import narration_tracks


def brand_clip_versions(drive, state_id):
    if not state_id:
        return {}
    return {name: [file["id"], file.get("md5Checksum") or file.get("version")]
            for name, file in list_file_metadata(drive, state_id).items() if name in {"intro.mp4", "outro.mp4"}}


def duration_fingerprint(episode, brand, clips):
    script = episode["script"]
    return review.digest([length_plan(script), narration_tracks(script["scenes"], outro=ending_invitation(script)), brand.get("voice", {}),
                          *([OPENING_STING_SECONDS] if script.get("story_first") else []),
                          review.requested_voice(), clips, INTRO_DURATION, OUTRO_DURATION, SCENE_PAD, FRAME_RATE])


def select_buffered_episode(drive, buffer_id, archive_id, books_data, history_data, *, brand=None, state_id=None):
    queue = books_data.get("queue", [])
    uploaded = history_data.get("uploaded", [])
    archived = archive_records(drive, archive_id, queue)
    published = [book for book in queue if book.get("status") == "published"]
    candidate = None
    for folder in list_episode_folders(drive, buffer_id):
        try:
            episode = read_json(drive, "episode.json", folder["id"])
        except FileNotFoundError:
            print(f"Skipping incomplete buffer {folder['name']}.")
            continue
        if episode.get("status") == "awaiting_visuals":
            print(f"Skipping {folder['name']} while its visuals are pending.")
            continue
        if episode.get("generation_mode") == "trial":
            print(f"Skipping trial draft {folder['name']} in the production buffer.", flush=True)
            continue
        title = episode["book_title"]
        book_id = episode["book_id"]
        part = episode.get("part", 1)
        duplicate = any(episode_matches(record, book_id, title, part) for record in [*uploaded, *archived])
        duplicate |= any(book["id"] == book_id or normalize_title(book["title"]) == normalize_title(title)
                         for book in published)
        if episode.get("youtube_upload", {}).get("youtube_video_id"):
            # Resume this upload even if the final state write succeeded before the archive move failed.
            if not any(episode_matches(record, book_id, title, part) for record in archived):
                return folder["id"], episode
        if candidate:
            continue
        if duplicate:
            print(f"Skipping previously published buffer {folder['name']}.")
            continue
        if (episode.get("editorial_review") or {}).get("claim_hold") or not current_claim_trace(episode):
            print(f"Skipping {folder['name']} while its claim review needs attention. "
                  "Use M1 review_episode to review the saved draft.", flush=True)
            continue
        held = episode.get("duration_review") or {}
        if held.get("status") == "needs_review" and held.get("input_sha256") == duration_fingerprint(
            episode, brand or {}, brand_clip_versions(drive, state_id),
        ):
            print(f"Skipping {folder['name']} while its measured runtime needs review: {held['reason']}", flush=True)
            continue
        candidate = (folder["id"], episode)
    return candidate


def m2_input(drive, get_folder):
    root_id = channel_drive_root(drive, get_folder)
    if not root_id:
        return None
    state_id = get_folder(drive, "state", root_id)
    buffer_id = get_folder(drive, "buffer", root_id)
    archive_id = get_folder(drive, "archive", root_id)
    if not (state_id and buffer_id and archive_id):
        return None
    brand = read_json(drive, "brand.json", state_id)
    books = read_json(drive, "books.json", state_id)
    history = read_json(drive, "history.json", state_id)
    target = select_buffered_episode(drive, buffer_id, archive_id, books, history, brand=brand, state_id=state_id)
    if target:
        folder, episode = target
        if (not (episode.get("youtube_upload") or {}).get("youtube_video_id")
                and not scheduled_slot_due(brand, history, datetime.now(timezone.utc))):
            print("The next Long slot is outside the current scheduled run window.", flush=True)
            return None
        cost.bind(episode.get("episode_id"), drive, folder)
        return state_id, buffer_id, archive_id, brand, target
    return None
