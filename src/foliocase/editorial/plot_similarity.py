"""Paraphrase-aware plot similarity for Hindi and English story summaries.

Three signals, highest wins:

* ``wording`` — the existing ordered word match (catches copied text);
* ``paraphrase`` — content-word stems compared as a bag (order-free) plus character trigrams, so reworded,
  reordered or inflected summaries of the same plot still match;
* ``meaning`` — optional Gemini text embeddings, only when ``FOLIOCASE_PLOT_EMBEDDINGS=gemini`` and
  ``GEMINI_API_KEY`` are set. Any embedding failure falls back to the deterministic signals.

Scores are prompts for an editor, never verdicts.
"""

from collections import Counter
from difflib import SequenceMatcher
from functools import lru_cache
import json
import math
import os
import urllib.error
import urllib.request

from foliocase.video.visual_pacing import spoken_tokens

MIN_CONTENT_WORDS = 4
EMBEDDING_MODEL = "text-embedding-004"
EMBEDDING_TIMEOUT = 15

STOPWORDS = frozenset("""
a an the and or but of to in on at by for with from into onto over under about as is are was were be been being
it its this that these those he she they them his her their him who whom whose which what when where why how
not no so than then there here has have had do does did will would can could should may might must just very
also only own same other some any each every one two after before while until again once more most such
का की के है हैं में और एक को से ने पर था थी थे वह यह वो ये जो कि भी तो ही हो रहा रही रहे गया गई गए
कर करती करता करते अपनी अपना अपने उस उसकी उसका उसके इस इसकी जब तक लिए बाद पहले साथ नहीं कुछ कोई सब
""".split())

# Longest first, so "letters" and "letter" both reduce to "lett".
ENGLISH_SUFFIXES = tuple(sorted(("ations", "ation", "ingly", "ings", "ing", "edly", "ed", "ies", "es", "s", "ly", "ions",
                                 "ion", "ers", "er", "ment", "ness"), key=len, reverse=True))
HINDI_SUFFIXES = ("ियाँ", "ियों", "ाओं", "ाएँ", "ाएं", "ओं", "एँ", "एं", "ों", "ें", "ाँ", "ी", "े", "ा", "ि")


def stem(word):
    """A light suffix stemmer; enough to join inflections such as letters/letter or चिट्ठियाँ/चिट्ठी."""
    word = word.lower()
    suffixes = ENGLISH_SUFFIXES if word.isascii() else HINDI_SUFFIXES
    for suffix in suffixes:
        if word.endswith(suffix) and len(word) - len(suffix) >= (3 if word.isascii() else 2):
            return word[: -len(suffix)]
    return word


def content_stems(text):
    return [stem(word) for word, *_ in spoken_tokens(text or "") if word.lower() not in STOPWORDS]


def _cosine(left, right):
    a, b = Counter(left), Counter(right)
    dot = sum(a[key] * b[key] for key in a.keys() & b.keys())
    norm = math.sqrt(sum(v * v for v in a.values())) * math.sqrt(sum(v * v for v in b.values()))
    return dot / norm if norm else 0.0


def _trigrams(stems):
    joined = " ".join(stems)
    return {joined[i:i + 3] for i in range(max(0, len(joined) - 2))}


def wording_similarity(left, right):
    a = tuple(word for word, *_ in spoken_tokens(left or ""))
    b = tuple(word for word, *_ in spoken_tokens(right or ""))
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if min(len(a), len(b)) < 4:
        return 0.0
    return SequenceMatcher(None, a, b, autojunk=False).ratio()


def paraphrase_similarity(left, right):
    a, b = content_stems(left), content_stems(right)
    if min(len(a), len(b)) < MIN_CONTENT_WORDS:
        return 0.0
    grams_a, grams_b = _trigrams(a), _trigrams(b)
    jaccard = len(grams_a & grams_b) / len(grams_a | grams_b) if grams_a | grams_b else 0.0
    return .65 * _cosine(a, b) + .35 * jaccard


def embeddings_enabled():
    return (os.environ.get("FOLIOCASE_PLOT_EMBEDDINGS", "").strip().lower() == "gemini"
            and bool(os.environ.get("GEMINI_API_KEY", "").strip()))


@lru_cache(maxsize=256)
def _embedding(text):
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    url = f"https://generativelanguage.googleapis.com/v1beta/models/{EMBEDDING_MODEL}:embedContent"
    body = json.dumps({"model": f"models/{EMBEDDING_MODEL}", "content": {"parts": [{"text": text[:2000]}]},
                       "taskType": "SEMANTIC_SIMILARITY"}).encode()
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json", "x-goog-api-key": key})
    with urllib.request.urlopen(request, timeout=EMBEDDING_TIMEOUT) as response:
        values = json.loads(response.read())["embedding"]["values"]
    return tuple(float(value) for value in values)


def meaning_similarity(left, right):
    """Cosine of Gemini embeddings, or None when disabled or unavailable."""
    if not embeddings_enabled() or not (left or "").strip() or not (right or "").strip():
        return None
    try:
        a, b = _embedding(left), _embedding(right)
    except (urllib.error.URLError, OSError, KeyError, ValueError, json.JSONDecodeError) as error:
        print(f"[Warn] Plot embeddings unavailable ({type(error).__name__}). Using wording and paraphrase checks.", flush=True)
        return None
    norm = math.sqrt(sum(x * x for x in a)) * math.sqrt(sum(y * y for y in b))
    return sum(x * y for x, y in zip(a, b)) / norm if norm else None


# Embedding cosines run high even for unrelated stories; map the useful band onto the 0-1 scale.
MEANING_FLOOR, MEANING_CEILING = .75, .95


def plot_similarity(left, right):
    """Return (score, method) with the strongest signal; score is rounded to three decimals."""
    scores = {"wording": wording_similarity(left, right), "paraphrase": paraphrase_similarity(left, right)}
    meaning = meaning_similarity(left, right)
    if meaning is not None:
        scores["meaning"] = max(0.0, min(1.0, (meaning - MEANING_FLOOR) / (MEANING_CEILING - MEANING_FLOOR)))
    method = max(scores, key=scores.get)
    return round(scores[method], 3), method
