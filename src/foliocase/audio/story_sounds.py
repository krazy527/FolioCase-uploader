"""Story sounds: an important sound gets its own moment instead of playing under the narration.

The narrator stops after the anchor word, a short silence lets the listener lean in, the sound plays, another
silence lets it land, and the narration resumes. Music drops to near silence across that gap. A climax holds longer,
fades the music out until the end of the scene, adds a reverb tail and a brief ear-ringing tone.

Holds are stored on each scene as ``story_holds`` so every voice worker sees them. The mixer places the sound in the
measured pause that follows the anchor; if a voice provider could not leave the pause, the sound falls back to an
overlay and the storyboard says why.
"""

from foliocase.video.visual_pacing import spoken_tokens

ROOM_BEFORE_MS, ROOM_AFTER_MS = 450, 700
CLIMAX_BEFORE_MS, CLIMAX_AFTER_MS = 600, 2500
CLIMAX_MUSIC_LEAD = 1.5
STORY_DUCK, CLIMAX_DUCK = .92, .97
MAX_HOLD_MS = 8000
ATTACHED = set("\"'“”‘’«»()[]।॥!?,.;:…—-")
MOMENTS = ("climax",)
# A Short keeps its story sounds but cannot spend Long silences on them: one modest hold, no climax treatment.
SHORT_MAX_HOLD_MS = 2000
SHORT_SOUND_MARGIN_MS = 200


def hold_ms(duration_ms, moment=None):
    """Silence the narrator leaves: lead-in, the sound itself, and time for it to land."""
    before, after = (CLIMAX_BEFORE_MS, CLIMAX_AFTER_MS) if moment == "climax" else (ROOM_BEFORE_MS, ROOM_AFTER_MS)
    return min(MAX_HOLD_MS, before + int(duration_ms) + after)


def short_hold_ms(duration_ms):
    """The hold a Short leaves for a story sound."""
    return min(SHORT_MAX_HOLD_MS, hold_ms(duration_ms))


def short_sound_seconds(duration_ms):
    """How much of the sound fits inside a Short hold after the lead-in."""
    return min(int(duration_ms), short_hold_ms(duration_ms) - ROOM_BEFORE_MS - SHORT_SOUND_MARGIN_MS) / 1000


def lead_in(moment=None):
    return (CLIMAX_BEFORE_MS if moment == "climax" else ROOM_BEFORE_MS) / 1000


def direction_holds(direction):
    """Story-sound holds for one scene direction (authored cues with ``room``)."""
    if not isinstance(direction, dict) or direction.get("silent"):
        return []
    return [{"anchor": cue["anchor"], "occurrence": cue["occurrence"], "hold_ms": hold_ms(cue["duration_ms"], cue.get("moment")),
             **({"moment": cue["moment"]} if cue.get("moment") else {})}
            for cue in direction.get("cues", []) if cue.get("room") and cue.get("gain_percent", 100) > 0]


def sync_story_holds(episode):
    """Write each scene's holds from the production plan; scenes without story sounds carry no key."""
    scenes = (episode.get("script") or {}).get("scenes") or []
    plan = episode.get("production_plan") or {}
    holds = {anchor["scene_id"]: direction_holds(direction)
             for anchor, direction in zip(plan.get("anchors", []), plan.get("directions", []))}
    for scene in scenes:
        rows = holds.get(scene.get("scene_id")) or []
        if rows:
            scene["story_holds"] = rows
        else:
            scene.pop("story_holds", None)


def token_end(text, anchor, occurrence):
    """Character index just after the anchor's occurrence in ``text``, widened over attached punctuation; or None."""
    seen = 0
    for word, _, end in spoken_tokens(text):
        if word == anchor:
            seen += 1
            if seen == occurrence:
                while end < len(text) and text[end] in ATTACHED:
                    end += 1
                return end
    return None


def token_index(text, anchor, occurrence):
    """Position of the anchor's occurrence among the spoken tokens of ``text``, or None."""
    seen = 0
    for index, (word, *_) in enumerate(spoken_tokens(text)):
        if word == anchor:
            seen += 1
            if seen == occurrence:
                return index
    return None


def apply_holds(beats, holds, narration):
    """Split beats after each anchor (or extend the beat's pause) so the narrator leaves room for the sound."""
    if not beats or not holds:
        return beats
    offsets, cursor = [], 0
    for beat in beats:
        offsets.append(cursor)
        cursor += len(beat["text"]) + 1
    joined = " ".join(beat["text"] for beat in beats)
    for hold in holds:
        end = token_end(joined, hold["anchor"], hold["occurrence"])
        if end is None:
            continue
        index = max(i for i, start in enumerate(offsets) if start <= end - 1)
        beat, local = beats[index], end - offsets[index]
        if local >= len(beat["text"].rstrip()):
            beat["pause_after_ms"] = max(beat.get("pause_after_ms", 0), hold["hold_ms"])
        else:
            beat["inline_cues"] = [*beat.get("inline_cues", []),
                                   {"after": beat["text"][:local].rstrip(), "duration_ms": hold["hold_ms"]}]
        beat.setdefault("story_holds", []).append(hold)
    return beats


def room_start(pauses, anchor_seconds, hold, moment=None, *, search=4.0):
    """Start of the sound inside the measured pause after the anchor, or None when no such pause exists."""
    need = .6 * hold / 1000
    for start, end in pauses:
        if anchor_seconds - .05 <= start <= anchor_seconds + search and end - start >= need:
            return start + min(lead_in(moment), max(0, (end - start) - .2) / 2)
    return None


