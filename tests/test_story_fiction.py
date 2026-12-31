"""Original-fiction genre profile, Story Bible packaging, story review and standalone Short.

Writer responses come from tests/fixtures/story_pilot.json. No model, Drive or publishing request is made.
"""

from copy import deepcopy
import json
from pathlib import Path
from unittest.mock import patch

import pytest

from foliocase.artwork.visual_direction import normalize_visual_bible, scene_image_prompt
from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.speech_tracks import narration_tracks, performance_tracks
from foliocase.channel.content_formats import story_profile, validate_snapshot
from foliocase.channel.story_profile import review_questions, validate_story_profile, writing_brief
from foliocase.drafting import cinematic, draft_progress, format_draft, production_plan
from foliocase.drafting.short_story import validated_short_story
from foliocase.editorial import story_review
from foliocase.publishing import production_review
from foliocase.video.visual_pacing import measure_speech
from test_channel_portal import brand, submission

PILOT = json.loads(Path(__file__).with_name("fixtures").joinpath("story_pilot.json").read_text(encoding="utf-8"))


def website_entry(filename="episode-example.json"):
    raw = json.loads((Path(__file__).parents[1] / "docs" / filename).read_text(encoding="utf-8"))
    item = submission()
    for field in ("title", "author", "category", "editorial_notes"):
        item[field] = raw.pop(field)
    raw.pop("input_kind")
    item["content_submission"] = raw
    return item


@pytest.mark.parametrize("filename", ["episode-example.json", "episode-sound-example.json"])
def test_website_authored_examples_survive_drafting(filename):
    item = website_entry(filename)
    raw = item["content_submission"]
    script, profile, _ = format_draft.format_draft(item, brand(youtube_language="hi"), None, None)
    scenes = script["scenes"]
    assert [s["narration"] for s in scenes] == [s["narration"] for s in raw["scenes"]]
    assert scenes[1]["reuse_previous_frame"] and not scenes[2].get("reuse_previous_frame")
    episode = {"script": script, "content_profile": profile}
    production_plan.attach_plan(episode, item)
    production_plan.verify_plan(episode)
    if "story_bible" not in raw:
        assert [cue["occurrence"] for cue in episode["production_plan"]["directions"][1]["cues"]] == [1, 2]
    else:
        assert script["presentation_profile"] == "cinematic"
        assert [b["speaker"] for b in scenes[1]["beats"] if b["speaker"] != "narrator"] == ["dev", "ira", "dev"]
        for scene in scenes:
            assert [s["shot_id"] for s in scene["shots"]] == [s["shot_id"] for s in scene["shot_plan"]]
        review = story_review.review_story(script, profile=script["story_profile"])
        assert review["status"] == "pass", review["findings"]


def test_manual_sound_keeps_speaker_turns_and_reuses_the_returning_speaker_frame():
    item = website_entry()
    script, profile, _ = format_draft.format_draft(item, brand(), None, None)
    episode = {"script": script, "content_profile": profile}
    production_plan.attach_plan(episode, item)
    scene = script["scenes"][1]
    beats = performance_tracks(script)[1]
    assert [b["speaker"] for b in beats if b["speaker"] != "narrator"] == ["dev", "ira", "dev"]
    turns = [{**beat, "start_seconds": i * 3, "end_seconds": i * 3 + 3} for i, beat in enumerate(beats)]
    speech = measure_speech(scene["narration"], len(turns) * 3, [], performance=turns)
    cuts = cinematic.shot_cues(scene, speech, beats, turns)
    assert [shot["visual_id"] for _, _, shot in cuts] == ["s2_shop", "s2_dev", "s2_ira", "s2_dev", "s2_drawer"]
    cue, = authored_cues(episode, 2, speech, lambda at: at)
    assert cue["status"] == "planned" and cue["kind"] == "drawer_slide"
    assert cue["start_seconds"] == turns[-1]["start_seconds"] + .25
    del item["content_submission"]["directions"]
    without_fx, *_ = format_draft.format_draft(item, brand(), None, None)
    with_fx, plain = performance_tracks(script), performance_tracks(without_fx)
    # An ordinary effect leaves the voice untouched; a story sound (room) makes the narrator stop after its anchor.
    assert with_fx[1] == plain[1]
    held = next(beat for beat in with_fx[0] if beat["text"].startswith("आखिरी घड़ी"))
    assert held["inline_cues"] == [{"after": "आखिरी घड़ी पैक हो चुकी थी। फिर भी घंटी बजी।", "duration_ms": 2350}]
    assert with_fx[0] != plain[0]


