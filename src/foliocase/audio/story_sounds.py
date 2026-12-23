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


def hold_ms(duration_ms, moment=None):
    """Silence the narrator leaves: lead-in, the sound itself, and time for it to land."""
    before, after = (CLIMAX_BEFORE_MS, CLIMAX_AFTER_MS) if moment == "climax" else (ROOM_BEFORE_MS, ROOM_AFTER_MS)
    return min(MAX_HOLD_MS, before + int(duration_ms) + after)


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


def apply_trigger_holds(beats):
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
            hold = hold_ms(round(cue["duration_seconds"] * 1000), cue.get("moment"))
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
