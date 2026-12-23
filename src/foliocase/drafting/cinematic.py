"""Validate optional theatrical scripts and resolve their editorial beats."""

import math
import re

from foliocase.drafting.episode_opening import EXPLICIT_EXAMPLE_CUE, story_disclosure
from foliocase.audio.scene_sfx import ACCENTS as SOUND_ACCENTS, ACTION_EFFECTS, AMBIENCE
from foliocase.audio.custom_sfx import custom_fields
from foliocase.audio.story_sounds import hold_ms, room_start, short_hold_ms, short_sound_seconds
from foliocase.audio.narration_delivery import COLD_OPEN_TONE
from foliocase.artwork.scene_direction import EMOTION_PHASES, SHOT_FRAMING
from foliocase.artwork.visual_pool import validate_pools
from foliocase.drafting.short_story import validated_short_story
from foliocase.video.visual_pacing import spoken_tokens


VERSION = 1
POOL_GUIDANCE = """
For dialogue exchanges or distinct inserts, use a scene visual_pool instead of per-shot prompts.
The six-shot guideline only applies to ordinary scenes. Share the episode budget by need.
A quiet scene may use one frame. A busy scene can use more than six shots when the action
and timing justify them. Never fill a quota. First use an
establishing frame. Each item has visual_id (s{scene_id}_v_slug,
unique across the episode), role (establishing, speaker, action_insert or reaction), framing
(wide, interaction, close_up or detail), character_ids (only visible characters), visual_prompt
and optional speaker matching the cast ID. Never supply image filenames. For pooled scenes each
shot has shot_id, beat_id, anchor (exact unique phrase within that beat), visual_id and transition=cut.
Reuse the same visual_id when a speaker returns. Allow at least 1.8 seconds per shot.
""".strip()
ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
LABEL = re.compile(rf"{EXPLICIT_EXAMPLE_CUE}|काल्पनिक|कल्पना कीजिए|कल्पना करें|मान लीजिए|सोचिए अगर|\b(?:fictional example|imagine|suppose)\b", re.I)
TAG = re.compile(r"\[[^\[\]\n]+\]")
TONES = {
    "shocked": "reveal", "whisper": "whisper", "whispering": "whisper", "suspense": "tense",
    "breathless": "urgent", "scared": "tense", "angry": "firm", "sarcastic": "chuckle",
    "reflective": "reflective", "tender": "tender", "curious": "curious", "calm": "calm",
}
PAUSES = {"hold": 380, "beat": 210, "pause": 290, "dramatic_pause": 490, "gasp": 290}
MOODS = {"steady", "quiet", "tension", "investigative", "reflective", "momentum"}
ACTORS = {"female", "male", "male_firm"}
VOICE_AGES = {"teen", "young_adult", "adult", "older_adult"}
VOICE_STYLES = {"conversational", "warm", "firm", "calm", "energetic", "formal", "smooth", "suspense"}
VOICE_BRIEF_GUIDANCE = (
    "For each fictional cast entry, optionally add perceived_age (teen, young_adult, adult, older_adult) "
    "and style (conversational, warm, firm, calm, energetic, formal, smooth, suspense). "
    "Use the character's sustained register. Keep scene emotions in performance_tags. Leave uncertain fields out."
)
GROUNDED_DELIVERY_GUIDANCE = (
    "Give the narrator the grounded register of a Hindi documentary or conversational podcast. "
    "Carry tension through the next specific decision, clue, or consequence. "
    "Make earned emotional turns clearly audible, roughly 20-50% more emphatic than the calm baseline, "
    "using precise reactions and a short pause or emphasis on the reveal itself. "
    "Open with a projected, energetic question or consequence; then settle into your grounded voice. "
    "Keep routine links conversational. Avoid stacked exclamations or repeated gasp cues. "
    "Fictional character emotion should fit the listener's understanding of what just changed."
)
FOLEY = ACTION_EFFECTS | AMBIENCE
ACCENTS = SOUND_ACCENTS | {"reverse_cymbal"}
USES = {"story", "teaching", "qualification"}


def text(value):
    return " ".join(value.split()) if isinstance(value, str) else ""


def clean_narration(value):
    return text(TAG.sub(lambda match: " " if cue_name(match[0]) in TONES | PAUSES else match[0], text(value)))


def cue_name(value):
    return value.strip("[]").strip().casefold().replace(" ", "_").replace("-", "_")