@pytest.mark.parametrize("field,value", [("visual_id", "unknown"), ("anchor", "लगाया। दीदी")])
def test_pooled_shots_require_local_frames_and_a_single_turn(field, value):
    item = website_entry()
    item["content_submission"]["scenes"][1]["shot_plan"][0][field] = value
    with pytest.raises(ValueError, match="Scene 2"):
        format_draft.format_draft(item, brand(), None, None)


def story_entry(**changes):
    item = submission("original_story")
    item["content_submission"].pop("scenes")
    item["content_submission"].update(input_kind="brief", brief="आख़िरी चिट्ठी", story_profile=deepcopy(PILOT["profile"]),
                                      **changes)
    return item


def write(entry, *, outline=None, script=None, settings=None, prompts=None):
    def run(stage, prompt, validator, **kwargs):
        if prompts is not None:
            prompts[stage] = prompt
        result = deepcopy((outline or PILOT["outline"]) if stage == "format_outline" else (script or PILOT["script"]))
        validator(result)
        return result

    with patch.object(draft_progress.ScriptProgress, "run", side_effect=run):
        return format_draft.format_draft(entry, settings or brand(), None, None)


@pytest.mark.parametrize("change,message", [
    ({"genre": "horror_supernatural"}, "not enabled"),
    ({"tone": "loud"}, "tone"),
    ({"audience_profile": "family_all_ages", "intensity": "high"}, "family"),
    ({"delivery": {"long": True, "short": False, "duration_mode": "story_decides"}}, "Long-only"),
    ({"delivery": {"long": True, "short": True, "duration_mode": "target", "target_minutes": 40}}, "2 to 20"),
    ({"ending_type": "series_cliffhanger"}, "series ID"),
    ({"originality_declared": False}, "original"),
    ({"schema_version": 2}, "schema"),
])
def test_story_profile_rejects_unsupported_values_and_combinations(change, message):
    with pytest.raises(ValueError, match=message):
        validate_story_profile({**PILOT["profile"], **change}, preset="original_story")


def test_genre_profile_is_limited_to_original_story_and_general_audiences():
    with pytest.raises(ValueError, match="Original story"):
        validate_story_profile(PILOT["profile"], preset="poetry")
    with pytest.raises(ValueError, match="Children"):
        story_profile(story_entry(), brand(made_for_kids=True), "original_story")
    assert story_profile(submission("original_story"), brand(), "original_story") is None


def test_preset_genre_is_pinned_and_must_match_the_episode():
    snapshot = {"id": "preset_" + "a" * 32, "version": 2, "base": "original_story", "name": "Mystery",
                "writing": "Open on a clue.", "review": "Is the clue fair?", "genre": "mystery_thriller_suspense"}
    validate_snapshot(snapshot, "original_story")
    with pytest.raises(ValueError, match="genre"):
        validate_snapshot({**snapshot, "base": "custom"}, "custom")
    with pytest.raises(ValueError, match="genre"):
        validate_snapshot({**snapshot, "genre": "horror_supernatural"}, "original_story")
    plain = submission("original_story")
    plain["content_submission"]["creative_preset"] = snapshot
    with pytest.raises(ValueError, match="different genre"):
        story_profile(plain, brand(), "original_story")


