"""Editor-approved writing rules and separate post-publication observations."""

import argparse
import hashlib
import json
import math
import re
from collections import defaultdict
from copy import deepcopy
from datetime import datetime

from foliocase.channel.categories import CATEGORY_LABELS, category_key
from foliocase.channel.content_formats import FORMATS
from foliocase.channel.story_profile import GENRES
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.services.drive_utils import channel_drive_root, find_folder, get_drive_service, list_subfolders, read_json, upsert_json
from foliocase.channel.episode_selection import MIN_CATEGORY_LONG_VIDEOS, MIN_CATEGORY_VIEWS, MIN_VIDEO_VIEWS, number
from foliocase.publishing.youtube_analytics import REPORT_TIMEZONE, launch_window_dates, thumbnail_metrics

LESSONS_FILE = "editorial_lessons.json"
OBSERVATIONS_FILE = "editorial_observations.json"
MIN_PROMOTION_PUBLIC_LONGS = 15
DROP_THRESHOLD = .15

# These are editorial judgments from reviewed scripts and rendered fixtures.
SEED_RULES = (
    ("opening-choice", "opening", "Open on a concrete choice or consequence and answer the promise at the payoff.",
     "A specific question gives the listener an unambiguous story to follow.", ("ep_twelve_tiffins_preview",)),
    ("clear-book-bridge", "opening", "Make the bridge name the book or idea and tell the listener why it belongs in this story.",
     "An unfamiliar listener needs that context when the main action starts.", ("ep_twelve_tiffins_preview",)),
    ("source-scope", "outline", "Attribute disputed facts to their sources; give invented examples their own visual disclosure.",
     "An example and a documented claim need different support.", ("ep_book_009_p1", "ep_book_011_p1")),
    ("speaker-ownership", "performance", "Give a character the line when it communicates their choice or reaction.",
     "The narrator can guide the listener without describing every emotion twice.", ("ep_meera_audition_p1", "ep_twelve_tiffins_preview")),
    ("audible-action", "performance", "Anchor each foreground sound to a described action, and leave essential words clear.",
     "Specific sounds help locate an action when the picture is out of view.", ("ep_twelve_tiffins_preview",)),
    ("earned-ending", "ending", "Resolve the opening choice before making the channel invitation.",
     "The payoff needs its own space at the end of the scene.", ("ep_twelve_tiffins_preview",)),
)


