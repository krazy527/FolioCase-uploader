"""Prompts and validators for the brief writer when an episode carries a genre story profile.

Nothing here runs for entries without a story profile, so their prompts, checkpoints and drafts are unchanged.
"""

import json
import re

from foliocase.channel.series import attach_portraits, cast_prompt, lock_bible
from foliocase.channel.story_profile import uses_mystery_checks, writing_brief
from foliocase.drafting.story_bible import bible_ids, phrase_hits, validate_bible, validate_scene
from foliocase.drafting.story_package import apply_story, turn_span
from foliocase.editorial.story_review import blocking_issues

CONCEPT_FIELDS = {"title": 100, "premise": 400, "protagonist_goal": 300, "conflict": 300, "distinctness": 300,
                  "emotional_direction": 200, "opening_question": 200, "payoff": 300, "risks": 300}
SHORT_ROLES = ("hook", "context", "conflict", "turn", "payoff")
STORY_OUTLINE = """
Also return story_bible with premise; world {summary, period, locations [{id, name, visual_anchor in English with
stable geography, light and key objects, rules}] (1-6)}; characters [{id, name, role (protagonist, antagonist, ally,
suspect, witness, mentor or supporting), age_band (child, teen, young_adult, adult, middle_aged or older_adult),
appearance_lock in English (stable, non-sensitive face, hair and build), wardrobe_rules, personality, goal,
fear_or_flaw, knowledge_boundaries, arc, and voice {voice_role female, male or male_firm; optional perceived_age and
style} only for characters who speak}] (1-8, at most 5 speaking, exactly one protagonist); relationships [{from, to,
kind}]; props [{id, name, description}]; timeline [{id, label}]; setups [{id, description, setup_scene_id,
payoff_scene_id}]; continuity_rules. IDs are lowercase snake_case, unique across the Bible and never narrator.
For each outline scene also give location_id, time_id, character_ids, pov_character_id, viewer_knows, change,
intention, obstacle, turn (new clue, action, decision or consequence), next_question, setup_ids, payoff_ids and
duration_seconds [min, max]. Keep one story spine with cause and effect between scenes.
""".strip()
MYSTERY_OUTLINE = """
Add story_bible.mystery with central_question, stakes, optional deadline, known_facts, unknown_facts, clues [{id,
kind clue or red_herring, description, planted_scene_id, payoff_scene_id, resolution_scene_id for a red herring}],
reveal {scene_id, explanation, clue_ids: at least two real clues planted in earlier scenes}, payoff, spoiler_terms
(short words that would give away the reveal) and deliberate_hook (true only if the reveal is meant as the hook).
""".strip()
STORY_SCRIPT = """
Write each scene's narration as one paragraph without line breaks. For each scene also return location_id, time_id,
character_ids (characters present), prop_ids, character_states [{character_id, wardrobe, condition, emotion}] only
when they differ from the Bible, dialogue_turns (up to 3 [{character_id of a speaking character present, text copied
exactly once from the narration, intent, optional performance_tag}]), shot_plan (up to 6 [{shot_id, purpose
new_information, action, reaction or intentional_hold; framing wide, interaction, close_up or detail; anchor, an exact
unique narration phrase inside one speaker's words; action; English visual_prompt; character_ids; prop_ids; camera;
camera_angle; opening_state; ending_state; requires_end_frame only for a reveal or pose whose exact ending matters}]),
setup_ids, payoff_ids, mood and continue_frame. Give every character in frame an emotion in character_states: it sets
their facial expression in the picture. The mood sets the narrator's acting (suspenseful, eerie, tense, melancholic,
warm, hopeful, reflective or relieved), so choose it per scene. Each visual_prompt must agree with the narration: the
same place (inside or outside), action, named props, people and their ages, and only objects of the story's period.
Give a character the line when it carries their decision, reaction or
relationship change; the narrator does not repeat it. Dialogue fits each character's age, knowledge and situation.
The alternate_opening keeps scene 1's dialogue lines, shot anchors and clue evidence verbatim.
""".strip()
TAKELAB_SHOT_GUIDANCE = """
For illustrated video, stage most beats as a medium or close view of one foreground subject.
Use a wide view when the audience needs to learn the layout or understand a group action.
Anonymous background extras never need character IDs. List only the named faces the viewer can recognize
in this shot in shot_plan.character_ids. Keep speaking or present characters in the scene's cast.
Use detail framing and character_ids: [] when only hands, an object, or a display are in frame.
State what the opening shows and describe one clear visible change in order. Use one camera move at most.
Keep the picture legible for the duration of the beat. Avoid two consecutive views of the same prop or action
unless the second shows a new clue or consequence. Use a display with no readable labels unless the story needs them.
Reserve an exact end frame for a payoff that depends on the final pose, object state or reveal.
""".strip()

