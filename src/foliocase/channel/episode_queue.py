"""Read episode records, choose a pending book and track prior examples."""

import http.client
import re
import time
import unicodedata

from foliocase.channel.book_catalog import cached_catalog, catalog_hint, catalog_identity, lookup_catalog
from foliocase.drafting.draft_models import ask_gemini
from foliocase.services.drive_utils import escape_drive_query_literal, read_json, upsert_json
from foliocase.editorial.editorial_review import (
    DECISION_FILE, REVIEW_VERSION, decision_matches, draft_correction, review_fingerprint, review_input,
    source_excerpts,
)
from foliocase.channel import episode_selection as selection
from foliocase.channel.series import series_wait_reason
from foliocase.artwork.cast_gate import CAST_DECISION_FILE, cast_approved, retakes
from foliocase.editorial.story_review import DECISION_FILE as STORY_DECISION_FILE, review_outdated, story_waiting


EPISODE_PATTERN = re.compile(r"ep_(.+)_p([1-9]\d*)")


def normalize_title(title):
    title = unicodedata.normalize("NFKC", title).casefold().translate(str.maketrans("", "", "'’ʼ"))
    words = re.findall(r"[^\W_]+", title)
    if words and words[0] in {"the", "a", "an"}:
        words = words[1:]
    # Common English spellings of the Tolstoy title are the same book.
    words = ["ilyich" if word in {"ilyitch", "ilich", "ilitch"} else word for word in words]
    if words == ["ivan", "ilyich"]:
        words = ["death", "of", *words]
    return " ".join(words)


def episode_matches(record, book_id, book_title, part):
    episode_id = record.get("episode_id") or ""
    if episode_id == f"ep_{book_id}_p{part}":
        return True
    match = EPISODE_PATTERN.fullmatch(episode_id)
    other_id = record.get("book_id") or (match[1] if match else "")
    other_part = record.get("part") or (int(match[2]) if match else None)
    if other_id and other_id == book_id:
        return other_part is None or other_part == part
    other_title = normalize_title(record.get("book_title") or record.get("title") or "")
    return bool(other_title and other_title == normalize_title(book_title))


def list_episode_folders(service, parent_id):
    page_token = None
    while True:
        page = service.files().list(
            q=(
                f"'{escape_drive_query_literal(parent_id)}' in parents "
                "and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
            ),
            fields="nextPageToken,files(id,name)", orderBy="name", pageSize=100, pageToken=page_token,
        ).execute()
        yield from page.get("files", [])
        page_token = page.get("nextPageToken")
        if not page_token:
            return


def archive_records(service, archive_id, known_books):
    titles = {book["id"]: book["title"] for book in known_books}
    records = []
    for folder in list_episode_folders(service, archive_id):
        match = EPISODE_PATTERN.fullmatch(folder["name"])
        record = {"episode_id": folder["name"]}
        if match:
            record.update(book_id=match[1], part=int(match[2]), book_title=titles.get(match[1]))
        else:
            record["book_title"] = folder["name"]
        try:
            record.update(read_json(service, "episode.json", folder["id"]))
        except FileNotFoundError:
            pass
        records.append(record)
    return records


def recent_buffer_records(service, buffer_id, limit=10):
    folders = service.files().list(
        q=(
            f"'{escape_drive_query_literal(buffer_id)}' in parents "
            "and mimeType = 'application/vnd.google-apps.folder' and trashed = false"
        ),
        fields="files(id, name)",
        orderBy="modifiedTime desc",
        pageSize=limit,
    ).execute().get("files", [])
    records = []
    for folder in folders:
        if not EPISODE_PATTERN.fullmatch(folder.get("name", "")):
            continue
        try:
            record = read_json(service, "episode.json", folder["id"])
        except FileNotFoundError:
            continue
        record.setdefault("episode_id", folder["name"])
        records.append(record)
    return records


