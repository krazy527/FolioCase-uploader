"""Validate the Story Bible and per-scene story metadata for original fiction.

The Story Bible is the single authoritative record of cast, world, props, timeline and (for mysteries) the clue
chain. ``story_package`` turns it into the smaller representation the artwork, voice and render stages consume.
"""

from hashlib import sha256
import re

from foliocase.artwork.visual_pool import validate_pools
from foliocase.channel.story_profile import CATALOG
from foliocase.drafting.cinematic import ACTORS, TONES, VOICE_AGES, VOICE_STYLES

BIBLE_VERSION = 1
ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
RESERVED_IDS = {"narrator"}
MAX_CHARACTERS, MAX_SPEAKERS, MAX_LOCATIONS, MAX_ITEMS, MAX_CLUES = 8, 5, 6, 12, 10
MAX_TURNS, MAX_SHOTS = 3, 6
MOOD_ALIASES = {"suspense": "suspenseful", "suspense filled": "suspenseful", "tension": "tense",
                "ominous": "eerie", "creepy": "eerie", "sad": "melancholic", "melancholy": "melancholic",
                "nostalgic": "reflective", "thoughtful": "reflective", "comforting": "warm", "relief": "relieved"}


def _text(value, label, limit, *, optional=False):
    if optional and value in (None, ""):
        return ""
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"Story Bible: enter {label} within {limit} characters")
    return " ".join(value.split())


def _texts(value, label, count, limit):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > count:
        raise ValueError(f"Story Bible: list up to {count} {label}")
    return [_text(item, label, limit) for item in value]


def _id(value, label, seen=None):
    if not isinstance(value, str) or not ID.fullmatch(value) or value in RESERVED_IDS:
        raise ValueError(f"Story Bible: {label} needs a lowercase ID such as character_01")
    if seen is not None:
        if value in seen:
            raise ValueError(f"Story Bible: ID {value} is used twice")
        seen.add(value)
    return value


def _scene(value, label, scene_count):
    if type(value) is not int or not 1 <= value <= scene_count:
        raise ValueError(f"Story Bible: {label} must name a scene from 1 to {scene_count}")
    return value


def _rows(value, label, limit, *, minimum=0):
    if value is None:
        value = []
    if not isinstance(value, list) or not minimum <= len(value) <= limit or any(not isinstance(row, dict) for row in value):
        raise ValueError(f"Story Bible: use {minimum}-{limit} {label} objects")
    return value


def _voice(value, name):
    if value is None:
        return None
    if not isinstance(value, dict) or value.get("voice_role") not in ACTORS:
        raise ValueError(f"Story Bible: {name} needs a voice_role of {', '.join(sorted(ACTORS))}")
    voice = {"voice_role": value["voice_role"]}
    for key, options in (("perceived_age", VOICE_AGES), ("style", VOICE_STYLES)):
        if value.get(key) not in (None, ""):
            if value[key] not in options:
                raise ValueError(f"Story Bible: choose a supported {key} for {name}")
            voice[key] = value[key]
    return voice


def _characters(rows, seen):
    cast = []
    for row in _rows(rows, "character", MAX_CHARACTERS, minimum=1):
        name = _text(row.get("name"), "a character name", 45)
        character = {"id": _id(row.get("id"), f"character {name}", seen), "name": name}
        for key, options in (("role", CATALOG["character_roles"]), ("age_band", CATALOG["age_bands"])):
            if row.get(key) not in options:
                raise ValueError(f"Story Bible: choose a supported {key.replace('_', ' ')} for {name}")
            character[key] = row[key]
        character["appearance_lock"] = _text(row.get("appearance_lock"), f"{name}'s stable appearance", 300)
        for key, count, limit in (("wardrobe_rules", 4, 160), ("personality", 5, 40), ("knowledge_boundaries", 4, 200)):
            character[key] = _texts(row.get(key), key.replace("_", " "), count, limit)
        for key in ("goal", "fear_or_flaw", "arc"):
            if value := _text(row.get(key), f"{name}'s {key.replace('_', ' ')}", 200, optional=True):
                character[key] = value
        if voice := _voice(row.get("voice"), name):
            character["voice"] = voice
        cast.append(character)
    if sum("voice" in row for row in cast) > MAX_SPEAKERS:
        raise ValueError(f"Story Bible: give voices to at most {MAX_SPEAKERS} speaking characters")
    if not any(row["role"] == "protagonist" for row in cast):
        raise ValueError("Story Bible: mark one character as the protagonist")
    return cast