def test_two_genre_treatments_change_writing_and_review_without_touching_legacy_prompts():
    detective = validate_story_profile({**PILOT["profile"], "subgenre": "detective_mystery"}, preset="original_story")
    psychological = validate_story_profile({**PILOT["profile"], "subgenre": "psychological_thriller"},
                                           preset="original_story")
    assert writing_brief(detective) != writing_brief(psychological)
    assert len(review_questions(detective)) == 13
    legacy_prompts, story_prompts = {}, {}
    plain = story_entry()
    plain["content_submission"].pop("story_profile")
    legacy_outline = {"promise": "पहली बारिश", "scenes": [{"scene_id": 1, "chapter": "छत", "beat": "बूँद"},
                                                          {"scene_id": 2, "chapter": "आँगन", "beat": "मिट्टी"}]}
    legacy_script = {"scenes": [{"scene_id": 1, "narration": "पहली बूँद गिरी।", "visual_prompt": "Raindrop"},
                                {"scene_id": 2, "narration": "आँगन में मिट्टी महकी।", "visual_prompt": "Wet soil"}]}
    legacy, profile, _ = write(plain, outline=legacy_outline, script=legacy_script, prompts=legacy_prompts)
    assert "story_bible" not in legacy and "genre" not in profile and "presentation_profile" not in legacy
    assert all("story_bible" not in prompt and "Story profile" not in prompt for prompt in legacy_prompts.values())
    write(story_entry(), prompts=story_prompts)
    assert "story_bible" in story_prompts["format_outline"] and "dialogue_turns" in story_prompts["format_script"]


def test_story_bible_survives_packaging_into_art_voice_and_review():
    script, profile, _ = write(story_entry(standalone_short=True))
    assert profile["genre"] == "mystery_thriller_suspense" and profile["subgenre"] == "domestic_suspense"
    assert script["story_profile"]["genre"] == profile["genre"]
    cast = {row["id"]: row["appearance"] for row in script["characters"]}
    assert set(cast) == {"meera", "kabir", "raghu"} and "silver nose stud" in cast["meera"]
    assert [scene["setting_id"] for scene in script["scenes"]] == ["home", "home", "post_office", "home", "home"]
    assert all(scene["visual_basis"] == "fictional_scene" for scene in script["scenes"])
    assert script["scenes"][2]["character_ids"] == ["meera", "raghu"]
    assert script["thumbnail_character_id"] == "meera"
    prompt = scene_image_prompt(script["scenes"][3], normalize_visual_bible(script["visual_bible"]), cast)
    assert "silver nose stud" in prompt and "Shawl over the maroon kurta" in prompt and "Second night" in prompt
    # Dialogue turns become speaker beats the existing voice pipeline renders with the cast voices.
    assert script["presentation_profile"] == "cinematic" and script["cast"]["raghu"]["voice_role"] == "male_firm"
    speakers = [[beat["speaker"] for beat in track] for track in performance_tracks(script)[:5]]
    assert speakers[2] == ["narrator", "raghu", "narrator", "raghu"]
    assert speakers[4] == ["narrator", "meera", "narrator", "kabir", "narrator"]
    assert all(" ".join(beat["text"] for beat in scene["beats"]) == scene["narration"] for scene in script["scenes"])
    turns = script["scenes"][4]["dialogue_turns"]
    assert [turn["line_id"][:3] for turn in turns] == ["s5-", "s5-"] and len({turn["line_id"] for turn in turns}) == 2
    assert script["scenes"][1]["shots"][0]["shot_id"] == "ink_detail"
    assert script["scenes"][1]["shot_plan"][0]["purpose"] == "new_information"
    clues = {clue["id"]: clue["evidence"] for clue in script["story_bible"]["mystery"]["clues"]}
    assert clues["clue_ink"] == "अक्षरों की नीली स्याही"
    review = story_review.review_story(script, [], profile=script["story_profile"])
    assert review["status"] == "pass" and len(review["questions"]) == 13
    card = production_review.story_scorecard(script, {}, {})
    assert "story_continuity" in card and "genre_01" in card and card["standalone_short"] is not None


def test_alternate_opening_keeps_dialogue_and_selected_text_drives_the_beats():
    script, *_ = write(story_entry(opening_choice="alternate"))
    first = script["scenes"][0]
    assert first["narration"] == PILOT["script"]["alternate_opening"]
    assert [beat["speaker"] for beat in first["beats"]] == ["narrator", "meera", "narrator"]
    broken = deepcopy(PILOT["script"])
    broken["alternate_opening"] = "दरवाज़े के नीचे से एक पीला लिफ़ाफ़ा आया। गली ख़ाली थी।"
    with pytest.raises(ValueError, match="alternate_opening"):
        write(story_entry(), script=broken)


