"""Do recent episodes *sound* the same? Compare the music and effects heard in each Long, not only the words.

A signature lists the music tracks in play order, the effect kinds used and the sounds of the first 30 seconds.
The preview compares it with the newest uploads and lists repeats for the editor; it never blocks a release.
"""

OPENING_SECONDS = 30
RECENT_EPISODES = 10
EFFECT_OVERLAP = .6


def _music_name(row):
    return row.get("filename") or row.get("source") or "unknown"


def audio_signature(music_rows, effect_rows):
    music = []
    for row in music_rows or ():
        name = _music_name(row)
        if not music or music[-1] != name:
            music.append(name)
    used = [row for row in effect_rows or () if row.get("status") == "used"]
    used.sort(key=lambda row: row.get("start_seconds", 0))
    return {"music": music, "effects": [row.get("kind") for row in used],
            "opening": [row.get("kind") for row in used if row.get("start_seconds", 0) < OPENING_SECONDS]}


def recent_signatures(history, current_id, limit=RECENT_EPISODES):
    rows = [(row.get("episode_id"), row.get("audio_signature")) for row in reversed((history or {}).get("uploaded", []))
            if row.get("audio_signature") and row.get("episode_id") != current_id]
    return rows[:limit]


def audio_repeats(signature, recent):
    """Plain-language repeats: same lead music, same opening sounds, or mostly the same effects."""
    findings = []
    lead = signature["music"][0] if signature.get("music") else None
    same_lead = [episode for episode, other in recent if lead and other.get("music") and other["music"][0] == lead]
    if len(same_lead) >= 2 or (same_lead and same_lead[0] == (recent[0][0] if recent else None)):
        findings.append({"kind": "same_music", "detail": f"Opens on the same music ({lead}) as {', '.join(same_lead[:3])}.",
                         "episodes": same_lead[:3]})
    opening = signature.get("opening") or []
    for episode, other in recent:
        if opening and opening == (other.get("opening") or []):
            findings.append({"kind": "same_opening_sounds", "detail": f"The first 30 seconds use the same sounds "
                             f"({', '.join(opening)}) as {episode}.", "episodes": [episode]})
            break
    mine = set(signature.get("effects") or ())
    for episode, other in recent:
        theirs = set(other.get("effects") or ())
        if len(mine) >= 3 and len(theirs) >= 3:
            overlap = len(mine & theirs) / len(mine | theirs)
            if overlap >= EFFECT_OVERLAP:
                findings.append({"kind": "similar_effects", "detail": f"{round(overlap * 100)}% of the effect types "
                                 f"match {episode}.", "episodes": [episode], "overlap": round(overlap, 3)})
                break
    return findings
