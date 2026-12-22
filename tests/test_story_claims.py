"""Real-world claims in fiction are a separate hard gate, and genre questions can carry editor answers."""

from copy import deepcopy

from foliocase.editorial.story_review import claim_checks, valid_decision


def scenes(*narrations):
    return {"scenes": [{"scene_id": n, "narration": text} for n, text in enumerate(narrations, 1)]}


def test_claim_like_sentences_are_listed_once_with_stable_keys():
    script = scenes("मीरा ने चिट्ठी खोली। 1947 में बँटवारे के बाद यह घर खाली हुआ।",
                    "शोध के अनुसार 40.5% लोग सपने भूल जाते हैं। कबीर हँसा।",
                    "According to the police, the bridge closed in 2019. She smiled.")
    claims = claim_checks(script)
    assert [row["scene_id"] for row in claims] == [1, 2, 3]
    assert claims[1]["sentence"] == "शोध के अनुसार 40.5% लोग सपने भूल जाते हैं।"
    assert claim_checks(deepcopy(script)) == claims
    assert claim_checks(scenes("मीरा ने पीली चिट्ठी खोली। कबीर हँसा।")) == []


def test_approval_needs_a_decision_and_a_source_for_each_verified_claim():
    review = {"review_sha256": "abc", "status": "pass", "similarity": [],
              "claims": [{"key": "s1-x", "scene_id": 1, "sentence": "1947 में…"}]}
    base = {"approved": True, "review_sha256": "abc", "similarity_decisions": {}}
    assert not valid_decision(review, base)
    assert not valid_decision(review, {**base, "claim_decisions": {"s1-x": {"decision": "verified"}}})
    assert not valid_decision(review, {**base, "claim_decisions": {"s1-x": {"decision": "remove"}}})
    assert valid_decision(review, {**base, "claim_decisions": {"s1-x": {"decision": "fictional"}}})
    assert valid_decision(review, {**base, "claim_decisions": {"s1-x": {"decision": "verified", "source": "Census 1951"}}})
    legacy = {key: value for key, value in review.items() if key != "claims"}
    assert valid_decision(legacy, base)
