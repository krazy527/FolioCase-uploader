"""Layered 2.5D prototype: camera, character state and a short encoded scene."""

import json
import shutil
import subprocess

import pytest

from foliocase.trials import layered_prototype as layered
from media_support import requires_media

TIMELINE = [
    {"speaker": "narrator", "expression": "calm", "start_seconds": 0.5, "end_seconds": 3.0},
    {"speaker": "male", "expression": "curious", "start_seconds": 3.3, "end_seconds": 5.0},
    {"speaker": "narrator", "expression": "calm", "start_seconds": 5.3, "end_seconds": 7.0, "sound_seconds": 7.45},
    {"speaker": "female", "expression": "reveal", "start_seconds": 8.5, "end_seconds": 10.0, "gesture": "palm"},
]


def test_the_camera_pushes_in_leans_to_the_speaker_and_jolts_at_the_story_sound():
    start, *_ = layered.camera(0, 12, TIMELINE)
    end, *_ = layered.camera(12, 12, TIMELINE)
    assert start == 1 and end == pytest.approx(1.055)
    assert layered.camera(4, 12, TIMELINE)[1] < 0 < layered.camera(9, 12, TIMELINE)[1]
    assert layered.camera(6, 12, TIMELINE)[1] == -12  # the last speaker's side while the narrator talks
    assert layered.camera(7.5, 12, TIMELINE)[2:] != (0., 0.) and layered.camera(8.2, 12, TIMELINE)[2:] == (0., 0.)


def test_only_the_speaker_moves_their_mouth_and_both_react_to_the_story_sound():
    cues = ([0.0], ["D"])
    _, _, _, speaking, _ = layered.character_state("male", 4, TIMELINE, 1.0, cues)
    mouth, *_ = layered.character_state("female", 4, TIMELINE, 1.0, cues)
    assert speaking and mouth[1] == 0
    for name in ("male", "female"):
        _, brows, *_ = layered.character_state(name, 7.6, TIMELINE, 0., cues)
        assert brows == tuple(layered.EXPRESSIONS["reveal"][:2])
    *_, gesture = layered.character_state("female", 9.2, TIMELINE, 1.0, cues)
    assert gesture[0] == "palm" and 0 <= gesture[1] < 1


def test_without_rhubarb_the_mouth_follows_the_speech_level(monkeypatch):
    monkeypatch.setattr(layered.shutil, "which", lambda _: None)
    times, shapes = layered.lip_cues("voice.wav", None, [0, 0, 0, .8, .8, .8, 0, 0, 0])
    assert times == [0, .12, .24] and shapes[0] == "X" and shapes[1] != "X" and shapes[2] == "X"


@requires_media
@pytest.mark.skipif(not shutil.which("espeak-ng"), reason="eSpeak NG is required for the demo voices")
def test_a_short_layered_scene_renders_with_its_report(tmp_path, monkeypatch):
    monkeypatch.setattr(layered, "SCRIPT", (
        layered.Line("narrator", "calm", "मुंबई की एक शाम।"),
        layered.Line("narrator", "calm", "कप मेज़ पर रखा।", hold_after=layered.HOLD_SECONDS, story_sound="cup_set_down"),
        layered.Line("female", "reveal", "चलो शुरू करते हैं!", gesture="palm"),
    ))
    report = layered.render(tmp_path, voices="espeak")  # offline voices; no network in tests
    assert (tmp_path / "layered-prototype.mp4").is_file() and len(report["stills"]) == 4
    assert report["frames"] == pytest.approx(report["duration_seconds"] * layered.FPS, abs=2)
    assert report["seconds_per_frame"] > 0 and report["estimated_minutes_for_12_minute_episode"] > 0
    assert report["loudness"]["status"] in ("mastered", "within_target")
    assert report["voices"] == "eSpeak NG placeholder"
    saved = json.loads((tmp_path / "layered-prototype.json").read_text(encoding="utf-8"))
    sound = saved["timeline"][1]["sound_seconds"]
    assert sound == pytest.approx(saved["timeline"][1]["end_seconds"] + .45, abs=.01)
    assert saved["timeline"][2]["start_seconds"] > sound + .5  # the narrator waits for the story sound


@requires_media
def test_a_failed_edge_line_falls_back_to_one_offline_voice_set(tmp_path, monkeypatch):
    spoken = []

    def fake(line, raw, engine):
        spoken.append((line.speaker, engine))
        if engine == "edge" and len(spoken) == 2:
            raise OSError("offline")
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "sine=frequency=200:duration=0.6",
                        "-ar", "22050", str(raw)], check=True)

    monkeypatch.setattr(layered, "voice_line", fake)
    _, timeline, _, engine = layered.synthesize_lines(tmp_path)
    assert engine == "espeak" and len(timeline) == len(layered.SCRIPT)
    assert [entry for entry in spoken if entry[1] == "espeak"] == [(line.speaker, "espeak") for line in layered.SCRIPT]
