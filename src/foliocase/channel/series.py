"""Series continuity across episodes: a locked cast, canonical character portraits and an episode registry.

Drive layout under the channel root::

    series/<series_id>/series.json            title, locked cast, portrait registry, episodes, playlist ID
    series/<series_id>/characters/<id>.jpg    canonical portrait for each recurring character

The first released episode that shows a character supplies its portrait; later episodes reuse it and never
overwrite it. Identity (name, age, appearance, wardrobe, voice) comes from the series cast, so a writer cannot
drift a recurring character's face or voice between episodes.
"""

from copy import deepcopy
import json
from datetime import datetime, timezone
from hashlib import sha256

from foliocase.services.drive_utils import (
    channel_drive_root, drive_call, find_folder, get_or_create_folder, list_files_in_folder, read_json, upsert_bytes,
    upsert_json,
)

SERIES_FOLDER = "series"
SERIES_FILE = "series.json"
CHARACTERS_FOLDER = "characters"
SERIES_VERSION = 1
IDENTITY_FIELDS = ("name", "age_band", "appearance_lock", "wardrobe_rules", "voice")


def appearance_sha256(appearance):
    return sha256(" ".join(str(appearance).split()).encode("utf-8")).hexdigest()


def title_from_id(series_id):
    return series_id.replace("_", " ").title()


def empty_series(series_id, title=""):
    return {"schema_version": SERIES_VERSION, "series_id": series_id, "title": title or title_from_id(series_id),
            "cast": [], "characters": {}, "episodes": {}}


def series_folder(drive, series_id, *, create=False):
    root = channel_drive_root(drive, get_or_create_folder if create else find_folder)
    if not root:
        return None
    lookup = get_or_create_folder if create else find_folder
    parent = lookup(drive, SERIES_FOLDER, root)
    return lookup(drive, series_id, parent) if parent else None


def load_series(drive, series_id):
    """The saved series record, or None before its first released episode."""
    folder = series_folder(drive, series_id)
    if not folder:
        return None
    try:
        data = read_json(drive, SERIES_FILE, folder)
    except FileNotFoundError:
        return None
    if data.get("schema_version") != SERIES_VERSION or data.get("series_id") != series_id:
        raise ValueError(f"series/{series_id}/{SERIES_FILE} has an unsupported format. Check it before writing.")
    return data


def save_series(drive, data):
    upsert_json(drive, SERIES_FILE, data, series_folder(drive, data["series_id"], create=True))


def locked_cast(series):
    return {row["id"]: row for row in (series or {}).get("cast", [])}


def cast_prompt(series, profile):
    """Writer guidance listing the recurring characters whose identity is locked."""
    cast = list(locked_cast(series).values())
    if not cast:
        return ""
    number = profile.get("episode_number")
    episode = f"Episode {number} of" if number else "An episode of"
    rows = [{key: row[key] for key in ("id", *IDENTITY_FIELDS, "role") if key in row} for row in cast]
    return (f"\n{episode} the series {series['title']}. Reuse these recurring characters with the same id, name, "
            "age, appearance, wardrobe and voice; give them new goals and arcs for this episode only when the story "
            "needs them: " + json.dumps(rows, ensure_ascii=False, sort_keys=True))


def lock_bible(bible, series, profile):
    """Return a Bible whose recurring characters carry the series identity, and check required characters."""
    required = set(profile.get("recurring_character_ids", []))
    cast = locked_cast(series)
    present = {row["id"] for row in bible["characters"]}
    if missing := sorted(required - present):
        raise ValueError("Include the recurring series characters: " + ", ".join(missing))
    characters = []
    for row in bible["characters"]:
        locked = cast.get(row["id"])
        if locked:
            row = {**row, **{key: deepcopy(locked[key]) for key in IDENTITY_FIELDS if key in locked}}
            if "voice" not in locked:
                row.pop("voice", None)
        characters.append(row)
    if sum("voice" in row for row in characters) > 5:
        raise ValueError("The series cast and this episode give voices to more than five speaking characters")
    return {**bible, "characters": characters, "series_id": profile["series_id"],
            **({"episode_number": profile["episode_number"]} if profile.get("episode_number") else {})}


def attach_portraits(script, series):
    """Point each visual cast entry at its canonical portrait when the identity still matches."""
    registry = (series or {}).get("characters", {})
    characters = []
    for row in script.get("characters", []):
        entry = registry.get(row["id"])
        if entry and entry.get("file_id") and entry.get("appearance_sha256") == appearance_sha256(row["appearance"]):
            row = {**row, "series_portrait": {"file_id": entry["file_id"], "image_file": entry["image_file"],
                                              "source_episode": entry.get("source_episode")}}
        characters.append(row)
    return {**script, "characters": characters}


def check_episode(series, profile, episode_id):
    """An episode number belongs to one episode. Retries of the same episode are fine."""
    number = profile.get("episode_number")
    saved = ((series or {}).get("episodes") or {}).get(str(number)) if number else None
    if saved and saved.get("episode_id") != episode_id:
        raise ValueError(f"Episode {number} of {profile['series_id']} is already {saved['episode_id']}. "
                         "Choose another episode number.")


def episode_series(drive, entry, episode_id):
    """Read-only series record for a queued series episode; checks that its episode number is still free."""
    profile = (entry.get("content_submission") or {}).get("story_profile") or {}
    series_id = profile.get("series_id")
    if not isinstance(series_id, str) or not series_id:
        return None
    series = load_series(drive, series_id)
    check_episode(series, profile, episode_id)
    return series