def choice(value, options, default=None):
    return value if isinstance(value, str) and value in options else default


def category_style(category):
    words = set(re.findall(r"[a-z]+", str(category or "").casefold()))
    if words & {"health", "medical", "medicine", "finance", "investing", "wealth", "economics", "financial"}:
        return "Explain risks and qualifications plainly. Keep performance restrained on those lines. Never imply guarantees."
    if words & {"fiction", "mystery", "thriller", "romance", "poetry", "novel", "fantasy", "literature"}:
        return "Use the fictional world's actual choices and relationships. Let tension, warmth or grief fit the scene."
    if words & {"biography", "history", "documentary", "memoir", "investigative", "crime"}:
        return "Build tension through sourced chronology and consequences. Keep real accounts in the narrator's voice."
    if words & {"business", "entrepreneurship", "startup", "management", "sales", "marketing"}:
        return "Dramatize a decision and its consequences. Make the stakes legible before the result."
    if words & {"psychology", "philosophy", "productivity", "thinking", "habits", "self", "development"}:
        return "Show the idea through one relatable choice. Give reflection room and avoid turning interpretation into fact."
    if words & {"science", "technology", "engineering", "biological", "nature", "environment"}:
        return "Build curiosity around a testable question. Explain what the evidence establishes and where uncertainty remains."
    if words & {"politics", "policy", "education", "sociology", "society", "culture", "religion", "folklore"}:
        return "Show how a decision affects people. Identify the perspective and cultural context of claims and interpretations."
    if words & {"family", "relationships", "parenting", "grief", "trauma"}:
        return "Favor empathy and agency. Let ordinary reactions carry the scene and deliver necessary context calmly."
    return "Choose the emotional register from the scene. Use stakes and choices where they are grounded in the book or example."


def guidance(category, *, outline=False, story_first=False):
    style = category_style(category)
    direction = (
        "Cinematic presentation. Aim for at least 90% story and at most 10% direct teaching without removing "
        "any required disclaimer, context, or payoff. The सूत्रधार talks naturally to the viewer. Give every "
        "scene a new middle or ending hook with a consequence or payoff. Use quiet beats between earned peaks. "
        + style
    )
    if story_first:
        direction = ("Tell the story through actions, dialogue and consequences. Let quiet scenes breathe "
                     "and preserve necessary context, qualification and payoff. " + style)
    if outline:
        return direction + (" Give each outline scene an emotional turn and its new question or decision. "
                            "Use emotion_phase (setup, rising_pressure, peak, relief, or next_question) within each chapter. "
                            "A short or reflective chapter may skip phases. Give the listener room after a strong peak.")
    directions = """
The original narration string stays the exact clean spoken transcript. Split it verbatim into ordered beats,
each with beat_id (unique lowercase identifier), speaker, text, purpose (story, teaching or qualification), and optional
performance_tags (shocked, whisper, suspense, breathless, scared, angry, sarcastic, curious, reflective,
tender, calm, hold, beat, pause, dramatic_pause, gasp). Never put bracket tags in spoken text.
Use purpose=qualification for spoken warnings, uncertainty, health/finance advice and legal disclaimers.
Give those lines to the narrator with steady delivery and no dramatic effects.
Use optional pause_after_ms, or inline_cues with tag, after (an exact unique phrase ending at a sentence
boundary), and duration_ms. Every scene has micro_hook with beat_id and a later payoff_scene_id or its own
scene ID when the scene pays it off. Name the hook in one brief description when useful.
Carry the outline's emotion_phase forward. If the chapter's action changes, choose the phase that matches
the final scene. For relief, leave enough room for the consequence before opening the next question.

Use narrator by default. For approved fiction or an explicitly labeled original illustration, character lines
may use stable speaker IDs. Define up to five roles in cast (speaker ID to name, role, and voice_role of
female, male, or male_firm). Put that cast mapping in the response, including any roles introduced in this
half. The opening narrator line must frame an invented example before any character speaks. Never assign a
voice to a real person, simulate a real recording, or invent documentary quotes. Disclaimers stay in narration.
Use up to six shots per scene with shot_id, beat_id, anchor (an exact unique phrase), framing (wide,
interaction, close_up or detail), and visual_prompt. Shots show distinct, supported actions while retaining
the scene's existing visual basis and cast. Start a new sentence or turn at major cut and foley anchors
so the event can still be located when word timing is unavailable. Keep consecutive words natural.
Optional mood on a beat (steady, quiet, tension, investigative,
reflective or momentum). For audible actions use sfx_triggers with kind, anchor, duration_seconds,
and offset_ms. Voices should lead. Use phone_ring, keys_drop, coins_clink, sewing_machine, paper_flip,
door_close, footsteps, clock_tick, drawer_slide, rain, wind, boom_impact, riser_tension, reverse_cymbal or
heartbeat_low only where relevant. Time the effect to the actual action or emotional turn.
For two to four sounds the story depends on (a clap, a bell, a laugh, a scream), set priority "story" and anchor
the last word of a sentence: the narrator stops, the sound plays alone and the music falls away. Mark the single
biggest one moment "climax" for a longer silence and a reverb tail. A character's laugh, sigh or sob is a described
sound (kind plus an English prompt); repeat the same kind and prompt with echo true when it returns as a memory.
Close your eyes and listen: a sound the narration names must be heard, or the line should not name it.
""".strip()
    if story_first:
        directions = directions.replace(
            "The opening narrator line must frame an invented example before any character speaks.",
            "Use a narrator handoff to establish who speaks. An original example uses the on-screen "
            "story_disclosure field with illustrative visuals.",
        ).replace("Every scene has micro_hook", "A scene with an earned question or consequence can include micro_hook")
        directions += (
            " Keep playing roles to the smallest cast the story needs. Give them short, natural "
            "Hindi turns that reveal a choice or feeling. Keep voice identity fixed. Vary cadence, "
            "energy and breath from beat to beat. Keep pauses short at ordinary handoffs. "
            "When shifting pace or emphasis within a turn, split at a natural phrase boundary."
        )
    return direction + ("\n" if story_first else "") + directions


