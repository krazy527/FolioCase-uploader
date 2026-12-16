"""Viewer-facing branding shared by M0, M1 and every M2 voice provider."""

import re


HINDI_TAGLINE = "हर किताब में एक राज है।"
DEFAULT_SHORT_CTA = "पूरी कहानी फ़ोलियोकेस चैनल पर देखिए। " + HINDI_TAGLINE
OUTRO_NARRATION = (
    "अगली किताब में क्या छिपा है? उसे जानने के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए। "
    + HINDI_TAGLINE
)

_STANDALONE_TAGLINE = re.compile(
    r"(?:^|(?<=[.!?।]))\s*(?:(?:FolioCase|फ़ोलियोकेस|फोलियोकेस)\s*[.!?।]+\s*)?"
    r"(?:Every\s+Book\s+is\s+an\s+Investigation|हर किताब में एक राज है)\s*(?:[.!?।]+|$)",
    re.IGNORECASE,
)


def strip_outro_tagline(narration):
    """Leave the closing story beat and let the recorded outro speak the tagline."""
    return _STANDALONE_TAGLINE.sub(" ", narration).strip()


# The writer chooses a shape after the payoff. Keep the channel name in the recorded copy.
ENDING_INVITATIONS = {
    "warm": ("कहानी सुनने का शुक्रिया। ऐसी और कहानियों के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए।", "warm"),
    "question": ("आप उसकी जगह होते तो क्या करते? अपनी राय बताइए और अगली कहानी के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए।", "curious"),
    "next_story": ("किताबों से निकली ऐसी और कहानियाँ सुनने के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए।", "curious"),
    "takeaway": ("अगर इस कहानी से कोई बात आपके काम आई, तो अगली कहानी के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए।", "reflective"),
    "community": ("इस कहानी ने आपको क्या याद दिलाया? हमें बताइए। ऐसी बातचीत के लिए फ़ोलियोकेस को सब्सक्राइब कीजिए।", "warm"),
    "quiet": ("जब अगली कहानी सुनने का मन हो, फ़ोलियोकेस पर फिर मिलिएगा। चाहें तो चैनल को सब्सक्राइब कर लीजिए।", "reflective"),
    "bright": ("मज़ा आया? अगली कहानी के लिए फ़ोलियोकेस को अभी सब्सक्राइब कर लीजिए।", "curious"),
}
ENDING_INVITATION_GUIDANCE = """
Let the payoff and final emotion finish on their own. In the second-half JSON, set ending_invitation
to the shape that suits that final feeling: warm (gratitude), question (a meaningful choice),
next_story (more stories like this), takeaway (what the listener can use), community (share
an experience), quiet (a low-pressure reflective close), or bright (an upbeat ending). The
separate outro speaks the invitation. Leave subscribe copy out of the story transcript.
""".strip()


def ending_invitation(script):
    custom = (script.get("channel_copy") or {}).get("outro")
    if isinstance(custom, str) and custom.strip():
        return custom, ""
    key = script.get("ending_invitation")
    return ENDING_INVITATIONS.get(key, (OUTRO_NARRATION, "")) if isinstance(key, str) else (OUTRO_NARRATION, "")
