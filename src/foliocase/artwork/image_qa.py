"""Check each new scene image against its shot before the episode uses it.

Gemini looks at the picture next to the shot prompt, the narration it illustrates, the named characters and the
story period. A frame that reads as a photograph in an illustrated episode, shows a modern object in a period
story, gives a character the wrong expression, shows the wrong number of people, blends two characters, drops a
named prop or puts the scene in the wrong place is regenerated once with a new seed; the better of the two is kept.

The check is advisory and fail-soft: with no ``GEMINI_API_KEY``, past the per-run cap or on any provider error the
image is used as generated. Results are recorded on the script as ``visual_qa`` rows for the Buffer.
"""

import base64
import http.client
import json
import os
import time
import urllib.error
import urllib.request

from foliocase.drafting.draft_models import GEMINI_MODELS
from foliocase.services import cost_receipt as cost

QA_VERSION = 1
MAX_CHECKS = 36  # vision calls per run, retries included
MAX_RETRIES = 8  # regenerated images per run
QA_TIMEOUT = 20
QA_BUDGET_SECONDS = 240  # all checks of one run together; the art step has an 18-minute window
MAX_FAILURES = 2  # consecutive provider failures before the check turns itself off for the run
PROBLEMS = {
    "photo_style": "looks like a photograph or photorealistic render instead of the episode's illustrated style",
    "modern_object": "shows an object that does not belong to the story's period or setting",
    "wrong_expression": "a character's facial expression contradicts the emotion of the line",
    "people_count": "shows a different number of people than the shot names",
    "mixed_identity": "two characters look alike or one has another character's age, face or clothing",
    "missing_prop": "a prop the narration names is missing or replaced by a different object",
    "wrong_location": "the place (inside/outside, room, landscape) contradicts the narration",
    "broken_figure": "broken anatomy, duplicated limbs or faces, or an unreadable composition",
    "text_in_image": "visible lettering, captions or watermarks",
}
QA_ERRORS = (OSError, http.client.HTTPException, ValueError, KeyError, TypeError, IndexError, json.JSONDecodeError)
SCHEMA = {
    "type": "object",
    "properties": {
        "verdict": {"type": "string", "enum": ["pass", "fail"]},
        "problems": {"type": "array", "maxItems": 5, "items": {
            "type": "object",
            "properties": {"kind": {"type": "string", "enum": sorted(PROBLEMS)}, "detail": {"type": "string"}},
            "required": ["kind", "detail"],
        }},
    },
    "required": ["verdict", "problems"],
}


def qa_enabled(script):
    """On for new story episodes with a Gemini key; ``FOLIOCASE_IMAGE_QA=off`` turns it off."""
    if os.environ.get("FOLIOCASE_IMAGE_QA", "").strip().lower() in {"off", "0", "false", "no"}:
        return False
    return script.get("visual_continuity") == 1 and bool(os.environ.get("GEMINI_API_KEY", "").strip())


def qa_prompt(prompt, visual, people, period=""):
    names = [f"{row['name']} ({row.get('age_band', 'age not stated').replace('_', ' ')})" for row in people]
    lines = [
        "You check one illustration for a narrated Hindi story video before it is published.",
        "Compare the image with the shot below. Report only clear problems a viewer would notice.",
        f"Shot prompt: {prompt[:1800]}",
        f"Narration this image illustrates: {str(visual.get('narration') or '')[:1200]}",
    ]
    if names:
        lines.append(f"Named people in frame ({len(names)}): {', '.join(names)}.")
    if period:
        lines.append(f"Story period and setting: {period[:300]}.")
    lines.append("Problem kinds: " + "; ".join(f"{kind}: {text}" for kind, text in PROBLEMS.items()) + ".")
    lines.append('Return JSON {"verdict": "pass" or "fail", "problems": [{"kind": ..., "detail": short English}]}. '
                 "Use fail only when at least one problem is clearly visible.")
    return "\n".join(lines)


def parse_verdict(result):
    if not isinstance(result, dict) or result.get("verdict") not in ("pass", "fail"):
        raise ValueError("verdict must be pass or fail")
    problems = []
    for row in result.get("problems") or []:
        if isinstance(row, dict) and row.get("kind") in PROBLEMS:
            problems.append({"kind": row["kind"], "detail": " ".join(str(row.get("detail") or "").split())[:200]})
    verdict = "fail" if result["verdict"] == "fail" and problems else "pass"
    return {"verdict": verdict, "problems": problems[:5] if verdict == "fail" else []}


