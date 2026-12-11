import io
import json
import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaIoBaseUpload

from brand_copy import HINDI_TAGLINE


BRAND_CONFIG = {
    "channel_name": "FolioCase",
    "tagline": "Every Book is an Investigation.",
    "tagline_hi": HINDI_TAGLINE,
    "language": "Hinglish",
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


def get_drive_service():
    creds = Credentials(
        token=None,
        refresh_token=os.environ["GOOGLE_DRIVE_REFRESH_TOKEN"],
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    )
    creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def get_or_create_folder(service, name, parent_id=None):
    parent_filter = f"'{parent_id}' in parents" if parent_id else "'root' in parents"
    query = (
        f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' "
        f"and {parent_filter} and trashed = false"
    )
    res = service.files().list(q=query, fields="files(id, name)").execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]

    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    folder = service.files().create(body=meta, fields="id").execute()
    return folder["id"]


def upsert_json(service, filename, payload, parent_id):
    query = f"name = '{filename}' and '{parent_id}' in parents and trashed = false"
    res = service.files().list(q=query, fields="files(id)").execute()
    files = res.get("files", [])

    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    media = MediaIoBaseUpload(io.BytesIO(raw), mimetype="application/json", resumable=False)

    if files:
        file_id = files[0]["id"]
        service.files().update(fileId=file_id, media_body=media).execute()
        return file_id

    meta = {"name": filename, "parents": [parent_id]}
    created = service.files().create(body=meta, media_body=media, fields="id").execute()
    return created["id"]


def main():
    service = get_drive_service()

    root_id = get_or_create_folder(service, "FolioCase")
    state_id = get_or_create_folder(service, "state", root_id)
    get_or_create_folder(service, "buffer", root_id)
    get_or_create_folder(service, "archive", root_id)

    upsert_json(service, "brand.json", BRAND_CONFIG, state_id)
    books_file_id = upsert_json(service, "books.json", INITIAL_BOOKS, state_id)
    upsert_json(service, "history.json", INITIAL_HISTORY, state_id)

    # M0 Acceptance Test: Read back books.json from Google Drive
    raw_bytes = service.files().get_media(fileId=books_file_id).execute()
    verified = json.loads(raw_bytes.decode("utf-8"))

    print("M0 Setup & Read/Write Verification Passed!")
    print(f"Root Folder ID : {root_id}")
    print(f"Books in Queue : {len(verified['queue'])}")
    for b in verified["queue"]:
        print(f" - [{b['id']}] {b['title']} ({b['category']})")


if __name__ == "__main__":
    main()