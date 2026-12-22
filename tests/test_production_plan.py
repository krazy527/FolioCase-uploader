from array import array
from copy import deepcopy
import shutil
import subprocess
from unittest.mock import patch

import pytest

from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.elevenlabs_voice import elevenlabs_audio_tracks
from foliocase.audio.pronunciation import caption_words, voice_text
from foliocase.audio.media_mix import SFX_GAIN, ducked_music, select_cinematic_effects, sound_effect_inputs
from foliocase.audio.speech_tracks import hf_audio_tracks, narration_cache_filename
from foliocase.audio.scene_sfx_synth import RECIPES, synthesize_effect
from foliocase.audio.speech_audio import PCM_RATE
from foliocase.audio.speech_tracks import narration_tracks
from foliocase.drafting.production_plan import EFFECTS, attach_plan, build_plan, scene_anchors, verify_plan
from foliocase.publishing import production_review
from foliocase.video.visual_pacing import measure_speech
from media_support import requires_media


def example():
    episode = {"content_profile": {"preset": "poetry", "youtube_language": "hi"},
               "script": {"scenes": [{"scene_id": 7, "narration": "सुनो।\nसुनो।\nरानी।"}]}}
    cue = {"kind": "glass_clink", "anchor": "सुनो", "occurrence": 2, "offset_ms": 100, "duration_ms": 300}
    direction = {"cues": [cue], "protect": ["रानी"], "silent": False}
    attach_plan(episode, {"content_submission": {"directions": [direction]}})
    return episode, direction, cue


def test_plan_is_opt_in_and_does_not_change_voice_inputs():
    assert EFFECTS <= RECIPES.keys()
    episode, direction, cue = example()
    verify_plan(episode)
    scenes = episode["script"]["scenes"]
    anchors = scene_anchors(scenes[0])
    assert len(set(anchors["line_ids"])) == 3
    before = deepcopy(episode)
    tracks = narration_tracks(scenes)
    cue["offset_ms"] = -200
    episode["production_plan"] = build_plan(episode, [direction], revision=2)
    verify_plan(episode)
    assert episode["production_plan"]["anchors"] == [anchors]
    assert tracks == narration_tracks(scenes)
    with patch.object(production_review, "find_folder", return_value=None), \
            patch.object(production_review, "list_file_metadata", return_value={}):
        def signature(item):
            return production_review.preview_source(None, "episode", "state", item, {})
        assert signature(before) != signature(episode)
    legacy = {"script": episode["script"]}
    attach_plan(legacy, {})
    verify_plan(legacy)
    assert "production_plan" not in legacy


@pytest.mark.parametrize("field,value", [("occurrence", 3), ("occurrence", True), ("anchor", "सुना"),
                                         ("duration_ms", 50), ("duration_ms", 4001), ("offset_ms", 1001)])
def test_reject_invalid_direction(field, value):
    episode, _, cue = example()
    cue[field] = value
    with pytest.raises(ValueError, match="Invalid sound"):
        verify_plan(episode)


def test_lock_rejects_text_or_schema_change():
    episode, *_ = example()
    episode["script"]["scenes"][0]["narration"] += " एक और पंक्ति।"
    with pytest.raises(ValueError, match="locked narration"):
        verify_plan(episode)
    episode["production_plan"]["schema_version"] = 2
    with pytest.raises(ValueError, match="Unsupported"):
        verify_plan(episode)


def test_word_retake_changes_only_its_scene_for_all_track_builders():
    script = {"scenes": [{"scene_id": 1, "narration": "पहली पंक्ति।"},
                         {"scene_id": 2, "narration": "रानी, “रानी!”"}]}
    episode = {"script": script}
    def names():
        tracks = narration_tracks(script["scenes"])
        return [list(elevenlabs_audio_tracks(episode, "actor")), list(hf_audio_tracks(script, {})),
                [narration_cache_filename("edge", {}, t, i) for i, t in enumerate(tracks, 1)]]
    before = names()
    scene = script["scenes"][1]
    scene["pronunciations"] = [{"anchor": "रानी", "occurrence": 2, "say": "राणी"}]
    assert voice_text(scene) == "रानी, “राणी!”"
    assert scene["narration"] == "रानी, “रानी!”"
    for original, edited in zip(before, names(), strict=True):
        assert [i for i, (a, b) in enumerate(zip(original, edited, strict=True)) if a != b] == [1]
    assert caption_words(scene, [("रानी", 0, 1), ("राणी", 1, 2)]) == [("रानी", 0, 1), ("रानी", 1, 2)]
    assert caption_words(scene, [("रानी", 0, 1)]) == []
    scene["pronunciations"][0]["say"] = "नई कहानी"
    with pytest.raises(ValueError, match="one spoken word"):
        voice_text(scene)


def test_repeated_word_provider_timing_and_quiet_lock():
    episode, direction, cue = example()
    timing = measure_speech("सुनो। सुनो। रानी।", 4, [],
                            aligned_words=[("सुनो", 0, .8), ("सुनो", 1, 1.5), ("रानी", 2, 3)])
    def result():
        return authored_cues(episode, 7, timing, lambda at: at + 10)[0]
    assert result()["start_seconds"] == 11.1
    cue["offset_ms"] = 600
    assert "protected word" in result()["reason"]
    cue.update(allow_trim=True, gain_percent=50)
    repaired = result()
    assert repaired["duration_seconds"] == .25
    assert repaired["requested_end_seconds"] == 11.9
    effects = select_cinematic_effects([repaired], {"glass_clink": ("clink.wav", .45)})
    assert f"volume={SFX_GAIN / 2:.4f}" in sound_effect_inputs(effects, 2)[1][0]
    cue["gain_percent"] = 0
    assert "muted" in result()["reason"]
    cue["gain_percent"] = 100
    direction["silent"] = True
    assert "muted" in result()["reason"]
    direction["silent"] = False
    timing = measure_speech("सुनो। सुनो। रानी।", 4, [])
    assert "no measured timing" in result()["reason"]
    timing = measure_speech("सुनो। रानी।", 3, [])
    assert "missing" in result()["reason"]


@requires_media
def test_effects_remain_audible_under_voice_and_respect_manual_gain(tmp_path):
    path = tmp_path / "door.wav"
    duration = synthesize_effect("door_close", path)

    def render(gain, voice=.21, layers=1):
        effects = [(str(path), .5, duration, gain)] * layers
        inputs, filters = sound_effect_inputs(effects, 2)
        graph = ";".join([*filters, ducked_music("[0:a]", "[1:a]", 3, effects)])
        data = subprocess.check_output([
            "ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"aevalsrc={voice}*sin(2*PI*230*t):s={PCM_RATE}:d=3",
            "-f", "lavfi", "-i", f"aevalsrc=0.02*sin(2*PI*118*t):s={PCM_RATE}:d=3",
            *inputs, "-filter_complex", graph, "-map", "[mix]", "-ac", "1", "-f", "f32le", "-"
        ], timeout=30)
        return array("f", data)

    muted = render(0)

    def effect_rms(gain):
        # Subtract identical voice and music to measure just the effect.
        samples = render(gain)
        start, end = PCM_RATE // 2, round((.5 + duration) * PCM_RATE)
        assert samples[:start] == muted[:start]
        return (sum((samples[i] - muted[i]) ** 2 for i in range(start, end)) / (end - start)) ** .5

    full = effect_rms(100)
    # About 8 dB under the narration: clearly audible, still below the words.
    assert .045 < full < .08
    assert effect_rms(50) == pytest.approx(full / 2, rel=.01)
    assert max(map(abs, render(100, voice=1.1, layers=3))) <= .85
