"""Story-sound holds reach every narrator: Edge, Indic Parler, Gemini, gTTS, ElevenLabs Flash and the Short."""

import asyncio
from copy import deepcopy
import json
from pathlib import Path
import subprocess
import wave
from unittest.mock import patch

import pytest

from foliocase.audio import speech_pipeline, speech_providers
from foliocase.audio.authored_cues import authored_cues
from foliocase.audio.elevenlabs_voice import elevenlabs_audio_tracks
from foliocase.audio.media_mix import load_effect
from foliocase.audio.narration_delivery import ELEVEN_FLASH, ELEVEN_MULTILINGUAL, elevenlabs_performance
from foliocase.audio.scene_sfx import silence_ranges
from foliocase.audio.speech_audio import PCM_RATE, write_joined_voice
from foliocase.audio.speech_providers import speech_chunks
from foliocase.audio.speech_tracks import (
    held_track, hf_audio_tracks, narration_cache_filename, narration_holds, narration_tracks, performance_tracks,
)
from foliocase.audio.story_sounds import (
    excerpt_holds, excerpt_occurrence, hold_pieces, short_hold_ms, short_sound_seconds,
)
from foliocase.drafting import cinematic
from foliocase.drafting.production_plan import attach_plan
from foliocase.drafting.short_story import validated_short_story
from foliocase.pipeline.render_queue import duration_fingerprint
from foliocase.video.visual_pacing import measure_speech, spoken_tokens
from media_support import requires_media
from test_short_voices import adapted_script

NARRATION = "नील ने दो बार ताली बजाई। फिर सब चुप हो गए। उसने फिर ताली बजाई और हँसा।"
HOLDS = [{"anchor": "बजाई", "occurrence": 1, "hold_ms": 1950}, {"anchor": "बजाई", "occurrence": 2, "hold_ms": 2500}]


def two_scenes(holds=None):
    scenes = [{"scene_id": 1, "chapter": "एक", "narration": "रात गहरी थी। हवा ठंडी थी।"},
              {"scene_id": 2, "chapter": "एक", "narration": NARRATION}]
    if holds:
        scenes[1]["story_holds"] = holds
    return {"scenes": scenes}


def test_requests_end_after_each_held_anchor():
    assert speech_chunks(NARRATION) == [(NARRATION, 0, "")]
    assert speech_chunks(NARRATION, holds=HOLDS) == [
        ("नील ने दो बार ताली बजाई।", 1950, ""), ("फिर सब चुप हो गए। उसने फिर ताली बजाई", 2500, ""), ("और हँसा।", 0, "")]
    # A hold on the last word stays as the final pause, so the joiner keeps it as trailing silence.
    assert speech_chunks(NARRATION, holds=[{"anchor": "हँसा", "occurrence": 1, "hold_ms": 1500}])[-1][1] == 1500
    assert hold_pieces(NARRATION, HOLDS) == [(text, pause) for text, pause, _ in speech_chunks(NARRATION, holds=HOLDS)]
    # Sentence styles stay with their sentence on both sides of a cut.
    styles = speech_chunks(NARRATION, sentence_styles=["a", "b", "c"], holds=HOLDS)
    assert [style for *_, style in styles] == ["a", "b", "c", "c"]


def frames(seconds):
    data = b"\x10\x27" * round(PCM_RATE * seconds)
    return data, 0, 0


@pytest.mark.parametrize("pause,trailing", [(1500, 1500), (700, 0), (0, 0)])
def test_only_a_story_hold_survives_as_trailing_silence(tmp_path, pause, trailing):
    path = tmp_path / "joined.wav"
    write_joined_voice(path, [(frames(.5), 300), (frames(.5), pause)])
    with wave.open(str(path)) as audio:
        assert audio.getnframes() == round(PCM_RATE * (1 + .3 + trailing / 1000))


