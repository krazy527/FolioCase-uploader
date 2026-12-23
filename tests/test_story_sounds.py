"""Story sounds: the narrator leaves room, the sound plays alone, a climax holds longer, a memory echoes."""

from array import array
from copy import deepcopy
import subprocess

import pytest

from foliocase.audio import story_sounds
from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.media_mix import (
    CLIMAX_TAIL_SECONDS, EAR_RING, MEMORY_GAIN, SFX_GAIN, ducked_music, select_cinematic_effects, sound_effect_inputs,
)
from foliocase.audio.narration_delivery import ELEVEN_MULTILINGUAL, ELEVEN_V3, elevenlabs_performance
from foliocase.audio.scene_sfx_synth import RECIPES, synthesize_effect
from foliocase.audio.speech_audio import PCM_RATE
from foliocase.drafting import cinematic
from foliocase.drafting.production_plan import attach_plan, verify_plan
from foliocase.editorial.story_review import promised_sound_findings
from foliocase.video.visual_pacing import measure_speech, spoken_tokens
from media_support import requires_media

NARRATION = "नील ने दो बार ताली बजाई। फिर सब चुप हो गए।"
CLAP = {"kind": "double_clap", "prompt": "Two sharp hand claps in a stone courtyard", "source": "auto",
        "anchor": "बजाई", "occurrence": 1, "offset_ms": 0, "duration_ms": 800}


def episode(cue=None, *, silent=False):
    data = {"content_profile": {"preset": "original_story", "youtube_language": "hi"},
            "script": {"scenes": [{"scene_id": 1, "narration": NARRATION}]}}
    direction = {"cues": [cue or {**CLAP, "room": True}], "protect": [], "silent": silent}
    attach_plan(data, {"content_submission": {"directions": [direction]}})
    return data


class Cache:
    def __init__(self, path, length):
        self.path, self.length, self.requests = str(path), length, []

    def get(self, kind):
        self.requests.append(kind)
        return self.path, self.length

    def get_custom(self, kind, **_):
        self.requests.append(kind)
        return self.path, self.length


def test_hold_covers_lead_in_sound_and_landing_and_climax_holds_longer():
    assert story_sounds.hold_ms(800) == 450 + 800 + 700
    assert story_sounds.hold_ms(800, "climax") == 600 + 800 + 2500
    assert story_sounds.hold_ms(10_000, "climax") == story_sounds.MAX_HOLD_MS


def test_holds_follow_the_plan_and_skip_muted_or_ordinary_cues():
    data = episode()
    scene = data["script"]["scenes"][0]
    assert scene["story_holds"] == [{"anchor": "बजाई", "occurrence": 1, "hold_ms": 1950}]
    for changed in (episode({**CLAP, "room": True, "gain_percent": 0}), episode(CLAP), episode(silent=True)):
        verify_plan(changed)
        assert "story_holds" not in changed["script"]["scenes"][0]
    climax = episode({**CLAP, "room": True, "moment": "climax"})
    assert climax["script"]["scenes"][0]["story_holds"][0] == {"anchor": "बजाई", "occurrence": 1, "hold_ms": 3900,
                                                               "moment": "climax"}


@pytest.mark.parametrize("cue", [{**CLAP, "moment": "climax"}, {**CLAP, "room": "yes"}, {**CLAP, "echo": 1},
                                 {**CLAP, "room": True, "moment": "finale"}])
def test_invalid_story_fields_are_rejected(cue):
    with pytest.raises(ValueError):
        episode(cue)


def test_cinematic_beats_split_after_the_anchor_and_extend_a_sentence_end():
    beats = [{"beat_id": "b1", "speaker": "narrator", "text": NARRATION, "inline_cues": [], "pause_after_ms": 140}]
    story_sounds.apply_holds(beats, [{"anchor": "बजाई", "occurrence": 1, "hold_ms": 1950}], NARRATION)
    assert beats[0]["inline_cues"] == [{"after": "नील ने दो बार ताली बजाई।", "duration_ms": 1950}]
    units = cinematic.units(beats)
    assert [unit["pause_ms"] for unit in units] == [1950, 140]
    ending = [{"beat_id": "b1", "speaker": "narrator", "text": "नील ने दो बार ताली बजाई।", "pause_after_ms": 140}]
    story_sounds.apply_holds(ending, [{"anchor": "बजाई", "occurrence": 1, "hold_ms": 1950}], ending[0]["text"])
    assert ending[0]["pause_after_ms"] == 1950 and "inline_cues" not in ending[0]


