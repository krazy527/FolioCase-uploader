import json
from datetime import datetime, timedelta, timezone
from foliocase.channel.series import backfill_series_promotions
from foliocase.publishing.series_playlist import backfill_series_playlists
from foliocase.channel.categories import CATEGORY_LABELS, category_key, category_label
from foliocase.channel.episode_selection import category_audience
from foliocase.editorial.editorial_lessons import save_observations
from foliocase.channel.channel_profile import channel_content, verify_youtube_channel
from foliocase.services.drive_utils import (
    channel_drive_root,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    list_files_in_folder,
    list_subfolders,
    read_json,
    upsert_json,
)
from foliocase.drafting.draft_models import ask_gemini
from foliocase.channel.episode_queue import available_pending_episodes
from foliocase.publishing.youtube_analytics import log_youtube_sync_failure, record_packaging_reach, sync_optional_youtube_analytics

GEMINI_MODEL = "gemini-3.5-flash-lite"
MIN_PENDING_BOOKS = 3
ARCHIVE_IMAGE_RETENTION_DAYS = 30


def sync_youtube_statistics(youtube, history_data):
    uploaded = history_data.get("uploaded", [])
    # Shorts get their own stats and publish dates so M3 compares them only with other Shorts.
    video_ids = [item[field] for item in uploaded for field in ("youtube_video_id", "short_video_id") if item.get(field)]
    if not video_ids:
        return

    stats_by_id = {}
    public_dates = {}
    for i in range(0, len(video_ids), 50):
        batch = ",".join(video_ids[i : i + 50])
        res = youtube.videos().list(
            part="statistics,status,snippet", id=batch,
            fields="items(id,statistics(viewCount,likeCount,commentCount),status/privacyStatus,snippet/publishedAt)",
        ).execute()
        for item in res.get("items", []):
            stats = item.get("statistics", {})
            status = item.get("status", {})
            stats_by_id[item["id"]] = {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comments": int(stats.get("commentCount", 0)),
                "privacy_status": status.get("privacyStatus", "unknown"),
            }
            if status.get("privacyStatus") == "public":
                public_dates[item["id"]] = item.get("snippet", {}).get("publishedAt")

    for entry in uploaded:
        vid = entry.get("youtube_video_id")
        if vid in stats_by_id:
            entry["stats"] = stats_by_id[vid]
        if public_dates.get(vid):
            entry["published_at"] = public_dates[vid]
        short = entry.get("short_video_id")
        if short in stats_by_id:
            entry["short_stats"] = stats_by_id[short]
        if public_dates.get(short):
            entry["short_published_at"] = public_dates[short]


def queue_title_key(title):
    base = title.split(":")[0].split(" - ")[0].strip().lower()
    return "".join(ch for ch in base if ch.isalnum())


def generate_new_books(brand, existing_titles, top_categories, next_id_num):
    seen_titles = {queue_title_key(t) for t in existing_titles if t}
    fav_hint = (
        f"Consider these categories with comparable watch samples without crowding out fresh topics: {', '.join(top_categories[:3])}."
        if top_categories
        else "Mix the canonical categories around different audience interests."
    )

    prompt = f"""
You are the content strategist for '{brand["channel_name"]}' ({brand["tagline"]}), a movie-recap style Hinglish videobook channel.
Suggest 7 new high-hook books to add to the production queue.

Rules:
1. Do NOT repeat any of these existing books: {json.dumps(existing_titles)}
2. Use these category labels, one per book: {", ".join(CATEGORY_LABELS.values())}.
3. {fav_hint}
4. Propose original analysis or a clearly labeled illustration. Do not infer adaptation rights, invent sources, or mark a title public domain.
5. Set "requires_disclaimer": true for Personal Finance, Investing, Health, or Legal topics; otherwise false.
6. Keep "parts_total": 1 so each book fits cleanly into a 12-16 minute episode.
7. Give each book one distinct opening decision, one clear audience question, and a concrete episode angle.
   Pick interesting, understandable stories even if there is little audience data. Record the angle and an uncertainty
   in editorial_notes. Do not assume high demand based on title recognition.

Return ONLY valid JSON:
{{
  "new_books": [
    {{
      "title": "Exact Book Title",
      "author": "Author Name",
      "category": "Category Name",
      "public_domain": false,
      "editorial_notes": "One new episode angle and what needs fact-checking.",
      "requires_disclaimer": false,
      "parts_total": 1
    }}
  ]
}}
""".strip()

    def validate(result):
        rows = result.get("new_books") if isinstance(result, dict) else None
        if not isinstance(rows, list) or not rows:
            raise ValueError("Gemini must return a non-empty new_books array.")
        for row in rows:
            if not isinstance(row, dict) or any(
                not isinstance(row.get(key), str) or not row[key].strip() for key in ("title", "author", "category")
            ):
                raise ValueError("Each book needs a title, author and category.")
            if type(row.get("parts_total", 1)) is not int or row.get("parts_total", 1) < 1:
                raise ValueError("parts_total must be a positive integer.")

    parsed = ask_gemini(prompt, validate, models=(GEMINI_MODEL,), temperature=0.7, timeout=90)
    formatted, used_categories = [], set()
    for item in parsed.get("new_books", []):
        clean_title = item["title"].strip()
        norm_key = queue_title_key(clean_title)
        group = category_key(item["category"])
        if not norm_key or norm_key in seen_titles or group in used_categories:
            continue

        seen_titles.add(norm_key)
        used_categories.add(group)
        formatted.append({
            "id": f"book_{next_id_num + len(formatted):03d}",
            "title": clean_title,
            "author": item["author"].strip(),
            "category": category_label(item["category"]),
            "source_category": item["category"].strip(),
            "public_domain": False,
            "editorial_notes": item["editorial_notes"].strip()[:800] if isinstance(item.get("editorial_notes"), str) else "",
            "requires_disclaimer": (bool(item.get("requires_disclaimer", False)) or group == "personal finance"
                                    or any(label in item["category"].casefold() for label in ("health", "legal", "medical"))),
            "parts_total": int(item.get("parts_total", 1)),
            "parts_done": 0,
            "status": "pending",
        })
        if len(formatted) == 5:
            break

    return formatted


