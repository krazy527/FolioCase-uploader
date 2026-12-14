"""Shared opening and language rules for writing, review, and the intro cut."""

import re

from caption_timing import speech_sentences


DEVANAGARI_LETTER = re.compile(r"[\u0904-\u0939]")
HOOK_TARGET_SECONDS = 15
HYPOTHETICAL_START = re.compile(
    r"""^[\s"'“‘(]*(?:(?:ज़रा|जरा|अगर)\s+)?"""
    r"""(?:मान\s+(?:लीजिए|लीजिये|लो|लें)|(?:सोचिए|सोचिये|कल्पना\s+कीजिए)|"""
    r"""imagine\b|suppose\b|what if\b)""",
    re.IGNORECASE,
)
EXPLICIT_EXAMPLE_CUE = (
    r"(?:(?:एक\s+|इस\s+|यह\s+|ये\s+)?(?:काल्पनिक|कल्पित|गढ़ी हुई)\s+(?:मिसाल|उदाहरण|कहानी|किस्सा|दृश्य)"
    r"|(?:यह\s+|ये\s+|इस\s+)?(?:कहानी|किस्सा|मिसाल)\s+(?:(?:हमने|मैंने)\s+)?(?:गढ़[ीा]\s+(?:है|हुआ है|हुई है)|काल्पनिक\s+है))"
)
EXAMPLE_LABEL = re.compile(rf"^\W*{EXPLICIT_EXAMPLE_CUE}")

SPOKEN_HINDI_GUIDANCE = """
Write for one Hindi-speaking listener. Use everyday Hindi in Devanagari and familiar English
names and terms in Roman letters. Say each person or institution's role in a short spoken phrase.
For example, say “US financial regulator SEC” in a Hindi sentence instead of “अमेरिका की निवेश
बाज़ार की नियामक संस्था”. Explain unfamiliar English terms in a few plain Hindi words when first
needed. Say what changed before explaining why. Read the lines aloud in your head and simplify
stacked clauses, formal translations and unfamiliar names. Keep stage directions out of narration.
Use this same spoken wording in the audio and captions.
""".strip()

COLD_OPEN_GUIDANCE = """
Design one cold open with three beats in this order. Open inside a crisis, choice, or paradox
already in motion. Give one concrete detail that makes the stake matter. End with one direct
question the final scene will answer. Aim for about 18-25 spoken words or 15 seconds. Put all three
beats in the first one or two complete sentences of Scene 1 and end with a question mark. Return
hook_sentence_count as 1 or 2 in Scene 1. Start in Devanagari. Skip textbook openers such as
“मान लीजिए”, “सोचिए” or “Imagine”, greetings, generic teasers and requests to keep watching.
The next one or two short sentences are the post-bumper context bridge. Name the person, company,
book or idea needed to understand the stake. Let the action continue in Scene 1 and let Scene 2
advance it. End the episode with a plain answer to the very same opening question.
""".strip()

OPENING_MODES = {
    "documented": (
        "Enter an incident supported by the supplied excerpts and their scope. Attribute promises, "
        "testimony or allegations to the speaker or document. Use one supported detail, with a number "
        "or date only when the excerpt supports it. Use a supported qualitative stake if a figure "
        "is unavailable. Keep invented examples out of the documented cold open."
    ),
    "idea": (
        "Use an original, clearly labeled illustrative example. Vary the short spoken cue to suit the story; "
        "for example, ‘इस कल्पित कहानी में’ or ‘ये कहानी हमने गढ़ी है—’. Weave it into the first line and "
        "go straight to the decision or consequence; do not use a stock intro across episodes or a separate preamble. "
        "Make the fiction clear before the first invented beat. Keep illustrative events and figures separate from "
        "claims about the author, book, or real events."
    ),
    "fiction": (
        "Open inside one character's choice or predicament within the supplied fictional setting "
        "and scope. Keep the fictional framing clear and honor the pilot's spoken disclosure when supplied."
    ),
}


def opening_issue(scene, mode):
    """Check observable hook structure. Source support and the actual payoff belong to editorial review."""
    narration = scene["narration"]
    sentences = speech_sentences(narration)
    count = scene.get("hook_sentence_count")
    if type(count) is not int or count not in (1, 2) or len(sentences) <= count:
        return "Scene 1 needs one or two marked hook sentences followed by a spoken context bridge."
    hook = " ".join(sentences[:count])
    bridge = sentences[count]
    if any(HYPOTHETICAL_START.match(sentence) for sentence in sentences[:count]):
        return "Scene 1 starts with a textbook hypothetical. Begin inside the decision or crisis."
    if mode == "documented" and any(EXAMPLE_LABEL.match(sentence) for sentence in sentences[:count]):
        return "Use the source-supported incident in a documented cold open."
    if mode == "idea" and not EXAMPLE_LABEL.match(hook):
        return "Clearly mark the original example in the opening line before its first invented beat; vary the wording naturally."
    if not DEVANAGARI_LETTER.search(hook) or not DEVANAGARI_LETTER.search(bridge):
        return "The hook and its following context bridge both need spoken Devanagari Hindi."
    if not hook.rstrip("""”’"')""").endswith("?") or hook.count("?") != 1:
        return "End the hook with one direct question that the episode will answer."
    if not 12 <= len(hook.split()) <= 32:
        return "Keep the hook close to 18-25 spoken words, within 12-32 words."
    return ""