def rule_digest(rule):
    if "format" in rule or "language" in rule:
        fields = [rule.get(key) for key in ("id", "stage", "instruction", "rationale", "episode_ids",
                                           "categories", "format", "language")]
        if "genre" in rule:
            # Genre scope is signed only when present, so earlier approvals keep their fingerprints.
            fields.append(rule["genre"])
        return hashlib.sha256(json.dumps(fields, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    approved_content = {key: rule.get(key) for key in
                        ("id", "stage", "instruction", "rationale", "episode_ids", "categories")}
    return hashlib.sha256(json.dumps(approved_content, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def approve_rule(rule, editor):
    if not valid_rule(rule) or not isinstance(editor, str) or not editor.strip():
        raise ValueError("A lesson needs a stage, instruction, rationale, evidence and named editor")
    return {**rule, "approval": {"editor": editor.strip(), "sha256": rule_digest(rule)}}


def seed_lessons():
    return {"version": 1, "rules": [
        approve_rule({"id": key, "stage": stage, "instruction": instruction, "rationale": rationale,
                      "episode_ids": list(episodes), "categories": []}, "FolioCase repository baseline")
        for key, stage, instruction, rationale, episodes in SEED_RULES
    ]}


def valid_rule(rule):
    if not isinstance(rule, dict) or not all(
        isinstance(rule.get(key), str) and rule[key].strip() for key in ("id", "stage", "instruction", "rationale")
    ):
        return False
    episodes, categories = rule.get("episode_ids"), rule.get("categories")
    if "format" in rule or "language" in rule:
        if (not isinstance(rule.get("format"), str)
                or (rule["format"] not in (*FORMATS, "book_narration")
                    and not re.fullmatch(r"preset_[a-f0-9]{32}", rule["format"]))
                or not isinstance(rule.get("language"), str)
                or not re.fullmatch(r"[a-zA-Z]{2,3}(?:-[a-zA-Z0-9]{2,8}){0,3}", rule["language"])):
            return False
    if "genre" in rule and ("format" not in rule or not isinstance(rule["genre"], str) or rule["genre"] not in GENRES):
        return False
    return (rule["stage"] in {"outline", "opening", "performance", "ending"}
            and isinstance(episodes, list) and bool(episodes)
            and all(isinstance(item, str) and item.strip() for item in episodes)
            and isinstance(categories, list)
            and all(isinstance(item, str) and item in CATEGORY_LABELS for item in categories))


def approved_rules(lessons, category, *, preset="book_narration", language="hi", genre=""):
    group = category_key(category)
    selected = {}
    rules = lessons.get("rules") if isinstance(lessons, dict) else None
    for rule in rules if isinstance(rules, list) else ():
        if not valid_rule(rule):
            continue
        if rule.get("format", "book_narration") != preset or rule.get("language", language).lower() != language.lower():
            continue
        if rule.get("genre") and rule["genre"] != genre:
            continue
        approval = rule.get("approval")
        if (not isinstance(approval, dict) or not isinstance(approval.get("editor"), str)
                or not approval["editor"].strip() or approval.get("sha256") != rule_digest(rule)
                or rule["categories"] and group not in rule["categories"]):
            continue
        selected.setdefault(rule["id"], {key: rule[key] for key in ("id", "stage", "instruction")})
    return list(selected.values())


def load_lessons(drive, state_id):
    try:
        return read_json(drive, LESSONS_FILE, state_id)
    except FileNotFoundError:
        return seed_lessons()


def nearby_drop(points, seconds, duration):
    position = seconds / duration
    valid = []
    for point in points:
        offset, watch = number(point.get("elapsedVideoTimeRatio")), number(point.get("audienceWatchRatio"))
        if offset is not None and watch is not None and 0 <= offset <= 1 and watch >= 0:
            valid.append((offset, watch))
    before = max((point for point in valid if position - .035 <= point[0] < position), default=None)
    after = min((point for point in valid if position <= point[0] <= position + .035), default=None)
    if before and after:
        return {"seconds": round(seconds, 2), "before": list(before), "after": list(after),
                "change": round(after[1] - before[1], 4)}
    return None


def timeline_position(timeline, seconds):
    """Scene and beat on screen at an analytics landmark, when the saved storyboard can say."""
    for shot in timeline.get("shots", []) or ():
        start, end = number(shot.get("start_seconds")), number(shot.get("end_seconds"))
        if start is not None and end is not None and start <= seconds < end:
            return {key: shot[key] for key in ("scene_id", "beat_id") if shot.get(key) is not None}
    return {}


def retention_at(points, seconds, duration):
    """Interpolated audience watch ratio at an elapsed time. None when the curve does not cover it."""
    if not points or not duration or seconds > duration:
        return None
    target = seconds / duration
    valid = sorted((number(point.get("elapsedVideoTimeRatio")), number(point.get("audienceWatchRatio")))
                   for point in points)
    valid = [(at, watch) for at, watch in valid if at is not None and watch is not None]
    before = max((point for point in valid if point[0] <= target), default=None)
    after = min((point for point in valid if point[0] >= target), default=None)
    if not before or not after:
        return None
    if after[0] == before[0]:
        return round(before[1], 4)
    share = (target - before[0]) / (after[0] - before[0])
    return round(before[1] + share * (after[1] - before[1]), 4)


def observation(entry, launch, daily, timeline):
    start, end, _ = launch_window_dates(entry["published_at"])
    window = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    watch = launch.get("watch_time") or {}
    retention = launch.get("retention") or {}
    watch = watch if all(watch.get(key) == value for key, value in window.items()) else {}
    retention = retention if all(retention.get(key) == value for key, value in window.items()) else {}
    reach = thumbnail_metrics({day: row for day, row in daily.items()
                               if window["start_date"] <= day <= window["end_date"]}, entry["youtube_video_id"])
    points = retention.get("points", [])
    duration = number(timeline.get("duration_seconds"))
    landmarks = []
    if points and duration and duration > 0:
        events = [("opening", event.get("start_seconds")) for event in timeline.get("brand", [])
                  if event.get("type") in {"opening_sting", "intro"}]
        events.extend(("chapter", event.get("start_seconds")) for event in timeline.get("chapters", [])[1:])
        if not any(kind == "opening" and number(seconds) for kind, seconds in events):
            events.insert(0, ("opening", duration * .05))
        for kind, seconds in events:
            if (at := number(seconds)) and 0 < at < duration:
                if change := nearby_drop(points, at, duration):
                    landmarks.append({"kind": kind, **change})
    for row in landmarks:
        row.update(timeline_position(timeline, row["seconds"]))
    views = number(watch.get("views")) or 0
    findings = sorted({row["kind"] + "_drop" for row in landmarks if row["change"] <= -DROP_THRESHOLD})
    pending = [name for name, present in (("watch_time", watch), ("retention", points),
               ("thumbnail_reach", reach["report_days"] == 7 and reach["impressions"] is not None),
               ("timeline", duration and duration > 0)) if not present]
    return {
        "episode_id": entry.get("episode_id"), "video_id": entry["youtube_video_id"],
        "category": category_key(entry.get("category")), **window, "watch_time": watch, "reach": reach,
        "retention_points": len(points), "duration_seconds": duration, "landmarks": landmarks,
        "first_30s_retention": retention_at(points, 30, duration),
        "subscribers": {key: launch.get("subscribers", {}).get(key) for key in ("subscribersGained", "subscribersLost")
                        if all(launch.get("subscribers", {}).get(field) == value for field, value in window.items())},
        "editorial_review": timeline.get("editorial_review"),
        "applied_rule_ids": timeline.get("editorial_rules", []),
        "findings": findings, "pending": pending,
        "qualifies": views >= MIN_VIDEO_VIEWS and bool(landmarks)
                     and (number(watch.get("averageViewDuration")) or 0) > 0
                     and (number(watch.get("averageViewPercentage")) or 0) > 0,
    }


def promotion_review(rows, public_ids, public_shorts=()):
    # The review threshold counts public Longs only. Shorts are compared with Shorts once it is met.
    if len(public_ids) < MIN_PROMOTION_PUBLIC_LONGS:
        return {"status": "waiting_for_public_longs", "public_longs": len(public_ids), "next_review_at": 15}
    comparable = defaultdict(dict)
    # Match launch age, category and two-minute length bands.
    for row in rows.values():
        if row["qualifies"] and (row["video_id"] in public_ids or row["video_id"] in public_shorts):
            # Longs and Shorts never share a cohort, and genre fiction compares only within its genre.
            key = (row.get("cut", "long"), row.get("format", "book_narration"), row.get("genre", ""),
                   row.get("language", "hi"), row["category"], math.floor(row["duration_seconds"] / 120))
            comparable[key][row["video_id"]] = row
    candidates = []
    for (cut, preset, genre, language, category, band), group in sorted(comparable.items()):
        for finding in sorted({name for row in group.values() for name in row["findings"]}):
            matching = [row for row in group.values() if finding in row["findings"]]
            if (len(matching) >= MIN_CATEGORY_LONG_VIDEOS
                    and sum(number(row["watch_time"]["views"]) or 0 for row in matching) >= MIN_CATEGORY_VIEWS):
                candidates.append({"category": category, "duration_band_seconds": [band * 120, (band + 1) * 120],
                                   "finding": finding, "format": preset, "language": language, "cut": cut,
                                   **({"genre": genre} if genre else {}),
                                   "episode_ids": sorted(row["episode_id"] or row["video_id"] for row in matching)})
    return {"status": "editor_review" if candidates else "insufficient_repeated_evidence",
            "public_longs": len(public_ids), "candidates": candidates, "next_review_at": 20 if len(public_ids) < 20 else None}


CUTS = (("long", "youtube_video_id", "published_at", "stats"),
        ("short", "short_video_id", "short_published_at", "short_stats"))


def observation_scope(entry, cut):
    profile = entry.get("content_profile") or {}
    scope = {"format": profile.get("creative_preset_id") or profile.get("preset") or "book_narration",
             "language": profile.get("youtube_language") or "hi"}
    if cut == "short":
        scope["cut"] = "short"
    for key in ("genre", "subgenre"):
        if profile.get(key):
            scope[key] = profile[key]
    return scope


def update_observations(history, previous, timeline_for, *, today=None):
    today = today or datetime.now(REPORT_TIMEZONE).date()
    rows = deepcopy(previous.get("observations", {}))
    analytics = history.get("youtube_analytics") or {}
    public = {"long": set(), "short": set()}
    for entry, (cut, id_field, date_field, stats_field) in ((entry, cut) for entry in history.get("uploaded", [])
                                                           for cut in CUTS):
        video_id = entry.get(id_field)
        if not video_id or (entry.get(stats_field) or {}).get("privacy_status") != "public":
            continue
        public[cut].add(video_id)
        if not entry.get(date_field):
            continue
        try:
            start, _, available = launch_window_dates(entry[date_field])
        except (ValueError, TypeError):
            continue
        if today < available:
            continue
        # Long keys keep their original form so existing observation files stay continuous.
        key = f"{video_id}:{start.isoformat()}" if cut == "long" else f"short:{video_id}:{start.isoformat()}"
        scope = observation_scope(entry, cut)
        prior = rows.get(key)
        if prior:
            prior.update(scope)
        if prior and not prior["pending"]:
            continue
        launch = ((analytics.get("videos") or {}).get(video_id) or {}).get("launch") or {}
        projected = {**entry, "youtube_video_id": video_id, "published_at": entry[date_field]}
        if cut == "short":
            projected["cut"] = "short"
        row = observation(projected, launch, analytics.get("reach_daily") or {}, timeline_for(projected))
        row.update(scope)
        if prior:
            # Daily reach expires from the rolling cache. Preserve the strongest coverage for this exact window.
            if prior["reach"]["report_days"] > row["reach"]["report_days"]:
                row["reach"] = prior["reach"]
                if "thumbnail_reach" not in prior["pending"]:
                    row["pending"] = [item for item in row["pending"] if item != "thumbnail_reach"]
            if len(prior["pending"]) < len(row["pending"]):
                continue
        rows[key] = row
    return {"version": 1, "observations": rows,
            "promotion_review": promotion_review(rows, public["long"], public["short"])}


def save_observations(drive, state_id, archive_id, history):
    try:
        previous = read_json(drive, OBSERVATIONS_FILE, state_id)
    except FileNotFoundError:
        previous = {}
    folders = {folder["name"]: folder["id"] for folder in list_subfolders(drive, archive_id)}

    def timeline_for(entry):
        folder = folders.get(entry.get("episode_id"))
        if not folder:
            return {}
        data = {}
        board = SHORT_STORYBOARD_FILE if entry.get("cut") == "short" else "timed_storyboard.json"
        try:
            data.update(read_json(drive, board, folder))
        except FileNotFoundError:
            pass
        try:
            editorial = read_json(drive, "editorial_review.json", folder)
            data["editorial_review"] = {
                "file": "editorial_review.json", "folder_id": folder,
                "summary": editorial.get("summary"), "findings": [
                    {key: finding.get(key) for key in ("scene_id", "kind", "severity", "issue")}
                    for finding in editorial.get("issues", [])
                ],
            }
        except FileNotFoundError:
            pass
        try:
            data["editorial_rules"] = read_json(drive, "episode.json", folder).get("script", {}).get("editorial_rules", [])
        except FileNotFoundError:
            pass
        return data

    report = update_observations(history, previous, timeline_for)
    if report != previous:
        upsert_json(drive, OBSERVATIONS_FILE, report, state_id)
    print(f"Editorial observations: {len(report['observations'])}. Promotion: {report['promotion_review']['status']}.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--approve", required=True, metavar="RULE_ID")
    parser.add_argument("--editor", required=True)
    args = parser.parse_args()
    drive = get_drive_service()
    root = channel_drive_root(drive, find_folder)
    state_id = find_folder(drive, "state", root) if root else None
    if not state_id:
        raise ValueError("FolioCase/state must exist before approving a lesson")
    lessons = load_lessons(drive, state_id)
    matches = [index for index, rule in enumerate(lessons["rules"]) if rule.get("id") == args.approve]
    if len(matches) != 1:
        raise ValueError("Choose one unique rule ID")
    index, = matches
    lessons["rules"][index] = approve_rule(lessons["rules"][index], args.editor)
    upsert_json(drive, LESSONS_FILE, lessons, state_id)


if __name__ == "__main__":
    main()
