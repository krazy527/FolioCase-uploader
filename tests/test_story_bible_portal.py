"""The portal's guided Story Bible editor produces a Bible that M1's validator accepts (kept in step with the web test)."""

from foliocase.drafting.story_bible import validate_bible, validate_scene

GUIDED = {
    "premise": "Letters predict tomorrow.", "continuity_rules": ["Yellow envelopes"],
    "world": {"summary": "A small town.", "locations": [{"id": "home", "name": "Home", "visual_anchor": "Green gate"}]},
    "characters": [
        {"id": "meera", "name": "Meera", "role": "protagonist", "age_band": "adult", "appearance_lock": "Round glasses",
         "wardrobe_rules": ["Grey shawl"]},
        {"id": "kabir", "name": "Kabir", "role": "ally", "age_band": "young_adult", "appearance_lock": "Curly hair"},
    ],
    "mystery": {"central_question": "Who writes the letters?", "stakes": "Meera may lose her brother.",
                "payoff": "Kabir confesses.",
                "clues": [{"id": "ink", "kind": "clue", "description": "Same ink", "planted_scene_id": 1, "evidence": "पीली चिट्ठी"},
                          {"id": "laugh", "kind": "clue", "description": "He laughs", "planted_scene_id": 1}],
                "reveal": {"scene_id": 2, "explanation": "Kabir wrote them.", "clue_ids": ["ink", "laugh"]}},
}
SCENES = ["मीरा ने पीली चिट्ठी खोली।", "कबीर हँसा। स्याही वही थी।"]
LINKS = [{"location_id": "home", "character_ids": ["meera"]}, {"location_id": "home", "character_ids": ["meera", "kabir"]}]


def test_guided_bible_passes_the_m1_validator():
    bible = validate_bible(GUIDED, scene_count=2, mystery=True)
    assert [row["id"] for row in bible["characters"]] == ["meera", "kabir"]
    for number, (narration, links) in enumerate(zip(SCENES, LINKS), 1):
        meta = validate_scene(links, bible, scene_id=number, narration=narration)
        assert meta["location_id"] == "home"