@pytest.mark.parametrize("mutate,message", [
    (lambda o, s: o["story_bible"]["mystery"]["reveal"].update(clue_ids=["clue_ink", "late"]) or
     o["story_bible"]["mystery"]["clues"].append({"id": "late", "kind": "clue", "description": "Late clue",
                                                  "planted_scene_id": 5}) or
     s["clue_evidence"].append({"clue_id": "late", "text": "मीरा ने बैग उठाया"}), "not received"),
    (lambda o, s: s["clue_evidence"].pop(0), "Quote clue clue_ink"),
    (lambda o, s: s["scenes"][2]["dialogue_turns"][0].update(character_id="kabir"), "speaking character must be listed"),
    (lambda o, s: o["story_bible"]["characters"][1].update(id="meera"), "used twice"),
    (lambda o, s: s["scenes"][0].update(location_id="garden"), "location_id"),
])
def test_unearned_reveal_and_invalid_story_data_send_the_draft_back_to_the_writer(mutate, message):
    outline, script = deepcopy(PILOT["outline"]), deepcopy(PILOT["script"])
    mutate(outline, script)
    with pytest.raises(ValueError, match=message):
        write(story_entry(), outline=outline, script=script)


def test_repeated_premise_needs_an_editor_decision_and_series_exception_is_explicit():
    script, *_ = write(story_entry())
    recent = [{"episode_id": "ep_old_p1", "script": deepcopy(script)}]
    review = story_review.review_story(script, recent, profile=script["story_profile"])
    fields = {flag["field"] for flag in review["similarity"]}
    assert {"premise", "conflict", "reveal", "cast"} <= fields
    assert not any(flag["series_exception_available"] for flag in review["similarity"])
    package = {"episode_id": "ep_new_p1", "story_review": review}
    decision = {"approved": True, "review_sha256": review["review_sha256"],
                "similarity_decisions": {flag["key"]: "distinct" for flag in review["similarity"]}}
    with patch.object(story_review, "read_json", side_effect=FileNotFoundError):
        assert not story_review.story_gate(None, "folder", package)
    with patch.object(story_review, "read_json", return_value=decision):
        assert story_review.story_gate(None, "folder", package)
    with patch.object(story_review, "read_json", return_value={**decision, "similarity_decisions": {}}):
        assert not story_review.story_gate(None, "folder", package)
    series = deepcopy(script)
    series["story_bible"]["series_id"] = "chitthi"
    old = deepcopy(series)
    sequel = story_review.review_story(series, [{"episode_id": "ep_old_p1", "script": old}], profile=series["story_profile"])
    assert sequel["similarity"] and all(flag["series_exception_available"] for flag in sequel["similarity"])
    assert "cast" not in {flag["field"] for flag in sequel["similarity"]}
    intentional = {"approved": True, "review_sha256": sequel["review_sha256"],
                   "similarity_decisions": {flag["key"]: "intentional_series" for flag in sequel["similarity"]}}
    assert story_review.valid_decision(sequel, intentional)
    assert not story_review.valid_decision(review, {**intentional, "review_sha256": review["review_sha256"]})


def test_blocked_story_cannot_be_approved_and_spoilers_are_flagged():
    script, *_ = write(story_entry())
    script["youtube_title"] = "कबीर की चिट्ठी का राज़"
    script["story_bible"]["mystery"]["reveal"]["clue_ids"] = ["herring_raghu"]
    review = story_review.review_story(script, [], profile=script["story_profile"])
    kinds = {row["kind"] for row in review["findings"]}
    assert review["status"] == "blocked" and {"reveal_uses_red_herring", "early_reveal"} <= kinds
    assert not story_review.valid_decision(review, {"approved": True, "review_sha256": review["review_sha256"],
                                                    "similarity_decisions": {}})


