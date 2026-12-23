"""Compare each scene's picture prompts with its narration before any artwork is paid for.

A story scene whose visual prompt contradicts the narration (the line says outside, the prompt says inside; the line
names a candle stub, the prompt asks for a red thread; a tender line drawn with a pained face; a smartphone in a
period fable) is corrected automatically. The writer's prompt is kept as ``visual_prompt_original`` and the result
is recorded as ``visual_review`` on the script, which also pins it: a retry never asks again.
"""

import os

from foliocase.drafting.draft_models import SCRIPT_PASS_ERRORS, ask_gemini

REVIEW_VERSION = 1
REVIEW_TIMEOUT = 120
MAX_PROMPT = 600
ISSUES = ("location", "action", "prop", "expression", "people_count", "period_object", "identity")
SCHEMA = {
    "type": "object",
    "properties": {"corrections": {"type": "array", "maxItems": 48, "items": {
        "type": "object",
        "properties": {
            "scene_id": {"type": "integer"},
            "visual_id": {"type": "string"},
            "issues": {"type": "array", "minItems": 1, "maxItems": 5, "items": {
                "type": "object",
                "properties": {"kind": {"type": "string", "enum": list(ISSUES)}, "detail": {"type": "string"}},
                "required": ["kind", "detail"],
            }},
            "corrected_prompt": {"type": "string"},
        },
        "required": ["scene_id", "visual_id", "issues", "corrected_prompt"],
    }}},
    "required": ["corrections"],
}


def review_enabled(script):
    if os.environ.get("FOLIOCASE_VISUAL_REVIEW", "").strip().lower() in {"off", "0", "false", "no"}:
        return False
    return (script.get("visual_continuity") == 1 and bool(script.get("story_bible"))
            and bool(os.environ.get("GEMINI_API_KEY", "").strip()))


def prompt_targets(script):
    """Every prompt that becomes a Long scene image: the scene prompt or each frame of its visual pool."""
    targets = {}
    for scene in script["scenes"]:
        pool = scene.get("visual_pool") or []
        if pool:
            for item in pool:
                if isinstance(item, dict) and isinstance(item.get("visual_id"), str) and item.get("visual_prompt"):
                    targets[(scene["scene_id"], item["visual_id"])] = item
        elif scene.get("visual_prompt"):
            targets[(scene["scene_id"], "")] = scene
    return targets


def review_prompt(script, targets):
    cast = {row["id"]: row for row in script.get("characters") or [] if isinstance(row, dict) and "id" in row}
    period = (script.get("visual_bible") or {}).get("era_and_setting", "") if isinstance(script.get("visual_bible"), dict) else ""
    lines = [
        "You are the continuity editor of a narrated Hindi story video. For each scene, compare the narration "
        "with its English picture prompts. Find only clear contradictions a viewer would notice:",
        "location (inside/outside, which room or landscape), action (what the characters are doing), prop (a named "
        "object missing or replaced by another), expression (a face that contradicts the emotion of the line), "
        "people_count (more or fewer people than the scene has), period_object (a phone, screen or modern object "
        "in a story set before them), identity (a character drawn with another character's age or look).",
        "When a prompt contradicts its narration, return a corrected English prompt under 600 characters that keeps "
        "the writer's framing and style and changes only what is wrong. Name each person with their age and look. "
        "Leave prompts that agree with the narration out of the answer. An empty corrections list is a good answer.",
        f"Story period and setting: {period or 'not stated'}.",
        "Cast: " + "; ".join(f"{row['id']} = {row.get('name', row['id'])}: {row.get('appearance', '')[:240]}"
                             for row in cast.values()),
    ]
    scenes = {scene["scene_id"]: scene for scene in script["scenes"]}
    for scene_id in dict.fromkeys(scene_id for scene_id, _ in targets):
        scene = scenes[scene_id]
        lines.append(f"\nScene {scene_id}. Characters: {', '.join(scene.get('character_ids') or []) or 'none named'}.")
        lines.append(f"Narration: {scene['narration'][:3000]}")
        for (target_scene, visual_id), item in targets.items():
            if target_scene == scene_id:
                label = f"visual_id {visual_id}" if visual_id else 'visual_id ""'
                lines.append(f"Prompt ({label}): {item['visual_prompt'][:MAX_PROMPT]}")
    lines.append('Return JSON {"corrections": [{"scene_id", "visual_id" ("" for the scene prompt), '
                 '"issues": [{"kind", "detail"}], "corrected_prompt"}]}.')
    return "\n".join(lines)