def _mystery(raw, scene_count, ids):
    if not isinstance(raw, dict):
        raise ValueError("Story Bible: a mystery needs central_question, clues and reveal")
    clue_ids = set()
    clues = []
    for row in _rows(raw.get("clues"), "clue", MAX_CLUES, minimum=1):
        kind = row.get("kind")
        if kind not in ("clue", "red_herring"):
            raise ValueError("Story Bible: each clue kind is clue or red_herring")
        clue = {"id": _id(row.get("id"), "a clue", ids), "kind": kind,
                "description": _text(row.get("description"), "a clue description", 200),
                "planted_scene_id": _scene(row.get("planted_scene_id"), "planted_scene_id", scene_count)}
        # Outlines precede narration; the script pass or the creator supplies the exact spoken evidence.
        if evidence := _text(row.get("evidence"), "the clue's exact spoken evidence", 200, optional=True):
            clue["evidence"] = evidence
        for key in ("payoff_scene_id", "resolution_scene_id"):
            if row.get(key) is not None:
                clue[key] = _scene(row[key], key, scene_count)
        clue_ids.add(clue["id"])
        clues.append(clue)
    reveal = raw.get("reveal")
    if not isinstance(reveal, dict):
        raise ValueError("Story Bible: describe the reveal with scene_id, explanation and clue_ids")
    used = reveal.get("clue_ids")
    if not isinstance(used, list) or not used or any(item not in clue_ids for item in used):
        raise ValueError("Story Bible: the reveal must cite clue IDs defined in the clue list")
    return {
        "central_question": _text(raw.get("central_question"), "the central question", 200),
        "stakes": _text(raw.get("stakes"), "the stakes", 200),
        "deadline": _text(raw.get("deadline"), "the deadline", 120, optional=True),
        "known_facts": _texts(raw.get("known_facts"), "known facts", 6, 200),
        "unknown_facts": _texts(raw.get("unknown_facts"), "unknown facts", 6, 200),
        "clues": clues,
        "reveal": {"scene_id": _scene(reveal.get("scene_id"), "reveal scene_id", scene_count),
                   "explanation": _text(reveal.get("explanation"), "the reveal explanation", 400),
                   "clue_ids": list(dict.fromkeys(used))},
        "payoff": _text(raw.get("payoff"), "the payoff", 300),
        "spoiler_terms": _texts(raw.get("spoiler_terms"), "spoiler terms", 6, 40),
        "deliberate_hook": raw.get("deliberate_hook") is True,
    }