@requires_media
def test_edge_narration_leaves_the_hold_after_the_anchor(tmp_path, monkeypatch):
    """A fake Edge voice reads each request as a tone; the joined track has the hold where the request ended."""

    class Voice:
        def __init__(self, text, *_args, **_kwargs):
            self.seconds = .12 * len(text.split())

        async def save(self, path):
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i",
                            f"sine=frequency=220:duration={self.seconds:.2f}", "-f", "mp3", path], check=True)

    monkeypatch.setattr(speech_providers.edge_tts, "Communicate", Voice)
    target = tmp_path / "scene.wav"
    asyncio.run(speech_providers.synthesize_text(NARRATION, str(target), {}, "edge", holds=HOLDS))
    gaps = [end - start for start, end in silence_ranges(target, minimum=.8)]
    assert len(gaps) == 2 and gaps[0] == pytest.approx(1.95, abs=.12) and gaps[1] == pytest.approx(2.5, abs=.12)
    ending = tmp_path / "ending.wav"
    asyncio.run(speech_providers.synthesize_text(NARRATION, str(ending), {}, "edge",
                                                 holds=[{"anchor": "हँसा", "occurrence": 1, "hold_ms": 1500}]))
    (start, end), = silence_ranges(ending, minimum=.8)
    with wave.open(str(ending)) as audio:
        assert end == pytest.approx(audio.getnframes() / PCM_RATE, abs=.05) and end - start == pytest.approx(1.5, abs=.12)


def test_holds_follow_the_tracks_and_change_only_held_cache_names():
    script = two_scenes(HOLDS)
    tracks = narration_tracks(script["scenes"])
    holds = narration_holds(script["scenes"])
    assert len(holds) == len(tracks) == 4 and holds == [[], HOLDS, [], []]
    assert held_track(tracks[0], []) == tuple(tracks[0])
    plain = narration_cache_filename("edge", {}, held_track(tracks[0], holds[0]), 1)
    assert plain == narration_cache_filename("edge", {}, tracks[0], 1)
    assert narration_cache_filename("edge", {}, held_track(tracks[1], holds[1]), 2) != \
        narration_cache_filename("edge", {}, tracks[1], 2)


def test_parallel_indic_tracks_carry_holds_only_where_the_scene_has_them():
    plain, held = hf_audio_tracks(two_scenes(), {}), hf_audio_tracks(two_scenes(HOLDS), {})
    assert list(plain)[0] == list(held)[0] and list(plain)[2:] == list(held)[2:]
    assert list(plain)[1] != list(held)[1]
    assert held[list(held)[1]][-1] == {"story_holds": HOLDS} and len(plain[list(plain)[1]]) == 4


def test_local_indic_worker_receives_the_holds(tmp_path):
    script = two_scenes(HOLDS)
    narrations = narration_tracks(script["scenes"])
    requests = []

    def worker(command, **_):
        requests.append(json.loads(Path(command[-1]).read_text(encoding="utf-8")))
        raise subprocess.CalledProcessError(1, command)

    with patch.object(speech_pipeline.subprocess, "run", side_effect=worker), pytest.raises(subprocess.CalledProcessError):
        speech_pipeline.local_indic_episode(narrations, {}, str(tmp_path), [1, 2, 3, 4], None,
                                            holds=narration_holds(script["scenes"]))
    assert requests[0]["holds"] == [[], HOLDS, [], []]


def test_the_runtime_fingerprint_counts_holds_only_when_there_are_some():
    def fingerprint(script):
        with patch("foliocase.pipeline.render_queue.review.requested_voice", return_value=["prod"]):
            return duration_fingerprint({"script": script}, {}, {})
    assert fingerprint(two_scenes()) == fingerprint(deepcopy(two_scenes()))
    assert fingerprint(two_scenes()) != fingerprint(two_scenes(HOLDS))


def test_elevenlabs_flash_stops_for_story_sounds_after_the_opening():
    def tracks(script):
        return elevenlabs_audio_tracks({"script": script, "category": "Fiction"}, "voice", model=ELEVEN_FLASH)
    plain, held = tracks(two_scenes()), tracks(two_scenes(HOLDS))
    assert list(plain)[0] == list(held)[0] and list(plain)[2:] == list(held)[2:]
    scene = held[list(held)[1]]
    assert [pause for _, pause in scene] == [1950, 2500, 0]
    assert [payload["text"] for payload, _ in scene] == [text for text, _ in hold_pieces(NARRATION, HOLDS)]
    assert len({json.dumps(payload["voice_settings"]) for payload, _ in scene}) == 1


def test_short_excerpts_map_holds_by_position_or_by_an_unambiguous_word():
    exact = "उसने फिर ताली बजाई और हँसा।"
    assert excerpt_occurrence("बजाई", 2, NARRATION, exact) == 1 and excerpt_occurrence("बजाई", 1, NARRATION, exact) is None
    assert excerpt_occurrence("हँसा", 1, NARRATION, "आख़िर में वो हँसा।") == 1
    assert excerpt_occurrence("बजाई", 1, NARRATION, "उसने ताली बजाई।") is None  # twice in the scene: ambiguous
    climax = [{"anchor": "बजाई", "occurrence": 2, "hold_ms": 600 + 3000 + 2500, "moment": "climax"}]
    assert excerpt_holds(climax, NARRATION, exact) == [{"anchor": "बजाई", "occurrence": 1, "hold_ms": short_hold_ms(3000)}]
    assert short_hold_ms(3000) == 2000 and short_sound_seconds(3000) == pytest.approx(1.35)