def test_authored_story_keeps_locked_words_and_reports_narrator_fallback(capsys):
    item = submission("original_story")
    rows = []
    for scene, story in zip(item["content_submission"]["scenes"], ({"character_ids": ["asha"]}, {"character_ids": []})):
        rows.append({**scene, "location_id": "door", **story})
    rows[0]["mood"] = " Suspense-filled "
    rows[1]["mood"] = "very nervous and curious"
    rows[0]["dialogue_turns"] = [{"character_id": "asha", "text": "बाहर कोई नहीं था।"}]
    bible = {"premise": "एक सुबह का दरवाज़ा", "world": {"summary": "A quiet house", "locations": [
        {"id": "door", "name": "Door", "visual_anchor": "Blue wooden door"}]},
        "characters": [{"id": "asha", "name": "आशा", "role": "protagonist", "age_band": "adult",
                        "appearance_lock": "Woman with short grey hair", "voice": {"voice_role": "female"}}],
        "mystery": {"central_question": "दरवाज़े पर कौन था?", "stakes": "आशा का भरोसा", "payoff": "वह घर लौटती है।",
                    "clues": [{"id": "empty_lane", "kind": "clue", "description": "Nobody outside",
                               "planted_scene_id": 1, "evidence": "सुबह दरवाज़ा खोला।"}],
                    "reveal": {"scene_id": 2, "explanation": "She was alone", "clue_ids": ["empty_lane"]}}}
    item["content_submission"].update(scenes=rows, story_bible=bible,
                                      story_profile={**PILOT["profile"], "subgenre": "", "delivery": {
                                          "long": True, "short": True, "duration_mode": "story_decides"}})
    script, *_ = format_draft.format_draft(item, brand(), None, None)
    assert script["scenes"][0]["narration"] == "उसने सुबह दरवाज़ा खोला।\nबाहर कोई नहीं था।"
    assert script["scenes"][0]["dialogue_turns"][0]["character_id"] == "asha"
    assert script["scenes"][0]["mood"] == "suspenseful"
    assert "mood" not in script["scenes"][1] and script["scenes"][1]["narration"] == rows[1]["narration"]
    assert "Scene 2 uses the default performance" in capsys.readouterr().out
    assert "presentation_profile" not in script and "narrator reads" in script["dialogue_voice_note"]
    assert script["characters"][0]["appearance"].startswith("Woman with short grey hair")
    review = story_review.review_story(script, [], profile=script["story_profile"])
    assert review["status"] == "revise" and "thin_clue_chain" in {row["kind"] for row in review["findings"]}
    item["content_submission"].pop("story_profile")
    with pytest.raises(ValueError, match="genre story profile"):
        format_draft.format_draft(item, brand(), None, None)


def test_standalone_fiction_short_has_its_own_arc_voice_and_visuals():
    script, *_ = write(story_entry(standalone_short=True))
    story = validated_short_story(script)
    assert [beat["scene_id"] for beat in story] == [1, 2, 4, 5] and all(beat["adapted"] for beat in story)
    assert [beat["role"] for beat in script["short_plan"]["beats"]] == ["hook", "context", "conflict", "payoff"]
    assert script["short_title"] == "चिट्ठी जो कल की ख़बर देती थी"
    assert len(script["short_visuals"]) == 4 and script["short_visuals"][1]["character_ids"] == ["meera", "kabir"]
    tracks = narration_tracks(script["scenes"], short_story=story)
    assert [track[0] for track in tracks[-4:]] == [beat["narration"] for beat in story]
    # An edited Short line no longer matches its reviewed plan and falls back to no standalone Short.
    script["short_story"][1]["narration"] += " फिर"
    assert validated_short_story(script) == []
    weak = deepcopy(PILOT["script"])
    weak["short_plan"]["beats"] = [beat for beat in weak["short_plan"]["beats"] if beat["role"] != "context"]
    fallback, *_ = write(story_entry(standalone_short=True), script=weak)
    assert "short_plan" not in fallback and "Reusing the opening" in fallback["short_edit_note"]