def validate_bible(raw, *, scene_count, mystery=False):
    """Return a normalized Story Bible. IDs are unique across every list so scene references stay unambiguous."""
    if not isinstance(raw, dict):
        raise ValueError("Story Bible: return a story_bible object")
    ids = set()
    world = raw.get("world") if isinstance(raw.get("world"), dict) else {}
    locations = [{
        "id": _id(row.get("id"), "a location", ids), "name": _text(row.get("name"), "a location name", 60),
        "visual_anchor": _text(row.get("visual_anchor"), "a location visual anchor", 200),
        "rules": _texts(row.get("rules"), "location rules", 5, 160),
    } for row in _rows(world.get("locations"), "location", MAX_LOCATIONS, minimum=1)]
    characters = _characters(raw.get("characters"), ids)
    props = [{"id": _id(row.get("id"), "a prop", ids), "name": _text(row.get("name"), "a prop name", 60),
              "description": _text(row.get("description"), "a prop description", 200)}
             for row in _rows(raw.get("props"), "prop", MAX_ITEMS)]
    timeline = [{"id": _id(row.get("id"), "a time", ids), "label": _text(row.get("label"), "a time label", 80)}
                for row in _rows(raw.get("timeline"), "timeline", MAX_ITEMS)]
    cast_ids = {row["id"] for row in characters}
    relationships = []
    for row in _rows(raw.get("relationships"), "relationship", MAX_ITEMS):
        if row.get("from") not in cast_ids or row.get("to") not in cast_ids or row["from"] == row["to"]:
            raise ValueError("Story Bible: relationships connect two different characters")
        relationships.append({"from": row["from"], "to": row["to"], "kind": _text(row.get("kind"), "a relationship", 60)})
    setups = [{"id": _id(row.get("id"), "a setup", ids), "description": _text(row.get("description"), "a setup", 200),
               "setup_scene_id": _scene(row.get("setup_scene_id"), "setup_scene_id", scene_count),
               "payoff_scene_id": _scene(row.get("payoff_scene_id"), "payoff_scene_id", scene_count)}
              for row in _rows(raw.get("setups"), "setup", MAX_ITEMS)]
    story_id = raw.get("story_id")
    bible = {
        "schema_version": BIBLE_VERSION,
        "story_id": story_id if isinstance(story_id, str) and ID.fullmatch(story_id) else "story",
        "premise": _text(raw.get("premise"), "the premise", 400),
        "world": {"summary": _text(world.get("summary"), "the world summary", 400),
                  "period": _text(world.get("period"), "the period", 80, optional=True), "locations": locations},
        "characters": characters, "relationships": relationships, "props": props, "timeline": timeline,
        "setups": setups, "continuity_rules": _texts(raw.get("continuity_rules"), "continuity rules", 8, 200),
    }
    series = raw.get("series_id")
    if isinstance(series, str) and ID.fullmatch(series):
        bible["series_id"] = series
    number = raw.get("episode_number")
    if number is not None:
        if type(number) is not int or not 1 <= number <= 999:
            raise ValueError("Story Bible: use an episode_number from 1 to 999")
        bible["episode_number"] = number
    if mystery or raw.get("mystery") is not None:
        bible["mystery"] = _mystery(raw.get("mystery"), scene_count, ids)
    return bible


def bible_ids(bible):
    return {
        "locations": {row["id"] for row in bible["world"]["locations"]},
        "characters": {row["id"] for row in bible["characters"]},
        "speakers": {row["id"] for row in bible["characters"] if "voice" in row},
        "props": {row["id"] for row in bible["props"]},
        "times": {row["id"] for row in bible["timeline"]},
        "links": {row["id"] for row in bible["setups"]} | {row["id"] for row in (bible.get("mystery") or {}).get("clues", [])},
    }


def _refs(value, allowed, label, scene_id, limit=MAX_ITEMS):
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > limit or any(item not in allowed for item in value):
        raise ValueError(f"Scene {scene_id}: {label} must reference IDs from the Story Bible")
    return list(dict.fromkeys(value))


def phrase_hits(narration, phrase):
    return [match.span() for match in re.finditer(r"(?<!\w)" + re.escape(phrase) + r"(?!\w)", narration)]