def prune_old_archive_images(drive, archive_id):
    cutoff = datetime.now(timezone.utc) - timedelta(days=ARCHIVE_IMAGE_RETENTION_DAYS)
    folders = list_subfolders(drive, archive_id)
    deleted_count = 0

    for folder in folders:
        created_str = folder.get("createdTime")
        if not created_str:
            continue
        created_dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
        if created_dt > cutoff:
            continue

        files_map = list_files_in_folder(drive, folder["id"])
        for fname, fid in files_map.items():
            if fname.lower().endswith(".jpg"):
                drive.files().delete(fileId=fid).execute()
                deleted_count += 1

    return deleted_count


def main():
    drive = get_drive_service()

    root_id = channel_drive_root(drive, get_or_create_folder)
    state_id = get_or_create_folder(drive, "state", root_id)
    buffer_id = get_or_create_folder(drive, "buffer", root_id)
    archive_id = get_or_create_folder(drive, "archive", root_id)

    brand = read_json(drive, "brand.json", state_id)
    books_data = read_json(drive, "books.json", state_id)
    history_data = read_json(drive, "history.json", state_id)

    # 1. Sync YouTube performance metrics
    if history_data.get("uploaded"):
        verified = None
        try:
            youtube = get_youtube_service()
            verify_youtube_channel(youtube, brand)
            verified = youtube
            sync_youtube_statistics(youtube, history_data)
        except Exception as error:
            log_youtube_sync_failure("YouTube basic statistics", error)
        if verified is not None:
            # Only a client verified against the expected channel may write playlists.
            # Series Longs whose playlist insert failed, or that predate series playlists, are added here.
            if added := backfill_series_playlists(verified, drive, history_data):
                print(f"Series playlists: added {added} earlier episodes.", flush=True)
        try:
            if promoted := backfill_series_promotions(drive, archive_id, history_data):
                print(f"Series records: promoted {promoted} released episodes.", flush=True)
        except Exception as error:
            log_youtube_sync_failure("Series portrait promotion", error)
        try:
            sync_optional_youtube_analytics(history_data)
        except Exception as error:
            log_youtube_sync_failure("YouTube analytics setup", error)
        record_packaging_reach(history_data)
    audience = category_audience(history_data)
    top_categories = sorted(audience, key=lambda category: (-audience[category]["score"], category))
    print(f"Categories with comparable watch data: {top_categories or 'Not enough data; using editorial angles'}")
    upsert_json(drive, "history.json", history_data, state_id)
    try:
        save_observations(drive, state_id, archive_id, history_data)
    except Exception as error:
        log_youtube_sync_failure("Editorial observations", error)

    # Older authored-only queues can predate the channel preset.
    preset = channel_content(brand).get("preset")
    queue = books_data.setdefault("queue", [])
    nonbook_only = queue and all(item.get("content_submission") for item in queue)
    if (preset and preset != "book_narration") or (not preset and nonbook_only):
        print("Skipping book refill for a creator-managed queue.", flush=True)
        return
    pending, _, _ = available_pending_episodes(drive, buffer_id, books_data, history_data)
    pending_count = len(pending)
    if pending_count < MIN_PENDING_BOOKS:
        existing_titles = [b["title"] for b in queue]
        existing_ids = [book["id"] for book in queue] + [
            entry.get("book_id", "") for entry in history_data.get("uploaded", [])
        ]
        next_num = max((int(book_id[5:]) for book_id in existing_ids
                        if isinstance(book_id, str) and book_id.startswith("book_") and book_id[5:].isdigit()),
                       default=0) + 1
        try:
            added = generate_new_books(brand, existing_titles, top_categories, next_num)
        except RuntimeError as error:
            print(f"[Warn] Queue replenishment deferred. Existing queue kept. {error}", flush=True)
        else:
            if added:
                latest = read_json(drive, "books.json", state_id)
                latest_queue = latest.setdefault("queue", [])
                titles = {queue_title_key(book["title"]) for book in latest_queue}
                reserved_ids = set(existing_ids) | {book["id"] for book in latest_queue}
                accepted = []
                for book in added:
                    title = queue_title_key(book["title"])
                    if title in titles:
                        continue
                    while f"book_{next_num:03d}" in reserved_ids:
                        next_num += 1
                    accepted.append({**book, "id": f"book_{next_num:03d}"})
                    titles.add(title)
                    next_num += 1
                if accepted:
                    latest_queue.extend(accepted)
                    upsert_json(drive, "books.json", latest, state_id)
                added = accepted
            print(f"Replenished queue with {len(added)} new books:")
            for b in added:
                print(f" + [{b['id']}] {b['title']} ({b['category']})")
    else:
        print(f"Queue healthy ({pending_count} eligible pending books). No replenishment needed.")

    # 3. Clean old JPG assets from archive/ while keeping episode.json
    deleted_imgs = prune_old_archive_images(drive, archive_id)
    print(f"Archive cleanup complete: {deleted_imgs} old JPG files pruned.")

    print("M3 Autonomous Loop finished successfully.")


if __name__ == "__main__":
    main()
