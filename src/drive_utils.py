import io
import json
import os
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload, MediaIoBaseUpload


def google_credentials(refresh_token):
    return Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri="https://oauth2.googleapis.com/token",
        client_id=os.environ["GOOGLE_CLIENT_ID"],
        client_secret=os.environ["GOOGLE_CLIENT_SECRET"],
    )


def get_drive_service():
    creds = google_credentials(os.environ["GOOGLE_DRIVE_REFRESH_TOKEN"])
    creds.refresh(Request())
    return build("drive", "v3", credentials=creds)


def get_youtube_service():
    creds = google_credentials(os.environ["GOOGLE_YT_REFRESH_TOKEN"])
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def find_folder(service, name, parent_id=None):
    parent_filter = f"'{parent_id}' in parents" if parent_id else "'root' in parents"
    query = (
        f"name = '{name}' and mimeType = 'application/vnd.google-apps.folder' "
        f"and {parent_filter} and trashed = false"
    )
    res = service.files().list(q=query, fields="files(id, name)").execute()
    return next((item["id"] for item in res.get("files", [])), None)


def get_or_create_folder(service, name, parent_id=None):
    folder_id = find_folder(service, name, parent_id)
    if folder_id:
        return folder_id
    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    folder = service.files().create(body=meta, fields="id").execute()
    return folder["id"]


def list_subfolders(service, parent_id):
    query = (
        f"'{parent_id}' in parents and mimeType = 'application/vnd.google-apps.folder' "
        f"and trashed = false"
    )
    res = service.files().list(
        q=query,
        orderBy="name asc",
        fields="files(id, name, createdTime)",
    ).execute()
    return res.get("files", [])


def iter_file_metadata(service, parent_id):
    query = f"'{parent_id}' in parents and trashed = false"
    page_token = None
    while True:
        res = service.files().list(
            q=query, pageSize=100, pageToken=page_token, fields="nextPageToken,files(id,name,md5Checksum,version)",
        ).execute()
        yield from res.get("files", [])
        page_token = res.get("nextPageToken")
        if not page_token:
            return


def list_file_metadata(service, parent_id):
    return {item["name"]: item for item in iter_file_metadata(service, parent_id)}


def list_files_in_folder(service, parent_id):
    return {name: item["id"] for name, item in list_file_metadata(service, parent_id).items()}


def download_file(service, file_id, dest_path):
    request = service.files().get_media(fileId=file_id)
    with open(dest_path, "wb") as fh:
        downloader = MediaIoBaseDownload(fh, request)
        done = False
        while not done:
            _, done = downloader.next_chunk(num_retries=3)


def move_folder(service, folder_id, old_parent_id, new_parent_id):
    service.files().update(
        fileId=folder_id,
        addParents=new_parent_id,
        removeParents=old_parent_id,
        fields="id, parents",
    ).execute()


def read_json(service, filename, parent_id):
    query = f"name = '{filename}' and '{parent_id}' in parents and trashed = false"
    res = service.files().list(q=query, fields="files(id)").execute()
    files = res.get("files", [])
    if not files:
        raise FileNotFoundError(f"{filename} not found in parent folder {parent_id}")
    raw = service.files().get_media(fileId=files[0]["id"]).execute()
    return json.loads(raw.decode("utf-8"))


def upsert_bytes(service, filename, raw_bytes, mimetype, parent_id):
    query = f"name = '{filename}' and '{parent_id}' in parents and trashed = false"
    res = service.files().list(q=query, fields="files(id)").execute()
    files = res.get("files", [])

    media = MediaIoBaseUpload(io.BytesIO(raw_bytes), mimetype=mimetype, resumable=False)
    if files:
        file_id = files[0]["id"]
        service.files().update(fileId=file_id, media_body=media).execute()
        return file_id

    meta = {"name": filename, "parents": [parent_id]}
    created = service.files().create(body=meta, media_body=media, fields="id").execute()
    return created["id"]


def upsert_json(service, filename, payload, parent_id):
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return upsert_bytes(service, filename, raw, "application/json", parent_id)


def upload_review_asset(service, name, path, mime, folder_id, existing_id=None):
    media = MediaFileUpload(str(path), mimetype=mime, chunksize=8 * 1024 * 1024, resumable=True)
    if existing_id:
        request = service.files().update(fileId=existing_id, media_body=media, fields="id,md5Checksum")
    else:
        request = service.files().create(body={"name": name, "parents": [folder_id]}, media_body=media,
                                         fields="id,md5Checksum")
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=3)
    return response
