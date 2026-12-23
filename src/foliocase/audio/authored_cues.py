"""Map creator-selected words to measured audio without changing the spoken track."""

from foliocase.audio.story_sounds import excerpt_occurrence, hold_ms, room_start, short_hold_ms, short_sound_seconds
from foliocase.video.visual_pacing import measure_speech, spoken_tokens


def _word_windows(speech):
    if speech.words:
        return [(word, start, end, "provider") for word, start, end in speech.words]
    # Without word alignment protect the entire enclosing measured interval.
    windows = []
    boundaries = {0: 0.0, **speech.starts, len(speech.sentences): speech.duration}
    # A brief comma pause can compete with a sentence break. Narrow protection
    # only if longer pauses resolve every sentence and agree with previous matches.
    if len(speech.starts) < len(speech.sentences):
        strong = measure_speech(" ".join(speech.sentences), speech.duration,
                                [(a, b) for a, b in speech.pauses if b - a >= .35])
        if (strong.sentences == speech.sentences and len(strong.starts) == len(speech.sentences)
                and all(strong.starts[i] == at for i, at in speech.starts.items())):
            boundaries.update(strong.starts)
    for index, sentence in enumerate(speech.sentences):
        start = boundaries[max(i for i in boundaries if i <= index)]
        end = boundaries[min(i for i in boundaries if i > index)]
        for position, (word, *_) in enumerate(spoken_tokens(sentence)):
            match = "measured_sentence" if position == 0 and index in speech.starts else None
            windows.append((word, start, end, match))
    return windows


def story_placement(speech, match, cue, *, short=False):
    """Place a story sound inside the pause the narrator left after its anchor word.

    A Short leaves a shorter hold (``short_hold_ms``) and plays only the part of the sound that fits in it.
    """
    _, at, right, alignment = match
    anchor_end = right if alignment == "provider" else at
    # Without word timing the anchor is only known to lie inside its sentence, so search to the sentence end.
    search = 4.0 if alignment == "provider" else max(4.0, right - at + .5)
    hold = short_hold_ms(cue["duration_ms"]) if short else hold_ms(cue["duration_ms"], cue.get("moment"))
    start = room_start(speech.pauses, anchor_end, hold, None if short else cue.get("moment"), search=search)
    if start is None:
        return None
    length = short_sound_seconds(cue["duration_ms"]) if short else cue["duration_ms"] / 1000
    end = min(speech.duration - .03, start + length)
    return (start, end, alignment or "measured_pause") if end - start >= .149999 else None


def short_story_cues(direction, narration, excerpt):
    """A standalone Short beat keeps the scene's story sounds whose anchor it speaks, renumbered to its words."""
    cues = []
    for index, cue in enumerate(direction["cues"], 1):
        if not cue.get("room"):
            continue
        occurrence = excerpt_occurrence(cue["anchor"], cue["occurrence"], narration, excerpt)
        if occurrence:
            cues.append((index, {**{key: value for key, value in cue.items() if key != "moment"},
                                 "occurrence": occurrence}))
    return cues


def authored_cues(episode, scene_id, speech, playback_time, *, excerpt=None, beat=None):
    """Timed rows for a scene's authored cues. With ``excerpt`` (a standalone Short beat, numbered ``beat``) only
    the story sounds the beat speaks are placed, each in the Short's shorter hold."""
    plan = episode.get("production_plan")
    if not plan:
        return []
    direction = next(d for anchor, d in zip(plan["anchors"], plan["directions"], strict=True)
                     if anchor["scene_id"] == scene_id)
    short = excerpt is not None
    if short:
        narration = next((scene["narration"] for scene in episode["script"]["scenes"] if scene["scene_id"] == scene_id), "")
        cues = short_story_cues(direction, narration, excerpt)
        direction = {**direction, "protect": []}  # the beat's own words decide; protected words may be cut
    else:
        cues = list(enumerate(direction["cues"], 1))
    words = _word_windows(speech)
    protected = [(left, right) for word, left, right, _ in words if word in direction["protect"]]
    rows = []
    for index, cue in cues:
        row = {**cue, "origin": "authored", "scene_id": scene_id,
               "cue_id": f"s{scene_id}-fx{index}" + (f"-short{beat}" if short and beat else ""),
               "priority": "action", "status": "skipped",
               # A custom sound is fetched at its cue length, so the Long's cached file is reused when the Long
               # played it in full.
               **({"sound_ms": cue["duration_ms"]} if short else {})}
        rows.append(row)
        matches = [w for w in words if w[0] == cue["anchor"]]
        if cue.get("gain_percent", 100) == 0:
            row["reason"] = "creator muted this effect"
        elif direction["silent"]:
            row["reason"] = "creator muted scene effects"
        elif len(matches) < cue["occurrence"]:
            row["reason"] = "spoken anchor missing in this cut"
        elif any(not any(w[0] == word for w in words) for word in direction["protect"]):
            row["reason"] = "protected word missing in this cut"
        elif cue.get("room") and (placed := story_placement(speech, matches[cue["occurrence"] - 1], cue, short=short)):
            start, end, alignment = placed
            row.update(status="planned", alignment=alignment, room=True, priority="story", start_seconds=playback_time(start),
                       duration_seconds=round(end - start, 6), scene_end_seconds=playback_time(speech.duration))
        else:
            if row.pop("room", None):
                row.pop("moment", None)
                row["room_status"] = "no pause after the anchor in this voice; played over the narration"
            _, at, _, alignment = matches[cue["occurrence"] - 1]
            start = max(.04, at + cue["offset_ms"] / 1000)
            # Over the narration a Short plays only the part of a story sound that would have fitted its hold.
            length = short_sound_seconds(cue["duration_ms"]) if short else cue["duration_ms"] / 1000
            end = min(speech.duration - .03, start + length)
            if alignment and cue.get("allow_trim"):
                # Never move a cue across a word. Shorten only its trailing edge.
                for left, right in protected:
                    if start < left - .15 < end and left - .15 - start >= .15:
                        row.setdefault("requested_end_seconds", playback_time(end))
                        end = left - .15
                        row["repair"] = "trimmed before protected speech"
            if not alignment:
                row["reason"] = "spoken anchor has no measured timing"
            elif end - start < .149999:
                row["reason"] = "too close to scene boundary"
            elif any(start < right + .15 and end > left - .15 for left, right in protected):
                row["reason"] = "protected word needs clear speech"
            else:
                row.update(status="planned", alignment=alignment, start_seconds=playback_time(start),
                           duration_seconds=round(end - start, 6))
    return rows
