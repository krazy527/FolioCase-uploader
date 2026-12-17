import io
import json
import os

from googleapiclient.http import MediaIoBaseUpload

from foliocase.channel.brand_copy import HINDI_TAGLINE
from foliocase.editorial.editorial_lessons import LESSONS_FILE, seed_lessons
from foliocase.services.drive_utils import channel_drive_root, create_drive_file, drive_call, get_drive_service, get_or_create_folder, list_files_in_folder


BRAND_CONFIG = {
    "channel_name": "FolioCase",
    "tagline": "Every Book is an Investigation.",
    "tagline_hi": HINDI_TAGLINE,
    "language": "Hinglish",
    "publishing": {"long_interval_hours": 48, "long_lead_hours": 48, "short_delay_hours": 12},
    "palette": {
        "background": "#121212",
        "accent": "#EF4444",
        "text": "#FAF5EF"
    },
    "voice": {
        "provider": "edge-tts",
        "voice_id": "hi-IN-MadhurNeural",
        "rate": "+4%",
        "pitch": "-2Hz"
    },
    "visual_style_suffix": (
        "cinematic noir graphic novel illustration, moody dramatic rim lighting, "
        "charcoal shadows with subtle crimson highlights, 16:9 widescreen, no text, no watermarks"
    )
}

INITIAL_BOOKS = {
    "queue": [
        {
            "id": "book_001",
            "title": "The Death of Ivan Ilyich",
            "author": "Leo Tolstoy",
            "category": "Philosophical Fiction",
            "public_domain": True,
            "requires_disclaimer": False,
            "parts_total": 1,
            "parts_done": 0,
            "status": "pending"
        },
        {
            "id": "book_002",
            "title": "The Mom Test",
            "author": "Rob Fitzpatrick",
            "category": "Entrepreneurship",
            "public_domain": False,
            "requires_disclaimer": False,
            "parts_total": 1,
            "parts_done": 0,
            "status": "pending"
        },
        {
            "id": "book_003",
            "title": "Four Thousand Weeks",
            "author": "Oliver Burkeman",
            "category": "Productivity",
            "public_domain": False,
            "requires_disclaimer": False,
            "parts_total": 1,
            "parts_done": 0,
            "status": "pending"
        },
        {
            "id": "book_004",
            "title": "The Scout Mindset",
            "author": "Julia Galef",
            "category": "Critical Thinking",
            "public_domain": False,
            "requires_disclaimer": False,
            "parts_total": 1,
            "parts_done": 0,
            "status": "pending"
        },
        {
            "id": "book_005",
            "title": "The Geometry of Wealth",
            "author": "Brian Portnoy",
            "category": "Personal Finance",
            "public_domain": False,
            "requires_disclaimer": True,
            "parts_total": 1,
            "parts_done": 0,
            "status": "pending"
        }
    ]
}

INITIAL_HISTORY = {
    "uploaded": [],
    "last_category": None
}


def main():
    service = get_drive_service()

    root_id = channel_drive_root(service, get_or_create_folder)
    state_id = get_or_create_folder(service, "state", root_id)
    get_or_create_folder(service, "buffer", root_id)
    get_or_create_folder(service, "archive", root_id)

    state_files = list_files_in_folder(service, state_id)
    configured = bool(os.environ.get("FOLIOCASE_DRIVE_ROOT_ID", "").strip())
    defaults = {
        "brand.json": {"channel_name": "My channel", "tagline": "", "content": {"publication_mode": "private"}}
        if configured else BRAND_CONFIG,
        "books.json": {"queue": []} if configured else INITIAL_BOOKS,
        "history.json": INITIAL_HISTORY,
        LESSONS_FILE: seed_lessons(),
    }
    for filename, payload in defaults.items():
        if filename in state_files:
            print(f"Preserved {filename}")
            continue

        raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        created = create_drive_file(
            service, {"name": filename, "parents": [state_id]},
            media=lambda: MediaIoBaseUpload(io.BytesIO(raw), mimetype="application/json", resumable=False),
        )
        state_files[filename] = created["id"]
        print(f"Created {filename}")

    raw = drive_call(lambda: service.files().get_media(fileId=state_files["books.json"]).execute())
    queue = json.loads(raw)["queue"]
    if not isinstance(queue, list):
        raise ValueError("books.json must contain a queue list")

    print(f"M0 setup complete. Books in queue: {len(queue)}")


if __name__ == "__main__":
    main()