def register_release(series, episode, portraits):
    """Record a released episode, add new cast identities and canonical portraits. Existing entries win."""
    script = episode["script"]
    profile = episode.get("content_profile") or {}
    data = deepcopy(series)
    if profile.get("series_title") and data["title"] == title_from_id(data["series_id"]):
        data["title"] = profile["series_title"]
    known = locked_cast(data)
    for row in script.get("story_bible", {}).get("characters", []):
        if row["id"] not in known:
            data["cast"].append({key: deepcopy(row[key]) for key in ("id", "role", *IDENTITY_FIELDS) if key in row})
    appearances = {row["id"]: row["appearance"] for row in script.get("characters", [])}
    for char_id, entry in portraits.items():
        if char_id not in data["characters"] and char_id in appearances:
            data["characters"][char_id] = {**entry, "appearance_sha256": appearance_sha256(appearances[char_id]),
                                           "source_episode": episode["episode_id"]}
    receipt = episode.get("youtube_upload") or {}
    number = profile.get("episode_number")
    key = str(number) if number else episode["episode_id"]
    data["episodes"][key] = {**data["episodes"].get(key, {}), "episode_id": episode["episode_id"],
                             **({"episode_number": number} if number else {}),
                             **{field: receipt[field] for field in ("youtube_video_id", "short_video_id") if receipt.get(field)},
                             "released_at": data["episodes"].get(key, {}).get("released_at")
                             or datetime.now(timezone.utc).isoformat(timespec="seconds")}
    return data


def promote_release(drive, episode, episode_folder):
    """Copy this episode's new portraits into the series folder and update the registry. Best effort by design."""
    profile = episode.get("content_profile") or {}
    series_id = profile.get("series_id")
    if not series_id or not episode.get("script", {}).get("story_bible"):
        return None
    series = load_series(drive, series_id) or empty_series(series_id, profile.get("series_title", ""))
    folder = series_folder(drive, series_id, create=True)
    characters_folder = get_or_create_folder(drive, CHARACTERS_FOLDER, folder)
    existing = list_files_in_folder(drive, characters_folder)
    references = find_folder(drive, "character_references", episode_folder)
    saved = list_files_in_folder(drive, references) if references else {}
    portraits = {}
    for row in episode["script"].get("characters", []):
        reference = (row.get("reference") or {}).get("image_file", "")
        source = saved.get(reference.removeprefix("character_references/"))
        if row["id"] in series["characters"] or row.get("series_portrait") or not source:
            continue
        name = f"{row['id']}.jpg"
        if name in existing:
            file_id = existing[name]
        else:
            raw = drive_call(lambda: drive.files().get_media(fileId=source).execute())
            file_id = upsert_bytes(drive, name, raw, "image/jpeg", characters_folder)
        portraits[row["id"]] = {"file_id": file_id, "image_file": f"{SERIES_FOLDER}/{series_id}/{CHARACTERS_FOLDER}/{name}"}
    updated = register_release(series, episode, portraits)
    if updated != series:
        save_series(drive, updated)
    print(f"Series {series_id}: {len(portraits)} new canonical portraits, {len(updated['cast'])} cast entries.",
          flush=True)
    return updated


def episode_key(profile, episode_id):
    number = profile.get("episode_number")
    return str(number) if number else episode_id


def promoted(series, profile, episode_id):
    return bool(((series or {}).get("episodes") or {}).get(episode_key(profile, episode_id), {}).get("released_at"))


def backfill_series_promotions(drive, archive_id, history):
    """M3: promote released series episodes whose promotion failed at release, from their archive folders."""
    count = 0
    cache = {}
    for entry in history.get("uploaded", []):
        profile = entry.get("content_profile") or {}
        series_id, episode_id = profile.get("series_id"), entry.get("episode_id")
        if not series_id or not episode_id:
            continue
        if series_id not in cache:
            cache[series_id] = load_series(drive, series_id)
        if promoted(cache[series_id], profile, episode_id):
            continue
        folder = find_folder(drive, episode_id, archive_id)
        if not folder:
            continue
        try:
            episode = read_json(drive, "episode.json", folder)
        except FileNotFoundError:
            continue
        cache[series_id] = promote_release(drive, episode, folder) or cache[series_id]
        count += 1
    return count


def series_wait_reason(drive, entry, queue):
    """Hold a later episode until every earlier queued episode of its series is released and promoted.

    Its locked cast and portraits come from those releases, so drafting it earlier would generate new faces.
    """
    profile = (entry.get("content_submission") or {}).get("story_profile") or {}
    series_id, number = profile.get("series_id"), profile.get("episode_number")
    if not series_id or not isinstance(number, int) or number <= 1:
        return None
    earlier = []
    for row in queue:
        other = (row.get("content_submission") or {}).get("story_profile") or {}
        if other.get("series_id") == series_id and isinstance(other.get("episode_number"), int) \
                and other["episode_number"] < number:
            earlier.append((other["episode_number"], row))
    if not earlier:
        return None
    unreleased = sorted(n for n, row in earlier if row.get("status") != "published")
    if unreleased:
        return f"Waiting for Episode {unreleased[0]} of {series_id} to be released, so the series cast is locked."
    series = load_series(drive, series_id)
    pending = sorted(n for n, row in earlier if not promoted(series, {"episode_number": n}, ""))
    if pending:
        return f"Waiting for Episode {pending[0]} of {series_id} to be promoted to the series record (M3 retries)."
    return None
