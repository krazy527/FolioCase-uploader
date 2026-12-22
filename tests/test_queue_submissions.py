"""books.json keeps light queue entries; each entry's full content lives in state/submissions and is checked on read."""

from copy import deepcopy
import json
from unittest.mock import patch

import pytest

from foliocase.channel import queue_submissions as qs
from test_channel_portal import submission


class FakeDrive:
    """Files by (folder, name) as raw bytes."""

    def __init__(self, books):
        self.files = {("state", "books.json"): qs.encode(books)}
        self.fail = set()

    def read_bytes(self, _service, name, folder):
        if (folder, name) not in self.files:
            raise FileNotFoundError(name)
        return self.files[folder, name]

    def read_json(self, service, name, folder):
        return json.loads(self.read_bytes(service, name, folder))

    def upsert_bytes(self, _service, name, raw, _mime, folder):
        if name in self.fail:
            raise OSError("upload failed")
        self.files[folder, name] = raw

    def upsert_json(self, service, name, payload, folder):
        self.upsert_bytes(service, name, qs.encode(payload), "application/json", folder)

    def patches(self):
        return (patch.object(qs, "read_bytes", side_effect=self.read_bytes),
                patch.object(qs, "read_json", side_effect=self.read_json),
                patch.object(qs, "upsert_bytes", side_effect=self.upsert_bytes),
                patch.object(qs, "upsert_json", side_effect=self.upsert_json),
                patch.object(qs, "find_folder", side_effect=lambda _s, name, parent: name if any(f == name for f, _ in self.files) else None),
                patch.object(qs, "get_or_create_folder", side_effect=lambda _s, name, parent: name))


def queue():
    authored = {**submission(), "id": "authored_one"}
    brief = {**submission(), "id": "brief_two"}
    brief["content_submission"] = {k: v for k, v in brief["content_submission"].items() if k not in ("scenes",)}
    brief["content_submission"].update(input_kind="brief", brief="A short brief.")
    book = {"id": "book_three", "title": "Bad Blood", "author": "A", "category": "Business", "status": "pending"}
    return {"queue": [authored, brief, book]}


def run(drive, **kwargs):
    with drive.patches()[0], drive.patches()[1], drive.patches()[2], drive.patches()[3], drive.patches()[4], drive.patches()[5]:
        return qs.migrate_queue(None, "state", log=lambda *_: None, **kwargs)


def test_split_keeps_light_fields_and_moves_heavy_ones():
    entry = queue()["queue"][0]
    light, raw = qs.split_entry(entry)
    assert "scenes" not in light["content_submission"] and light["content_submission"]["preset"]
    assert light["submission_ref"]["file"] == "authored_one.json" and "scenes" in light["submission_ref"]["keys"]
    assert json.loads(raw) == entry["content_submission"]
    assert qs.split_entry(light) == (light, None)
    book = queue()["queue"][2]
    assert qs.split_entry(book) == (book, None)


def test_migration_backs_up_moves_verifies_and_hydrates_to_the_original():
    original = queue()
    drive = FakeDrive(original)
    result = run(drive)
    assert result["moved"] == 2 and result["planned"] == 2
    assert any(name.startswith("books.backup-") for _, name in drive.files)
    saved = json.loads(drive.files["state", "books.json"])
    assert all("scenes" not in row.get("content_submission", {}) for row in saved["queue"])
    assert saved["queue"][2] == original["queue"][2]
    with drive.patches()[0], drive.patches()[4]:
        for before, after in zip(original["queue"][:2], saved["queue"][:2]):
            assert qs.hydrate(None, "state", after)["content_submission"] == before["content_submission"]
    assert run(drive)["planned"] == 0  # running again changes nothing


def test_dry_run_writes_nothing_and_failures_stay_inline():
    drive = FakeDrive(queue())
    before = dict(drive.files)
    assert run(drive, dry_run=True) == {"entries": 3, "moved": 0, "planned": 2, "dry_run": True}
    assert drive.files == before
    drive.fail = {"brief_two.json"}
    assert run(drive)["moved"] == 1
    saved = json.loads(drive.files["state", "books.json"])
    assert "submission_ref" in saved["queue"][0] and "submission_ref" not in saved["queue"][1]


def test_edits_made_during_migration_are_kept():
    drive = FakeDrive(queue())
    real_upsert = drive.upsert_bytes

    def edit_while_uploading(service, name, raw, mime, folder):
        real_upsert(service, name, raw, mime, folder)
        if name == "authored_one.json":
            books = json.loads(drive.files["state", "books.json"])
            books["queue"][0]["content_submission"]["refrain"] = "changed meanwhile"
            drive.files["state", "books.json"] = qs.encode(books)

    drive.upsert_bytes = edit_while_uploading
    assert run(drive)["moved"] == 1
    saved = json.loads(drive.files["state", "books.json"])
    assert saved["queue"][0]["content_submission"]["refrain"] == "changed meanwhile"
    assert "scenes" in saved["queue"][0]["content_submission"]


def test_hydrate_refuses_a_changed_or_missing_file_and_leaves_inline_entries_alone():
    drive = FakeDrive(queue())
    run(drive)
    entry = json.loads(drive.files["state", "books.json"])["queue"][0]
    drive.files["submissions", "authored_one.json"] += b" "
    with drive.patches()[0], drive.patches()[4], pytest.raises(ValueError, match="changed after it was queued"):
        qs.hydrate(None, "state", entry)
    inline = queue()["queue"][1]
    assert qs.hydrate(None, "state", deepcopy(inline)) == inline
    with patch.object(qs, "find_folder", return_value=None), pytest.raises(ValueError, match="missing"):
        qs.hydrate(None, "state", entry)


def test_portal_and_pipeline_move_the_same_fields():
    import re
    from pathlib import Path
    web = Path(__file__).resolve().parents[1].joinpath("web", "lib", "queue-submissions.ts").read_text(encoding="utf-8")
    listed = re.search(r"heavyKeys = \[([^\]]+)\]", web).group(1)
    assert set(re.findall(r'"(\w+)"', listed)) == qs.HEAVY_KEYS
