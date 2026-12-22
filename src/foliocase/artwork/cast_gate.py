"""Optional editor approval of character portraits before any recurring scene art is generated.

When ``content.cast_approval`` is on in brand.json, M1 first makes only the character reference portraits for a
fiction draft, records them in ``episode.json`` under ``cast_review`` and stops. The editor approves them in
Buffer → Cast, or asks for a retake of one portrait. A retake changes that character's portrait seed, so the next
M1 run draws a new portrait and asks again. Scene art starts only after the exact portraits are approved.
"""

from hashlib import sha256
import json

CAST_DECISION_FILE = "cast_decision.json"
MAX_RETAKES = 9


def cast_approval_enabled(brand, script):
    """On when the channel asks for portrait approval, or works in Guided creative mode."""
    content = brand.get("content") or {}
    wanted = content.get("cast_approval") is True or content.get("creative_mode") == "guided"
    return wanted and bool(script.get("story_bible"))


def portrait_rows(script):
    """Episode-drawn portraits that need a decision. Series portraits were approved in their own episode."""
    names = {row["id"]: row.get("name", row["id"]) for row in (script.get("story_bible") or {}).get("characters", [])}
    rows = []
    for character in script.get("characters", []):
        reference = character.get("reference") or {}
        if reference.get("image_file") and not reference.get("series"):
            rows.append({"character_id": character["id"], "name": names.get(character["id"], character["id"]),
                         "image_file": reference["image_file"], "appearance": character.get("appearance", "")})
    return rows


def cast_fingerprint(rows):
    return sha256(json.dumps([[row["character_id"], row["image_file"]] for row in rows]).encode()).hexdigest()


def retakes(decision):
    """Per-character retake counts the editor requested, bounded so seeds stay predictable."""
    raw = (decision or {}).get("retakes") or {}
    return {key: value for key, value in raw.items()
            if isinstance(key, str) and type(value) is int and 0 < value <= MAX_RETAKES}


def cast_approved(rows, decision):
    if not rows:
        return True
    return (isinstance(decision, dict) and decision.get("approved") is True
            and decision.get("fingerprint") == cast_fingerprint(rows))


def cast_review(rows, decision=None):
    """Saved in episode.json so the portal can show the portraits and M1 can tell a new retake request apart."""
    return {"fingerprint": cast_fingerprint(rows), "portraits": rows,
            **({"retakes": retakes(decision)} if retakes(decision) else {})}