def validate_scene(row, bible, *, scene_id, narration, authored=False):
    """Normalize the story fields of one scene. The spoken narration itself is never rewritten here."""
    ids = bible_ids(bible)
    location = row.get("location_id")
    if location not in ids["locations"]:
        raise ValueError(f"Scene {scene_id}: choose a location_id from the Story Bible")
    meta = {"location_id": location,
            "character_ids": _refs(row.get("character_ids"), ids["characters"], "character_ids", scene_id),
            "prop_ids": _refs(row.get("prop_ids"), ids["props"], "prop_ids", scene_id),
            "setup_ids": _refs(row.get("setup_ids"), ids["links"], "setup_ids", scene_id),
            "payoff_ids": _refs(row.get("payoff_ids"), ids["links"], "payoff_ids", scene_id)}
    if row.get("time_id") not in (None, ""):
        if row["time_id"] not in ids["times"]:
            raise ValueError(f"Scene {scene_id}: choose a time_id from the Story Bible timeline")
        meta["time_id"] = row["time_id"]
    if (value := row.get("mood")) not in (None, ""):
        if not isinstance(value, str):
            raise ValueError(f"Scene {scene_id}: the scene mood must be text")
        mood = " ".join(value.casefold().replace("-", " ").replace("_", " ").split())
        mood = MOOD_ALIASES.get(mood, mood)
        if mood in CATALOG["moods"]:
            meta["mood"] = mood
        elif authored:
            print(f"[M1] Scene {scene_id} uses the default performance for an unsupported optional mood.", flush=True)
        else:
            raise ValueError(f"Scene {scene_id}: choose a supported scene mood")
    turns = row.get("dialogue_turns") or []
    if not isinstance(turns, list) or len(turns) > MAX_TURNS:
        raise ValueError(f"Scene {scene_id}: use up to {MAX_TURNS} dialogue turns")
    meta["dialogue_turns"] = []
    for turn in turns:
        if not isinstance(turn, dict) or turn.get("character_id") not in ids["speakers"]:
            raise ValueError(f"Scene {scene_id}: dialogue needs a speaking character with a Story Bible voice")
        if turn["character_id"] not in meta["character_ids"]:
            raise ValueError(f"Scene {scene_id}: a speaking character must be listed in character_ids")
        spoken = _text(turn.get("text"), "a dialogue line", 400)
        if len(phrase_hits(narration, spoken)) != 1:
            raise ValueError(f"Scene {scene_id}: copy each dialogue line exactly once from the narration")
        # Same hashing as production_plan anchors: the ID follows the words, not their position.
        line_id = f"s{scene_id}-{sha256(spoken.encode('utf-8')).hexdigest()[:16]}"
        entry = {"line_id": line_id, "character_id": turn["character_id"], "text": spoken,
                 "intent": _text(turn.get("intent"), "a dialogue intent", 80, optional=True)}
        if turn.get("performance_tag") not in (None, ""):
            if turn["performance_tag"] not in TONES:
                raise ValueError(f"Scene {scene_id}: choose a supported performance tag")
            entry["performance_tag"] = turn["performance_tag"]
        meta["dialogue_turns"].append(entry)
    states = row.get("character_states") or []
    if not isinstance(states, list) or len(states) > MAX_SPEAKERS:
        raise ValueError(f"Scene {scene_id}: list up to {MAX_SPEAKERS} character states")
    meta["character_states"] = []
    for state in states:
        if not isinstance(state, dict) or state.get("character_id") not in meta["character_ids"]:
            raise ValueError(f"Scene {scene_id}: a character state must name a character present in the scene")
        entry = {"character_id": state["character_id"]}
        for key in ("wardrobe", "condition", "emotion"):
            if value := _text(state.get(key), f"the {key} state", 120, optional=True):
                entry[key] = value
        meta["character_states"].append(entry)
    if "visual_pool" in row:
        pool = row["visual_pool"]
        validate_pools([{"scene_id": scene_id, "visual_pool": pool}], set(meta["character_ids"]))
        for frame in pool:
            if frame.get("image_file") or frame.get("role") not in ("establishing", "speaker", "action_insert", "reaction"):
                raise ValueError(f"Scene {scene_id}: supply a supported visual role and no image filename")
            speaker = frame.get("speaker")
            if (speaker or frame["role"] == "speaker") and (
                    speaker not in ids["speakers"] or speaker not in frame.get("character_ids", [])):
                raise ValueError(f"Scene {scene_id}: visual speaker must be a visible voiced character")
        if pool:
            meta["visual_pool"] = [{key: frame[key] for key in (
                "visual_id", "role", "framing", "visual_prompt", "character_ids", "speaker"
            ) if key in frame} for frame in pool]
    meta["shot_plan"] = validate_shots(row.get("shot_plan"), meta, scene_id=scene_id, narration=narration)
    meta["continue_frame"] = row.get("continue_frame") is True
    return meta


