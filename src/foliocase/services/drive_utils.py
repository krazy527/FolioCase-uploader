import http.client
import io
import json
import os
from time import sleep

from google.auth.exceptions import TransportError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload, MediaIoBaseDownload, MediaIoBaseUpload
from httplib2 import ServerNotFoundError

from foliocase.services.retry_timing import retry_after_seconds


DRIVE_TRANSPORT_ERRORS = (ConnectionError, TimeoutError, http.client.HTTPException, ServerNotFoundError, TransportError)
DRIVE_RETRY_DELAYS = (1, 2)
DRIVE_MAX_RETRY_DELAY = 15


def drive_retryable(error):
    if not isinstance(error, HttpError):
        return True
    if error.resp.status in {408, 429, 500, 502, 503, 504}:
        return True
    if error.resp.status != 403:
        return False
    try:
        reasons = json.loads(error.content)["error"]["errors"]
        return any(item.get("reason") in {"rateLimitExceeded", "userRateLimitExceeded"} for item in reasons
                   if isinstance(item, dict))
    except (ValueError, KeyError, TypeError):
        return False


def drive_call(operation, *, recover=None):
    for attempt in range(len(DRIVE_RETRY_DELAYS) + 1):
        try:
            return operation()
        except (HttpError, *DRIVE_TRANSPORT_ERRORS) as error:
            retryable = drive_retryable(error)
            status = error.resp.status if isinstance(error, HttpError) else None
            if recover and status not in {403, 429} and (retryable or status == 409):
                recovered = recover()
                if recovered is not None:
                    return recovered
            if not retryable or attempt == len(DRIVE_RETRY_DELAYS):
                raise
            hint = retry_after_seconds(error.resp) if isinstance(error, HttpError) else None
            delay = max(DRIVE_RETRY_DELAYS[attempt], hint or 0)
            if delay > DRIVE_MAX_RETRY_DELAY:
                raise
            sleep(delay)


def drive_file_metadata(service, file_id, fields):
    try:
        return drive_call(lambda: service.files().get(fileId=file_id, fields=fields).execute())
    except HttpError as error:
        if error.resp.status != 404:
            raise
        return None


def finish_drive_upload(request, *, recover=None):
    def check_upload():
        result = recover()
        return (None, result) if result is not None else None

    response = None
    while response is None:
        _, response = drive_call(request.next_chunk, recover=check_upload if recover else None)
    return response


def create_drive_file(service, metadata, *, fields="id", media=None, resumable=False):
    # Keep one Drive-issued ID even if the previous request was committed without a response.
    file_id = drive_call(lambda: service.files().generateIds(count=1).execute())["ids"][0]
    body = {**metadata, "id": file_id}

    def request():
        return service.files().create(body=body, fields=fields, **({"media_body": media()} if media else {}))

    def recover():
        return drive_file_metadata(service, file_id, fields)

    if resumable:
        return finish_drive_upload(request(), recover=recover)
    return drive_call(lambda: request().execute(), recover=recover)


def escape_drive_query_literal(value):
    """Escape a value used inside a single-quoted Google Drive query literal."""
    if not isinstance(value, str):
        value = str(value)
    return value.replace("\\", "\\\\").replace("'", "\\'")


def drive_query_literal(value):
    return escape_drive_query_literal(value)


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
    drive_call(lambda: creds.refresh(Request()))
    return build("drive", "v3", credentials=creds)


def get_youtube_service():
    creds = google_credentials(os.environ["GOOGLE_YT_REFRESH_TOKEN"])
    creds.refresh(Request())
    return build("youtube", "v3", credentials=creds)


def find_folder(service, name, parent_id=None):
    parent_filter = (
        f"'{escape_drive_query_literal(parent_id)}' in parents"
        if parent_id else "'root' in parents"
    )
    query = (
        f"name = '{escape_drive_query_literal(name)}' and mimeType = 'application/vnd.google-apps.folder' "
        f"and {parent_filter} and trashed = false"
    )
    res = drive_call(lambda: service.files().list(q=query, fields="files(id, name)").execute())
    return next((item["id"] for item in res.get("files", [])), None)