def validator(targets):
    def validate(result):
        if not isinstance(result, dict) or not isinstance(result.get("corrections"), list):
            raise ValueError("Return a corrections list")
        seen = set()
        for row in result["corrections"]:
            if not isinstance(row, dict) or (row.get("scene_id"), row.get("visual_id")) not in targets:
                raise ValueError("Each correction must name a scene_id and visual_id from the request")
            key = (row["scene_id"], row["visual_id"])
            if key in seen:
                raise ValueError("Correct each prompt once")
            seen.add(key)
            corrected = row.get("corrected_prompt")
            if not isinstance(corrected, str) or not corrected.strip() or len(corrected) > MAX_PROMPT:
                raise ValueError(f"corrected_prompt needs 1-{MAX_PROMPT} characters")
            if sum(ch.isascii() for ch in corrected) < .9 * len(corrected):
                raise ValueError("Write corrected prompts in English")
            issues = row.get("issues")
            if not isinstance(issues, list) or not issues or any(
                    not isinstance(issue, dict) or issue.get("kind") not in ISSUES for issue in issues):
                raise ValueError("List at least one issue with a supported kind")
    return validate


def review_pending(script):
    """No review yet, or an unavailable one while no Long scene image exists, so prompts can still change."""
    review = script.get("visual_review")
    if not review:
        return True
    return review.get("status") == "unavailable" and not any(
        item.get("image_file") for item in prompt_targets(script).values())


def review_visual_prompts(script, *, ask=ask_gemini):
    """Correct contradictory prompts in place, once per script. Returns the recorded review."""
    if not review_pending(script) or not review_enabled(script):
        return script.get("visual_review")
    targets = prompt_targets(script)
    if not targets:
        return None
    try:
        result = ask(review_prompt(script, targets), validator(targets), schema=SCHEMA, timeout=REVIEW_TIMEOUT,
                     temperature=0, stage="Visual prompt review")
    except (RuntimeError, *SCRIPT_PASS_ERRORS) as error:
        # Recorded so a retry after art exists does not change prompts; before any art a later run asks again.
        script["visual_review"] = {"version": REVIEW_VERSION, "status": "unavailable",
                                   "reason": type(error).__name__}
        print(f"[Warn] Visual prompt review unavailable ({type(error).__name__}). Using the writer's prompts.",
              flush=True)
        return script["visual_review"]
    corrections = []
    for row in result["corrections"]:
        item = targets[(row["scene_id"], row["visual_id"])]
        original = item["visual_prompt"]
        corrected = " ".join(row["corrected_prompt"].split())
        if corrected == original:
            continue
        item.setdefault("visual_prompt_original", original)
        item["visual_prompt"] = corrected
        corrections.append({"scene_id": row["scene_id"], **({"visual_id": row["visual_id"]} if row["visual_id"] else {}),
                            "issues": [{"kind": issue["kind"], "detail": " ".join(str(issue.get("detail", "")).split())[:200]}
                                       for issue in row["issues"]],
                            "original": original, "corrected": corrected})
    script["visual_review"] = {"version": REVIEW_VERSION, "status": "done", "checked": len(targets),
                               "corrections": corrections}
    print(f"Visual prompt review: {len(corrections)} of {len(targets)} prompts corrected.", flush=True)
    return script["visual_review"]