def test_story_changes_reach_the_preview_fingerprint():
    script, profile, _ = write(story_entry())
    episode = {"script": script, "content_profile": profile}
    with patch.object(production_review, "find_folder", return_value=None), \
            patch.object(production_review, "list_file_metadata", return_value={}):
        before = production_review.preview_source(None, "folder", "state", episode, brand())
        script["story_bible"]["characters"][0]["appearance_lock"] = "Different face"
        assert production_review.preview_source(None, "folder", "state", episode, brand()) != before


def test_m1_holds_story_episodes_before_paid_artwork_until_the_editor_approves():
    from unittest.mock import Mock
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
            patch.object(buffer_workflow, "review_visual_prompts", side_effect=reviewed.append),
        ):
            buffer_workflow.main()
        return artwork

    reviewed = []
    episode = "ep_authored_fixture_p1"
    assert not m1().called and not reviewed
    saved = values[episode, "episode.json"]
    assert saved["status"] == "awaiting_visuals" and saved["story_review"]["status"] == "pass"
    assert saved["content_profile"]["genre"] == "mystery_thriller_suspense"
    assert values["state", "books.json"]["queue"][0].get("parts_done", 0) == 0
    values[episode, story_review.DECISION_FILE] = {
        "approved": True, "review_sha256": saved["story_review"]["review_sha256"], "similarity_decisions": {}}
    assert m1().call_count == 1
    assert values[episode, "episode.json"]["status"] == "buffered"
    # The prompt review runs once, after story approval and before any scene art.
    assert len(reviewed) == 1 and reviewed[0]["visual_continuity"] == 1


def test_frame_similarity_flags_repeated_artwork_but_not_distinct_frames(tmp_path):
    import random
    from PIL import Image, ImageDraw
    from foliocase.artwork.image_similarity import frame_similarity

    scene = Image.new("RGB", (640, 360), "#203040")
    pen = ImageDraw.Draw(scene)
    for index in range(8):
        pen.rectangle((index * 70, 40 + index * 25, index * 70 + 60, 300), fill=(30 * index, 200 - 20 * index, 90))
    scene.save(tmp_path / "scene_001.jpg", quality=92)
    scene.resize((1280, 720)).save(tmp_path / "scene_002.jpg", quality=55)  # same frame, new size and compression
    noise = random.Random(7)
    other = Image.new("RGB", (64, 36))
    other.putdata([tuple(noise.randrange(256) for _ in range(3)) for _ in range(64 * 36)])
    other.resize((640, 360)).save(tmp_path / "scene_003.jpg")
    shots = [{"scene_id": 1, "asset": "scene_001.jpg", "visual_type": "artwork"},
             {"scene_id": 2, "asset": "scene_002.jpg", "visual_type": "artwork"},
             {"scene_id": 3, "asset": "scene_003.jpg", "visual_type": "artwork"},
             {"scene_id": 4, "asset": "card.jpg", "visual_type": "local_card"},
             {"scene_id": 5, "asset": "../escape.jpg"}]
    report = frame_similarity(tmp_path, shots)
    assert report["compared_assets"] == 3
    assert [(pair["assets"], pair["scene_ids"]) for pair in report["near_duplicates"]] == [
        (["scene_001.jpg", "scene_002.jpg"], [1, 2])]


def test_scorecard_reports_planned_actions_missing_from_the_cut():
    script, *_ = write(story_entry())
    shots = [{"scene_id": 2, "intent_id": "ink_detail", "asset": "a.jpg", "start_seconds": 4, "end_seconds": 7}]
    card = production_review.story_scorecard(script, {"shots": shots}, {})
    assert card["story_continuity"]["missing_actions"] == [
        {"scene_id": 3, "shot_id": "stamp_check", "action": "Raghu shows the envelope has no postmark"}]


