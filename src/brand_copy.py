"""Viewer-facing branding shared by M0, M1 and every M2 voice provider."""

import re


HINDI_TAGLINE = "हर किताब में एक राज़ है।"
DEFAULT_SHORT_CTA = "पूरी कहानी फ़ोलियोकेस चैनल पर देखिए। " + HINDI_TAGLINE
OUTRO_NARRATION = (
    "अगली किताब में क्या छिपा है? उसे जानने के लिए फ़ोलियोकेस को सब्सक्राइब कर लीजिए। "
    + HINDI_TAGLINE
)

_STANDALONE_TAGLINE = re.compile(
    r"(?:^|(?<=[.!?।]))\s*(?:(?:FolioCase|फ़ोलियोकेस|फोलियोकेस)\s*[.!?।]+\s*)?"
    r"(?:Every\s+Book\s+is\s+an\s+Investigation|हर किताब में एक राज़? है)\s*(?:[.!?।]+|$)",
    re.IGNORECASE,
)


def strip_outro_tagline(narration):
    """Leave the closing story beat and let the recorded outro speak the tagline."""
    return _STANDALONE_TAGLINE.sub(" ", narration).strip()