def short_script():
    """The adapted fiction Short with a story sound on a word its first beat also speaks."""
    script = adapted_script()
    beat = script["short_story"][0]
    scene = next(row for row in script["scenes"] if row["scene_id"] == beat["scene_id"])
    scene_words, beat_words = ([word for word, *_ in spoken_tokens(text)] for text in (scene["narration"], beat["narration"]))
    anchor = next(word for word in beat_words if scene_words.count(word) == 1 and beat_words.count(word) == 1)
    scene["story_holds"] = [{"anchor": anchor, "occurrence": 1, "hold_ms": 1950}]
    return script, anchor


def test_short_beats_carry_the_shorter_hold_to_every_voice():
    script, anchor = short_script()
    story = validated_short_story(script)
    holds = narration_holds(script["scenes"], short_story=story)
    assert holds[len(script["scenes"]) + 2] == [{"anchor": anchor, "occurrence": 1, "hold_ms": 1950}]
    assert all(not rows for rows in holds[len(script["scenes"]) + 3:])
    narration = story[0]["narration"]
    performance = elevenlabs_performance(narration, {"narration": narration}, ELEVEN_MULTILINGUAL, excerpt=True,
                                         holds=holds[len(script["scenes"]) + 2])
    assert performance[0][1] == 1950 and len(performance) == 2


def test_cinematic_short_beats_hold_inside_their_performance():
    """An adapted beat that quotes a character keeps a performance; the scene's story sound holds inside it."""
    script = adapted_script()
    beat = script["short_story"][1]
    scene = next(row for row in script["scenes"] if row["scene_id"] == beat["scene_id"])
    beat["narration"] = script["short_plan"]["beats"][1]["narration"] = (
        "अगली सुबह दूधवाला नहीं आया। कबीर ने हँसकर कहा, “दीदी, इत्तफ़ाक़ होगा।” पर मीरा चुप रही।")
    scene_words = [word for word, *_ in spoken_tokens(scene["narration"])]
    beat_words = [word for word, *_ in spoken_tokens(beat["narration"].split("“")[0])]
    anchor = next(word for word in beat_words if scene_words.count(word) == 1
                  and [w for w, *_ in spoken_tokens(beat["narration"])].count(word) == 1)
    scene["story_holds"] = [{"anchor": anchor, "occurrence": 1, "hold_ms": 1950}]
    story = validated_short_story(script)
    short = performance_tracks(script, True)[-len(story):][1]
    assert [row["speaker"] for row in short] == ["narrator", "kabir", "narrator"]
    held = [cue["duration_ms"] for row in short for cue in row.get("inline_cues", [])] + [
        row["pause_after_ms"] for row in short if row.get("story_holds")]
    assert 1950 in held
    assert " ".join(row["text"] for row in short) == beat["narration"]


def short_episode():
    episode = {"content_profile": {"preset": "original_story", "youtube_language": "hi"},
               "script": {"scenes": [{"scene_id": 1, "narration": NARRATION}]}}
    cues = [{"kind": "double_clap", "prompt": "Two sharp hand claps in a stone courtyard", "source": "auto",
             "anchor": "बजाई", "occurrence": 2, "offset_ms": 0, "duration_ms": 3000, "room": True, "moment": "climax"},
            {"kind": "glass_clink", "anchor": "हँसा", "occurrence": 1, "offset_ms": 0, "duration_ms": 300}]
    attach_plan(episode, {"content_submission": {"directions": [{"cues": cues, "protect": [], "silent": False}]}})
    return episode