def test_character_voices_need_a_hindi_episode():
    item = submission("original_story")
    rows = [{"chapter": "One", "narration": "Asha opened the door. Nobody was there.", "visual_prompt": "Blue door",
             "location_id": "door", "character_ids": ["asha"],
             "dialogue_turns": [{"character_id": "asha", "text": "Nobody was there."}]},
            {"chapter": "Two", "narration": "She walked home.", "visual_prompt": "Lane", "location_id": "door"}]
    bible = {"premise": "A morning door", "world": {"summary": "A quiet house", "locations": [
        {"id": "door", "name": "Door", "visual_anchor": "Blue wooden door"}]},
        "characters": [{"id": "asha", "name": "Asha", "role": "protagonist", "age_band": "adult",
                        "appearance_lock": "Woman with short grey hair", "voice": {"voice_role": "female"}}],
        "mystery": {"central_question": "Who knocked?", "stakes": "Her calm", "payoff": "She goes home.",
                    "clues": [{"id": "empty", "kind": "clue", "description": "Nobody outside", "planted_scene_id": 1,
                               "evidence": "Nobody was there."}],
                    "reveal": {"scene_id": 2, "explanation": "The wind", "clue_ids": ["empty"]}}}
    item["content_submission"].update(scenes=rows, story_bible=bible, story_profile=deepcopy(PILOT["profile"]))
    english, *_ = format_draft.format_draft(item, brand(youtube_language="en"), None, None)
    assert "presentation_profile" not in english and "Hindi" in english["dialogue_voice_note"]
    hindi, *_ = format_draft.format_draft(item, brand(), None, None)
    assert [beat["speaker"] for beat in hindi["scenes"][0]["beats"]] == ["narrator", "asha"]


def test_dialogue_glued_to_narrator_words_stays_with_the_narrator():
    from foliocase.drafting.story_package import dialogue_beats
    narration = 'माँ ने कहा—"रुको"—और चली गई। फिर बोली, “कल आना।” दरवाज़ा बंद हुआ।'
    turns = [{"line_id": "s1-a", "character_id": "maa", "text": "रुको"},
             {"line_id": "s1-b", "character_id": "maa", "text": "कल आना।"}]
    beats, unvoiced = dialogue_beats(1, narration, turns)
    assert unvoiced == ["s1-a"]
    assert [(beat["speaker"], beat["text"]) for beat in beats] == [
        ("narrator", 'माँ ने कहा—"रुको"—और चली गई। फिर बोली,'), ("maa", "“कल आना।”"), ("narrator", "दरवाज़ा बंद हुआ।")]
    assert " ".join(beat["text"] for beat in beats) == narration
    glued = deepcopy(PILOT["script"])
    first = glued["scenes"][0]
    first["narration"] = first["narration"].replace("धीरे से कहा, “यह मज़ाक किसका है?”", "धीरे से कहा—“यह मज़ाक किसका है?”")
    glued["alternate_opening"] = glued["alternate_opening"].replace("पूछा, “", "पूछा—“")
    with pytest.raises(ValueError, match="separate each dialogue line"):
        write(story_entry(), script=glued)


def test_m1_moves_past_a_story_waiting_for_approval_and_resumes_it_after_approval():
    from foliocase.channel import episode_queue

    books = [{"id": "story", "title": "Story"}, {"id": "next", "title": "Next"}]
    review = {"status": "pass", "review_sha256": "abc", "similarity": []}
    files = {("held", "episode.json"): {"status": "awaiting_visuals", "story_review": review}}

    def drive_json(_service, name, folder):
        return deepcopy(files.get((folder, name), {}))

    def pending():
        with (patch.object(episode_queue, "eligible_episode_books", return_value=(deepcopy(books), [])),
              patch.object(episode_queue, "list_episode_folders", return_value=[{"name": "ep_story_p1", "id": "held"}]),
              patch.object(episode_queue, "editorial_hold_is_waiting", return_value=False),
              patch.object(episode_queue, "optional_drive_json", side_effect=drive_json)):
            return episode_queue.available_pending_episodes(None, "buffer", {}, {})

    by_episode, _, excluded = pending()
    assert list(by_episode) == ["ep_next_p1"] and "story approval" in excluded[0]["reason"]
    files["held", story_review.DECISION_FILE] = {"approved": True, "review_sha256": "abc", "similarity_decisions": {}}
    assert list(pending()[0]) == ["ep_story_p1", "ep_next_p1"]
    files["held", "episode.json"]["story_review"]["status"] = "blocked"
    by_episode, _, excluded = pending()
    assert list(by_episode) == ["ep_next_p1"] and "blocking" in excluded[0]["reason"]