MYSTERY_SCRIPT = ("Return top-level clue_evidence [{clue_id, text}] for every clue and red herring, where text is an "
                  "exact phrase from its planted scene's narration that lets the viewer hear it before the reveal.")
SHORT_PLAN = """
Add a top-level short_plan for a standalone vertical Short a viewer can enjoy without the Long: title (under 100
characters, no twist), connection (optional natural link to the full story) and beats [{role, scene_id, narration,
English vertical visual_prompt, character_ids}] in the order hook, context, conflict, optional turn, payoff. Each beat
is 4-40 spoken words, 30-110 in total, and may adapt the scene's lines while keeping its facts, names and character
intent. The hook needs no earlier scene to make sense, the context names who and where, and the payoff ends the Short.
To let a character speak in the Short, copy one of that scene's dialogue lines exactly, inside its quotation marks;
the character's voice reads it and the narrator reads the rest.
""".strip()


def normalized(text):
    return " ".join(text.split()) if isinstance(text, str) else ""


def selected_concept(submission):
    concept = submission.get("selected_concept")
    if concept is None:
        return None
    if not isinstance(concept, dict) or set(concept) - set(CONCEPT_FIELDS):
        raise ValueError("Check the selected story concept")
    result = {}
    for key, limit in CONCEPT_FIELDS.items():
        value = concept.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError("Check the selected story concept")
        if value.strip():
            result[key] = normalized(value)
    if "premise" not in result:
        raise ValueError("The selected story concept needs a premise")
    return result


PART_TEXT_LIMITS = {"title": 100, "arc_question": 200, "final_payoff": 300}
PLANNED_PART_LIMITS = {"title": 100, "summary": 500, "plants": 300, "ends_on": 200}


def part_plan(value):
    """The creator-approved plan for one part of an auto-split story, or None. Invalid plans raise."""
    if value is None:
        return None
    plan = value.get("plan") if isinstance(value, dict) else None
    parts = plan.get("parts") if isinstance(plan, dict) else None
    count, number = (value.get("of"), value.get("part")) if isinstance(value, dict) else (None, None)
    if (type(count) is not int or count not in (2, 3) or type(number) is not int or not 1 <= number <= count
            or not isinstance(parts, list) or len(parts) != count):
        raise ValueError("Check the story's part plan: 2 or 3 parts and this part's number")
    clean = {key: normalized(plan.get(key)) for key in PART_TEXT_LIMITS}
    rows = []
    for index, row in enumerate(parts, 1):
        entry = {key: normalized((row or {}).get(key)) for key in PLANNED_PART_LIMITS} if isinstance(row, dict) else {}
        if not all(entry.get(key) for key in ("title", "summary", "ends_on")):
            raise ValueError(f"Part {index} of the plan needs a title, summary and ending")
        rows.append({"part": index, **{key: entry[key][:limit] for key, limit in PLANNED_PART_LIMITS.items()}})
    if not all(clean.values()):
        raise ValueError("The part plan needs a title, the big question and the final payoff")
    return {"part": number, "of": count, **{key: clean[key][:limit] for key, limit in PART_TEXT_LIMITS.items()},
            "parts": rows}


def part_prompt(plan):
    """Writer guidance for one part: the whole arc, this part's beats and how it must end."""
    if not plan:
        return ""
    this = plan["parts"][plan["part"] - 1]
    last = plan["part"] == plan["of"]
    ending = (f"End this part on the final payoff: {plan['final_payoff']}" if last else
              f"End this part on this cliffhanger without answering the big question: {this['ends_on']}")
    return ("\nThis is part " + f"{plan['part']} of {plan['of']} of the planned story “{plan['title']}”. "
            f"The big question across all parts: {plan['arc_question']}. The whole plan, as data: "
            + json.dumps(plan["parts"], ensure_ascii=False)
            + f"\nWrite only part {plan['part']}: {this['summary']} "
            + (f"Plant these for later parts: {this['plants']}. " if this["plants"] else "")
            + "This episode must still work alone: give it its own smaller question and answer it (the Story Bible "
            "mystery is this part's question), and introduce the cast so a new viewer can follow. " + ending)


