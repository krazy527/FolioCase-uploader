"""Offline replay through both production renderers. No Drive or provider credentials."""

import hashlib
import json
import os
from array import array
from pathlib import Path
import re
import shutil
import subprocess

import pytest

from foliocase.audio.scene_sfx import SceneSoundCache
from foliocase.drafting.authored_draft import authored_draft
from foliocase.drafting.production_plan import build_plan
from foliocase.drafting.short_story import short_call_to_action
from foliocase.pipeline import m2_render_upload as m2
from foliocase.publishing.production_review import check_media, story_scorecard
from foliocase.trials import trial_pipeline
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.video.visual_pacing import STORYBOARD_FILE
from test_episode_packaging import episode_fixture
from test_visual_pacing import create_brand


def fixture(name):
    if name == "book":
        return episode_fixture()
    entry = json.loads(Path(__file__).with_name("fixtures").joinpath("adaptive.json").read_text())[name]
    script, profile = authored_draft(entry, {"channel_name": "FolioCase"})
    assert [s["narration"] for s in script["scenes"]] == [
        s["narration"] for s in entry["content_submission"]["scenes"]]
    return {"episode_id": name, "book_title": entry["title"], "category": profile["preset"],
            "script": script, "content_profile": profile}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def check_timeline(board, duration):
    shots = board["shots"]
    assert shots and all(0 <= shot["start_seconds"] < shot["end_seconds"] <= duration + .08 for shot in shots)
    assert all(left["end_seconds"] <= right["start_seconds"] + .001 for left, right in zip(shots, shots[1:]))


def check_captions(path, duration):
    def seconds(time):
        h, m, s, ms = map(int, re.split("[:,]", time))
        return h * 3600 + m * 60 + s + ms / 1000

    pairs = re.findall(r"(\d\d:\d\d:\d\d,\d+) --> (\d\d:\d\d:\d\d,\d+)", path.read_text())
    assert pairs and all(0 <= seconds(a) < seconds(b) <= duration for a, b in pairs)


def check_audio_edit(before, after, cue):
    def stream(path, *args):
        return subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), *args, "-"], timeout=60)

    pictures = [stream(path, "-map", "0:v", "-c", "copy", "-f", "hash") for path in (before, after)]
    assert pictures[0] == pictures[1]
    start = int(cue["start_seconds"] * 16000)
    end = int(cue["end_seconds"] * 16000)
    audio = [array("h", stream(path, "-ac", "1", "-ar", "16000", "-f", "s16le"))[start:end]
             for path in (before, after)]
    assert all(len(track) == end - start for track in audio)
    assert sum((a - b) ** 2 for a, b in zip(*audio)) > 25 * (end - start)


def render(episode, root, cache, effects=None):
    root.mkdir(parents=True, exist_ok=True)
    cache.mkdir(parents=True, exist_ok=True)
    hits, fresh, hashes = [], [], {}

    def asset(key, extension, generate):
        name = digest(key.encode()) + extension
        target = cache / name
        if target.exists():
            hits.append(name)
        else:
            temp = target.with_suffix(".new" + extension)
            generate(temp)
            temp.replace(target)
            fresh.append(name)
        hashes[name] = digest(target.read_bytes())
        return str(target)

    def voice(text):
        def speak(path):
            subprocess.run(["espeak-ng", "-v", "hi", "-s", "145", "-w", str(path), "--stdin"],
                           input=text.encode(), check=True, timeout=30)
        return asset("espeak-ng:hi:145:" + text, ".wav", speak)

    script = episode["script"]
    audio = []
    for index, scene in enumerate(script["scenes"], 1):
        audio.append(voice(scene["narration"]))
        chapter = scene.get("chapter", episode["book_title"])
        card = asset("card:" + chapter, ".jpg",
                     lambda path: path.write_bytes(trial_pipeline.documentary_card(chapter, chapter)))
        shutil.copyfile(card, root / f"scene_{index:03d}.jpg")
    cta = voice(short_call_to_action(None, script))
    brand = root / "brand.mp4"
    create_brand(brand, "navy", 2)
    long, *_ = m2.render_long_video(episode, audio, str(root), intro_path=str(brand),
                                    outro_path=str(brand), trial=True, sound_cache=effects)
    short = m2.build_vertical_short(episode, {}, None, audio, cta, str(root), sound_cache=effects)
    boards = [json.loads((root / name).read_text()) for name in (STORYBOARD_FILE, SHORT_STORYBOARD_FILE)]
    receipt = {"script": script, "plan": episode.get("production_plan"), "assets": hashes, "cache_hits": hits, "fresh": fresh,
               "paid_requests": 0, "cost_usd": 0, "voice": "espeak-ng hi 145",
               "long": check_media(long, min_long_seconds=5), "short": check_media(short, short=True),
               "scorecard": story_scorecard(script, *boards)}
    for board, cut in zip(boards, ("long", "short"), strict=True):
        check_timeline(board, receipt[cut]["duration_seconds"])
    check_captions(root / "captions.srt", receipt["long"]["duration_seconds"])
    (root / "receipt.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2) + "\n")
    return receipt


@pytest.fixture
def preview_root(monkeypatch):
    if os.getenv("FOLIOCASE_ADAPTIVE_PREVIEW") != "1":
        pytest.skip("Set FOLIOCASE_ADAPTIVE_PREVIEW=1 for the offline media replay")
    fonts = Path(os.getenv("FOLIOCASE_TEST_HINDI_FONTS", "/usr/share/fonts/truetype/noto"))
    font = fonts / "NotoSansDevanagari-Bold.ttf"
    assert font.is_file()
    monkeypatch.setattr(trial_pipeline, "FONT_HINDI_PATH", str(font))
    return Path("output/trials/adaptive").resolve()


@pytest.mark.parametrize("name", ["book", "cassette", "poem"])
def test_private_replay(preview_root, name):
    root = preview_root / name
    first, replay = [render(fixture(name), root / take, root / "cache") for take in ("original", "replay")]
    assert not replay["fresh"]
    assert replay["cache_hits"]
    for field in ("assets", "script", "long", "short", "scorecard"):
        assert first[field] == replay[field]
    for cut in ("long", "short"):
        assert not replay[cut]["black_intervals_seconds"]
        assert not replay[cut]["silence_intervals_seconds"]


def test_cassette_mix(preview_root):
    root = preview_root / "cassette"
    original = root / "original"
    if not (original / "receipt.json").exists():
        render(fixture("cassette"), original, root / "cache")
    baseline = json.loads((original / "receipt.json").read_text())
    episode = fixture("cassette")
    episode["production_plan"] = build_plan(episode, [
        {"cues": [], "protect": [], "silent": False},
        {"cues": [{"kind": "glass_clink", "anchor": "टेप", "occurrence": 1,
                   "offset_ms": 900, "duration_ms": 450, "gain_percent": 85}], "protect": ["रानी"], "silent": False},
    ])
    mix = root / "with-cue"
    result = render(episode, mix, root / "cache", SceneSoundCache(None, None, mix))
    assert not result["fresh"]
    assert (baseline["assets"], baseline["script"]) == (result["assets"], result["script"])
    for name, movie in ((STORYBOARD_FILE, "final_video.mp4"), (SHORT_STORYBOARD_FILE, "final_short.mp4")):
        cues = json.loads((mix / name).read_text())["sound_effects"]
        assert len(cues) == 1 and cues[0]["status"] == "used", cues
        check_audio_edit(original / movie, mix / movie, cues[0])
