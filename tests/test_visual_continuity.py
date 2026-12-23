"""Visual continuity, the fiction presenter and the ending card."""

import importlib
import io
import json
from pathlib import Path
import subprocess
from unittest.mock import patch

import pytest

from foliocase.artwork import image_qa, visual_review
from foliocase.artwork.visual_direction import STYLE_LOCK, scene_image_prompt
from foliocase.drafting import format_draft
from foliocase.drafting.story_package import continuity_notes
from foliocase.pipeline import m2_render_upload
from foliocase.video import render_clips, render_shared
from foliocase.video.render_clips import ending_card_enabled, render_title_card
from foliocase.video.render_settings import ENDING_CARD_SECONDS, ENDING_TITLE_AT
from media_support import requires_media
from test_channel_portal import brand
from test_story_fiction import website_entry

CHARACTERS = {"neel": "Young man with a thin moustache", "maa": "Grey-haired woman in a cotton sari"}
PEOPLE = {"neel": {"id": "neel", "name": "Neel", "age_band": "young_adult"},
          "maa": {"id": "maa", "name": "Maa", "age_band": "older_adult"}}
SHOT = {"visual_prompt": "Neel claps twice in the moonlit courtyard while Maa watches.", "visual_basis": "fictional_scene",
        "character_ids": ["neel", "maa"], "scene_id": 3, "narration": "नील ने आँगन में दो बार ताली बजाई।"}


def test_new_story_prompts_state_the_head_count_ages_and_a_style_lock():
    prompt = scene_image_prompt(SHOT, {}, CHARACTERS, people=PEOPLE)
    assert "Exactly 2 named people in frame: neel (Neel, young adult), maa (Maa, older adult)." in prompt
    assert "do not blend or duplicate them" in prompt and prompt.endswith(STYLE_LOCK)
    # Episodes made before this change keep the exact prompt, so their saved art is reused.
    legacy = scene_image_prompt(SHOT, {}, CHARACTERS)
    assert "Exactly" not in legacy and STYLE_LOCK not in legacy
    assert prompt.startswith(legacy)


def test_continuity_notes_give_each_face_its_own_expression_line():
    meta = {"character_states": [{"character_id": "neel", "wardrobe": "white kurta", "emotion": "tender, eyes shining"},
                                 {"character_id": "maa", "emotion": "worried"}], "prop_ids": []}
    notes = continuity_notes({"props": [], "timeline": []}, meta)
    assert notes == ["neel: white kurta", "neel facial expression: tender, eyes shining", "maa facial expression: worried"]


def review_script():
    return {"visual_continuity": 1, "story_bible": {"world": {}},
            "characters": [{"id": "neel", "name": "Neel", "appearance": CHARACTERS["neel"]}],
            "visual_bible": {"era_and_setting": "A village in the 1950s"},
            "scenes": [{"scene_id": 1, "narration": "नील बाहर आँगन में मोमबत्ती का टुकड़ा लिए खड़ा था।",
                        "visual_prompt": "Neel indoors holding a red thread and a smartphone.", "character_ids": ["neel"]},
                       {"scene_id": 2, "narration": "माँ मुस्कुराई।", "visual_prompt": "Maa smiles.",
                        "visual_pool": [{"visual_id": "s2_wide", "visual_prompt": "Maa smiles by the lamp."}]}]}