def enabled(script):
    return script.get("presentation_profile") == "cinematic" and script.get("performance_schema_version") == VERSION


def phrase_span(haystack, needle):
    if not needle:
        return None
    hits = list(re.finditer(r"(?<!\w)" + re.escape(needle) + r"(?!\w)", haystack))
    return hits[0].span() if len(hits) == 1 else None


def bounded_int(value, default, low, high):
    return min(high, max(low, value)) if type(value) is int else default


def safe_cast(*records):
    cast = {"narrator": {"name": "Narrator", "role": "सूत्रधार"}}
    for record in records:
        if not isinstance(record, dict):
            continue
        for key, value in record.items():
            if (len(cast) >= 6 or not isinstance(key, str) or not ID.fullmatch(key) or key in cast
                    or not isinstance(value, dict)):
                continue
            role = choice(value.get("voice_role"), ACTORS)
            name, story_role = text(value.get("name")), text(value.get("role"))
            if role and 0 < len(name) <= 45 and 0 < len(story_role) <= 65:
                cast[key] = {"name": name, "role": story_role, "voice_role": role}
                for field, allowed in (("perceived_age", VOICE_AGES), ("style", VOICE_STYLES)):
                    if trait := choice(value.get(field), allowed):
                        cast[key][field] = trait
                link = value.get("character_id")
                if isinstance(link, str) and re.fullmatch(r"char_[1-3]", link):
                    cast[key]["character_id"] = link
    return cast


def described_sound(cue, allowed):
    """Custom kinds need a plain English description; built-in kinds may add one to request a specific sound."""
    if cue.get("prompt") is None:
        return {}
    try:
        return custom_fields({"kind": cue.get("kind"), "prompt": cue.get("prompt"), "source": cue.get("source", "auto")},
                             builtin=allowed)
    except ValueError:
        return {}


