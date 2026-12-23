"""Narrator acting: story tones, mood mapping and breathing room in slow scenes."""

import pytest

from foliocase.audio import narration_delivery as delivery
from foliocase.audio.narration_delivery import (
    BREATH_MS, DELIVERY, ELEVEN_MULTILINGUAL, MOOD_DELIVERY, elevenlabs_performance, scene_delivery, sentence_pause,
)
from foliocase.audio.speech_providers import EDGE_DELIVERY_ADJUSTMENTS, SCENE_DELIVERY_STYLES, speech_chunks
from foliocase.audio.speech_tracks import MIN_BEAT_PAUSE_MS, breathe
from foliocase.video.narrator_avatar import EXPRESSIONS, expression_for

STORY_TONES = ("mystery", "danger", "horror", "tragedy", "discovery")
LONG = ("पहला वाक्य यहाँ है और लंबा है। दूसरा वाक्य भी काफी लंबा है यहाँ। तीसरा वाक्य फिर से आता है अब। "
        "चौथा वाक्य भी काफी लंबा और भारी है। पाँचवाँ वाक्य भी यहाँ लंबा है दोस्तों। छठा वाक्य आखिरी है और लंबा है।")


@pytest.mark.parametrize("tone", STORY_TONES)
def test_story_tones_reach_every_provider_and_the_portrait(tone):
    assert DELIVERY[tone].tag.startswith("[") and DELIVERY[tone].hint
    assert tone in SCENE_DELIVERY_STYLES and tone in EDGE_DELIVERY_ADJUSTMENTS
    assert expression_for(tone) in EXPRESSIONS and expression_for(tone) != "calm"


@pytest.mark.parametrize("scene,expected", [
    ({"mood": "suspenseful"}, "mystery"), ({"mood": "eerie"}, "horror"), ({"mood": "tense"}, "danger"),
    ({"mood": "melancholic"}, "tragedy"), ({"mood": "warm"}, "tender"), ({"mood": "hopeful"}, "tender"),
    ({"mood": "reflective"}, "reflective"), ({"mood": "melancholic", "emotion": "calm"}, "tragedy"),
    ({"mood": "suspenseful", "emotion": "reveal"}, "mystery"), ({"mood": "eerie", "delivery": "whisper"}, "whisper"),
    ({"emotion": "tender", "mood": "tense"}, "tender"), ({}, "calm"),
])
def test_scene_mood_sets_the_acting_unless_something_more_specific_does(scene, expected):
    assert scene_delivery(scene) == expected
    assert set(MOOD_DELIVERY.values()) <= DELIVERY.keys()


def test_slow_tones_leave_longer_gaps_between_sentences():
    assert sentence_pause("एक बात।") == 125
    assert sentence_pause("एक बात।", "tragedy") == 200
    assert sentence_pause("क्या?", "horror") == round(210 * 1.4)
    assert sentence_pause("एक बात।", "danger") == 125


def test_a_tragic_scene_breathes_every_few_sentences():
    tragic = elevenlabs_performance(LONG, {"narration": LONG, "mood": "melancholic"}, ELEVEN_MULTILINGUAL)
    assert [pause for _, pause in tragic] == [BREATH_MS, 0]
    assert tragic[0][0]["text"].count("।") == delivery.BREATH_EVERY
    plain = elevenlabs_performance(LONG, {"narration": LONG}, ELEVEN_MULTILINGUAL)
    assert len(plain) == 1


def test_edge_chunks_scale_their_pauses_by_tone():
    text = "पहला वाक्य। दूसरा वाक्य।"
    assert speech_chunks(text, max_words=2)[0][1] == 125
    assert speech_chunks(text, max_words=2, tone="tragedy")[0][1] == 200


def test_slow_scenes_raise_the_minimum_pause_between_beats():
    beats = [{"pause_after_ms": 0}, {"pause_after_ms": 900}]
    breathe(beats, {"mood": "melancholic"})
    assert [beat["pause_after_ms"] for beat in beats] == [round(MIN_BEAT_PAUSE_MS * 1.6), 900]
    quick = [{"pause_after_ms": 0}]
    breathe(quick, {"mood": "tense"})
    assert quick == [{"pause_after_ms": 0}]


def test_book_scenes_keep_their_voice_requests():
    # Only story scenes are paced: a reflective or tender book scene sends the same request as before.
    for scene in ({"narration": LONG, "emotion": "reflective"}, {"narration": LONG, "delivery": "tender"}):
        performance = elevenlabs_performance(LONG, scene, ELEVEN_MULTILINGUAL)
        assert len(performance) == 1 and performance[0][1] == 0
        assert delivery.pacing_tone(scene) is None
    beats = [{"pause_after_ms": 0}]
    breathe(beats, {"emotion": "reflective"})
    assert beats == [{"pause_after_ms": 0}]
    assert delivery.pacing_tone({"delivery": "tragedy"}) == "tragedy"