def validate_shots(value, meta, *, scene_id, narration):
    """Each shot must state why it exists: new information, action, reaction or an intentional hold."""
    if value is None:
        return []
    if not isinstance(value, list) or len(value) > MAX_SHOTS:
        raise ValueError(f"Scene {scene_id}: use up to {MAX_SHOTS} planned shots")
    shots, seen = [], set()
    pool = {item["visual_id"]: item for item in meta.get("visual_pool", [])}
    for row in value:
        if not isinstance(row, dict):
            raise ValueError(f"Scene {scene_id}: each planned shot must be an object")
        shot_id = _id(row.get("shot_id"), "a shot", seen)
        if pool or "visual_id" in row:
            key = row.get("visual_id")
            if not isinstance(key, str) or key not in pool:
                raise ValueError(f"Scene {scene_id}: shot {shot_id} needs a visual_id from this scene's pool")
            frame = pool[key]
            row = {**row, "framing": frame["framing"], "visual_prompt": frame["visual_prompt"],
                   "character_ids": frame.get("character_ids", [])}
        if row.get("purpose") not in CATALOG["shot_purposes"] or row.get("framing") not in CATALOG["shot_framings"]:
            raise ValueError(f"Scene {scene_id}: shot {shot_id} needs a supported purpose and framing")
        anchor = _text(row.get("anchor"), "a shot anchor", 120)
        if len(phrase_hits(narration, anchor)) != 1:
            raise ValueError(f"Scene {scene_id}: shot {shot_id} anchor must be an exact unique narration phrase")
        requires_end = row.get("requires_end_frame", False)
        ending = _text(row.get("ending_state"), "the visible ending state", 250, optional=True)
        if type(requires_end) is not bool or (requires_end and not ending):
            raise ValueError(f"Scene {scene_id}: shot {shot_id} needs a visible ending state for an end frame")
        storyboard = {"ending_state": ending,
                      "opening_state": _text(row.get("opening_state"), "the visible opening state", 250, optional=True),
                      "camera_angle": _text(row.get("camera_angle"), "the camera angle", 60, optional=True),
                      "requires_end_frame": requires_end}
        shots.append({
            **({"visual_id": row["visual_id"]} if pool else {}),
            "shot_id": shot_id, "purpose": row["purpose"], "framing": row["framing"], "anchor": anchor,
            "action": _text(row.get("action"), "the shot action", 200),
            "visual_prompt": _text(row.get("visual_prompt"), "a shot visual prompt", 420),
            "character_ids": _refs(row.get("character_ids"), set(meta["character_ids"]), "shot character_ids", scene_id),
            "prop_ids": _refs(row.get("prop_ids"), set(meta["prop_ids"]), "shot prop_ids", scene_id),
            "camera": _text(row.get("camera"), "the camera direction", 60, optional=True),
            **{key: value for key, value in storyboard.items() if value},
        })
    return shots


def continuity_findings(bible, scenes):
    """Cross-scene checks that do not depend on the writer's own claims."""
    findings = []
    appearing = {char_id for scene in scenes for char_id in scene.get("character_ids", [])}
    for character in bible["characters"]:
        if character["role"] == "protagonist" and character["id"] not in appearing:
            findings.append({"severity": "revision", "kind": "absent_protagonist", "id": character["id"],
                             "issue": f"{character['name']} is the protagonist but appears in no scene."})
    used_locations = {scene.get("location_id") for scene in scenes}
    for location in bible["world"]["locations"]:
        if location["id"] not in used_locations:
            findings.append({"severity": "suggestion", "kind": "unused_location", "id": location["id"],
                             "issue": f"Location {location['name']} is defined but unused."})
    for setup in bible["setups"]:
        if setup["payoff_scene_id"] < setup["setup_scene_id"]:
            findings.append({"severity": "revision", "kind": "payoff_before_setup", "id": setup["id"],
                             "issue": f"Setup {setup['id']} pays off before it is set up."})
    return findings
