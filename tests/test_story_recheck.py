"""Story review after Buffer edits, clue-line diagnosis and promised sounds that start a word.

Writer responses come from tests/fixtures/story_pilot.json. No model, Drive or publishing request is made.
"""

from copy import deepcopy
import json
from hashlib import sha256
from unittest.mock import Mock, patch

import pytest

from foliocase.channel import episode_queue
from foliocase.drafting import draft_progress, format_draft
from foliocase.editorial import story_review
from test_channel_portal import brand
from test_story_fiction import PILOT, story_entry


def promised(text):
    return [row["sound"] for row in story_review.promised_sound_findings([{"scene_id": 1, "narration": text}])]


@pytest.mark.parametrize("text, sounds", [
    ("उसकी घड़ी सैंतालीस सेकंड पीछे चलती है।", []),
    ("सीसीटीवी फुटेज में कुछ नहीं था।", []),
    ("घबराहट में उसने फ़ोन उठाया।", []),
    ("विक्रम ज़ोर से हँसा।", ["laugh"]),
    ("पूरे कोर्ट में तालियाँ बजीं।", ["clap"]),
    ("दरवाज़े पर तीसरी थाप पड़ी।", ["clap"]),
    ("“हँसो मत,” उसने कहा।", ["laugh"]),
    ("A slaughter house, then he laughed.", ["laugh"]),
    ("उसने सीटी बजाई और फिर चीख सुनाई दी।", ["scream", "whistle"]),
])
def test_promised_sounds_match_only_at_the_start_of_a_word(text, sounds):
    assert sorted(promised(text)) == sorted(sounds)


def test_clue_detail_explains_what_the_scene_says_without_putting_narration_in_the_issue():
    line = "सिक्का रिसीवर से चिपककर हल्का सा काँपा"
    assert story_review.evidence_gap("कुछ भी नहीं हुआ।", "") .startswith("The clue has no spoken line")
    assert "longer word" in story_review.evidence_gap(f"{line}कर रुक गया।", line)
    assert "None of the line's words" in story_review.evidence_gap("दरवाज़ा बंद था।", line)
    detail = story_review.evidence_gap("और तभी सिक्का रिसीवर से चिपककर ज़ोर से काँपा, सब चुप हो गए।", line)
    assert f"Expected “{line}”" in detail and "“सिक्का रिसीवर से चिपककर ज़ोर से काँपा, सब चुप" in detail
    bible = {"mystery": {"clues": [{"id": "jail_call", "kind": "clue", "planted_scene_id": 2, "evidence": line},
                                   {"id": "upi", "kind": "clue", "planted_scene_id": 1, "evidence": "उन्नीस रुपये"}],
                         "reveal": {"scene_id": 3, "clue_ids": ["jail_call", "upi"]}}}
    finding, = story_review.clue_findings(bible, [{"scene_id": 1, "narration": f"{line}, उन्नीस रुपये।"},
                                                  {"scene_id": 2, "narration": "सिक्का गिर गया।"}])
    assert finding["issue"] == "Clue jail_call is not heard in scene 2. Quote its exact spoken evidence."
    assert finding["scene_id"] == 2 and "सिक्का गिर गया" in finding["detail"]
    issues = story_review.blocking_issues({"story_bible": bible, "scenes": [{"scene_id": 1, "narration": "उन्नीस रुपये"},
                                                                         {"scene_id": 2, "narration": "x"}]},
                                          {"genre": "mystery_thriller_suspense"})
    assert issues == [finding["issue"]]  # what the writer is told (and may log) never quotes the narration


def reviewed_package():
    script = deepcopy(PILOT["script"])
    bible = deepcopy(PILOT["outline"]["story_bible"])
    quotes = {row["clue_id"]: row["text"] for row in script["clue_evidence"]}
    for clue in bible["mystery"]["clues"]:
        clue["evidence"] = quotes[clue["id"]]
    scenes = [{"scene_id": row["scene_id"], "narration": row["narration"]} for row in script["scenes"]]
    story = {"story_bible": bible, "scenes": scenes, "story_profile": {"genre": "mystery_thriller_suspense"}}
    package = {"status": "awaiting_visuals", "script": story}
    package["story_review"] = story_review.review_story(story, [], profile=story["story_profile"])
    return package


