"""Hand a validated Story Bible to the existing artwork, voice and render contracts.

There is no second renderer. Characters become the visual cast used for portrait references, locations become
recurring settings, dialogue turns become cinematic speaker beats and planned shots become cinematic shot intents.
"""

import re

from foliocase.drafting import cinematic
from foliocase.drafting.story_bible import phrase_hits

PACKAGE_VERSION = 1


def appearance(character):
    """Immutable identity first; scene wardrobe changes are carried separately as scene state."""
    wardrobe = "; ".join(character["wardrobe_rules"])
    return character["appearance_lock"] + (f". Usual wardrobe: {wardrobe}" if wardrobe else "")


def visual_cast(bible):
    return [{"id": row["id"], "name": row["name"], "appearance": appearance(row), "age_band": row["age_band"]}
            for row in bible["characters"]]


def cinematic_cast(bible):
    return {row["id"]: {"name": row["name"], "role": row["role"].replace("_", " "), **row["voice"]}
            for row in bible["characters"] if "voice" in row}


def continuity_notes(bible, meta):
    """Structured continuity that the image prompt can state without rewriting the writer's prompt."""
    props = {row["id"]: row for row in bible["props"]}
    times = {row["id"]: row["label"] for row in bible["timeline"]}
    notes = []
    if meta.get("time_id"):
        notes.append(f"Time: {times[meta['time_id']]}")
    for state in meta.get("character_states", []):
        detail = ", ".join(state[key] for key in ("wardrobe", "condition") if state.get(key))
        # Character IDs match the "<id> appearance" lines the image prompt already uses.
        if detail:
            notes.append(f"{state['character_id']}: {detail}")
        if state.get("emotion"):
            # A separate line, so the face follows the emotion of the line instead of a default expression.
            notes.append(f"{state['character_id']} facial expression: {state['emotion']}")
    notes.extend(f"Prop {prop}: {props[prop]['description']}" for prop in meta["prop_ids"])
    return notes


ATTACHED = set("\"'“”‘’«»()[]।॥!?,.;:…")


def turn_span(narration, text):
    """The turn's span widened over attached quotes and punctuation, or None when narrator words touch it.

    Speaker beats must start and end at whitespace so that, joined with spaces, they equal the narration.
    A line glued to narrator words (for example by a dash) cannot be split without moving those words.
    """
    hits = phrase_hits(narration, text)
    if len(hits) != 1:
        return None
    (start, end), = hits
    while start > 0 and narration[start - 1] in ATTACHED:
        start -= 1
    while end < len(narration) and narration[end] in ATTACHED:
        end += 1
    if (start > 0 and not narration[start - 1].isspace()) or (end < len(narration) and not narration[end].isspace()):
        return None
    return start, end


def dialogue_beats(scene_id, narration, turns):
    """Split the exact narration into narrator and character turns. Joined with spaces they equal the narration.

    Returns the beats and the line IDs of turns that stay with the narrator because they cannot be separated.
    """
    spans, unvoiced = [], []
    for turn in turns:
        span = turn_span(narration, turn["text"])
        if span is None:
            unvoiced.append(turn["line_id"])
            continue
        spans.append((*span, turn))
    spans.sort(key=lambda span: span[0])
    if any(left[1] > right[0] for left, right in zip(spans, spans[1:])):
        raise ValueError(f"Scene {scene_id}: dialogue lines overlap in the narration")
    pieces, cursor = [], 0
    for start, end, turn in spans:
        pieces += [("narrator", narration[cursor:start], None), (turn["character_id"], narration[start:end], turn)]
        cursor = end
    pieces.append(("narrator", narration[cursor:], None))
    beats, pending = [], ""
    for speaker, words, turn in pieces:
        words = " ".join(filter(None, [pending, words.strip()]))
        pending = ""
        if not words:
            continue
        if not re.search(r"\w", words):
            if beats:
                beats[-1]["text"] += " " + words
            else:
                pending = words
            continue
        beat = {"beat_id": f"s{scene_id}_b{len(beats) + 1}", "speaker": speaker, "text": words, "purpose": "story"}
        if turn and turn.get("performance_tag"):
            beat["performance_tags"] = [turn["performance_tag"]]
        beats.append(beat)
    return beats, unvoiced


