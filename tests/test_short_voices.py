"""Adapted fiction Shorts: an exactly quoted dialogue line is read by the character's voice."""

from copy import deepcopy

from foliocase.audio.speech_tracks import adapted_performance, performance_tracks
from foliocase.drafting.short_story import validated_short_story
from test_story_fiction import story_entry, write


def adapted_script():
    script, *_ = write(story_entry(standalone_short=True))
    return script


def test_quoted_dialogue_in_an_adapted_beat_uses_the_character_voice():
    script = adapted_script()
    beat = script["short_story"][1]
    scene = next(row for row in script["scenes"] if row["scene_id"] == beat["scene_id"])
    beat["narration"] = "अगली सुबह दूधवाला नहीं आया। कबीर ने हँसकर कहा, “दीदी, इत्तफ़ाक़ होगा।” पर मीरा चुप रही।"
    script["short_plan"]["beats"][1]["narration"] = beat["narration"]
    story = validated_short_story(script)
    assert story[1]["narration"] == beat["narration"]
    tracks = performance_tracks(script, True)
    short = tracks[-len(story):][1]
    assert [row["speaker"] for row in short] == ["narrator", "kabir", "narrator"]
    assert short[1]["text"] == "“दीदी, इत्तफ़ाक़ होगा।”"
    assert " ".join(row["text"] for row in short) == beat["narration"]
    assert all(not row["sfx_triggers"] for row in short)
    assert adapted_performance(script, scene, "अगली सुबह दूधवाला नहीं आया।", 1) == []


def test_unquoted_adapted_beats_keep_the_narrator():
    script = adapted_script()
    story = validated_short_story(script)
    assert all(track == [] for track in performance_tracks(script, True)[-len(story):])


def test_a_line_that_breaks_the_spoken_text_falls_back_to_the_narrator():
    script = adapted_script()
    scene = next(row for row in script["scenes"] if row["scene_id"] == script["short_story"][1]["scene_id"])
    glued = "कबीर बोला—“दीदी, इत्तफ़ाक़ होगा।”"
    beats = adapted_performance(deepcopy(script), scene, glued, 1)
    assert beats == [] or " ".join(row["text"] for row in beats) == glued
