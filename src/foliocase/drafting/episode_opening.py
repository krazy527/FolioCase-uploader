"""Shared opening and language rules for writing, review, and the intro cut."""

from collections import Counter
import re
import unicodedata

from foliocase.video.caption_timing import speech_sentences


DEVANAGARI_LETTER = re.compile(r"[\u0904-\u0939]")
HOOK_TARGET_SECONDS = 15
HYPOTHETICAL_START = re.compile(
    r"""^[\s"'“‘(]*(?:(?:ज़रा|जरा|अगर)\s+)?"""
    r"""(?:मान\s+(?:लीजिए|लीजिये|लो|लें)|(?:सोचिए|सोचिये|सोचो|कल्पना\s+(?:कीजिए|करो|करें))|"""
    r"""imagine\b|suppose\b|what if\b)""",
    re.IGNORECASE,
)
EXPLICIT_EXAMPLE_CUE = (
    r"(?:(?:एक\s+|इस\s+|यह\s+|ये\s+)?(?:काल्पनिक|कल्पित|गढ़ी हुई)\s+(?:मिसाल|उदाहरण|कहानी|किस्सा|दृश्य)"
    r"|(?:यह\s+|ये\s+|इस\s+)?(?:कहानी|किस्सा|मिसाल)\s+(?:(?:हमने|मैंने)\s+)?(?:गढ़[ीा]\s+(?:है|हुआ है|हुई है)|काल्पनिक\s+है))"
)
EXAMPLE_LABEL = re.compile(rf"^\W*{EXPLICIT_EXAMPLE_CUE}")
SPOKEN_SCAFFOLDING = re.compile(
    r"(?<![\w\u0900-\u097f])(?:सोचिए|सोचिये|सोचो|समझिए|समझिये|समझो|"
    r"मान\s+(?:लीजिए|लीजिये|लो|लें)|कल्पना\s+(?:कीजिए|कीजिये|करो|करें)|काल्पनिक|कल्पित|"
    r"sochiye|sochie|samajhiye|samjhiye|kalpanik|imagine|suppose|fictional|hypothetical)(?![\w\u0900-\u097f])",
    re.IGNORECASE,
)


def adds_spoken_scaffolding(before, after):
    def cues(text):
        return Counter(" ".join(match.split()) for match in SPOKEN_SCAFFOLDING.findall(
            unicodedata.normalize("NFKC", text).casefold()))

    return bool(cues(after) - cues(before))

SPOKEN_HINDI_GUIDANCE = """
Write for one Hindi-speaking listener. Use everyday Hindi in Devanagari and familiar English
names and terms in Roman letters. Say each person or institution's role in a short spoken phrase.
For example, say “US financial regulator SEC” in a Hindi sentence instead of “अमेरिका की निवेश
बाज़ार की नियामक संस्था”. Explain unfamiliar English terms in a few plain Hindi words when first
needed. Say what changed before explaining why. Read the lines aloud in your head and simplify
stacked clauses, formal translations and unfamiliar names. Keep stage directions out of narration.
Use this same spoken wording in the audio and captions.
Enter the action, decision or consequence directly. Avoid spoken classroom framing such as
सोचिए, समझिए, मान लीजिए, कल्पना कीजिए and काल्पनिक. Mark genuine invented scenes with an on-screen
disclosure and keep supported attribution and required disclaimers in their appropriate places.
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
        "Open directly inside an original example's decision or consequence. Use visual_basis=illustrative "
        "with story_disclosure=original_example for the on-screen introduction. Keep illustrative events and figures separate from "
        "claims about the author, book, or real events."
    ),
    "fiction": (
        "Open inside one character's choice or predicament within the supplied fictional setting "
        "and scope. Mark its fictional framing on screen using story_disclosure and its matching visual basis."
    ),
}


def opening_issue(scene, mode, *, flexible=False):
    """Check observable hook structure. Source support and the actual payoff belong to editorial review."""
    narration = scene["narration"]
    sentences = speech_sentences(narration)
    count = hook_sentence_count(scene, sentences, flexible=flexible)
    if flexible and count is None:
        return "Mark the complete hook sentences and leave a spoken context bridge after them."
    if count is None:
        return "Scene 1 needs one or two marked hook sentences followed by a spoken context bridge."
    hook = " ".join(sentences[:count])
    bridge = sentences[count]
    if any(HYPOTHETICAL_START.match(sentence) for sentence in sentences[:count]):
        return "Scene 1 starts with a textbook hypothetical. Begin inside the decision or crisis."
    if mode == "documented" and any(EXAMPLE_LABEL.match(sentence) for sentence in sentences[:count]):
        return "Use the source-supported incident in a documented cold open."
    if flexible and any(EXAMPLE_LABEL.match(sentence) for sentence in sentences[:count]):
        return "Put fiction disclosure on screen and start the spoken line inside the story."
    if flexible:
        if not DEVANAGARI_LETTER.search(hook) or not DEVANAGARI_LETTER.search(bridge):
            return "The hook and its context bridge need conversational Devanagari Hindi."
        return ""
    if mode == "idea" and story_disclosure(scene) != "original_example" and not EXAMPLE_LABEL.match(hook):
        return "Mark the original example for on-screen disclosure and begin inside the action."
    if not DEVANAGARI_LETTER.search(hook) or not DEVANAGARI_LETTER.search(bridge):
        return "The hook and its following context bridge both need spoken Devanagari Hindi."
    if not hook.rstrip("""”’"')""").endswith("?") or hook.count("?") != 1:
        return "End the hook with one direct question that the episode will answer."
    if not 12 <= len(hook.split()) <= 32:
        return "Keep the hook close to 18-25 spoken words, within 12-32 words."
    return ""