@pytest.mark.parametrize("model", [ELEVEN_MULTILINGUAL, ELEVEN_V3])
def test_elevenlabs_requests_stop_for_the_hold(model):
    scene = {"narration": NARRATION}
    holds = [{"anchor": "बजाई", "occurrence": 1, "hold_ms": 1950}]
    performance = elevenlabs_performance(NARRATION, scene, model, holds=holds)
    assert [payload["text"].split("]")[-1].strip() for payload, _ in performance] == [
        "नील ने दो बार ताली बजाई।", "फिर सब चुप हो गए।"]
    assert performance[0][1] == 1950 and performance[-1][1] == 0
    # A Short beat receives holds remapped to its own words and applies them like a scene.
    assert len(elevenlabs_performance(NARRATION, scene, model, holds=holds, excerpt=True)) == 2


def words_with_gap(gap):
    """Provider word timing for NARRATION with a measured pause of ``gap`` seconds after the anchor."""
    tokens = [word for word, *_ in spoken_tokens(NARRATION)]
    rows, at = [], .1
    for word in tokens:
        rows.append((word, round(at, 3), round(at + .3, 3)))
        at += .32 + (gap if word == "बजाई" else 0)
    return rows, rows[tokens.index("बजाई")][2]


def test_authored_story_sound_plays_inside_the_narrators_pause():
    data = episode()
    words, anchor_end = words_with_gap(2.0)
    speech = measure_speech(NARRATION, words[-1][2] + .2, [(anchor_end + .02, anchor_end + 2.0)], aligned_words=words)
    row, = authored_cues(data, 1, speech, lambda at: round(10 + at, 6))
    assert row["status"] == "planned" and row["room"] is True and row["priority"] == "story"
    assert row["start_seconds"] == pytest.approx(10 + anchor_end + .02 + story_sounds.ROOM_BEFORE_MS / 1000)
    assert row["start_seconds"] + row["duration_seconds"] < 10 + anchor_end + 2.0
    assert row["scene_end_seconds"] == pytest.approx(10 + speech.duration)


def test_story_sound_falls_back_to_an_overlay_and_says_why():
    data = episode()
    words, _ = words_with_gap(0)
    speech = measure_speech(NARRATION, words[-1][2] + .2, [], aligned_words=words)
    row, = authored_cues(data, 1, speech, lambda at: at)
    assert row["status"] == "planned" and "room" not in row and row["priority"] == "action"
    assert row["room_status"].startswith("no pause after the anchor")


def test_cinematic_story_trigger_waits_for_the_pause():
    beat = {"beat_id": "b1", "speaker": "narrator", "text": NARRATION, "mood": None, "sfx_triggers": [
        {"kind": "door_close", "anchor": "बजाई", "offset_ms": 0, "priority": "story", "duration_seconds": .6}]}
    words, anchor_end = words_with_gap(1.9)
    speech = measure_speech(NARRATION, words[-1][2] + .2, [(anchor_end + .02, anchor_end + 1.9)], aligned_words=words)
    effects, _ = cinematic.timed_cues([beat], speech, [], lambda at, **_: at, scene_id=1)
    row, = effects
    assert row["room"] is True and row["start_seconds"] == pytest.approx(anchor_end + .02 + .45)
    assert row["scene_end_seconds"] == pytest.approx(speech.duration)


def test_music_windows_dip_to_near_silence_and_a_climax_stays_down_to_scene_end():
    assert story_sounds.music_window(10, 1, None) == pytest.approx((9.55, 2.15, .92))
    lead, length, depth = story_sounds.music_window(10, 1, "climax", scene_end=20)
    assert (lead, lead + length, depth) == pytest.approx((8.5, 20, .97))
    rows = [{"status": "used", "room": True, "start_seconds": 10, "duration_seconds": 1},
            {"status": "skipped", "room": True, "start_seconds": 30, "duration_seconds": 1},
            {"status": "used", "start_seconds": 40, "duration_seconds": 1}]
    assert story_sounds.story_music_windows(rows) == [story_sounds.music_window(10, 1)]


def test_story_sounds_are_chosen_first_and_a_climax_gets_a_tail_and_an_ear_ring(tmp_path):
    cache = Cache(tmp_path / "clap.wav", 1.0)
    rows = [{"status": "planned", "priority": "action", "kind": "door_close", "start_seconds": 5, "duration_seconds": 1},
            {"status": "planned", "priority": "story", "kind": "door_close", "start_seconds": 20, "duration_seconds": 1,
             "room": True, "moment": "climax"},
            {"status": "planned", "priority": "action", "kind": "door_close", "start_seconds": 40, "duration_seconds": 1,
             "echo": True}]
    effects = select_cinematic_effects(deepcopy(rows), cache, limit=2)
    assert [effect[1] for effect in effects] == [20, 20.25, 5]
    assert effects[0][4] == {"tail": True} and effects[1][0] == cache.path and EAR_RING in cache.requests
    memory = select_cinematic_effects([rows[2]], cache)
    assert memory[0][4] == {"memory": True}