def get_or_create_folder(service, name, parent_id=None):
    folder_id = find_folder(service, name, parent_id)
    if folder_id:
        return folder_id
    meta = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    folder = create_drive_file(service, meta)
    return folder["id"]


def channel_drive_root(service, get_folder):
    configured = os.environ.get("FOLIOCASE_DRIVE_ROOT_ID", "").strip()
    if configured:
        metadata = drive_file_metadata(service, configured, "id,mimeType,trashed")
        if metadata.get("trashed") or metadata.get("mimeType") != "application/vnd.google-apps.folder":
            raise ValueError("Configured Drive root is not an available folder")
        return configured
    return get_folder(service, "FolioCase")


def list_subfolders(service, parent_id):
    query = (
        f"'{escape_drive_query_literal(parent_id)}' in parents and mimeType = 'application/vnd.google-apps.folder' "
        f"and trashed = false"
    )
    res = drive_call(lambda: service.files().list(
        q=query,
        orderBy="name asc",
        fields="files(id, name, createdTime)",
    ).execute())
    return res.get("files", [])


def iter_file_metadata(service, parent_id):
    query = f"'{escape_drive_query_literal(parent_id)}' in parents and trashed = false"
    page_token = None
    while True:
        res = drive_call(lambda: service.files().list(
            q=query, pageSize=100, pageToken=page_token, fields="nextPageToken,files(id,name,md5Checksum,version)",
        ).execute())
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
            _, done = drive_call(downloader.next_chunk)


def move_folder(service, folder_id, old_parent_id, new_parent_id):
    def check_move():
        file = drive_file_metadata(service, folder_id, "id,parents")
        parents = file.get("parents", []) if file else []
        return file if new_parent_id in parents and old_parent_id not in parents else None

    drive_call(lambda: service.files().update(
        fileId=folder_id,
        addParents=new_parent_id,
        removeParents=old_parent_id,
        fields="id, parents",
    ).execute(), recover=check_move)


def read_bytes(service, filename, parent_id):
    query = (
        f"name = '{escape_drive_query_literal(filename)}' and "
        f"'{escape_drive_query_literal(parent_id)}' in parents and trashed = false"
    )
    res = drive_call(lambda: service.files().list(q=query, fields="files(id)").execute())
    files = res.get("files", [])
    if not files:
        raise FileNotFoundError(f"{filename} not found in parent folder {parent_id}")
    return drive_call(lambda: service.files().get_media(fileId=files[0]["id"]).execute())


def read_json(service, filename, parent_id):
    return json.loads(read_bytes(service, filename, parent_id).decode("utf-8"))


def upsert_bytes(service, filename, raw_bytes, mimetype, parent_id):
    query = (
        f"name = '{escape_drive_query_literal(filename)}' and "
        f"'{escape_drive_query_literal(parent_id)}' in parents and trashed = false"
    )
    res = drive_call(lambda: service.files().list(q=query, fields="files(id)").execute())
    files = res.get("files", [])

    def media():
        return MediaIoBaseUpload(io.BytesIO(raw_bytes), mimetype=mimetype, resumable=False)

    if files:
        file_id = files[0]["id"]
        drive_call(lambda: service.files().update(fileId=file_id, media_body=media()).execute())
        return file_id

    meta = {"name": filename, "parents": [parent_id]}
    created = create_drive_file(service, meta, media=media)
    return created["id"]


def upsert_json(service, filename, payload, parent_id):
    raw = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
    return upsert_bytes(service, filename, raw, "application/json", parent_id)


def upload_review_asset(service, name, path, mime, folder_id, existing_id=None):
    def media():
        return MediaFileUpload(str(path), mimetype=mime, chunksize=8 * 1024 * 1024, resumable=True)

    fields = "id,md5Checksum"
    if existing_id:
        request = service.files().update(fileId=existing_id, media_body=media(), fields=fields)
        return finish_drive_upload(request)
    return create_drive_file(service, {"name": name, "parents": [folder_id]}, media=media, fields=fields, resumable=True)
