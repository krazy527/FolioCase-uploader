"""Optional cast approval: portraits first, scene art only after the editor approves the exact portraits."""

from copy import deepcopy
from unittest.mock import Mock, patch

from foliocase.artwork import cast_gate
from foliocase.channel import episode_queue
from foliocase.drafting import draft_progress, format_draft
from foliocase.editorial import story_review
from test_channel_portal import brand
from test_story_fiction import PILOT, story_entry

EPISODE = "ep_authored_fixture_p1"


def script_with(*refs):
    return {"story_bible": {"characters": [{"id": "meera", "name": "मीरा"}, {"id": "kabir", "name": "कबीर"}]},
            "characters": [{"id": cid, "appearance": "a", "reference": ref} for cid, ref in refs]}


def test_only_episode_portraits_need_a_decision_and_retakes_change_the_fingerprint():
    script = script_with(("meera", {"image_file": "character_references/ref_meera_1.jpg"}),
                         ("kabir", {"image_file": "series/s/characters/kabir.jpg", "series": True}))
    rows = cast_gate.portrait_rows(script)
    assert [row["character_id"] for row in rows] == ["meera"] and rows[0]["name"] == "मीरा"
    assert not cast_gate.cast_approved(rows, None)
    decision = {"approved": True, "fingerprint": cast_gate.cast_fingerprint(rows)}
    assert cast_gate.cast_approved(rows, decision)
    redrawn = cast_gate.portrait_rows(script_with(("meera", {"image_file": "character_references/ref_meera_2.jpg"})))
    assert not cast_gate.cast_approved(redrawn, decision)
    assert cast_gate.cast_approved([], None)
    assert cast_gate.retakes({"retakes": {"meera": 2, "kabir": 0, "x": 99, "y": "1"}}) == {"meera": 2}
    assert not cast_gate.cast_approval_enabled({"content": {"cast_approval": True}}, {})
    assert cast_gate.cast_approval_enabled({"content": {"cast_approval": True}}, {"story_bible": {}} | script)


def test_m1_draws_portraits_waits_for_approval_and_redraws_on_retake():
    from foliocase.pipeline import buffer_workflow

    item = story_entry()
    settings = brand()
    settings["content"]["cast_approval"] = True
    values = {("state", "brand.json"): settings, ("state", "books.json"): {"queue": [item]},
              ("state", "history.json"): {"uploaded": []}}

    def read(_drive, name, folder):
        if (folder, name) not in values:
            raise FileNotFoundError(name)
        return deepcopy(values[folder, name])

    def save(_drive, name, data, folder):
        values[folder, name] = deepcopy(data)

    def run(stage, prompt, validator, **kwargs):
        result = deepcopy(PILOT["outline"] if stage == "format_outline" else PILOT["script"])
        validator(result)
        return result

    calls = []

    def artwork(_service, _folder, script, *_args, portraits_only=False, portrait_retakes=None, **_kwargs):
        calls.append(("portraits" if portraits_only else "scenes", dict(portrait_retakes or {})))
        for row in script["characters"]:
            take = (portrait_retakes or {}).get(row["id"], 0)
            row["reference"] = {"image_file": f"character_references/ref_{row['id']}_{take}.jpg"}

    def m1():
        with (
            patch.object(buffer_workflow, "get_drive_service", return_value=Mock()),
            patch.object(buffer_workflow, "get_or_create_folder", side_effect=lambda _drive, name, *_: name),
            patch.object(buffer_workflow, "read_json", side_effect=read),
            patch.object(buffer_workflow, "upsert_json", side_effect=save),
            patch.object(story_review, "read_json", side_effect=read),
            patch.object(buffer_workflow, "archive_records", return_value=[]),
            patch.object(buffer_workflow, "recent_buffer_records", return_value=[]),
            patch.object(buffer_workflow, "choose_next_episode", return_value=(item, {"angle": "Opening"})),
            patch.object(format_draft, "load_lessons", return_value={}),
            patch.object(draft_progress.ScriptProgress, "run", side_effect=run),
            patch.object(draft_progress, "read_json", side_effect=FileNotFoundError),
            patch.object(draft_progress, "upsert_json"),
            patch.object(buffer_workflow, "upload_visuals", side_effect=artwork),
        ):
            buffer_workflow.main()

    m1()  # writes the story and waits for story approval
    saved = values[EPISODE, "episode.json"]
    values[EPISODE, story_review.DECISION_FILE] = {
        "approved": True, "review_sha256": saved["story_review"]["review_sha256"], "similarity_decisions": {}}
    m1()
    assert calls == [("portraits", {})]
    saved = values[EPISODE, "episode.json"]
    assert saved["status"] == "awaiting_visuals"
    first = saved["cast_review"]
    assert first["portraits"] and not first.get("approved")

    # The editor asks for a new Meera portrait: M1 redraws only portraits, then waits again.
    meera = first["portraits"][0]["character_id"]
    values[EPISODE, cast_gate.CAST_DECISION_FILE] = {"approved": False, "retakes": {meera: 1}}
    with patch.object(episode_queue, "optional_drive_json", side_effect=lambda _s, name, folder: values.get((folder, name), {})):
        assert episode_queue.cast_hold_reason(None, EPISODE, saved) is None  # a fresh retake lets M1 run
    m1()
    assert calls[-1] == ("portraits", {meera: 1})
    second = values[EPISODE, "episode.json"]["cast_review"]
    assert second["fingerprint"] != first["fingerprint"] and second["retakes"] == {meera: 1}
    with patch.object(episode_queue, "optional_drive_json", side_effect=lambda _s, name, folder: values.get((folder, name), {})):
        assert "cast approval" in episode_queue.cast_hold_reason(None, EPISODE, values[EPISODE, "episode.json"])

    values[EPISODE, cast_gate.CAST_DECISION_FILE] = {"approved": True, "fingerprint": second["fingerprint"],
                                                     "retakes": {meera: 1}}
    m1()
    assert calls[-2:] == [("portraits", {meera: 1}), ("scenes", {meera: 1})]
    final = values[EPISODE, "episode.json"]
    assert final["status"] == "buffered" and final["cast_review"]["approved"]


def test_guided_creative_mode_turns_on_portrait_approval():
    script = {"story_bible": {"premise": "x"}}
    assert cast_gate.cast_approval_enabled({"content": {"creative_mode": "guided"}}, script)
    assert not cast_gate.cast_approval_enabled({"content": {"creative_mode": "auto"}}, script)
    assert not cast_gate.cast_approval_enabled({"content": {"creative_mode": "guided"}}, {})
