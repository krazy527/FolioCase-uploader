import json
from unittest.mock import patch

from foliocase.editorial import plot_similarity as plots
from foliocase.editorial.variation import compare_story

HINDI = "एक औरत को ऐसी चिट्ठियाँ मिलती हैं जो अगले दिन की घटनाएँ बताती हैं, और आख़िरी चिट्ठी उसकी अपनी लिखावट में है।"
REWORDED = "अगले दिन की घटनाएँ बताने वाली चिट्ठियाँ एक औरत तक पहुँचती हैं; आख़िरी चिट्ठी में उसकी अपनी लिखावट है।"
OTHER = "एक लड़का गाँव की दौड़ जीतने के लिए आवारा कुत्ते को सिखाता है।"


def test_reordered_hindi_premise_is_caught_as_a_paraphrase(monkeypatch):
    monkeypatch.delenv("FOLIOCASE_PLOT_EMBEDDINGS", raising=False)
    assert plots.wording_similarity(HINDI, REWORDED) < .55
    score, method = plots.plot_similarity(HINDI, REWORDED)
    assert score >= .55 and method == "paraphrase"
    assert plots.plot_similarity(HINDI, OTHER)[0] < .3


def test_stemmer_joins_inflections_and_skips_stopwords():
    assert plots.stem("चिट्ठियाँ") == plots.stem("चिट्ठी")
    assert plots.stem("letters") == plots.stem("letter")
    assert "और" not in plots.content_stems("राम और श्याम")


def test_short_text_never_scores_as_a_paraphrase():
    assert plots.paraphrase_similarity("औरत चिट्ठी", "चिट्ठी औरत") == 0


def test_story_flags_record_which_signal_matched():
    current = {"story_bible": {"premise": REWORDED, "characters": []}, "scenes": [{"narration": "x"}]}
    prior = {"episode_id": "ep_old", "script": {"story_bible": {"premise": HINDI, "characters": []}, "scenes": [{"narration": "y"}]}}
    flags = compare_story(current, [prior])
    assert [(row["field"], row["method"]) for row in flags] == [("premise", "paraphrase")]


def test_embeddings_are_opt_in_and_fail_soft(monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "key")
    monkeypatch.delenv("FOLIOCASE_PLOT_EMBEDDINGS", raising=False)
    assert plots.meaning_similarity("a b c d", "e f g h") is None
    monkeypatch.setenv("FOLIOCASE_PLOT_EMBEDDINGS", "gemini")
    plots._embedding.cache_clear()

    class Reply:
        def __init__(self, values):
            self.values = values

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def read(self):
            return json.dumps({"embedding": {"values": self.values}}).encode()

    vectors = iter([[1.0, 0.0], [0.96, 0.28]])
    with patch.object(plots.urllib.request, "urlopen", side_effect=lambda *_a, **_k: Reply(next(vectors))):
        score, method = plots.plot_similarity("The first story summary here", "A different story summary text")
    assert method == "meaning" and score == 1.0
    plots._embedding.cache_clear()
    with patch.object(plots.urllib.request, "urlopen", side_effect=OSError("offline")):
        assert plots.meaning_similarity("one two three four", "five six seven eight") is None
    plots._embedding.cache_clear()
