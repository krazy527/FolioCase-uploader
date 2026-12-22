"""Keep books.json small: each queue entry's full episode content lives in its own Drive file.

    state/books.json                       queue entries with light fields and a ``submission_ref``
    state/submissions/<entry id>.json      the full ``content_submission`` (scenes, Story Bible, directions, brief…)

M1 and Trial call ``hydrate`` before writing, so they see the full submission. Entries written before this change keep
their content inline and work unchanged; ``migrate_queue`` moves them out one at a time and only after the file reads
back with the same checksum. Run it with ``python -m foliocase.channel.queue_submissions --migrate [--dry-run]``.
"""

import argparse
from datetime import datetime, timezone
from hashlib import sha256
import json

from foliocase.services.drive_utils import (
    get_drive_service, get_or_create_folder, find_folder, channel_drive_root, read_bytes, read_json, upsert_bytes, upsert_json,
)

SUBMISSIONS_FOLDER = "submissions"
REF_VERSION = 1
# Large or writer-only fields. Everything else (format, input kind, story profile, rights, preset snapshot, refrain,
# thumbnail text, opening choice) stays inline because queue ranking, series ordering and the portal read it.
HEAVY_KEYS = frozenset({"scenes", "story_bible", "directions", "brief", "reference", "excerpt", "selected_concept",
                        "part_plan"})


def encode(payload):
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True).encode("utf-8")


def digest(raw):
    return sha256(raw).hexdigest()


def split_entry(entry):
    """Return (light entry, full submission bytes) or (entry, None) when nothing needs moving."""
    submission = entry.get("content_submission")
    if not isinstance(submission, dict) or entry.get("submission_ref") or not HEAVY_KEYS & submission.keys():
        return entry, None
    raw = encode(submission)
    light = {key: value for key, value in submission.items() if key not in HEAVY_KEYS}
    ref = {"version": REF_VERSION, "file": f"{entry['id']}.json", "sha256": digest(raw), "bytes": len(raw),
           "keys": sorted(HEAVY_KEYS & submission.keys())}
    return {**entry, "content_submission": light, "submission_ref": ref}, raw


def submissions_folder(service, state_id, *, create=False):
    return (get_or_create_folder if create else find_folder)(service, SUBMISSIONS_FOLDER, state_id)


def hydrate(service, state_id, entry):
    """The entry with its full submission. Inline (older) entries come back unchanged."""
    ref = entry.get("submission_ref")
    if not ref:
        return entry
    folder = submissions_folder(service, state_id)
    if not folder:
        raise ValueError(f"state/{SUBMISSIONS_FOLDER} is missing, so {entry.get('id')} cannot be written. "
                         "Restore it from Drive's trash or the books.json backup.")
    raw = read_bytes(service, ref["file"], folder)
    if digest(raw) != ref.get("sha256"):
        raise ValueError(f"{ref['file']} changed after it was queued. Restore the original or re-add the episode.")
    full = json.loads(raw.decode("utf-8"))
    return {**entry, "content_submission": {**full, **entry.get("content_submission", {})}}


def migrate_queue(service, state_id, *, dry_run=False, log=print):
    """Move inline submissions out of books.json, verifying each file before the entry is slimmed."""
    books = read_json(service, "books.json", state_id)
    queue = books.get("queue")
    if not isinstance(queue, list):
        raise ValueError("books.json has no queue.")
    plan = [(index, *split_entry(entry)) for index, entry in enumerate(queue)]
    moving = [(index, light, raw) for index, light, raw in plan if raw is not None]
    before = len(encode(books))
    log(f"{len(queue)} queue entries; {len(moving)} carry inline content to move "
        f"({sum(len(raw) for *_, raw in moving):,} bytes).")
    if dry_run or not moving:
        return {"entries": len(queue), "moved": 0, "planned": len(moving), "dry_run": dry_run}
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    upsert_json(service, f"books.backup-{stamp}.json", books, state_id)
    log(f"Backup saved as state/books.backup-{stamp}.json.")
    folder = submissions_folder(service, state_id, create=True)
    verified = {}
    for index, light, raw in moving:
        name = light["submission_ref"]["file"]
        try:
            upsert_bytes(service, name, raw, "application/json", folder)
            if digest(read_bytes(service, name, folder)) != light["submission_ref"]["sha256"]:
                raise ValueError("checksum mismatch after upload")
        except Exception as error:  # Keep this entry inline; the others still move.
            log(f"[Warn] {queue[index].get('id')} stays inline ({type(error).__name__}: {error}).")
            continue
        verified[queue[index]["id"]] = (queue[index], light)
    # Re-read just before writing, so portal or pipeline edits made meanwhile are kept.
    latest = read_json(service, "books.json", state_id)
    moved = 0
    for position, entry in enumerate(latest.get("queue", [])):
        original, light = verified.get(entry.get("id"), (None, None))
        if original is not None and entry.get("content_submission") == original.get("content_submission") \
                and not entry.get("submission_ref"):
            latest["queue"][position] = {**entry, "content_submission": light["content_submission"],
                                         "submission_ref": light["submission_ref"]}
            moved += 1
    upsert_json(service, "books.json", latest, state_id)
    log(f"Moved {moved} of {len(moving)} entries. books.json {before:,} → {len(encode(latest)):,} bytes.")
    return {"entries": len(queue), "moved": moved, "planned": len(moving), "dry_run": False,
            "backup": f"books.backup-{stamp}.json"}


def cli():
    parser = argparse.ArgumentParser(description="Move queue episode content out of books.json.")
    parser.add_argument("--migrate", action="store_true", required=True)
    parser.add_argument("--dry-run", action="store_true", help="Report what would move without writing.")
    args = parser.parse_args()
    service = get_drive_service()
    root = channel_drive_root(service, find_folder)
    state = find_folder(service, "state", root) if root else None
    if not state:
        raise SystemExit("[Error] Drive state is missing. Run M0 first.")
    migrate_queue(service, state, dry_run=args.dry_run)


if __name__ == "__main__":
    cli()