def music_window(start, duration, moment=None, *, scene_end=None):
    """(start, length, depth) of the music dip around a story sound; a climax keeps the music down to scene end."""
    before = lead_in(moment)
    if moment == "climax":
        lead = max(0, start - CLIMAX_MUSIC_LEAD)
        end = max(start + duration + CLIMAX_AFTER_MS / 1000, scene_end or 0)
        return lead, end - lead, CLIMAX_DUCK
    return max(0, start - before), before + duration + ROOM_AFTER_MS / 1000, STORY_DUCK


def apply_trigger_holds(beats, *, short=False):
    """Cinematic ``sfx_triggers`` with priority ``story`` leave the same room after their anchor phrase."""
    for beat in beats:
        for cue in beat.get("sfx_triggers", []):
            if cue.get("priority") != "story":
                continue
            at = beat["text"].find(cue["anchor"])
            if at < 0:
                continue
            end = at + len(cue["anchor"])
            while end < len(beat["text"]) and beat["text"][end] in ATTACHED:
                end += 1
            duration = round(cue["duration_seconds"] * 1000)
            hold = short_hold_ms(duration) if short else hold_ms(duration, cue.get("moment"))
            if end >= len(beat["text"].rstrip()):
                beat["pause_after_ms"] = max(beat.get("pause_after_ms", 0), hold)
            else:
                beat["inline_cues"] = [*beat.get("inline_cues", []), {"after": beat["text"][:end].rstrip(), "duration_ms": hold}]
    return beats


def story_music_windows(rows):
    """Music dips for every story sound the mixer used; a fallback overlay keeps the ordinary dip."""
    return [music_window(row["start_seconds"], row["duration_seconds"], row.get("moment"),
                         scene_end=row.get("scene_end_seconds"))
            for row in rows if row.get("status") == "used" and row.get("room")]


def sentence_holds(sentences, holds):
    """{sentence index: [(character end inside the sentence, hold ms), ...]} for holds counted across sentences."""
    wanted = {(hold["anchor"], hold["occurrence"]): hold["hold_ms"] for hold in holds or ()}
    counts, cuts = {}, {}
    for index, sentence in enumerate(sentences):
        for word, _, end in spoken_tokens(sentence):
            counts[word] = counts.get(word, 0) + 1
            ms = wanted.get((word, counts[word]))
            if not ms:
                continue
            while end < len(sentence) and sentence[end] in ATTACHED:
                end += 1
            cuts.setdefault(index, []).append((end, ms))
    return cuts


def split_sentence(sentence, cuts):
    """[(part, hold ms or 0)]: the sentence cut after each held anchor, the hold riding on its part."""
    parts, left = [], 0
    for end, ms in sorted(cuts):
        if sentence[left:end].strip():
            parts.append((sentence[left:end].strip(), ms))
        left = end
    if sentence[left:].strip():
        parts.append((sentence[left:].strip(), 0))
    return parts


def hold_pieces(text, holds):
    """The text split after every held anchor: [(piece, hold ms after it)], the last piece's hold possibly 0."""
    from foliocase.video.caption_timing import speech_sentences

    sentences = speech_sentences(text)
    cuts = sentence_holds(sentences, holds)
    pieces, current = [], []
    for index, sentence in enumerate(sentences):
        for part, ms in split_sentence(sentence, cuts.get(index, ())):
            current.append(part)
            if ms:
                pieces.append((" ".join(current), ms))
                current = []
    if current:
        pieces.append((" ".join(current), 0))
    return pieces


def _tokens(text):
    return [word for word, *_ in spoken_tokens(text)]


def excerpt_occurrence(anchor, occurrence, narration, excerpt):
    """The anchor's occurrence counted inside ``excerpt``, or None when the excerpt does not carry it.

    An exact excerpt maps by position. An adapted line keeps the sound only when the word is unambiguous: it
    appears once in the scene and once in the excerpt.
    """
    words, part = _tokens(narration), _tokens(excerpt)
    if not part:
        return None
    starts = [i for i in range(len(words) - len(part) + 1) if words[i:i + len(part)] == part]
    if len(starts) == 1:
        positions = [i for i, word in enumerate(words) if word == anchor]
        if not 1 <= occurrence <= len(positions):
            return None
        at, start = positions[occurrence - 1], starts[0]
        return part[:at - start + 1].count(anchor) if start <= at < start + len(part) else None
    return 1 if occurrence == 1 and words.count(anchor) == 1 and part.count(anchor) == 1 else None


def excerpt_holds(holds, narration, excerpt):
    """A scene's story holds remapped to a Short excerpt, shortened to the Short hold and without a climax."""
    mapped = []
    for hold in holds or ():
        occurrence = excerpt_occurrence(hold["anchor"], hold["occurrence"], narration, excerpt)
        if occurrence:
            duration = hold["hold_ms"] - (CLIMAX_BEFORE_MS + CLIMAX_AFTER_MS if hold.get("moment") == "climax"
                                          else ROOM_BEFORE_MS + ROOM_AFTER_MS)
            mapped.append({"anchor": hold["anchor"], "occurrence": occurrence, "hold_ms": short_hold_ms(duration)})
    return mapped