def base_prompt(profile, concept, series=None):
    text = "\n" + writing_brief(profile) + cast_prompt(series, profile)
    if concept:
        text += ("\nDevelop this creator-selected concept. Keep its premise and direction on every retry: "
                 + json.dumps(concept, ensure_ascii=False, sort_keys=True))
    return text


def outline_prompt(profile):
    return "\n" + STORY_OUTLINE + ("\n" + MYSTERY_OUTLINE if uses_mystery_checks(profile) else "")


def script_prompt(profile, *, short):
    return ("\n" + STORY_SCRIPT + ("\n" + MYSTERY_SCRIPT if uses_mystery_checks(profile) else "")
            + ("\n" + SHORT_PLAN if short else ""))


def check_outline(result, profile):
    bible = validate_bible(result.get("story_bible"), scene_count=len(result["scenes"]),
                           mystery=uses_mystery_checks(profile))
    ids = bible_ids(bible)
    if missing := sorted(set(profile.get("recurring_character_ids", [])) - ids["characters"]):
        raise ValueError("Include the recurring series characters in the Story Bible: " + ", ".join(missing))
    for row in result["scenes"]:
        if row.get("location_id") not in ids["locations"]:
            raise ValueError(f"Outline scene {row['scene_id']}: choose a location_id from the Story Bible")
        people = row.get("character_ids", [])
        if not isinstance(people, list) or any(item not in ids["characters"] for item in people):
            raise ValueError(f"Outline scene {row['scene_id']}: character_ids must come from the Story Bible")
        question = row.get("next_question", "")
        if not isinstance(question, str) or len(question) > 200:
            raise ValueError(f"Outline scene {row['scene_id']}: keep next_question within 200 characters")
    return bible


def clue_evidence(result, bible, narration):
    mystery = bible.get("mystery")
    if not mystery:
        return bible
    rows = result.get("clue_evidence")
    quotes = {}
    for row in rows if isinstance(rows, list) else ():
        if isinstance(row, dict) and isinstance(row.get("clue_id"), str) and isinstance(row.get("text"), str):
            quotes.setdefault(row["clue_id"], normalized(row["text"])[:200])
    clues = []
    for clue in mystery["clues"]:
        quote = quotes.get(clue["id"]) or clue.get("evidence", "")
        if not quote or not phrase_hits(narration.get(clue["planted_scene_id"], ""), quote):
            raise ValueError(f"Quote clue {clue['id']} exactly from scene {clue['planted_scene_id']} in clue_evidence")
        clues.append({**clue, "evidence": quote})
    return {**bible, "mystery": {**mystery, "clues": clues}}


def check_script(result, bible, profile):
    rows = result["scenes"]
    narration = {row["scene_id"]: normalized(row["narration"]) for row in rows}
    metas = [validate_scene(row, bible, scene_id=row["scene_id"], narration=narration[row["scene_id"]]) for row in rows]
    for row, meta in zip(rows, metas):
        if any(turn_span(narration[row["scene_id"]], turn["text"]) is None for turn in meta["dialogue_turns"]):
            raise ValueError(f"Scene {row['scene_id']}: separate each dialogue line from narrator words with a space")
    alternate = normalized(result.get("alternate_opening"))
    if alternate:
        first = [turn["text"] for turn in metas[0]["dialogue_turns"]] + [shot["anchor"] for shot in metas[0]["shot_plan"]]
        if any(len(phrase_hits(alternate, phrase)) != 1 for phrase in first):
            raise ValueError("Keep scene 1 dialogue lines and shot anchors verbatim in alternate_opening")
    bible = clue_evidence(result, bible, narration)
    if alternate:
        clue_evidence(result, bible, {**narration, 1: alternate})
    draft = {"story_bible": bible, "scenes": [{"scene_id": key, "narration": value} for key, value in narration.items()]}
    if issues := blocking_issues(draft, profile):
        raise ValueError("Revise the mystery logic: " + " ".join(issues))
    return bible


def with_series(bible, profile, series):
    """Lock recurring identities for series episodes. Standalone stories pass through unchanged."""
    if not profile.get("series_id"):
        return bible
    if bible.get("series_id") not in (None, profile["series_id"]):
        raise ValueError("The Story Bible names a different series from the episode's story profile")
    if bible.get("episode_number") not in (None, profile.get("episode_number")):
        raise ValueError("The Story Bible names a different episode number from the episode's story profile")
    return lock_bible(bible, series, profile)