def original_example_names(record):
    script = record.get("script")
    if not isinstance(script, dict) or script.get("opening_mode") != "idea":
        return []

    names = []

    def add_name(value):
        if isinstance(value, str) and value.strip():
            name = " ".join(value.strip().split())
            if name.casefold() not in {existing.casefold() for existing in names}:
                names.append(name)

    declared_names = script.get("example_character_names", [])
    if isinstance(declared_names, list):
        for name in declared_names:
            add_name(name)

    cast = script.get("cast")
    if isinstance(cast, dict):
        for actor in cast.values():
            if isinstance(actor, dict):
                add_name(actor.get("name"))

    characters = script.get("characters", [])
    if isinstance(characters, list):
        for character in characters:
            if not isinstance(character, dict):
                continue
            appearance = character.get("appearance")
            if isinstance(appearance, str):
                leading_phrase = appearance.split(",", 1)[0].strip()
                words = leading_phrase.split()
                excluded_leads = {"A", "An", "The", "Fictional", "Indian", "Russian", "American", "Nurse"}
                if (len(words) <= 2 and words and words[0] not in excluded_leads
                        and all(word[:1].isupper() and word[1:].islower() for word in words)):
                    add_name(leading_phrase)

    for field in ("youtube_description_en", "youtube_description"):
        description = script.get(field, "")
        if isinstance(description, str):
            for match in re.finditer(
                r"\b([A-Z][a-z]{1,30})\s+(?=(?:is|was|has|will|can|keeps|makes|needs|wants|asks)\b)",
                description,
            ):
                add_name(match.group(1))
    return names


def validate_example_character_names(names, recent_names):
    if not isinstance(names, list) or any(not isinstance(name, str) or not name.strip() for name in names):
        raise ValueError("example_character_names must be a list of non-empty strings")
    recent = {unicodedata.normalize("NFKC", name).casefold() for name in recent_names}
    repeated = [
        name for name in names
        if unicodedata.normalize("NFKC", " ".join(name.split())).casefold() in recent
    ]
    if repeated:
        raise ValueError(
            "Use a different name for the new original example; repeated recent name(s): "
            + ", ".join(repeated)
        )


def recent_original_example_names(history, archived, buffered, current_episode_id, limit=10):
    archived_by_id = {record.get("episode_id"): record for record in archived if record.get("episode_id")}
    uploaded_ids = []
    for row in reversed(history.get("uploaded", [])):
        if row.get("episode_id"):
            uploaded_ids.append(row["episode_id"])
            if len(uploaded_ids) == limit:
                break
    recent_archived = [archived_by_id[episode_id] for episode_id in uploaded_ids if episode_id in archived_by_id]
    if not recent_archived and not uploaded_ids:
        recent_archived = list(reversed(archived[-limit:]))

    names = []
    seen = set()
    for record in [*buffered[:limit], *recent_archived]:
        episode_id = record.get("episode_id")
        if episode_id == current_episode_id:
            continue
        for name in original_example_names(record):
            key = unicodedata.normalize("NFKC", name).casefold()
            if key not in seen:
                seen.add(key)
                names.append(name)
    return names


def original_example_guidance(names):
    listed_names = ", ".join(names) if names else "(none recorded)"
    return (
        "For a new hypothetical example, avoid these character names used in recent original examples:\n"
        f"{listed_names}.\n"
        "Do not reuse a listed name for an invented example. A named person is optional; prefer an "
        "unnamed role when it is clear. This restriction does not apply to established characters "
        "from the current book or the locked cast of this book's earlier parts."
    )


def eligible_episode_books(books_data, history_data, archived=()):
    queue = books_data.get("queue", [])
    blocked = [*history_data.get("uploaded", []), *archived]
    published_titles = {normalize_title(book["title"]) for book in queue if book.get("status") == "published"}
    candidates, excluded = [], []
    candidate_titles = set()
    for book in queue:
        part = book.get("parts_done", 0) + 1
        if book.get("status") != "pending" or part > book.get("parts_total", 1):
            continue
        title_key = normalize_title(book["title"])
        reason = selection.suitability_issue(book)
        if not reason and (title_key in published_titles or any(
                episode_matches(record, book["id"], book["title"], part) for record in blocked)):
            reason = "This book or part is already covered."
        if not reason and title_key in candidate_titles:
            reason = "Another eligible queue entry already represents this book."
        if reason:
            excluded.append({"book_id": book["id"], "title": book["title"], "reason": reason})
        else:
            candidates.append(book)
            candidate_titles.add(title_key)
    return candidates, excluded


def optional_drive_json(service, filename, folder_id):
    try:
        return read_json(service, filename, folder_id)
    except FileNotFoundError:
        return {}


