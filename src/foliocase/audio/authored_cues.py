"""Map creator-selected words to measured audio without changing the spoken track."""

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


def authored_cues(episode, scene_id, speech, playback_time):
    plan = episode.get("production_plan")
    if not plan:
        return []
    direction = next(d for anchor, d in zip(plan["anchors"], plan["directions"], strict=True)
                     if anchor["scene_id"] == scene_id)
    words = _word_windows(speech)
    protected = [(left, right) for word, left, right, _ in words if word in direction["protect"]]
    rows = []
    for index, cue in enumerate(direction["cues"], 1):
        row = {**cue, "origin": "authored", "scene_id": scene_id, "cue_id": f"s{scene_id}-fx{index}",
               "priority": "action", "status": "skipped"}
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
        else:
            _, at, _, alignment = matches[cue["occurrence"] - 1]
            start = max(.04, at + cue["offset_ms"] / 1000)
            end = min(speech.duration - .03, start + cue["duration_ms"] / 1000)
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
