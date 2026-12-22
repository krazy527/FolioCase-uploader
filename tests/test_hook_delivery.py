from foliocase.audio.narration_delivery import (
    COLD_OPEN_TONE, COLD_OPEN_VARIANTS, DELIVERY, ELEVEN_MULTILINGUAL, ELEVEN_V3, HOOK_PAUSE_MS, cold_open_variant,
    elevenlabs_performance,
)

HOOK = "रात के ग्यारह बजे एक पीला लिफ़ाफ़ा आया। उसमें लिखा था कि कल सुबह दूधवाला नहीं आएगा। मीरा ने उसे हँसी में उड़ा दिया, पर अगली सुबह सचमुच कोई नहीं आया और गली में अजीब सा सन्नाटा था।"


def test_hook_manner_follows_the_opening_scene():
    assert cold_open_variant({"music_mood": "subtle_suspense"}) == "suspense"
    assert cold_open_variant({"tension": 4}) == "suspense"
    assert cold_open_variant({"music_mood": "reflective"}) == "warm"
    assert cold_open_variant({"chapter_delivery": "calm"}) == "energetic"
    assert COLD_OPEN_VARIANTS["energetic"] == DELIVERY[COLD_OPEN_TONE]
    assert COLD_OPEN_VARIANTS["suspense"].speed < DELIVERY[COLD_OPEN_TONE].speed


def test_suspense_hook_is_slower_and_lands_with_a_longer_pause():
    scene = {"narration": HOOK, "music_mood": "subtle_suspense", "hook_sentence_count": 2}
    upbeat = {**scene, "music_mood": "momentum"}
    tense = elevenlabs_performance(HOOK, scene, ELEVEN_MULTILINGUAL, opening=True)
    energetic = elevenlabs_performance(HOOK, upbeat, ELEVEN_MULTILINGUAL, opening=True)
    assert tense[0][0]["voice_settings"]["speed"] < energetic[0][0]["voice_settings"]["speed"]
    assert tense[0][1] >= HOOK_PAUSE_MS and energetic[0][1] >= HOOK_PAUSE_MS
    v3 = elevenlabs_performance(HOOK, scene, ELEVEN_V3, opening=True)[0][0]["text"]
    assert v3.startswith("[curious]") and "[excited]" not in v3
    plain = elevenlabs_performance(HOOK, scene, ELEVEN_MULTILINGUAL)
    assert all(pause < HOOK_PAUSE_MS for _, pause in plain)