def prepare_book_context(service, state_id, book):
    if cached_catalog(book) or any(source["excerpt"] for source in source_excerpts(book)):
        return book
    try:
        entry = lookup_catalog(book)
    except (OSError, ValueError, http.client.HTTPException) as error:
        print(f"[Warn] Open Library catalog unavailable ({type(error).__name__}). Using the book idea and example.",
              flush=True)
        return book

    books = read_json(service, "books.json", state_id)
    for queued in books["queue"]:
        if queued["id"] != book["id"] or catalog_identity(queued) != entry["identity"]:
            continue
        existing = cached_catalog(queued)
        if existing:
            return {**book, "catalog_context": existing}
        queued["catalog_context"] = entry
        upsert_json(service, "books.json", books, state_id)
        if catalog_hint(queued):
            print("Loaded and saved matching Open Library context for the selected book.", flush=True)
        else:
            print("No usable Open Library synopsis. Using the book idea and example.", flush=True)
        return {**book, "catalog_context": entry}
    return book


def editorial_selection_profiles(service, state_id, candidates, brand):
    channel = f"{brand.get('channel_name', 'FolioCase')} ({brand.get('tagline', '')})"
    stored = optional_drive_json(service, selection.PROFILE_FILE, state_id)
    if not isinstance(stored, dict):
        stored = {}
    inputs = []
    for book in candidates:
        if book.get("content_submission"):
            continue
        profile = selection.profile_input(book)
        references = [source["reference"] for source in source_excerpts(book)]
        profile["source_references"] = list(dict.fromkeys([*profile["source_references"], *references]))[:8]
        inputs.append(profile)
    keys = {row["book_id"]: selection.profile_key(row, channel) for row in inputs}
    profiles, missing, cache = {}, [], {}
    for row in inputs:
        book_id = row["book_id"]
        key = keys[book_id]
        try:
            profiles[book_id] = cache[key] = selection.normalized_profile(stored.get(key))
        except ValueError:
            missing.append(row)
    batch = missing[:12]
    if batch:
        try:
            response = ask_gemini(selection.profile_prompt(batch, channel),
                                  lambda result: selection.profile_response(result, batch), timeout=55)
        except RuntimeError:
            print("[Warn] Episode editorial profiles unavailable. Using saved profiles and neutral scores.", flush=True)
        else:
            new_profiles = selection.profile_response(response, batch)
            profiles.update(new_profiles)
            cache.update({keys[book_id]: profile for book_id, profile in new_profiles.items()})
    if cache != stored:
        upsert_json(service, selection.PROFILE_FILE, cache, state_id)
    return profiles


def editorial_hold_is_waiting(service, folder_id, book):
    package = optional_drive_json(service, "episode.json", folder_id)
    checkpoint = package.get("editorial_review", {})
    if package.get("status") != "awaiting_visuals" or checkpoint.get("status") != "held":
        return False
    fingerprint = review_fingerprint(review_input(package, book))
    if checkpoint.get("script_sha256") != fingerprint or draft_correction(package, book):
        return False
    if checkpoint.get("version") != REVIEW_VERSION:
        return False
    if not checkpoint.get("claim_hold") and decision_matches(
        optional_drive_json(service, DECISION_FILE, folder_id), fingerprint,
    ):
        return False
    retry_after = checkpoint.get("retry_after")
    return not isinstance(retry_after, (int, float)) or time.time() < retry_after


def story_hold_is_waiting(service, folder_id):
    """A story draft waiting for its editor decision keeps its folder but not its place at the front of the queue."""
    package = optional_drive_json(service, "episode.json", folder_id)
    if not package.get("story_review"):
        return None
    if review_outdated(package):
        return None  # Edited since its review: M1 reviews the story again.
    if not story_waiting(package, optional_drive_json(service, STORY_DECISION_FILE, folder_id)):
        return cast_hold_reason(service, folder_id, package)
    if package["story_review"].get("status") == "blocked":
        return "The story review has blocking findings. Edit the scenes in Buffer, then choose Re-check story."
    return "Waiting for story approval in Buffer. The saved draft is retained."