def test_the_review_key_is_unchanged_and_any_edit_makes_the_review_outdated():
    package = reviewed_package()
    review, script = package["story_review"], package["script"]
    # The approval key keeps its earlier formula, so stories approved before this change stay approved.
    legacy = [review["findings"], review["similarity"], script["story_bible"],
              [scene["narration"] for scene in script["scenes"]], *([review["claims"]] if review.get("claims") else [])]
    assert review["review_sha256"] == sha256(json.dumps(legacy, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    assert story_review.review_outdated(package) is False
    edited = deepcopy(package)
    edited["script"]["scenes"][1]["narration"] += " नई पंक्ति।"
    assert story_review.review_outdated(edited) is True
    retold = deepcopy(package)
    retold["script"]["story_bible"]["mystery"]["clues"][0]["evidence"] = "नीली स्याही"
    assert story_review.review_outdated(retold) is True
    assert story_review.review_outdated({**package, "story_review_outdated": True}) is True
    assert story_review.review_outdated({**edited, "status": "buffered"}) is False


def test_an_edited_story_is_eligible_again_so_m1_can_review_it():
    package = reviewed_package()
    blocked = deepcopy(package)
    blocked["story_review"]["status"] = "blocked"
    with patch.object(episode_queue, "optional_drive_json", side_effect=lambda _s, name, _f:
                      blocked if name == "episode.json" else {}):
        assert "Re-check story" in episode_queue.story_hold_is_waiting("drive", "folder")
    blocked["story_review_outdated"] = True
    with patch.object(episode_queue, "optional_drive_json", side_effect=lambda _s, name, _f:
                      blocked if name == "episode.json" else {}):
        assert episode_queue.story_hold_is_waiting("drive", "folder") is None


def test_m1_reviews_buffer_edits_before_the_story_gate():
    from foliocase.pipeline import buffer_workflow

    item = story_entry()
    values = {("state", "brand.json"): brand(), ("state", "books.json"): {"queue": [item]},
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
            patch.object(buffer_workflow, "upload_visuals") as artwork,
            patch.object(buffer_workflow, "review_enabled", return_value=True),
            patch.object(buffer_workflow, "review_visual_prompts"),
        ):
            buffer_workflow.main()
        return artwork

    episode = "ep_authored_fixture_p1"
    assert not m1().called
    first = values[episode, "episode.json"]
    assert first["story_review"]["status"] == "pass"
    values[episode, story_review.DECISION_FILE] = {
        "approved": True, "review_sha256": first["story_review"]["review_sha256"], "similarity_decisions": {}}

    # A Buffer edit drops the clue line from scene 2: the old approval no longer releases artwork.
    edited = deepcopy(first)
    scene = edited["script"]["scenes"][1]
    scene["narration"] = scene["narration"].replace("अक्षरों की नीली स्याही", "अक्षरों के रंग")
    edited["story_review_outdated"] = True
    values[episode, "episode.json"] = edited
    assert not m1().called
    rechecked = values[episode, "episode.json"]
    assert "story_review_outdated" not in rechecked
    assert rechecked["story_review"]["status"] == "blocked"
    blocker = next(row for row in rechecked["story_review"]["findings"] if row["kind"] == "clue_not_audible")
    assert blocker["scene_id"] == 2 and "अक्षरों के रंग" in blocker["detail"]

    # Another wording that keeps the clue line passes, but it is not what was approved: approve the new review.
    fixed = deepcopy(rechecked)
    fixed["script"]["scenes"][1]["narration"] = first["script"]["scenes"][1]["narration"] + " मीरा चुप रही।"
    fixed["story_review_outdated"] = True
    values[episode, "episode.json"] = fixed
    assert not m1().called
    passed = values[episode, "episode.json"]
    assert passed["story_review"]["status"] == "pass"
    assert passed["story_review"]["review_sha256"] != first["story_review"]["review_sha256"]
    values[episode, story_review.DECISION_FILE] = {
        "approved": True, "review_sha256": passed["story_review"]["review_sha256"], "similarity_decisions": {}}
    assert m1().call_count == 1


def test_restoring_the_approved_text_keeps_its_approval(monkeypatch):
    package = reviewed_package()
    approved = deepcopy(package["story_review"])
    edited = deepcopy(package)
    edited["script"]["scenes"][1]["narration"] += " नई पंक्ति।"
    edited["story_review"] = story_review.review_story(edited["script"], [], profile=edited["script"]["story_profile"])
    restored = deepcopy(edited)
    restored["script"]["scenes"][1]["narration"] = package["script"]["scenes"][1]["narration"]
    review = story_review.review_story(restored["script"], [], profile=restored["script"]["story_profile"])
    assert review["review_sha256"] == approved["review_sha256"]


def test_a_new_clue_line_from_the_buffer_clears_the_blocker_on_re_check():
    package = reviewed_package()
    script = package["script"]
    scene = script["scenes"][1]
    scene["narration"] = scene["narration"].replace("अक्षरों की नीली स्याही", "अक्षरों के नीले रंग")
    blocked = story_review.review_story(script, [], profile=script["story_profile"])
    assert blocked["status"] == "blocked"
    # Buffer → Story review → "Use this line" quotes the words the locked scene really says.
    clue = next(row for row in script["story_bible"]["mystery"]["clues"] if row["id"] == "clue_ink")
    clue["evidence"] = "अक्षरों के नीले रंग"
    package.update(story_review=blocked, story_review_outdated=True)
    assert story_review.review_outdated(package)
    fixed = story_review.review_story(script, [], profile=script["story_profile"])
    assert fixed["status"] != "blocked"
    assert not [row for row in fixed["findings"] if row["kind"] == "clue_not_audible"]


def test_a_blocked_review_from_older_checks_is_refreshed_but_older_approvals_are_kept():
    package = reviewed_package()
    assert package["story_review"]["version"] == story_review.REVIEW_VERSION
    old_blocked = deepcopy(package)
    old_blocked["story_review"].update(status="blocked", version=1)
    assert story_review.review_outdated(old_blocked) is True
    old_passed = deepcopy(package)
    old_passed["story_review"]["version"] = 1
    assert story_review.review_outdated(old_passed) is False