def test_a_standalone_short_places_only_its_story_sounds_in_the_short_hold():
    excerpt = "उसने फिर ताली बजाई और हँसा।"
    tokens = [word for word, *_ in spoken_tokens(excerpt)]
    words, at = [], .1
    for word in tokens:
        words.append((word, round(at, 3), round(at + .3, 3)))
        at += .32 + (2.0 if word == "बजाई" else 0)
    anchor_end = words[tokens.index("बजाई")][2]
    speech = measure_speech(excerpt, words[-1][2] + .2, [(anchor_end + .02, anchor_end + 2.0)], aligned_words=words)
    row, = authored_cues(short_episode(), 1, speech, lambda value: value, excerpt=excerpt)
    assert row["status"] == "planned" and row["room"] and row["occurrence"] == 1 and "moment" not in row
    assert row["duration_seconds"] == pytest.approx(short_sound_seconds(3000)) and row["sound_ms"] == 3000
    requested = []

    class Cache:
        def get_custom(self, kind, **options):
            requested.append(options["duration_ms"])
            return "clap.wav", 3.0

    load_effect(Cache(), row["kind"], row)
    assert requested == [3000]  # the Long's cached sound, not a new shorter download
    assert authored_cues(short_episode(), 1, speech, lambda value: value, excerpt="फिर सब चुप हो गए।") == []


def test_cinematic_story_triggers_in_a_short_fit_the_short_hold():
    text = "नील ने दो बार ताली बजाई। फिर सब चुप हो गए।"
    beat = {"beat_id": "b1", "speaker": "narrator", "text": text, "mood": None, "sfx_triggers": [
        {"kind": "door_close", "anchor": "बजाई", "offset_ms": 0, "priority": "story", "duration_seconds": 3.0,
         "moment": "climax"}]}
    tokens = [word for word, *_ in spoken_tokens(text)]
    words, at = [], .1
    for word in tokens:
        words.append((word, round(at, 3), round(at + .3, 3)))
        at += .32 + (2.0 if word == "बजाई" else 0)
    anchor_end = words[tokens.index("बजाई")][2]
    speech = measure_speech(text, words[-1][2] + .2, [(anchor_end + .02, anchor_end + 2.0)], aligned_words=words)
    long_rows, _ = cinematic.timed_cues([beat], speech, [], lambda value, **_: value, scene_id=1)
    short_rows, _ = cinematic.timed_cues([beat], speech, [], lambda value, **_: value, scene_id=1, short=True)
    assert "room" not in long_rows[0]  # the Long climax needs a longer pause than this voice left
    assert short_rows[0]["room"] and "moment" not in short_rows[0] and short_rows[0]["sound_ms"] == 3000
    assert short_rows[0]["duration_seconds"] == pytest.approx(short_sound_seconds(3000))


def test_without_a_pause_a_short_plays_only_the_part_that_fits_its_hold():
    excerpt = "उसने फिर ताली बजाई और हँसा।"
    tokens = [word for word, *_ in spoken_tokens(excerpt)]
    words = [(word, round(.1 + .32 * i, 3), round(.4 + .32 * i, 3)) for i, word in enumerate(tokens)]
    speech = measure_speech(excerpt, words[-1][2] + 4, [], aligned_words=words)
    row, = authored_cues(short_episode(), 1, speech, lambda value: value, excerpt=excerpt, beat=2)
    assert row["status"] == "planned" and "room" not in row and row["room_status"].startswith("no pause")
    assert row["duration_seconds"] == pytest.approx(short_sound_seconds(3000)) and row["sound_ms"] == 3000
    assert row["cue_id"] == "s1-fx1-short2"
    beat = {"beat_id": "b1", "speaker": "narrator", "text": "नील ने दो बार ताली बजाई। फिर सब चुप हो गए।", "mood": None,
            "sfx_triggers": [{"kind": "door_close", "anchor": "बजाई", "offset_ms": 0, "priority": "story",
                              "duration_seconds": 3.0, "moment": "climax"}]}
    beat_tokens = [word for word, *_ in spoken_tokens(beat["text"])]
    timing = [(word, round(.1 + .32 * i, 3), round(.4 + .32 * i, 3)) for i, word in enumerate(beat_tokens)]
    plain = measure_speech(beat["text"], timing[-1][2] + 4, [], aligned_words=timing)
    effect, = cinematic.timed_cues([beat], plain, [], lambda value, **_: value, scene_id=1, short=True)[0]
    assert "moment" not in effect and effect["duration_seconds"] == pytest.approx(short_sound_seconds(3000))


def test_indic_never_sends_a_one_word_request_for_a_hold():
    text = "धड़ाम! दरवाज़ा गिर गया और सब डर गए।"
    hold = [{"anchor": "धड़ाम", "occurrence": 1, "hold_ms": 1950}]
    assert speech_chunks(text, holds=hold)[0] == ("धड़ाम!", 1950, "")
    assert speech_chunks(text, holds=hold, min_hold_words=2) == [(text, 0, "")]