def cast_hold_reason(service, folder_id, package):
    """Portraits drawn and waiting for the editor; a retake request lets M1 redraw them."""
    review = package.get("cast_review")
    if package.get("status") != "awaiting_visuals" or not review or review.get("approved"):
        return None
    decision = optional_drive_json(service, CAST_DECISION_FILE, folder_id) or None
    if retakes(decision) != (review.get("retakes") or {}) and not (decision or {}).get("approved"):
        return None  # A new retake request: M1 should redraw now.
    if cast_approved(review.get("portraits", []), decision):
        return None
    return "Waiting for cast approval in Buffer → Cast. The portraits are saved."


def available_pending_episodes(service, buffer_id, books_data, history, archived=()):
    candidates, excluded = eligible_episode_books(books_data, history, archived)
    by_episode = {f"ep_{book['id']}_p{book.get('parts_done', 0) + 1}": book for book in candidates}
    existing = {folder["name"]: folder["id"] for folder in list_episode_folders(service, buffer_id)} if candidates else {}
    for episode_id in by_episode.keys() & existing.keys():
        book = by_episode[episode_id]
        if editorial_hold_is_waiting(service, existing[episode_id], book):
            excluded.append({"book_id": book["id"], "title": book["title"], "episode_id": episode_id,
                             "reason": "Waiting on an editorial hold. The saved draft is retained."})
            del by_episode[episode_id]
        elif reason := story_hold_is_waiting(service, existing[episode_id]):
            excluded.append({"book_id": book["id"], "title": book["title"], "episode_id": episode_id, "reason": reason})
            del by_episode[episode_id]
    queue = books_data.get("queue", [])
    for episode_id, book in list(by_episode.items()):
        if reason := series_wait_reason(service, book, queue):
            excluded.append({"book_id": book["id"], "title": book["title"], "episode_id": episode_id, "reason": reason})
            del by_episode[episode_id]
    return by_episode, existing, excluded


def choose_next_episode(service, state_id, buffer_id, books_data, history, archived, brand, *, preview=False, target_episode=None):
    by_episode, existing, excluded = available_pending_episodes(service, buffer_id, books_data, history, archived)
    if target_episode is not None:
        # A one-off selection must not replace the scheduled run's saved winner or profile cache.
        book = by_episode.get(target_episode)
        if not book:
            reason = next((row["reason"] for row in excluded if row.get("episode_id") == target_episode or
                           (not row.get("episode_id") and target_episode.rsplit("_p", 1)[0] == f"ep_{row['book_id']}")),
                          "This part is no longer pending. Reload the queue.")
            raise ValueError(f"Cannot draft {target_episode}. {reason}")
        notes, = selection.rank_candidates([book], {}, history)
        return book, {**notes, "reason": "Selected manually for M1", "resume_existing": target_episode in existing}
    for entry in excluded:
        if entry.get("episode_id"):
            print(f"Deferring {entry['episode_id']} ({entry['title']}). {entry['reason']}", flush=True)
    if not preview:
        saved = optional_drive_json(service, selection.SELECTION_FILE, state_id)
        winner = saved.get("selected") or {}
        if winner.get("episode_id") in by_episode:
            print(f"Reusing episode selection for {winner['episode_id']}.", flush=True)
            return by_episode[winner["episode_id"]], winner

    # A draft created before selection reports still owns its place in the queue.
    resumable = next((episode_id for episode_id in by_episode if episode_id in existing), None)
    candidates = list(by_episode.values())
    profiles = editorial_selection_profiles(service, state_id, candidates, brand) if candidates else {}
    ranked = selection.rank_candidates(candidates, profiles, history)
    winner = next((row for row in ranked if row["episode_id"] == resumable), ranked[0] if ranked else None)
    if winner:
        winner = {**winner, "reason": "Resume an existing draft" if resumable else "Highest eligible score",
                  "resume_existing": bool(resumable)}
    report = {"selected": winner, "candidates": ranked, "excluded": excluded}
    filename = "selection_preview.json" if preview else selection.SELECTION_FILE
    upsert_json(service, filename, report, state_id)
    for row in ranked[:4]:
        print(f"Episode candidate: {row['title']} ({row['score']:.2f}). {row['audience_reason']}", flush=True)
    print(f"Episode selection saved to {filename}.", flush=True)
    return (by_episode[winner["episode_id"]], winner) if winner else (None, None)