def test_effect_filters_add_a_reverb_tail_and_a_muffled_memory():
    _, (plain,) = sound_effect_inputs([("a.wav", 1, .8)], 3)
    _, (tail,) = sound_effect_inputs([("a.wav", 1, .8, 100, {"tail": True})], 3)
    _, (memory,) = sound_effect_inputs([("a.wav", 1, .8, 100, {"memory": True})], 3)
    assert "aecho" not in plain and "apad" not in plain
    assert f"apad=pad_dur={CLIMAX_TAIL_SECONDS:.3f}" in tail and "aecho" in tail
    assert f"atrim=duration={.8 + CLIMAX_TAIL_SECONDS:.3f}" in tail
    assert "lowpass=f=2200" in memory and f"volume={SFX_GAIN * MEMORY_GAIN:.4f}" in memory
    # Padding comes before each echo so the repeats can ring out.
    for chain in (tail, memory):
        assert chain.index("apad") < chain.index("aecho")


def test_ordinary_dips_keep_their_cap_and_story_windows_go_deeper():
    normal = ducked_music("[0:a]", "[1:a]", 10, (), [(1, 1, .48), (1, 1, .48)])
    assert "1-min(0.70," in normal and "min(0.97" not in normal
    story = ducked_music("[0:a]", "[1:a]", 10, (), [(1, 1, .48), (4, 1, .97)])
    assert "max(min(0.70," in story and "min(0.97," in story


def test_ear_ring_recipe_is_a_quiet_high_tone():
    assert RECIPES[EAR_RING][0].frequency > 3000 and RECIPES[EAR_RING][0].noise == 0


@requires_media
def test_music_falls_silent_across_a_story_window(tmp_path):
    path = tmp_path / "clap.wav"
    length = synthesize_effect("double_clap", path)
    effects = [(str(path), 2.0, length, 100)]
    windows = [story_sounds.music_window(2.0, length)]
    inputs, filters = sound_effect_inputs(effects, 2)

    def render(effect_list, quiet):
        graph = ";".join([*sound_effect_inputs(effect_list, 2)[1], ducked_music("[0:a]", "[1:a]", 5, effect_list, quiet)])
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={PCM_RATE}:cl=stereo:d=5",
            "-f", "lavfi", "-i", f"aevalsrc=0.2*sin(2*PI*118*t):s={PCM_RATE}:d=5",
            *(inputs if effect_list else ()), "-filter_complex", graph, "-map", "[mix]", "-ac", "1", "-f", "f32le", "-",
        ], timeout=30)
        return array("f", data)

    def rms(samples, start, end):
        window = samples[round(start * PCM_RATE):round(end * PCM_RATE)]
        return (sum(value * value for value in window) / len(window)) ** .5

    bed = render([], [])
    dipped = render([], windows)
    # The bed is near silent inside the window and unchanged well outside it.
    assert rms(dipped, 2.1, 2.0 + length) < .08 * rms(bed, 2.1, 2.0 + length)
    assert rms(dipped, .3, .9) == pytest.approx(rms(bed, .3, .9), rel=.02)
    mixed = render(effects, windows)
    peak = max(range(round(1.5 * PCM_RATE), round(4.5 * PCM_RATE)), key=lambda i: abs(mixed[i])) / PCM_RATE
    assert 2.0 <= peak <= 2.0 + length


def test_promised_sounds_are_flagged_unless_a_cue_sits_in_the_sentence():
    scenes = [{"scene_id": 1, "narration": "नील हँसा। फिर उसने दो बार ताली बजाई। दो घंटे बीत गए।"}]
    findings = promised_sound_findings(scenes)
    assert [(row["kind"], row["sound"], row["severity"]) for row in findings] == [
        ("promised_sound", "laugh", "suggestion"), ("promised_sound", "clap", "suggestion")]
    plan = {"anchors": [{"scene_id": 1}], "directions": [{"cues": [{"anchor": "बजाई"}]}]}
    assert [row["sound"] for row in promised_sound_findings(scenes, plan)] == ["laugh"]
    beats = [{**scenes[0], "beats": [{"sfx_triggers": [{"anchor": "हँसा"}]}]}]
    assert [row["sound"] for row in promised_sound_findings(beats, plan)] == []
