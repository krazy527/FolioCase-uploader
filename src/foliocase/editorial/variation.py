"""Compare only the selected channel's drafts. Similarity is an advisory signal."""

from difflib import SequenceMatcher
from hashlib import sha256
import json

from foliocase.editorial.plot_similarity import plot_similarity
from foliocase.video.caption_timing import speech_sentences
from foliocase.video.visual_pacing import spoken_tokens


def recent_episodes(history, archived, buffered, current_id, limit=10):
    by_id = {row.get("episode_id"): row for row in archived}
    published = [by_id.get(row.get("episode_id"), row) for row in reversed(history.get("uploaded", []))]
    if not published:
        published = list(reversed(archived))
    seen = {current_id}
    for group in (buffered, published):
        count = 0
        for row in group:
            key = row.get("episode_id")
            if not key or key in seen or row.get("generation_mode") == "trial" or not row.get("script"):
                continue
            seen.add(key)
            yield row
            count += 1
            if count == limit:
                break


def _words(text):
    return tuple(word for word, *_ in spoken_tokens(text or ""))


def _passage(text, last=False):
    sentences = speech_sentences(text or "")
    return sentences[-1 if last else 0][:300] if sentences else ""


def _similarity(left, right):
    a, b = _words(left), _words(right)
    if not a or not b:
        return 0
    if a == b:
        return 1
    if min(len(a), len(b)) < 4:
        return 0
    return round(SequenceMatcher(None, a, b, autojunk=False).ratio(), 3)


def _signals(script):
    scenes = script.get("scenes") or []
    if not scenes:
        return {}
    return {"opening": _passage(scenes[0].get("narration")),
            "ending": _passage(scenes[-1].get("narration"), last=True),
            "first_frame": (scenes[0].get("visual_prompt") or "")[:300],
            "headline": script.get("youtube_title") or ""}


def compare_script(script, recent, *, refrain=""):
    signals = _signals(script)
    matches = []
    for prior in recent:
        old = _signals(prior["script"])
        for field, value in signals.items():
            other = old.get(field, "")
            score = _similarity(value, other)
            if score >= .8:
                intentional = field in ("opening", "ending") and _words(value) == _words(refrain)
                matches.append({"field": field, "previous_episode": prior["episode_id"], "current": value,
                                "previous": other, "similarity": score, "intentional": intentional})
    seen = {}
    for scene in script.get("scenes", []):
        line = scene.get("narration", "")
        key = _words(line)
        if key and key in seen:
            matches.append({"field": "scene", "scene_id": scene["scene_id"], "previous_scene": seen[key],
                            "current": line[:300], "similarity": 1, "intentional": key == _words(refrain)})
        seen[key] = scene["scene_id"]
    return matches


PLOT_THRESHOLD = .55


def _story_signals(script):
    """Premise, conflict, protagonist, reveal, ending and scene order: the plot, not the wording."""
    bible = script.get("story_bible") or {}
    mystery = bible.get("mystery") or {}
    lead = next((row for row in bible.get("characters", []) if row.get("role") == "protagonist"), {})
    outline = script.get("format_outline") or {}
    signals = {
        "premise": bible.get("premise") or outline.get("promise") or "",
        "conflict": mystery.get("central_question") or mystery.get("stakes") or "",
        "protagonist_goal": lead.get("goal") or "",
        "reveal": (mystery.get("reveal") or {}).get("explanation") or "",
        "ending": mystery.get("payoff") or _passage((script.get("scenes") or [{}])[-1].get("narration"), last=True),
        "scene_order": " ".join(row.get("beat", "") for row in outline.get("scenes", [])),
    }
    return {key: value[:600] for key, value in signals.items() if isinstance(value, str) and value.strip()}


def compare_story(script, recent, *, series_id=""):
    """Flag plot-level resemblance for an editor decision. A score is a prompt to look, never a verdict."""
    current = _story_signals(script)
    if not current:
        return []
    names = {row.get("name") for row in (script.get("story_bible") or {}).get("characters", [])}
    flags = []
    for prior in recent:
        old_script = prior.get("script") or {}
        old = _story_signals(old_script)
        same_series = bool(series_id) and (old_script.get("story_bible") or {}).get("series_id") == series_id
        shared_cast = sorted(names & {row.get("name") for row in (old_script.get("story_bible") or {}).get("characters", [])}
                             - {None})
        for field, value in current.items():
            score, method = plot_similarity(value, old.get(field, ""))
            if score >= PLOT_THRESHOLD:
                flags.append({"key": f"{field}:{prior['episode_id']}", "field": field, "method": method,
                              "previous_episode": prior["episode_id"], "current": value[:300],
                              "previous": old[field][:300], "similarity": score,
                              "series_exception_available": same_series, "decision": None})
        if shared_cast and not same_series:
            flags.append({"key": f"cast:{prior['episode_id']}", "field": "cast", "previous_episode": prior["episode_id"],
                          "current": ", ".join(shared_cast), "previous": ", ".join(shared_cast), "similarity": 1,
                          "series_exception_available": False, "decision": None})
    return flags


def choose_opening(progress, result, recent, refrain="", preference="auto"):
    """Pick only writer-supplied versions. Never patch an existing authored script."""
    primary = result["scenes"][0]["narration"]
    alternate = result.get("alternate_opening")
    candidates = [primary] + ([alternate] if alternate and alternate != primary else [])
    fingerprint = sha256(json.dumps([candidates, refrain, preference], ensure_ascii=False).encode()).hexdigest()
    saved = progress.state.get("opening_selection") or {}
    if saved.get("input_sha256") == fingerprint and saved.get("selected") in range(len(candidates)):
        return candidates[saved["selected"]], saved
    scores = []
    for candidate in candidates:
        line = _passage(candidate)
        scores.append(max((_similarity(line, _signals(row["script"]).get("opening")) for row in recent), default=0))
    selected, reason = 0, "Keep the writer's first opening"
    if refrain and _words(refrain) == _words(_passage(primary)):
        reason = "Preserve the creator's refrain"
    elif len(candidates) > 1 and preference == "alternate":
        selected, reason = 1, "Creator requested the alternate"
    elif len(candidates) > 1 and preference == "auto" and scores[0] >= .8 and scores[1] < scores[0]:
        selected, reason = 1, "The alternate shares fewer words with recent openings"
    decision = {"selected": selected, "reason": reason, "similarity": scores,
                "candidates": candidates, "input_sha256": fingerprint}
    progress.state["opening_selection"] = decision
    progress.save()
    return candidates[selected], decision
