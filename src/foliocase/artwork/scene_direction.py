"""Optional production cues shared by script generation, review, and rendering."""

import re

from foliocase.video.caption_timing import speech_sentences

EMOTIONS = frozenset({"calm", "curious", "tense", "reflective", "reveal", "tender"})
EMOTION_PHASES = frozenset({"setup", "rising_pressure", "peak", "relief", "next_question"})
MUSIC_MOODS = frozenset({
    "steady", "subtle_suspense", "tension", "investigative", "momentum", "reflective", "triumph", "quiet",
})
SHOT_FRAMING = {
    "wide": "Wide establishing frame with room on both sides of the subject for a gentle pan.",
    "interaction": "Balanced medium shot. Keep the people and their shared action in the central safe area.",
    "close_up": "Close-up on the active subject with a little breathing room at the edges.",
    "detail": "Compose an object or gesture in the central third, with space for a small crop into that same detail.",
}
DELIVERY_BY_EMOTION = {
    "curious": "curious", "tense": "tense", "reflective": "reflective", "reveal": "curious", "tender": "reflective",
}
SCENE_BEAT_GUIDANCE = """
For each scene add emotion (calm, curious, tense, reflective, reveal, or tender), tension (an integer
from 1 to 5), shot_type (wide, interaction, close_up, or detail), and visual_anchor. visual_anchor
is 3-9 consecutive words copied exactly and uniquely from the narration. It points to the visible
action or detail, in one spoken sentence. For a timed detail or quiet moment, copy words from
the beginning of that sentence. Put that action in visual_prompt. Do not add text or
lettering to the image. For an occasional detail shot, place the detail in the center so a
subtle crop can reveal it. Only use detail when there is something concrete to notice.
Keep the existing delivery and chapter_delivery fields. Use calm, low tension scenes between turns.
Reserve tension 4-5 for earned reveals or consequences. At the first scene of a meaningful new
chapter, optionally set music_mood to steady, subtle_suspense, tension, investigative, momentum,
reflective, or triumph. For a quiet key beat
set music_mood to quiet so the music can drop under the narration. Omit it elsewhere.
For each supplied vertical Short visual, also pick a shot_type. Keep SFX sparse and independent.
""".strip()
SHOT_INTENT_GUIDANCE = """
For a meaningful second visual in a long scene, optionally add one shot_intent object with
anchor, visual_prompt and shot_type. Copy 3-9 unique words from the start of a later spoken
sentence into anchor. Describe only the new framing or visible action already supported by the
narration, in the same setting, period and cast. Use this for a real visual change, such as
cutting from a room to the decisive object on the table. Omit shot_intent if a reframe is enough,
the subject or setting would change, or the scene calls for a hold.
Include at most three shot_intent entries in this pass. Use no more than two sentences for each
visual_prompt in those entries.
When a visual would spoil a later reveal, describe the opening image in the scene's visual_prompt.
Reserve the reveal for the later shot_intent, using only details the viewer can already hear at that beat.
""".strip()
PRESERVE_BEAT_GUIDANCE = """
Keep the visual anchor words intact if the scene still describes the same visual beat. If the beat
cannot be kept, preserve the intended meaning and avoid adding unrelated visible details.
""".strip()


def cue_value(scene, key, choices):
    value = scene.get(key) if isinstance(scene, dict) else None
    return value if isinstance(value, str) and value in choices else ""


def anchor_offset(narration, anchor):
    if not isinstance(narration, str) or not isinstance(anchor, str):
        return None
    words = anchor.split()
    if not 3 <= len(words) <= 9:
        return None
    line = " ".join(narration.split())
    phrase = re.escape(" ".join(words))
    matches = list(re.finditer(rf"(?<![^\s“‘(\"'])(?={phrase}(?=$|[\s।.!?,;:…”’\"')]))", line))
    return matches[0].start() if len(matches) == 1 else None


def scene_anchor(scene):
    anchor = scene.get("visual_anchor")
    if anchor_offset(scene.get("narration"), anchor) is None:
        return ""
    return " ".join(anchor.split())


def sentence_anchor_index(narration, sentences, anchor):
    if anchor_offset(narration, anchor) is None:
        return None
    for index, sentence in enumerate(sentences):
        offset = anchor_offset(sentence, anchor)
        if offset is not None and not any(char.isalnum() for char in sentence[:offset]):
            return index
    return None


def scene_shot_intent(scene, sentences):
    intent = scene.get("shot_intent")
    if not isinstance(intent, dict):
        return None
    framing = cue_value(intent, "shot_type", SHOT_FRAMING)
    prompt = intent.get("visual_prompt")
    anchor = intent.get("anchor")
    index = sentence_anchor_index(scene.get("narration"), sentences, anchor)
    if not index or not framing or not isinstance(prompt, str) or not 12 <= len(prompt.strip()) <= 450:
        return None
    return index, {"anchor": " ".join(anchor.split()), "visual_prompt": prompt.strip(), "shot_type": framing}


def clean_scene_direction(scene):
    """Keep older scripts valid and strip cues that cannot safely drive production."""
    for key, choices in (("emotion", EMOTIONS), ("shot_type", SHOT_FRAMING), ("music_mood", MUSIC_MOODS)):
        value = cue_value(scene, key, choices)
        if value:
            scene[key] = value
        else:
            scene.pop(key, None)
    tension = scene.get("tension")
    if type(tension) is not int or not 1 <= tension <= 5:
        scene.pop("tension", None)
    anchor = scene_anchor(scene)
    if anchor:
        scene["visual_anchor"] = anchor
    else:
        scene.pop("visual_anchor", None)
    if "shot_intent" in scene:
        result = scene_shot_intent(scene, speech_sentences(scene["narration"]))
        if result:
            scene["shot_intent"] = result[1]
        else:
            scene.pop("shot_intent")


def scene_tension(scene):
    value = scene.get("tension")
    return value if type(value) is int and 1 <= value <= 5 else 0


def emotion_delivery(scene):
    emotion = cue_value(scene, "emotion", EMOTIONS)
    if emotion in {"tense", "reveal"} and scene_tension(scene) < 4:
        return ""
    return DELIVERY_BY_EMOTION.get(emotion, "")