def test_contradictory_prompts_are_corrected_once_and_the_original_is_kept(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    script = review_script()
    requests = []
    corrected = "Neel stands outside in the moonlit courtyard holding a small candle stub."

    def ask(prompt, validate, **options):
        requests.append((prompt, options))
        answer = {"corrections": [{"scene_id": 1, "visual_id": "", "corrected_prompt": corrected, "issues": [
            {"kind": "location", "detail": "narration is outside"}, {"kind": "period_object", "detail": "smartphone"}]}]}
        validate(answer)
        return answer

    review = visual_review.review_visual_prompts(script, ask=ask)
    scene = script["scenes"][0]
    assert scene["visual_prompt"] == corrected
    assert scene["visual_prompt_original"] == "Neel indoors holding a red thread and a smartphone."
    assert review["status"] == "done" and review["checked"] == 2 and len(review["corrections"]) == 1
    assert 'visual_id s2_wide' in requests[0][0] and "1950s" in requests[0][0]
    assert requests[0][1]["schema"] == visual_review.SCHEMA
    # Pinned: a retry does not ask again.
    assert visual_review.review_visual_prompts(script, ask=lambda *_, **__: pytest.fail("asked twice")) is review


@pytest.mark.parametrize("row", [
    {"scene_id": 9, "visual_id": "", "corrected_prompt": "A courtyard.", "issues": [{"kind": "prop", "detail": "x"}]},
    {"scene_id": 1, "visual_id": "", "corrected_prompt": "आँगन में नील।", "issues": [{"kind": "prop", "detail": "x"}]},
    {"scene_id": 1, "visual_id": "", "corrected_prompt": "A courtyard.", "issues": []},
    {"scene_id": 2, "visual_id": "", "corrected_prompt": "Maa smiles.", "issues": [{"kind": "prop", "detail": "x"}]},
])
def test_review_answers_must_name_a_real_prompt_in_english(row):
    targets = visual_review.prompt_targets(review_script())
    with pytest.raises(ValueError):
        visual_review.validator(targets)({"corrections": [row]})


def test_review_failure_is_pinned_and_keeps_the_writers_prompts(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    script = review_script()

    def broken(*_, **__):
        raise RuntimeError("Gemini unavailable")

    assert visual_review.review_visual_prompts(script, ask=broken)["status"] == "unavailable"
    assert script["scenes"][0]["visual_prompt"].startswith("Neel indoors")
    monkeypatch.delenv("GEMINI_API_KEY")
    assert not visual_review.review_enabled(review_script())
    assert not visual_review.review_enabled({**review_script(), "visual_continuity": None, "story_bible": {}})


def checker(answers, **options):
    script = {"visual_continuity": 1, "visual_bible": {"era_and_setting": "1950s village"}}
    calls = []

    def ask(prompt, image):
        calls.append((prompt, image))
        answer = answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer

    return script, calls, image_qa.ImageChecker(script, PEOPLE, ask=ask, **{"enabled": True, **options})


FAIL = {"verdict": "fail", "problems": [{"kind": "photo_style", "detail": "photographic"},
                                        {"kind": "mixed_identity", "detail": "Neel looks like Maa"}]}
PASS = {"verdict": "pass", "problems": []}


def test_a_failed_image_is_regenerated_once_and_the_better_one_kept():
    script, calls, qa = checker([FAIL, PASS])
    kept = qa.review("scene_003.jpg", b"first", "prompt", SHOT, lambda: b"second")
    assert kept == b"second" and [image for _, image in calls] == [b"first", b"second"]
    assert "Neel (young adult), Maa (older adult)" in calls[0][0] and "1950s village" in calls[0][0]
    row, = script["visual_qa"]
    assert row["action"] == "regenerated" and row["scene_id"] == 3 and row["retry_verdict"] == "pass"
    assert [problem["kind"] for problem in row["problems"]] == ["photo_style", "mixed_identity"]


def test_a_worse_retry_keeps_the_original_and_a_pass_needs_no_retry():
    script, _, qa = checker([FAIL, {"verdict": "fail", "problems": FAIL["problems"] * 2}, PASS])
    assert qa.review("a.jpg", b"first", "p", SHOT, lambda: b"second") == b"first"
    assert qa.review("b.jpg", b"good", "p", SHOT, lambda: pytest.fail("no retry for a pass")) == b"good"
    assert [row["action"] if "action" in row else row["verdict"] for row in script["visual_qa"]] == [
        "kept original after retry", "pass"]


def test_image_check_is_fail_soft_and_capped():
    script, calls, qa = checker([OSError("offline")])
    assert qa.review("a.jpg", b"first", "p", SHOT, lambda: pytest.fail("no retry")) == b"first"
    assert [(row["verdict"], row["action"]) for row in script["visual_qa"]] == [
        ("unchecked", "not checked: check unavailable (OSError)")]
    script, calls, qa = checker([FAIL, FAIL], retries=0)
    assert qa.review("a.jpg", b"first", "p", SHOT, lambda: pytest.fail("no retry")) == b"first"
    assert script["visual_qa"][0]["action"] == "kept; retry budget reached"
    script, calls, qa = checker([PASS, PASS], limit=1)
    qa.review("a.jpg", b"1", "p", SHOT, lambda: b"")
    assert qa.review("b.jpg", b"2", "p", SHOT, lambda: b"") == b"2" and len(calls) == 1
    assert script["visual_qa"][-1]["action"] == "not checked: run budget reached"
    # The thumbnail and Short frames have their own budget, so a spent Long budget does not starve them.
    qa.review("short_001.jpg", b"3", "p", {"asset": "short_1"}, lambda: b"")
    assert len(calls) == 2 and script["visual_qa"][-1]["verdict"] == "pass"


def test_image_check_runs_only_for_new_story_episodes_with_a_key(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    assert image_qa.qa_enabled({"visual_continuity": 1})
    assert not image_qa.qa_enabled({})
    monkeypatch.setenv("FOLIOCASE_IMAGE_QA", "off")
    assert not image_qa.qa_enabled({"visual_continuity": 1})


def test_vision_request_sends_the_image_and_parses_the_verdict(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    seen = []

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def opener(request, timeout):
        seen.append(json.loads(request.data))
        text = json.dumps({"verdict": "fail", "problems": [{"kind": "modern_object", "detail": "a smartphone"},
                                                           {"kind": "invented", "detail": "ignored"}]})
        return Response(json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]}).encode())

    verdict = image_qa.ask_vision("check", b"\xff\xd8jpeg", opener=opener)
    assert verdict == {"verdict": "fail", "problems": [{"kind": "modern_object", "detail": "a smartphone"}]}
    parts = seen[0]["contents"][0]["parts"]
    assert parts[0] == {"text": "check"} and parts[1]["inline_data"]["mime_type"] == "image/jpeg"
    assert image_qa.parse_verdict({"verdict": "fail", "problems": []}) == {"verdict": "pass", "problems": []}


def test_fiction_hides_the_narrator_portrait_unless_the_channel_wants_it():
    fiction = {"script": {"story_profile": {"genre": "fable"}}}
    book = {"script": {"scenes": []}}
    assert not render_shared.narrator_avatar_allowed(fiction, {})
    assert render_shared.narrator_avatar_allowed(fiction, {"content": {"narrator_avatar_fiction": True}})
    assert render_shared.narrator_avatar_allowed(book, {})


def test_voice_waveform_and_the_teesri_thaap_patch_are_gone():
    assert not hasattr(render_shared, "voice_waveform") and not hasattr(m2_render_upload, "voice_waveform")
    with pytest.raises(ModuleNotFoundError):
        importlib.import_module("foliocase.drafting.teesri_thaap")


def test_fiction_ends_on_a_title_card_unless_the_json_turns_it_off():
    assert ending_card_enabled({"script": {"story_bible": {"world": {}}}})
    assert not ending_card_enabled({"script": {"story_bible": {"world": {}}, "ending_card": False}})
    assert not ending_card_enabled({"script": {"scenes": []}})
    item = website_entry()
    item["content_submission"]["ending_card"] = False
    script, *_ = format_draft.format_draft(item, brand(youtube_language="hi"), None, None)
    assert script["ending_card"] is False
    script, *_ = format_draft.format_draft(website_entry(), brand(youtube_language="hi"), None, None)
    assert "ending_card" not in script


@pytest.fixture
def hindi_font(monkeypatch):
    """The configured Devanagari font, or a local Devanagari font when the Noto one is not installed."""
    candidates = [Path(render_clips.FONT_HINDI_PATH),
                  *Path("/usr/share/fonts/truetype").glob("**/*Devanagari*.ttf")]
    font = next((path for path in candidates if path.is_file()), None)
    if font is None:
        pytest.skip("No Devanagari font installed")
    monkeypatch.setattr(render_clips, "FONT_HINDI_PATH", str(font))


@requires_media
def test_ending_card_is_silent_black_then_the_title(tmp_path, hindi_font):
    clip = tmp_path / "ending_card.mp4"
    assert render_title_card(str(clip), "तीसरी थाप") == ENDING_CARD_SECONDS
    probe = json.loads(subprocess.check_output(["ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type,width,height",
                                                "-of", "json", str(clip)], text=True))
    assert float(probe["format"]["duration"]) == pytest.approx(ENDING_CARD_SECONDS, abs=.1)
    assert {(s["codec_type"], s.get("width")) for s in probe["streams"]} == {("video", 1280), ("audio", None)}
    volume = subprocess.run(["ffmpeg", "-v", "info", "-i", str(clip), "-af", "volumedetect", "-f", "null", "-"],
                            capture_output=True, text=True, check=True).stderr
    assert "max_volume: -91" in volume

    def brightness(at):
        frame = subprocess.check_output(["ffmpeg", "-v", "error", "-ss", str(at), "-i", str(clip), "-frames:v", "1",
                                         "-vf", "format=gray,scale=64:36", "-f", "rawvideo", "-"])
        return max(frame)

    assert brightness(.5) < 24
    assert brightness(ENDING_TITLE_AT + 1.2) > 60


def test_new_story_artwork_checks_each_long_frame_with_the_continuity_prompt():
    from foliocase.artwork import artwork_assets

    scene = {"scene_id": 1, "chapter": "Opening", "visual_prompt": "Neel claps in the courtyard",
             "narration": "नील ने ताली बजाई।", "character_ids": ["neel"], "visual_basis": "fictional_scene"}
    script = {"opening_mode": "fiction", "thumbnail_prompt": "A courtyard", "scenes": [scene], "visual_continuity": 1,
              "characters": [{"id": "neel", "name": "Neel", "age_band": "young_adult", "appearance": CHARACTERS["neel"]}]}
    reviews = []

    class Checker:
        def __init__(self, checked_script, people):
            assert checked_script is script and people["neel"]["age_band"] == "young_adult"

        def review(self, filename, picture, prompt, visual, regenerate):
            reviews.append((filename, prompt, visual.get("scene_id"), visual.get("asset")))
            return regenerate()

    with patch.object(artwork_assets, "ImageChecker", Checker), \
            patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
            patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
            patch.object(artwork_assets, "list_files_in_folder", return_value={}), \
            patch.object(artwork_assets, "get_or_create_folder", return_value="portraits"), \
            patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture") as generate, \
            patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"ref"), \
            patch.object(artwork_assets, "upsert_bytes", return_value="new") as upload, \
            patch.object(artwork_assets, "upsert_json"):
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep_story_p1", category="Fiction", include_short=False)
    # The thumbnail and the scene frame are checked; portraits are approved by the editor instead.
    assert [(scene_id, asset) for _, _, scene_id, asset in reviews] == [(None, "thumbnail"), (1, None)]
    filename, prompt, _, _ = reviews[1]
    assert filename.startswith("scene_001")
    assert "Exactly 1 named person in frame: neel (Neel, young adult)." in prompt and prompt.endswith(STYLE_LOCK)
    retry = generate.call_args_list[-1]
    assert retry.kwargs["seed"] == generate.call_args_list[-2].kwargs["seed"] + artwork_assets.QA_RETRY_SEED
    assert any(call.args[1] == filename for call in upload.call_args_list)


def test_image_check_turns_itself_off_after_repeated_provider_failures():
    script, calls, qa = checker([OSError("down"), OSError("down"), PASS])
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        assert qa.review(name, b"x", "p", SHOT, lambda: pytest.fail("no retry")) == b"x"
    assert len(calls) == 2 and not qa.enabled
    assert [row["action"] for row in script["visual_qa"]] == [
        "not checked: check unavailable (OSError)", "not checked: check unavailable (OSError)",
        "not checked: checks off after repeated provider failures"]
    _, calls, off = checker([], enabled=False)
    script = off.script
    off.review("d.jpg", b"x", "p", SHOT, lambda: b"")
    assert "visual_qa" not in script and not calls


def test_an_unavailable_review_is_asked_again_only_while_no_art_exists(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    script = review_script()
    script["visual_review"] = {"version": 1, "status": "unavailable", "reason": "RuntimeError"}
    assert visual_review.review_pending(script)
    answer = {"corrections": []}
    assert visual_review.review_visual_prompts(script, ask=lambda *_, **__: answer)["status"] == "done"
    later = review_script()
    later["visual_review"] = {"version": 1, "status": "unavailable"}
    later["scenes"][1]["visual_pool"][0]["image_file"] = "scene_002_v01.jpg"
    assert not visual_review.review_pending(later)


def test_thumbnail_and_short_frames_are_checked_with_their_own_labels():
    from foliocase.artwork import artwork_assets

    scene = {"scene_id": 1, "chapter": "Opening", "visual_prompt": "Neel claps in the courtyard",
             "narration": "नील ने ताली बजाई।", "character_ids": ["neel"], "visual_basis": "fictional_scene"}
    shorts = [{"visual_prompt": f"Vertical frame {index} of Neel", "character_ids": ["neel"],
               "visual_basis": "fictional_scene"} for index in range(1, 4)]
    script = {"opening_mode": "fiction", "thumbnail_prompt": "Neel's raised hands", "thumbnail_character_id": "neel",
              "thumbnail_visual_basis": "fictional_scene", "scenes": [scene], "short_visuals": shorts,
              "visual_continuity": 1,
              "characters": [{"id": "neel", "name": "Neel", "age_band": "young_adult", "appearance": CHARACTERS["neel"]}]}
    seen = []

    class Checker:
        def __init__(self, *_):
            pass

        def review(self, filename, picture, prompt, visual, regenerate):
            seen.append((visual.get("asset"), filename))
            return picture

    with patch.object(artwork_assets, "ImageChecker", Checker), \
            patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
            patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
            patch.object(artwork_assets, "list_files_in_folder", return_value={}), \
            patch.object(artwork_assets, "get_or_create_folder", return_value="portraits"), \
            patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture"), \
            patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"ref"), \
            patch.object(artwork_assets, "upsert_bytes", return_value="new"), patch.object(artwork_assets, "upsert_json"):
        artwork_assets.upload_visuals(None, "folder", script, {}, "ep_story_p1", category="Fiction")
    assert [asset for asset, _ in seen] == ["thumbnail", None, "short_1", "short_2", "short_3"]
    assert seen[0][1].startswith("thumbnail_base") and seen[2][1].startswith("short_001")


def test_the_check_reads_a_thumbnail_as_key_art_and_a_short_as_a_vertical_frame():
    thumbnail = image_qa.qa_prompt("A face in shadow", {"asset": "thumbnail", "narration": "ignored"}, [])
    assert "thumbnail's key art" in thumbnail and "ignored" not in thumbnail
    short = image_qa.qa_prompt("A face", {"asset": "short_2", "narration": "नील हँसा।"}, [])
    assert "vertical frame" in short and "नील हँसा।" in short
    assert "Narration" not in image_qa.qa_prompt("A face", {"asset": "short_1"}, [])
    script, _, qa = checker([PASS])
    qa.review("thumbnail_base.jpg", b"x", "p", {"asset": "thumbnail", "character_ids": ["neel"]}, lambda: b"")
    assert script["visual_qa"] == [{"file": "thumbnail_base.jpg", "version": image_qa.QA_VERSION, "verdict": "pass",
                                    "problems": [], "asset": "thumbnail"}]
