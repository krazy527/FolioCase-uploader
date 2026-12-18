"""Keep the Short's spoken beats and follow-up traceable to the long script."""

import re

from foliocase.channel.brand_copy import DEFAULT_SHORT_CTA, HINDI_TAGLINE
from foliocase.video.caption_timing import speech_sentences
from foliocase.drafting.episode_opening import DEVANAGARI_LETTER, EXAMPLE_LABEL, story_disclosure


BRIDGE_CTA = "इसका जवाब फ़ोलियोकेस पर पूरी कहानी में देखिए।"
BRIDGE_GUIDANCE = """
Optionally return short_bridge with question, answer_scene_id, and answer_excerpt.
Keep the Short's own payoff intact. Pick one specific new follow-up about a choice or consequence
raised by the Short. The long script must directly answer it in a scene or full sentence you left
out of the Short. Write a single natural question in Devanagari Hindi, 6-15 words, ending in ?.
Copy that exact full answer sentence from the long narration and preserve any fiction framing or
qualification. Avoid adding claims, figures, advice, URLs, or mentioning a link or button.
If there is no earned follow-up, omit short_bridge.
""".strip()


def validated_adapted_short(script, beats):
    """A fiction Short plan may adapt lines. It must still match its reviewed plan beat for beat."""
    plan = script["short_plan"].get("beats")
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    if (not isinstance(beats, list) or not isinstance(plan, list) or not 4 <= len(beats) <= 5
            or len(plan) != len(beats)):
        return []
    english = str(script.get("spoken_language", "")).split("-")[0].lower() == "en"
    result, previous = [], 0
    for beat, planned in zip(beats, plan):
        if not isinstance(beat, dict) or not isinstance(planned, dict):
            return []
        scene_id, narration = beat.get("scene_id"), beat.get("narration")
        if (type(scene_id) is not int or scene_id < previous or scene_id not in scenes or not isinstance(narration, str)
                or beat.get("adapted") is not True or narration != planned.get("narration")
                or scene_id != planned.get("scene_id")):
            return []
        clean = " ".join(narration.split())
        if not 4 <= len(clean.split()) <= 40 or not re.search(r"[A-Za-z]" if english else r"[ऄ-ह]", clean):
            return []
        result.append({"scene_id": scene_id, "narration": clean, "adapted": True})
        if dictionary := scenes[scene_id].get("voice_dictionary"):
            result[-1]["voice_dictionary"] = dictionary
        previous = scene_id
    return result if 30 <= sum(len(beat["narration"].split()) for beat in result) <= 110 else []


def validated_short_story(script):
    beats = script.get("short_story")
    if isinstance(script.get("short_plan"), dict) and script["short_plan"].get("mode") == "adapted":
        return validated_adapted_short(script, beats)
    valid_counts = (2, 3) if script.get("story_first") else (3,)
    if not isinstance(beats, list) or len(beats) not in valid_counts:
        return []
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    result = []
    previous_id = 0
    for beat in beats:
        if not isinstance(beat, dict):
            return []
        scene_id, narration = beat.get("scene_id"), beat.get("narration")
        if type(scene_id) is not int or scene_id <= previous_id or scene_id not in scenes or not isinstance(narration, str):
            return []
        sentence_spans = speech_sentences(scenes[scene_id]["narration"])
        selected = speech_sentences(narration)
        clean = " ".join(narration.split())
        if (not 1 <= len(selected) <= 2 or " ".join(selected) != clean or not any(
            selected == sentence_spans[start:start + len(selected)] for start in range(len(sentence_spans))
        )):
            return []
        english = script.get("content_format") and str(script.get("spoken_language", "")).split("-")[0].lower() == "en"
        if not 6 <= len(clean.split()) <= 34 or not re.search(r"[A-Za-z]" if english else r"[ऄ-ह]", clean):
            return []
        result.append({"scene_id": scene_id, "narration": clean})
        if dictionary := scenes[scene_id].get("voice_dictionary"):
            result[-1]["voice_dictionary"] = dictionary
        previous_id = scene_id
    words = sum(len(beat["narration"].split()) for beat in result)
    return result if 36 <= words <= 78 else []


def compose_brief_short(script, proposed):
    """Accept only excerpts from the final selected narration and use matching artwork."""
    story = validated_short_story({**script, "short_story": proposed})
    if not story:
        script["short_edit_note"] = "No valid standalone excerpts matched the final draft. Reusing the opening."
        return
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    script["short_story"] = story
    script["short_visuals"] = [
        {key: scenes[beat["scene_id"]][key] for key in (
            "visual_prompt", "visual_basis", "setting_id", "creator_setting", "character_ids"
        ) if key in scenes[beat["scene_id"]]}
        for beat in [*story, *([story[-1]] if len(story) == 2 else [])]
    ]


def validated_short_bridge(script, story):
    bridge = script.get("short_bridge")
    if not story or not isinstance(bridge, dict):
        return None
    if script.get("opening_mode") == "idea" and not EXAMPLE_LABEL.match(story[0]["narration"]):
        first = next((scene for scene in script["scenes"] if scene["scene_id"] == story[0]["scene_id"]), {})
        if not script.get("story_first") or story_disclosure(first) != "original_example":
            return None
    question = bridge.get("question")
    if not isinstance(question, str):
        return None
    question = " ".join(question.split())
    if (not 6 <= len(question.split()) <= 15 or len(question) > 120
            or not DEVANAGARI_LETTER.search(question) or not question.endswith("?")
            or re.search(r"[\d।.!<>\[\]#]|\?.+|\b(?:link|click|tap)\b|लिंक|क्लिक|टैप", question, re.I)):
        return None
    scene_id, answer = bridge.get("answer_scene_id"), bridge.get("answer_excerpt")
    if type(scene_id) is not int or not isinstance(answer, str):
        return None
    answer = " ".join(answer.split())
    source = next((scene["narration"] for scene in script["scenes"] if scene["scene_id"] == scene_id), "")
    short_sentences = {sentence for beat in story for sentence in speech_sentences(beat["narration"])}
    if (len(answer) < 12 or answer.rstrip('”’"\'').endswith("?") or answer not in speech_sentences(source)
            or answer in short_sentences or question in short_sentences):
        return None
    return {"question": question, "answer_scene_id": scene_id, "answer_excerpt": answer}


def short_call_to_action(bridge, script=None):
    custom = ((script or {}).get("channel_copy") or {}).get("short_cta")
    if isinstance(custom, str) and custom.strip():
        return f"{bridge['question']} {custom}" if bridge else custom
    if bridge:
        return f"{bridge['question']} {BRIDGE_CTA} {HINDI_TAGLINE}"
    style = (script or {}).get("ending_invitation")
    if style in ("quiet", "warm", "takeaway"):
        return "इस फ़ैसले की पूरी कहानी फ़ोलियोकेस पर सुनिए।"
    if style in ("community", "question"):
        return "आप क्या करते? फ़ोलियोकेस पर पूरी कहानी देखकर अपनी राय बताइए।"
    if style in ("bright", "next_story"):
        return "पूरी कहानी और ऐसे ही दूसरे क़िस्से फ़ोलियोकेस पर देखिए।"
    return DEFAULT_SHORT_CTA