HOOK_STRATEGIES = {
    "immediate_crisis": "Enter an action just before it goes wrong.",
    "impossible_choice": "Put a person between two costly options.",
    "unanswered_consequence": "Show a decision and hold back its result.",
    "contradiction": "Put two facts that should not fit together side by side.",
    "deadline": "Show exactly what can be lost when time runs out.",
    "revealing_object": "Start with a story-specific object that changes what we know.",
    "startling_result": "Reveal the unusual outcome and let the story explain how it happened.",
    "small_clue": "Give a small detail a clear, surprising stake.",
    "human_reaction": "Open on a believable reaction whose cause the audience wants to hear.",
    "promise_under_pressure": "Show what somebody wants to keep and what threatens it.",
    "reversal": "Begin with an apparent certainty, then expose the detail that upends it.",
    "fair_mystery": "Pose a concrete puzzle that the episode can solve from fair clues.",
    "before_and_after": "Put an ordinary moment next to the change it could never predict.",
    "direct_challenge": "Invite the audience to predict this specific decision or outcome.",
    "consequence_first": "Show who paid the price and leave the cause open.",
}
BOOK_BRIDGES = {
    "source_reveal": "Name the book as a source only when the incident is actually supported.",
    "theme_bridge": "Connect the dilemma to a theme the book explores, then name the book.",
    "character_to_idea": "Carry the person's choice into the book's relevant idea.",
    "question_to_source": "Carry the listener's question into the source's central question.",
    "evidence_first": "Orient listeners to a supported event or document before naming the title.",
}
STORY_OPENING_GUIDANCE = """
Choose a hook_strategy and book_bridge that fit this story and record the keys in the outline.
These are approaches, not scripts. Start inside a concrete beat. Raise one explicit or implied
question that the ending resolves. Use the complete sentences needed to earn curiosity, with no
word target. Mark their number as hook_sentence_count, leaving at least one context sentence
after them. Orient the listener briefly after the hook, with the book connection clear.
Build around one main choice and familiar everyday or social stakes. Use a small cast and
recognisable Indian contexts where they clarify the idea. Keep the source’s nuance and evidence.
Never open with कल्पना करो, सोचिए, एक काल्पनिक कहानी, or other spoken hypothetical framing.
For invented scenes, the editor adds an on-screen card from story_disclosure. Keep the spoken
opening inside the action, and make the book bridge a connection to the idea rather than an
attribution of the invented incident. Real claims still require the supplied evidence.
""" + "\nHook approaches: " + " ".join(f"{key}: {value}" for key, value in HOOK_STRATEGIES.items()) + (
    "\nBook transitions: " + " ".join(f"{key}: {value}" for key, value in BOOK_BRIDGES.items())
)
STORY_OPENING_MODES = {
    **OPENING_MODES,
    "idea": (
        "Open directly in one original example, with visual_basis=illustrative and "
        "story_disclosure=original_example in every scene that depicts that scenario. Keep the "
        "idea connection clear when returning to the book. Never attribute invented events to the source."
    ),
    "fiction": (
        "Open inside the fictional setting and scope. Mark original fiction with "
        "story_disclosure=original_fiction and visual_basis=fictional_scene. Preserve the rights scope."
    ),
}
DISCLOSURE_COPY = {
    "original_example": "काल्पनिक उदाहरण",
    "original_fiction": "मौलिक काल्पनिक कहानी",
    "book_fiction": "उपन्यास का काल्पनिक दृश्य",
}


def story_disclosure(scene):
    value, basis = scene.get("story_disclosure"), scene.get("visual_basis")
    if basis == "illustrative" and value == "original_example":
        return value
    if basis == "fictional_scene" and value == "original_fiction":
        return value
    if basis == "book_event" and value == "book_fiction":
        return value
    return None


def hook_sentence_count(scene, sentences, *, flexible=False):
    count = scene.get("hook_sentence_count")
    if type(count) is int and 1 <= count < len(sentences) and (flexible or count <= 2):
        return count
    return None