def cinematic_shots(beats, plan):
    """Return placed cinematic shot intents and the IDs of planned shots whose anchor crosses a speaker turn."""
    shots, unplaced = [], []
    for shot in plan:
        beat = next((row for row in beats if len(phrase_hits(row["text"], shot["anchor"])) == 1), None)
        if beat is None:
            unplaced.append(shot["shot_id"])
            continue
        if "visual_id" in shot:
            shots.append({"shot_id": shot["shot_id"], "beat_id": beat["beat_id"], "anchor": shot["anchor"],
                          "visual_id": shot["visual_id"], "transition": "cut"})
            continue
        shots.append({"shot_id": shot["shot_id"], "beat_id": beat["beat_id"], "anchor": shot["anchor"],
                      "framing": shot["framing"], "visual_prompt": shot["visual_prompt"]})
    return shots, unplaced


def apply_story(script, bible, metas, *, next_questions=(), dialogue_voices=True):
    """Return a new script whose scenes carry the Story Bible references the downstream stages understand."""
    scenes, previous = [], None
    for scene, meta in zip(script["scenes"], metas, strict=True):
        updated = {**scene, **{key: value for key, value in meta.items() if key != "continue_frame"},
                   "setting_id": meta["location_id"], "visual_basis": "fictional_scene"}
        updated.pop("creator_setting", None)
        if notes := continuity_notes(bible, meta):
            updated["continuity_notes"] = notes
        same_place = previous and previous["location_id"] == meta["location_id"] and \
            previous.get("time_id") == meta.get("time_id") and previous["chapter"] == scene["chapter"]
        if meta.get("continue_frame") and same_place:
            updated["reuse_previous_frame"] = True
        else:
            updated.pop("reuse_previous_frame", None)
        scenes.append(updated)
        previous = updated
    protagonist = next(row["id"] for row in bible["characters"] if row["role"] == "protagonist")
    result = {**script, "scenes": scenes, "story_bible": bible, "story_package_version": PACKAGE_VERSION,
              "characters": visual_cast(bible),
              "visual_bible": {"era_and_setting": bible["world"]["period"] or bible["world"]["summary"][:200],
                               "settings": [{"id": row["id"], "description": f"{row['name']}: {row['visual_anchor']}"}
                                            for row in bible["world"]["locations"]]},
              "thumbnail_visual_basis": "fictional_scene", "thumbnail_setting_id": scenes[0]["setting_id"],
              "thumbnail_character_id": protagonist if protagonist in scenes[0]["character_ids"] else None}
    result["short_visuals"] = [
        {key: row[key] for key in ("visual_prompt", "character_ids", "visual_basis", "setting_id") if key in row}
        for row in (scenes[index % len(scenes)] for index in range(3))
    ]
    speakers = cinematic_cast(bible)
    # Cinematic beats normalize whitespace, so locked text with line breaks stays with the narrator.
    reformatted = any(cinematic.clean_narration(scene["narration"]) != scene["narration"] for scene in scenes)
    if not dialogue_voices or not speakers or reformatted:
        if any(scene.get("visual_pool") for scene in scenes):
            raise ValueError("Story visual pools need Hindi, a voiced character and single-spaced narration without cue tags")
        if any(meta["dialogue_turns"] for meta in metas):
            result["dialogue_voice_note"] = ("The narrator reads every line. Character voices need Hindi, "
                                             "a voice in the Story Bible and single-spaced narration without cue tags.")
        return result
    ids = [scene["scene_id"] for scene in scenes]
    for index, scene in enumerate(scenes):
        scene["beats"], unvoiced = dialogue_beats(scene["scene_id"], scene["narration"], scene["dialogue_turns"])
        if unvoiced:
            scene["unvoiced_line_ids"] = unvoiced
        scene["shots"], unplaced = cinematic_shots(scene["beats"], scene.get("shot_plan", []))
        if unplaced and scene.get("visual_pool"):
            raise ValueError(f"Scene {scene['scene_id']}: keep shot {unplaced[0]} inside one speaker turn")
        if unplaced:
            scene["unplaced_shot_ids"] = unplaced
        question = next_questions[index] if index < len(next_questions) else ""
        if question or index + 1 == len(ids):
            # The final scene pays off its own promise; earlier scenes hand their question to the next one.
            payoff = ids[index + 1] if index + 1 < len(ids) else scene["scene_id"]
            scene["micro_hook"] = {"beat_id": scene["beats"][-1]["beat_id"], "payoff_scene_id": payoff,
                                   **({"description": question[:160]} if question else {})}
    cinematic.finalize(result, speakers)
    return result
