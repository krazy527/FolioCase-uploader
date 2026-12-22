from pathlib import Path

from PIL import Image

from foliocase.publishing import thumbnail_styles as thumbs
from foliocase.publishing.publish_metadata import build_noir_thumbnail


def base(tmp_path):
    path = tmp_path / "base.jpg"
    Image.new("RGB", (1600, 900), "#334455").save(path)
    return path


def test_every_layout_renders_a_full_size_thumbnail(tmp_path):
    assert len(thumbs.STYLES) >= 10 and set(thumbs.STYLES) == set(thumbs.STYLE_LABELS)
    for style in thumbs.STYLES:
        out = tmp_path / f"{style}.jpg"
        assert thumbs.render_thumbnail(base(tmp_path), out, "किसने लिखी ये चिट्ठियाँ?", style=style, channel="कहानी घर") == style
        with Image.open(out) as picture:
            assert picture.size == (1280, 720)


def test_text_language_follows_the_video_then_the_channel():
    episode = {"episode_id": "ep_1", "content_profile": {"youtube_language": "hi"},
               "script": {"thumbnail_hook": "THE LAST LETTER", "youtube_title_hindi_hook": "आख़िरी चिट्ठी"}}
    assert thumbs.thumbnail_text(episode, {}) == "आख़िरी चिट्ठी"
    english = {**episode, "content_profile": {"youtube_language": "en"}}
    assert thumbs.thumbnail_text(english, {}) == "THE LAST LETTER"
    channel_only = {"episode_id": "ep_2", "script": {"thumbnail_hook": "Time runs out"}}
    assert thumbs.thumbnail_text(channel_only, {"content": {"youtube_language": "en"}}) == "TIME RUNS OUT"
    assert thumbs.thumbnail_text(channel_only, {"content": {"youtube_language": "hi"}}) in thumbs.DEFAULT_TEXT["hi"]


def test_creator_text_and_mystery_question_come_before_defaults():
    script = {"thumbnail_text": "किसने लिखा?", "story_bible": {"mystery": {"central_question": "चिट्ठियाँ कौन भेज रहा है?"}}}
    assert thumbs.thumbnail_text({"script": script}, {}) == "किसने लिखा?"
    del script["thumbnail_text"]
    assert thumbs.thumbnail_text({"script": script}, {}) == "चिट्ठियाँ कौन भेज रहा है?"
    script["story_bible"]["mystery"]["central_question"] = "एक बहुत लंबा सवाल जो थंबनेल पर कभी फिट नहीं होगा क्योंकि इसमें बहुत शब्द हैं"
    assert thumbs.thumbnail_text({"episode_id": "x", "script": script}, {}) in thumbs.DEFAULT_TEXT["hi"]


def test_style_rotation_avoids_recent_uploads_and_respects_a_pinned_layout():
    recent = ["spotlight", "ring", "glow"]
    picks = {thumbs.choose_style(f"ep_{n}", recent=recent) for n in range(40)}
    assert not picks & set(recent) and len(picks) > 5
    assert thumbs.choose_style("ep_1", pinned="cinema", recent=["cinema"]) == "cinema"
    assert thumbs.choose_style("ep_1") == thumbs.choose_style("ep_1")
    history = {"uploaded": [{"packaging": {"thumbnail_style": "ring"}}, {"packaging": {}}, {}]}
    assert thumbs.recent_styles(history) == ["ring"]


def test_publish_wrapper_returns_the_layout_and_never_prints_the_title(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr("foliocase.publishing.publish_metadata.render_thumbnail",
                        lambda base_path, out, text, **kwargs: seen.append(text) or kwargs["style"])
    style = build_noir_thumbnail(base(tmp_path), tmp_path / "t.jpg", "A Very Long Episode Title", "Fiction",
                                 brand={"content": {"thumbnail_style": "duotone", "youtube_language": "hi"}},
                                 episode={"episode_id": "ep", "script": {"youtube_title_hindi_hook": "आख़िरी सवाल"}})
    assert style == "duotone" and seen == ["आख़िरी सवाल"]