def series_script(script, series):
    return attach_portraits(script, series) if series else script


def finish(script, outline, result, profile, *, dialogue_voices=True, series=None, portraits=None):
    """Validate against the final selected narration and attach the Story Bible to the packaged script.

    ``series`` is the cast snapshot saved with the writing checkpoint; ``portraits`` is the live series record.
    """
    bible = with_series(check_outline(outline, profile), profile, series)
    narration = {scene["scene_id"]: scene["narration"] for scene in script["scenes"]}
    bible = clue_evidence(result, bible, narration)
    metas = [validate_scene(row, bible, scene_id=row["scene_id"], narration=narration[row["scene_id"]])
             for row in result["scenes"]]
    questions = [row.get("next_question", "") for row in outline["scenes"]]
    packaged = apply_story(script, bible, metas, next_questions=questions, dialogue_voices=dialogue_voices)
    return series_script(packaged, portraits)


def authored_story(script, submission, profile, *, dialogue_voices=True, series=None):
    """Creator-supplied Bible and scene metadata. The narration stays exactly as submitted."""
    rows = submission["scenes"]
    if any(normalized(row.get("continuity")) for row in rows):
        raise ValueError("Use Story Bible locations instead of free-text recurring settings")
    bible = validate_bible(submission["story_bible"], scene_count=len(rows), mystery=uses_mystery_checks(profile))
    bible = with_series(bible, profile, series)
    metas = [validate_scene(row, bible, scene_id=index, narration=normalized(row["narration"]), authored=True)
             for index, row in enumerate(rows, 1)]
    # Manual effects are timed against the finished speech, independently of who speaks each line.
    return series_script(apply_story(script, bible, metas, dialogue_voices=dialogue_voices), series)


def short_words(text, spoken):
    pattern = r"[ऄ-ह]" if spoken == "hi" else r"[A-Za-z]"
    return len(text.split()) if re.search(pattern, text) else 0


def compose_story_short(script, plan, spoken):
    """Accept an independent fiction Short plan. Adapted lines get their own voice, caption and timing outputs."""
    note = "No valid standalone Short plan. Reusing the opening."
    if not isinstance(plan, dict) or not isinstance(plan.get("beats"), list) or not 4 <= len(plan["beats"]) <= 5:
        script["short_edit_note"] = note
        return
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    cast = {row["id"] for row in script["story_bible"]["characters"]}
    beats, order, previous = [], [], 0
    for row in plan["beats"]:
        if (not isinstance(row, dict) or row.get("role") not in SHORT_ROLES or row.get("scene_id") not in scenes
                or row["scene_id"] < previous):
            script["short_edit_note"] = note
            return
        text = normalized(row.get("narration"))
        visual = normalized(row.get("visual_prompt"))
        people = row.get("character_ids") or []
        if (not 4 <= short_words(text, spoken) <= 40 or not 12 <= len(visual) <= 420
                or not isinstance(people, list) or any(item not in cast for item in people)):
            script["short_edit_note"] = note
            return
        previous = row["scene_id"]
        order.append(SHORT_ROLES.index(row["role"]))
        beats.append({"role": row["role"], "scene_id": row["scene_id"], "narration": text, "visual_prompt": visual,
                      "character_ids": list(dict.fromkeys(people))})
    roles = [beat["role"] for beat in beats]
    total = sum(len(beat["narration"].split()) for beat in beats)
    if (order != sorted(order) or len(set(roles)) != len(roles) or roles[0] != "hook" or roles[-1] != "payoff"
            or not {"context", "conflict"} <= set(roles) or not 30 <= total <= 110):
        script["short_edit_note"] = note
        return
    title = normalized(plan.get("title"))[:100] or script.get("short_title")
    connection = normalized(plan.get("connection"))[:160]
    script["short_plan"] = {"mode": "adapted", "title": title, **({"connection": connection} if connection else {}),
                            "beats": beats}
    script["short_title"] = title
    script["short_story"] = [{"scene_id": beat["scene_id"], "narration": beat["narration"], "adapted": True}
                             for beat in beats]
    script["short_visuals"] = [
        {"visual_prompt": beat["visual_prompt"], "character_ids": beat["character_ids"],
         "visual_basis": "fictional_scene", "setting_id": scenes[beat["scene_id"]]["setting_id"]}
        for beat in beats
    ]