def ask_vision(prompt, image, *, models=GEMINI_MODELS, opener=urllib.request.urlopen):
    """One Gemini vision request; tries the second model on a provider failure."""
    key = os.environ.get("GEMINI_API_KEY", "").strip()
    body = json.dumps({
        "contents": [{"parts": [{"text": prompt},
                                {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(image).decode()}}]}],
        "generationConfig": {"responseMimeType": "application/json", "responseJsonSchema": SCHEMA,
                             "maxOutputTokens": 1024, "temperature": 0},
    }).encode("utf-8")
    last = None
    for model in models:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        request = urllib.request.Request(url, data=body, method="POST",
                                         headers={"Content-Type": "application/json", "x-goog-api-key": key})
        row = cost.text_attempt("Gemini", model)
        try:
            with opener(request, timeout=QA_TIMEOUT) as response:
                payload = json.load(response)
            usage = payload.get("usageMetadata") or {}
            cost.tokens(row, usage.get("promptTokenCount"), usage.get("candidatesTokenCount"), prompt=prompt)
            parts = payload["candidates"][0]["content"]["parts"]
            return parse_verdict(json.loads("".join(part.get("text", "") for part in parts if not part.get("thought"))))
        except QA_ERRORS as error:
            if isinstance(error, urllib.error.HTTPError):
                error.close()
            last = error
    raise last or ValueError("no Gemini model available")


class ImageChecker:
    """Per-run image QA with a call cap and one regeneration per failed image."""

    def __init__(self, script, people, *, ask=ask_vision, enabled=None, limit=MAX_CHECKS, retries=MAX_RETRIES):
        self.script = script
        self.people = people
        self.ask = ask
        self.enabled = qa_enabled(script) if enabled is None else enabled
        self.calls = 0
        self.limit = limit
        self.retries = retries
        self.failures = 0
        self.deadline = None
        visual_bible = script.get("visual_bible") if isinstance(script.get("visual_bible"), dict) else {}
        self.period = str(visual_bible.get("era_and_setting") or "")

    def _check(self, image, prompt, visual):
        if self.deadline is None:
            self.deadline = time.monotonic() + QA_BUDGET_SECONDS
        if not self.enabled or self.calls >= self.limit or time.monotonic() >= self.deadline:
            return None
        self.calls += 1
        people = [self.people[char_id] for char_id in dict.fromkeys(visual.get("character_ids") or [])
                  if isinstance(char_id, str) and char_id in self.people]
        try:
            verdict = self.ask(qa_prompt(prompt, visual, people, self.period), image)
        except QA_ERRORS as error:
            self.failures += 1
            if self.failures >= MAX_FAILURES:
                self.enabled = False
            print(f"[Warn] Image check unavailable ({type(error).__name__}). Using the image as generated"
                  f"{'; image checks are off for this run' if not self.enabled else ''}.", flush=True)
            return None
        self.failures = 0
        return verdict

    def _record(self, row):
        rows = [existing for existing in self.script.get("visual_qa") or [] if existing.get("file") != row["file"]]
        self.script["visual_qa"] = [*rows, row]

    def review(self, filename, picture, prompt, visual, regenerate):
        """Return the picture to keep. ``regenerate()`` makes the one retry with a new seed."""
        first = self._check(picture, prompt, visual)
        if first is None:
            return picture
        row = {"file": filename, "version": QA_VERSION, "verdict": first["verdict"], "problems": first["problems"],
               **({"scene_id": visual["scene_id"]} if type(visual.get("scene_id")) is int else {}),
               **({"visual_id": visual["visual_id"]} if isinstance(visual.get("visual_id"), str) else {})}
        if first["verdict"] == "pass" or self.retries <= 0 or self.calls >= self.limit:
            if first["verdict"] == "fail":
                row["action"] = "kept; retry budget reached"
            self._record(row)
            return picture
        self.retries -= 1
        try:
            retry = regenerate()
        except (RuntimeError, *QA_ERRORS) as error:
            self._record({**row, "action": f"kept; retry failed ({type(error).__name__})"})
            return picture
        second = self._check(retry, prompt, visual)
        better = second is not None and (second["verdict"] == "pass" or len(second["problems"]) < len(first["problems"]))
        self._record({**row, "action": "regenerated" if better else "kept original after retry",
                      **({"retry_verdict": second["verdict"], "retry_problems": second["problems"]} if second else {})})
        return retry if better else picture
