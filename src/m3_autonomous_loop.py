import json
import os
import urllib.request
from datetime import datetime, timedelta, timezone
from drive_utils import (
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    list_files_in_folder,
    list_subfolders,
    read_json,
    upsert_json,
)
from youtube_analytics import log_youtube_sync_failure, sync_optional_youtube_analytics

GEMINI_MODEL = "gemini-3.5-flash-lite"
MIN_PENDING_BOOKS = 3
ARCHIVE_IMAGE_RETENTION_DAYS = 30


def sync_youtube_statistics(youtube, history_data):
    uploaded = history_data.get("uploaded", [])
    video_ids = [item["youtube_video_id"] for item in uploaded if item.get("youtube_video_id")]
    if not video_ids:
        return {}

    stats_by_id = {}
    for i in range(0, len(video_ids), 50):
        batch = ",".join(video_ids[i : i + 50])
        res = youtube.videos().list(part="statistics,status", id=batch).execute()
        for item in res.get("items", []):
            stats = item.get("statistics", {})
            status = item.get("status", {})
            stats_by_id[item["id"]] = {
                "views": int(stats.get("viewCount", 0)),
                "likes": int(stats.get("likeCount", 0)),
                "comments": int(stats.get("commentCount", 0)),
                "privacy_status": status.get("privacyStatus", "unknown"),
            }

    category_scores = {}
    for entry in uploaded:
        vid = entry.get("youtube_video_id")
        if vid in stats_by_id:
            entry["stats"] = stats_by_id[vid]
            cat = entry.get("category", "General")
            score = stats_by_id[vid]["views"] + (stats_by_id[vid]["likes"] * 10)
            category_scores[cat] = category_scores.get(cat, 0) + score

    return category_scores


def generate_new_books(brand, existing_titles, top_categories, next_id_num):
    api_key = os.environ["GEMINI_API_KEY"]
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{GEMINI_MODEL}:generateContent?key={api_key}"

    def normalize(title):
        base = title.split(":")[0].split(" - ")[0].strip().lower()
        return "".join(ch for ch in base if ch.isalnum())

    seen_titles = {normalize(t) for t in existing_titles if t}

    fav_hint = (
        f"Prioritize high-engagement categories like: {', '.join(top_categories[:3])}."
        if top_categories
        else "Mix diverse categories: Psychology, Biography, Science, Business, Public-Domain Fiction."
    )

    prompt = f"""
You are the content strategist for '{brand["channel_name"]}' ({brand["tagline"]}), a movie-recap style Hinglish videobook channel.
Suggest 7 new high-hook books to add to the production queue.

Rules:
1. Do NOT repeat any of these existing books: {json.dumps(existing_titles)}
2. Every book in this batch MUST have a DIFFERENT category (no consecutive same-category episodes).
3. {fav_hint}
4. Only mark "public_domain": true for pre-1928 works; for modern non-fiction, set "public_domain": false.
5. Set "requires_disclaimer": true for Personal Finance, Investing, Health, or Legal topics; otherwise false.
6. Keep "parts_total": 1 so each book fits cleanly into a 12-16 minute episode.

Return ONLY valid JSON:
{{
  "new_books": [
    {{
      "title": "Exact Book Title",
      "author": "Author Name",
      "category": "Category Name",
      "public_domain": false,
      "requires_disclaimer": false,
      "parts_total": 1
    }}
  ]
}}
""".strip()

    body = json.dumps({
        "contents": [{"parts": [{"text": prompt}]}],
        "generationConfig": {
            "temperature": 0.7,
            "responseMimeType": "application/json",
        },
    }).encode("utf-8")

    req = urllib.request.Request(
        url,
        data=body,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=90) as resp:
        raw_resp = json.loads(resp.read().decode("utf-8"))

    parsed = json.loads(raw_resp["candidates"][0]["content"]["parts"][0]["text"])
    formatted = []
    for item in parsed.get("new_books", []):
        clean_title = item["title"].strip()
        norm_key = normalize(clean_title)
        if not norm_key or norm_key in seen_titles:
            continue

        seen_titles.add(norm_key)
        formatted.append({
            "id": f"book_{next_id_num + len(formatted):03d}",
            "title": clean_title,
            "author": item["author"].strip(),
            "category": item["category"].strip(),
            "public_domain": bool(item.get("public_domain", False)),
            "requires_disclaimer": bool(item.get("requires_disclaimer", False)),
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

    root_id = get_or_create_folder(drive, "FolioCase")
    state_id = get_or_create_folder(drive, "state", root_id)
    archive_id = get_or_create_folder(drive, "archive", root_id)

    brand = read_json(drive, "brand.json", state_id)
    books_data = read_json(drive, "books.json", state_id)
    history_data = read_json(drive, "history.json", state_id)

    # 1. Sync YouTube performance metrics
    cat_scores = {}
    if history_data.get("uploaded"):
        try:
            cat_scores = sync_youtube_statistics(get_youtube_service(), history_data)
        except Exception as error:
            log_youtube_sync_failure("YouTube basic statistics", error)
        try:
            sync_optional_youtube_analytics(history_data)
        except Exception as error:
            log_youtube_sync_failure("YouTube analytics setup", error)
    top_categories = sorted(cat_scores, key=cat_scores.get, reverse=True)
    print(f"Top categories: {top_categories or 'Not enough data yet'}")
    upsert_json(drive, "history.json", history_data, state_id)

    # 2. Replenish books.json if pending queue is low
    queue = books_data.setdefault("queue", [])
    pending_count = sum(1 for b in queue if b.get("status") == "pending")
    if pending_count < MIN_PENDING_BOOKS:
        existing_titles = [b["title"] for b in queue]
        next_num = len(queue) + 1
        added = generate_new_books(brand, existing_titles, top_categories, next_num)
        queue.extend(added)
        print(f"Replenished queue with {len(added)} new books:")
        for b in added:
            print(f" + [{b['id']}] {b['title']} ({b['category']})")
    else:
        print(f"Queue healthy ({pending_count} pending books). No replenishment needed.")

    # 3. Clean old JPG assets from archive/ while keeping episode.json
    deleted_imgs = prune_old_archive_images(drive, archive_id)
    print(f"Archive cleanup complete: {deleted_imgs} old JPG files pruned.")

    upsert_json(drive, "books.json", books_data, state_id)
    print("M3 Autonomous Loop finished successfully.")


if __name__ == "__main__":
    main()