def scene_beats(script, scene, excerpt=None):
    """Use the reviewed transcript as authority after each editorial edit or Short cut."""
    if not enabled(script):
        return []
    narration = text(scene["narration"])
    raw = scene.get("beats")
    if not isinstance(raw, list) or not 1 <= len(raw) <= 7:
        return []
    if not all(isinstance(item, dict) for item in raw) or " ".join(clean_narration(item.get("text")) for item in raw) != narration:
        return []
    cast = safe_cast(script.get("cast"))
    parsed, seen = [], set()
    mode, basis = script.get("opening_mode"), scene.get("visual_basis")
    fiction = mode == "fiction" and basis in ("fictional_scene", "book_event")
    example = basis == "illustrative" and mode != "fiction"
    established = script.get("story_first") is True and story_disclosure(scene) == "original_example"
    for item in raw:
        identifier, words = item.get("beat_id"), clean_narration(item.get("text"))
        if (not isinstance(identifier, str) or not ID.fullmatch(identifier) or identifier in seen
                or not words or TAG.search(words)):
            return []
        seen.add(identifier)
        purpose = choice(item.get("purpose"), USES, "story")
        speaker = choice(item.get("speaker"), cast, "narrator")
        if purpose == "qualification":
            speaker = "narrator"
        if speaker != "narrator" and not (fiction or example and established):
            speaker = "narrator"
        if speaker == "narrator" and LABEL.search(words):
            established = True
        tags = item.get("performance_tags")
        tags = [cue_name(tag) for tag in tags[:5] if isinstance(tag, str)
                and cue_name(tag) in TONES | PAUSES] if isinstance(tags, list) else []
        row = {"beat_id": identifier, "speaker": speaker, "text": words, "performance_tags": tags,
               "purpose": purpose,
               "mood": choice(item.get("mood"), MOODS),
               "pause_after_ms": bounded_int(item.get("pause_after_ms"), max((PAUSES.get(tag, 0) for tag in tags), default=0),
                                              0, 700),
               "inline_cues": [], "sfx_triggers": [], "skipped_sfx": item.get("skipped_sfx", []) if isinstance(item.get("skipped_sfx"), list) else []}
        inline = item.get("inline_cues")
        if isinstance(inline, list):
            for cue in inline[:2]:
                if not isinstance(cue, dict):
                    continue
                after, tag = text(cue.get("after")), choice(cue_name(text(cue.get("tag"))), PAUSES)
                span = phrase_span(words, after)
                if (span and tag and after.endswith(("।", ".", "!", "?", "…")) and span[1] < len(words)
                        and words[span[1]].isspace()):
                    row["inline_cues"].append({"after": after, "tag": tag, "duration_ms":
                                               bounded_int(cue.get("duration_ms"), PAUSES[tag], 100, 700)})
        effects = item.get("sfx_triggers")
        if isinstance(effects, list):
            for cue in effects[:3]:
                if not isinstance(cue, dict):
                    continue
                allowed = FOLEY | ACCENTS
                kind, anchor = choice(cue.get("kind"), allowed), text(cue.get("anchor"))
                described = described_sound(cue, allowed)
                if described:
                    kind = cue["kind"]
                duration = cue.get("duration_seconds")
                if not kind or not phrase_span(words, anchor):
                    row["skipped_sfx"].append({"kind": cue.get("kind"), "anchor": anchor,
                                               "reason": "unsupported effect or spoken anchor changed"})
                else:
                    priority = choice(cue.get("priority"), {"reveal", "action", "ambience", "story"},
                                      "reveal" if kind in ACCENTS else "ambience" if kind in AMBIENCE else "action")
                    row["sfx_triggers"].append({"kind": kind, "anchor": anchor, **described,
                        "offset_ms": bounded_int(cue.get("offset_ms"), 0, -450, 700),
                        "priority": priority,
                        **({"moment": "climax"} if priority == "story" and cue.get("moment") == "climax" else {}),
                        **({"echo": True} if cue.get("echo") is True else {}),
                        "duration_seconds": min(4, max(.15, duration)) if type(duration) in (int, float)
                        and math.isfinite(duration) else 2.6})
        if purpose == "qualification":
            row["skipped_sfx"].extend({**cue, "reason": "qualification needs clean speech"}
                                      for cue in row["sfx_triggers"])
            row.update(performance_tags=[], mood="quiet", inline_cues=[], sfx_triggers=[], pause_after_ms=0)
        parsed.append(row)
    if excerpt is None or text(excerpt) == narration:
        return parsed
    span = phrase_span(narration, text(excerpt))
    if not span:
        return []
    left, right = span
    result, cursor = [], 0
    for item in parsed:
        end = cursor + len(item["text"])
        if cursor < right and end > left:
            cut = narration[max(left, cursor):min(right, end)].strip()
            result.append({**item, "text": cut,
                           "sfx_triggers": [cue for cue in item["sfx_triggers"] if phrase_span(cut, cue["anchor"])],
                           "inline_cues": [cue for cue in item["inline_cues"] if phrase_span(cut, cue["after"])]})
        cursor = end + 1
    # Preserve the old spoken disclosure contract when no visual disclosure was authored.
    visual_example = script.get("story_first") and story_disclosure(scene) == "original_example"
    if example and not visual_example and (not result or not LABEL.search(result[0]["text"])):
        result = [{**item, "speaker": "narrator"} for item in result]
    return result if " ".join(item["text"] for item in result) == text(excerpt) else []


def short_story(script):
    story = validated_short_story(script)
    if not enabled(script):
        return story
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    for segment in story:
        scene = scenes[segment["scene_id"]]
        if scene.get("visual_basis") != "illustrative":
            continue
        # A standalone excerpt that removes the spoken framing can sound like testimony.
        if LABEL.search(scene["narration"]) and not LABEL.search(segment["narration"]):
            return []
    return story


def shot_intents(scene, beats):
    raw = scene.get("shots")
    if not isinstance(raw, list):
        return []
    indexed = {beat["beat_id"]: beat for beat in beats}
    output, seen = [], set()
    for shot in raw[:6]:
        if not isinstance(shot, dict):
            continue
        identifier, beat_id, anchor = shot.get("shot_id"), shot.get("beat_id"), text(shot.get("anchor"))
        framing = choice(shot.get("framing"), SHOT_FRAMING)
        prompt = text(shot.get("visual_prompt"))
        if (not isinstance(identifier, str) or not ID.fullmatch(identifier) or identifier in seen
                or not isinstance(beat_id, str) or beat_id not in indexed or not framing or not 12 <= len(prompt) <= 420
                or not phrase_span(indexed[beat_id]["text"], anchor)):
            continue
        seen.add(identifier)
        output.append({"shot_id": identifier, "beat_id": beat_id, "anchor": anchor, "shot_type": framing,
                       "visual_prompt": prompt, "asset_key": f'{scene["scene_id"]}_{identifier}'})
    return output


def finalize(script, cast):
    validate_pools(script["scenes"])
    script.update(presentation_profile="cinematic", performance_schema_version=VERSION, cast=safe_cast(cast))
    character_ids = {item["id"] for item in script.get("characters", [])}
    for actor in script["cast"].values():
        if actor.get("character_id") not in character_ids:
            actor.pop("character_id", None)
    ids = {scene["scene_id"] for scene in script["scenes"]}
    for scene in script["scenes"]:
        reconcile_scene(script, scene, ids)


def reconcile_scene(script, scene, ids):
    narration = clean_narration(scene["narration"])
    scene["narration"] = narration
    beats = scene_beats(script, scene)
    if not beats:
        # Preserve unchanged turns when a length, language or editorial edit changes a nearby line.
        raw = scene.get("beats")
        unchanged, cursor = [], 0

        def filler(words, index):
            return {"beat_id": f's{scene["scene_id"]:03d}_edit{index}', "speaker": "narrator", "text": words}

        for item in raw[:7] if isinstance(raw, list) else ():
            if not isinstance(item, dict):
                continue
            span = phrase_span(narration, clean_narration(item.get("text")))
            if not span or span[0] < cursor:
                continue
            left, right = span
            if gap := narration[cursor:left].strip():
                unchanged.append(filler(gap, len(unchanged)))
            unchanged.append(item)
            cursor = right
        if gap := narration[cursor:].strip():
            unchanged.append(filler(gap, len(unchanged)))
        scene["beats"] = unchanged
        beats = scene_beats(script, scene) or [filler(narration, 0)]
    scene["beats"] = beats
    phase = choice(scene.get("emotion_phase"), EMOTION_PHASES)
    if not phase:
        scene.pop("emotion_phase", None)
    elif phase == "relief" and not any(beat.get("mood") for beat in beats):
        beats[0]["mood"] = "reflective"
    if scene.get("visual_pool"):
        current = {beat["beat_id"]: beat["text"] for beat in beats}
        scene["shots"] = [shot for shot in scene.get("shots", [])
                          if phrase_span(current.get(shot["beat_id"], ""), shot["anchor"])]
    else:
        scene["shots"] = [
            {"shot_id": shot["shot_id"], "beat_id": shot["beat_id"], "anchor": shot["anchor"],
             "framing": shot["shot_type"], "visual_prompt": shot["visual_prompt"]}
            for shot in shot_intents(scene, beats)
        ]
    hook = scene.get("micro_hook")
    latter_beats = {beat["beat_id"] for beat in beats[len(beats) // 2:]}
    if (not isinstance(hook, dict) or not choice(hook.get("beat_id"), latter_beats)
            or type(hook.get("payoff_scene_id")) is not int or hook["payoff_scene_id"] not in ids
            or hook["payoff_scene_id"] < scene["scene_id"]):
        scene["micro_hook"] = {"beat_id": beats[-1]["beat_id"], "status": "needs_editorial_review"}


def units(beats):
    """Split only requested inline pauses, keeping the clean transcript unchanged."""
    result = []
    for beat in beats:
        words, splits = beat["text"], {}
        for cue in beat.get("inline_cues", []):
            if span := phrase_span(words, cue["after"]):
                stop = span[1]
                if stop < len(words):
                    splits[stop] = max(cue["duration_ms"], splits.get(stop, 0))
        splits[len(words)] = max(beat.get("pause_after_ms", 0), 140)
        left = 0
        for end, pause in sorted(splits.items()):
            result.append({"beat_id": beat["beat_id"], "speaker": beat["speaker"], "text": words[left:end].strip(),
                           "tone": COLD_OPEN_TONE if beat.get("cold_open") else
                           next((TONES[tag] for tag in beat.get("performance_tags", []) if tag in TONES), "calm"),
                           "pause_ms": pause})
            left = end
    return result


def anchor_time(speech, performance, beat, anchor):
    """Prefer measured word times, then measured turn or sentence starts."""
    span = phrase_span(beat["text"], anchor)
    scene_span = phrase_span(" ".join(speech.sentences), beat["text"])
    if not span:
        return None
    sentence_hit = None
    if scene_span:
        offset = scene_span[0] + span[0]
        full = " ".join(speech.sentences)
        index = sum(end <= offset for _, _, end in spoken_tokens(full))
        if speech.words and index < len(speech.words):
            return speech.words[index][1], "provider"
        running = 0
        for index, sentence in enumerate(speech.sentences):
            if running <= offset and offset < running + len(sentence):
                if offset == running and index in speech.starts:
                    sentence_hit = speech.starts[index], "measured_sentence"
                break
            running += len(sentence) + 1
    matches = [row for row in performance if row["beat_id"] == beat["beat_id"] and phrase_span(row["text"], anchor)]
    if len(matches) == 1:
        row = matches[0]
        start, end = row["start_seconds"], row["end_seconds"]
        local, _ = phrase_span(row["text"], anchor)
        fraction = len(row["text"][:local].split()) / max(1, len(row["text"].split()))
        if not local:
            return start, "measured_turn"
        return sentence_hit or (start + (end - start) * fraction, "estimated_turn")
    return sentence_hit


def pool_cues(scene, speech, beats, performance):
    # A saved single-voice episode can also carry visual-only beats.
    if not beats and text(" ".join(speech.sentences)) == text(" ".join(b["text"] for b in scene.get("beats", []))):
        beats = scene.get("beats", [])
    pool = {item["visual_id"]: item for item in scene["visual_pool"]}
    speakers = {item["speaker"]: item for item in pool.values() if item.get("speaker")}
    cuts = []
    for beat in beats:
        key = beat["beat_id"]
        turns = [turn for turn in performance if turn["beat_id"] == key]
        matched = speakers.get(beat.get("speaker")) if beat.get("speaker") != "narrator" else None
        shots = [shot for shot in scene.get("shots", []) if shot["beat_id"] == key
                 and phrase_span(beat["text"], shot["anchor"])]
        if not shots and matched:
            shots = [{"visual_id": matched["visual_id"], "anchor": beat["text"]}]
        for index, shot in enumerate(shots):
            item = pool[shot["visual_id"]]
            speaker_cut = item.get("role") == "speaker" or item is matched
            anchor = beat["text"] if speaker_cut else shot["anchor"]
            when = ((turns[0]["start_seconds"], "measured_turn") if speaker_cut and turns else
                    anchor_time(speech, performance, beat, anchor))
            if when:
                cuts.append((*when, {"shot_id": shot.get("shot_id", f"{key}_{index}"), "beat_id": key,
                                     "anchor": shot["anchor"], "visual_id": item["visual_id"],
                                     "speaker_visual_id": matched["visual_id"] if matched else None,
                                     "shot_type": item["framing"], "asset_key": item["visual_id"]}))
    return sorted(cuts, key=lambda cut: cut[0])


def shot_cues(scene, speech, beats, performance):
    if scene.get("visual_pool"):
        return pool_cues(scene, speech, beats, performance)
    indexed = {beat["beat_id"]: beat for beat in beats}
    cuts = []
    for intent in shot_intents(scene, beats):
        when = anchor_time(speech, performance, indexed[intent["beat_id"]], intent["anchor"])
        if when:
            cuts.append((*when, intent))
    return sorted(cuts, key=lambda cut: cut[0])


def timed_cues(beats, speech, performance, playback_time, *, scene_id, limits=(), short=False):
    """Place sound inside the edited scene segments so the bumper never inherits a cue.

    In a Short a story sound waits for the Short's shorter hold, plays the part that fits and has no climax tail.
    """
    effects, music = [], []
    mood_points = []
    for beat in beats:
        effects.extend({**cue, "scene_id": scene_id, "beat_id": beat["beat_id"],
                        "origin": "cinematic", "status": "skipped"} for cue in beat.get("skipped_sfx", ()))
        if beat["mood"]:
            anchor = next((row["text"] for row in performance if row["beat_id"] == beat["beat_id"]
                           and beat["text"].startswith(row["text"])), " ".join(beat["text"].split()[:4]))
            hit = anchor_time(speech, performance, beat, anchor)
            if hit and hit[1] != "estimated_turn":
                mood_points.append((*hit, beat))
            elif beat["mood"] != "steady":
                music.append({"scene_id": scene_id, "beat_id": beat["beat_id"], "mood": beat["mood"],
                              "status": "skipped", "reason": "beat starts without a measured boundary"})
        for effect in beat["sfx_triggers"]:
            row = {**effect, "scene_id": scene_id, "beat_id": beat["beat_id"], "origin": "cinematic"}
            hit = anchor_time(speech, performance, beat, effect["anchor"])
            if not hit or hit[1] == "estimated_turn":
                effects.append({**row, "status": "skipped", "reason": "spoken anchor has no measured timing"})
                continue
            at, alignment = hit
            edges = (0, *limits, speech.duration)
            left, right = next(((a, b) for a, b in zip(edges, edges[1:]) if a <= at < b),
                               (speech.duration, speech.duration))
            if effect.get("priority") == "story":
                sound_ms = round(effect["duration_seconds"] * 1000)
                moment = None if short else effect.get("moment")
                hold = short_hold_ms(sound_ms) if short else hold_ms(sound_ms, moment)
                gap = room_start(speech.pauses, at, hold, moment)
                if gap is not None and gap + .15 < right:
                    if short:
                        row.pop("moment", None)
                    plays = short_sound_seconds(sound_ms) if short else effect["duration_seconds"]
                    effects.append({**row, "status": "planned", "room": True, "alignment": alignment,
                                    "duration_seconds": min(right - gap - .03, plays),
                                    "start_seconds": playback_time(gap),
                                    "scene_end_seconds": playback_time(right, ending=True),
                                    **({"sound_ms": sound_ms} if short else {})})
                    continue
                row["room_status"] = "no pause after the anchor in this voice; played over the narration"
                if short:
                    row.pop("moment", None)
                    row["sound_ms"] = round(effect["duration_seconds"] * 1000)
            start = max(left + .04, at + effect["offset_ms"] / 1000)
            plays = (short_sound_seconds(round(effect["duration_seconds"] * 1000))
                     if short and effect.get("priority") == "story" else effect["duration_seconds"])
            length = min(right - start - .03, plays)
            if length < .15:
                effects.append({**row, "status": "skipped", "reason": "too close to scene or bumper boundary"})
            else:
                effects.append({**row, "status": "planned", "duration_seconds": length,
                                "start_seconds": playback_time(start), "alignment": alignment})
    for index, (at, alignment, beat) in enumerate(mood_points):
        if beat["mood"] == "steady":
            continue
        following = mood_points[index + 1][0] if index + 1 < len(mood_points) else speech.duration
        end = min(following, next((edge for edge in limits if edge > at), speech.duration))
        row = {"scene_id": scene_id, "beat_id": beat["beat_id"], "mood": beat["mood"],
               "start_seconds": playback_time(at), "end_seconds": playback_time(end, ending=True),
               "alignment": alignment}
        music.append({**row, "status": "planned"} if end - at >= 1.5 else {
            **row, "status": "skipped", "reason": "the next cue or edit leaves too little room",
        })
    return effects, music
