"""Prepare isolated editorial pilots and compare them with published book episodes."""

import argparse
import os
import re
import shutil
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from time import monotonic

from google.auth.transport.requests import AuthorizedSession

from drive_utils import (
    download_file,
    find_folder,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    google_credentials,
    list_files_in_folder,
    read_json,
    upsert_json,
)
from editorial_review import review_fingerprint, review_input
from episode_selection import early_retention
from episode_length import DurationNeedsReview, length_plan
from m1_write_buffer import apply_editorial_review, generate_hinglish_script, narration_word_count, upload_visuals
from youtube_analytics import (
    REPORT_TIMEZONE,
    analytics_rows,
    log_youtube_sync_failure,
    sync_thumbnail_reach,
    watch_time_by_video,
)


PILOTS = {
    "book_idea": {
        "title": "The Mom Test",
        "author": "Rob Fitzpatrick",
        "category": "Entrepreneurship",
        "display_title": "किसने सच में टिफ़िन मँगाया?",
        "label": "इस कहानी के पात्र और घटनाएँ एक काल्पनिक उदाहरण हैं।",
        "label_en": "The characters and events are a fictional example illustrating one idea from The Mom Test.",
        "synopsis": (
            "सबने कहा कि वे टिफ़िन मँगाएँगे। फिर खाने का ऑर्डर देने वाले इतने कम क्यों निकले?\n\n"
            "Everyone said they would order lunch. Then hardly anyone did. "
            "A tiffin founder tries a better way to find out what customers want.\n\n"
            "Book: The Mom Test by Rob Fitzpatrick (https://www.momtestbook.com/)"
        ),
        "brief": (
            "Explain one idea from The Mom Test: ask about specific past behavior instead of asking people "
            "to predict their future behavior. Use an original Indian apartment tiffin venture as the running "
            "example. Open with public enthusiasm yielding very few actual orders. Show the founder asking "
            "when people last ordered lunch and why, learning one concrete obstacle, and running a small "
            "test based on that observation. End with one question viewers could ask in their own situation. "
            "Introduce this as a fictional example in Scene 2 and never attribute its events to the book. "
            "Use the tiffin dilemma as the long title and give the author credit in the description."
        ),
        "hypothesis": "A practical dilemma lets viewers understand and recall one book idea.",
    },
    "original_mystery": {
        "title": "नीली रसीद",
        "author": "FolioCase",
        "category": "Fiction",
        "display_title": "नीली रसीद",
        "label": "यह FolioCase की एक काल्पनिक कहानी है।",
        "label_en": "An original fictional mystery by FolioCase.",
        "synopsis": (
            "मरम्मत केंद्र खुलने वाला है और नक़दी का लिफ़ाफ़ा ग़ायब है। "
            "आशा को तय करना है कि वह किस पर भरोसा करे।\n\n"
            "Just before the repair café opens, an envelope of cash goes missing. "
            "Asha has to decide who to trust."
        ),
        "brief": (
            "Write an original Hindi mystery called नीली रसीद. It has no source book or true case. "
            "At a neighbourhood repair café, an envelope of petty cash appears to be missing. Volunteer Asha "
            "has to decide whether to accuse a new helper before the café opens. Plant the blue receipt and "
            "the counter-signature before the reveal. Asha follows those clues, discovers that an authorized "
            "vendor payment was filed in the wrong packet, and corrects her accusation. Let the reveal follow "
            "from those clues. Introduce it as original fiction in Scene 2. Begin the title with नीली रसीद. "
            "Use the usual FolioCase chapter and visual rules with these original characters and setting."
        ),
        "hypothesis": "A fair-clue mystery sustains curiosity through its final reveal.",
    },
}
COMPARISON_FILE = "pilot_comparison.json"
PREVIEW_FILE = "pilot_preview.json"
DECISIONS = ("repeat", "revise", "retire")
WINDOW_DAYS = 7
MIN_VIEWS = 100
MIN_IMPRESSIONS = 100
VIDEO_ID = re.compile(r"[A-Za-z0-9_-]{11}")
DURATION = re.compile(r"P(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")


def optional_json(drive, filename, folder_id):
    if not folder_id:
        return {}
    try:
        return read_json(drive, filename, folder_id)
    except FileNotFoundError:
        return {}


def write_draft(drive, folder_id, pilot_id, book, brand):
    episode = optional_json(drive, "episode.json", folder_id)
    if not episode:
        script = generate_hinglish_script(book, brand, service=drive, folder_id=folder_id, pilot=book)
        episode = {
            "episode_id": f"pilot_{pilot_id}",
            "pilot": pilot_id,
            "book_id": book["id"],
            "book_title": book["title"],
            "author": book["author"],
            "category": book["category"],
            "part": 1,
            "parts_total": 1,
            "status": "pilot_draft",
            "script": script,
            "word_count": sum(narration_word_count(scene["narration"]) for scene in script["scenes"]),
        }
        upsert_json(drive, "episode.json", episode, folder_id)
    apply_editorial_review(drive, folder_id, episode, book, "enforce")


def render_preview(drive, state_id, folder_id, episode, book, brand, output):
    from m2_render_upload import (
        SceneSoundCache,
        build_noir_thumbnail,
        media_duration,
        prepare_render_assets,
        render_long_video,
        select_narrator_avatar,
        synthesize_episode,
    )

    if not apply_editorial_review(drive, folder_id, episode, book, "enforce"):
        raise ValueError("Resolve the editorial hold in Drive before requesting a preview.")

    fingerprint = review_fingerprint(review_input(episode, book))
    script = episode["script"]
    scenes = script["scenes"]
    # Keep final artwork reusable for exactly this script, including when a previous render failed.
    upload_visuals(
        drive, folder_id, script, brand, episode["episode_id"], category=episode["category"],
        prefix=f"{fingerprint[:12]}_", resume=True, include_short=False,
    )
    upsert_json(drive, "episode.json", episode, folder_id)
    # Keep the public disclosure even if the writer or reviewer omitted it.
    context = scenes[1]
    if book["label"] not in context["narration"]:
        context["narration"] = f'{book["label"]} {context["narration"]}'
    episode["word_count"] = sum(narration_word_count(scene["narration"]) for scene in scenes)

    with tempfile.TemporaryDirectory(prefix="foliocase_pilot_") as work_dir:
        files = list_files_in_folder(drive, folder_id)
        for filename in [*(scene["image_file"] for scene in scenes), script["thumbnail_image_file"]]:
            download_file(drive, files[filename], os.path.join(work_dir, filename))
        intro, outro, tracks = prepare_render_assets(drive, state_id, work_dir, brand, True, episode=episode)
        brand_duration = sum(media_duration(path) for path in (intro, outro) if path)
        voice_cfg = brand.get("voice", {})
        plan = length_plan(script)
        audio, provider = synthesize_episode(
            scenes, voice_cfg, work_dir, 0 if plan else episode["word_count"], brand_duration, "edge-tts",
            cache=(drive, files, folder_id) if plan else None,
        )
        output.mkdir(parents=True, exist_ok=True)
        runtime = {}
        try:
            video, captions, chapters, music_credit = render_long_video(
                episode, audio[:len(scenes)], work_dir, intro, tracks, outro_path=outro,
                narrator=select_narrator_avatar(provider, None, voice_cfg),
                sound_cache=SceneSoundCache(drive, state_id, work_dir), outro_voice=audio[-1], duration_report=runtime,
            )
        except DurationNeedsReview as error:
            (output / "runtime_review.json").write_text(json.dumps(error.details, indent=2), encoding="utf-8")
            print(f"Pilot runtime needs review: {error}", flush=True)
            return
        shutil.copyfile(video, output / "episode.mp4")
        shutil.copyfile(captions, output / "captions.srt")
        build_noir_thumbnail(
            Path(work_dir) / script["thumbnail_image_file"], output / "thumbnail.jpg",
            book["display_title"], episode["category"], script.get("thumbnail_hook"),
        )
        title = f'{book["display_title"]} | {brand["channel_name"]}'[:100]
        description = (
            f'{book["label"]}\n{book["label_en"]}\n\n{book["synopsis"]}\n\nChapters\n'
            + "\n".join(chapters)
            + f'\n\n{brand["channel_name"]} — {brand["tagline"]}'
        )
        if music_credit:
            description += f"\n\nMusic credits\n{music_credit}"
        (output / "youtube_metadata.txt").write_text(f"{title}\n\n{description}\n", encoding="utf-8")
        preview = {
            "pilot": episode["pilot"],
            "script_sha256": fingerprint,
            "duration_seconds": round(media_duration(video)),
            "voice_provider": provider,
        }
        if runtime:
            preview["duration"] = runtime
        upsert_json(drive, PREVIEW_FILE, preview, folder_id)
        print(f"Preview rendered using {provider}. Review the artifact before uploading it in Studio.")


def video_details(youtube, video_id, baseline_id, expected_duration):
    if video_id == baseline_id or not all(VIDEO_ID.fullmatch(value) for value in (video_id, baseline_id)):
        raise ValueError("Supply two different YouTube video IDs (11 characters each).")
    response = youtube.videos().list(part="snippet,status,contentDetails", id=f"{video_id},{baseline_id}").execute()
    videos = {item["id"]: item for item in response.get("items", [])}
    details = []
    for item_id in (video_id, baseline_id):
        item = videos.get(item_id)
        if not item or item["status"]["privacyStatus"] != "public":
            raise ValueError(f"{item_id} must be public to compare its launch window.")
        snippet = item["snippet"]
        days, hours, minutes, seconds = map(int, (value or "0" for value in
            DURATION.fullmatch(item["contentDetails"]["duration"]).groups()))
        duration = timedelta(days=days, hours=hours, minutes=minutes, seconds=seconds).total_seconds()
        details.append({
            "video_id": item_id, "title": snippet["title"], "channel_id": snippet["channelId"],
            "published_at": snippet["publishedAt"], "duration_seconds": int(duration),
        })
    pilot, baseline = details
    if pilot["channel_id"] != baseline["channel_id"]:
        raise ValueError("The pilot and baseline must be on the same channel.")
    if abs(pilot["duration_seconds"] - expected_duration) > 5:
        raise ValueError("Pilot upload duration differs from the saved preview. Verify the video ID.")
    if (baseline["duration_seconds"] < 180
            or not .75 <= baseline["duration_seconds"] / pilot["duration_seconds"] <= 1.25):
        raise ValueError("Choose a long book episode within 25% of the pilot's duration.")
    if datetime.fromisoformat(baseline["published_at"]) >= datetime.fromisoformat(pilot["published_at"]):
        raise ValueError("Choose a book episode published before the pilot.")
    return details


def launch_window(video, today):
    published = datetime.fromisoformat(video["published_at"]).astimezone(REPORT_TIMEZONE).date()
    start, end = published + timedelta(days=1), published + timedelta(days=WINDOW_DAYS)
    available_after = end + timedelta(days=3)
    if today < available_after:
        raise ValueError(f"Wait until {available_after} Pacific time for seven complete days and two processing days.")
    return start, end


def thumbnail_metrics(daily, video_id):
    rows = [report["videos"][video_id] for report in daily.values() if video_id in report["videos"]]
    impressions = sum(row["video_thumbnail_impressions"] for row in rows)
    with_ctr = [row for row in rows if row["video_thumbnail_impressions_ctr"] is not None]
    ctr_impressions = sum(row["video_thumbnail_impressions"] for row in with_ctr)
    weighted = sum(row["video_thumbnail_impressions"] * row["video_thumbnail_impressions_ctr"] for row in with_ctr)
    return {
        "report_days": len(daily),
        "impressions": impressions if rows else None,
        "ctr_impressions": ctr_impressions,
        "impression_weighted_ctr": round(weighted / ctr_impressions, 6) if ctr_impressions else None,
    }


def video_metrics(session, video_id, start, end):
    deadline = monotonic() + 60

    def request(method, url, **kwargs):
        remaining = deadline - monotonic()
        if remaining <= 0:
            raise TimeoutError("Pilot analytics time limit reached")
        response = session.request(method, url, timeout=min(remaining, 8), max_allowed_time=remaining, **kwargs)
        response.raise_for_status()
        return response

    window = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    watch, points, daily = {}, [], {}
    try:
        watch = dict(watch_time_by_video(request, [video_id], window)).get(video_id) or {}
    except Exception as error:
        log_youtube_sync_failure("Pilot watch-time data", error)
    try:
        points = analytics_rows(
            request, window["start_date"], window["end_date"], metrics="audienceWatchRatio",
            dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}",
        )
    except Exception as error:
        log_youtube_sync_failure("Pilot early retention", error)
    try:
        sync_thumbnail_reach(request, daily, {video_id}, start, end, create_job=False)
    except Exception as error:
        log_youtube_sync_failure("Pilot thumbnail data", error)
    return {
        **window,
        "views": watch.get("views"),
        "early_retention_at_5_percent": early_retention({"points": points}),
        "average_view_percentage": watch.get("averageViewPercentage"),
        "average_view_duration_seconds": watch.get("averageViewDuration"),
        "watch_minutes": watch.get("estimatedMinutesWatched"),
        "thumbnail": thumbnail_metrics(daily, video_id),
    }


def comparison_deltas(pilot, baseline):
    enough_views = all((row["views"] or 0) >= MIN_VIEWS for row in (pilot, baseline))
    watch = {
        key: round(pilot[key] - baseline[key], 4)
        for key in ("early_retention_at_5_percent", "average_view_percentage", "average_view_duration_seconds")
        if enough_views and pilot[key] is not None and baseline[key] is not None
    }
    reach = [row["thumbnail"] for row in (pilot, baseline)]
    if all(row["report_days"] == WINDOW_DAYS and row["ctr_impressions"] >= MIN_IMPRESSIONS
           and row["ctr_impressions"] == row["impressions"] for row in reach):
        watch["impression_weighted_ctr"] = round(
            reach[0]["impression_weighted_ctr"] - reach[1]["impression_weighted_ctr"], 6,
        )
    return watch


def compare(drive, state_id, folder_id, episode, book, args):
    preview = optional_json(drive, PREVIEW_FILE, folder_id)
    if preview.get("script_sha256") != review_fingerprint(review_input(episode, book)):
        raise ValueError("Create and review a preview for the current script first.")
    saved = optional_json(drive, COMPARISON_FILE, folder_id)
    video_id = args.pilot_video_id.strip() or saved.get("pilot_video_id", "")
    baseline_id = args.baseline_video_id.strip() or saved.get("baseline_video_id", "")
    if saved and (video_id, baseline_id) != (saved.get("pilot_video_id"), saved.get("baseline_video_id")):
        saved = {}
    if not video_id or not baseline_id:
        raise ValueError("Enter the published pilot's video ID and a normal long book episode's video ID.")
    history = read_json(drive, "history.json", state_id)
    normal_ids = {entry.get("youtube_video_id") for entry in history.get("uploaded", [])}
    if baseline_id not in normal_ids or video_id in normal_ids:
        raise ValueError("Use one manually published pilot and one normal long episode from Drive history.")
    observation = args.observation.strip() or saved.get("editorial_observation", "")
    decision = args.decision or saved.get("decision")
    if decision and not observation:
        raise ValueError("Add a concrete editorial observation before recording a decision.")
    if episode["pilot"] == "original_mystery":
        first = optional_json(drive, COMPARISON_FILE, args.previous_folder_id)
        if video_id == first.get("pilot_video_id"):
            raise ValueError("The two pilots must use different YouTube videos.")
    videos = video_details(get_youtube_service(), video_id, baseline_id, preview["duration_seconds"])
    today = datetime.now(REPORT_TIMEZONE).date()
    windows = [launch_window(video, today) for video in videos]
    token = os.environ.get("GOOGLE_YT_ANALYTICS_REFRESH_TOKEN", "").strip() or os.environ["GOOGLE_YT_REFRESH_TOKEN"]
    with AuthorizedSession(google_credentials(token), refresh_timeout=8) as session:
        measured = []
        for role, video, (start, end) in zip(("pilot", "baseline"), videos, windows, strict=True):
            metrics = video_metrics(session, video["video_id"], start, end)
            historical = saved.get(role, {}).get("metrics", {})
            previous = historical if historical.get("start_date") == metrics["start_date"] else {}
            # A temporary API error must not erase a previously captured launch window.
            for key, value in previous.items():
                if metrics.get(key) is None:
                    metrics[key] = value
            if previous.get("thumbnail", {}).get("report_days", 0) > metrics["thumbnail"]["report_days"]:
                metrics["thumbnail"] = previous["thumbnail"]
            measured.append({**video, "metrics": metrics})
    pilot, baseline = measured
    report = {
        "pilot_id": episode["pilot"],
        "pilot_video_id": video_id,
        "baseline_video_id": baseline_id,
        "preview_script_sha256": preview["script_sha256"],
        "reported_at": datetime.now(REPORT_TIMEZONE).isoformat(),
        "hypothesis": book["hypothesis"],
        "pilot": pilot,
        "baseline": baseline,
        "pilot_minus_baseline": comparison_deltas(pilot["metrics"], baseline["metrics"]),
        "minimum_views_for_watch_comparison": MIN_VIEWS,
        "minimum_impressions_for_ctr_comparison": MIN_IMPRESSIONS,
        "editorial_observation": observation,
        "decision": decision,
    }
    upsert_json(drive, COMPARISON_FILE, report, folder_id)
    print(f"Saved {COMPARISON_FILE}. Decision: {decision or 'pending editorial review'}.")
    if not report["pilot_minus_baseline"]:
        print("Comparable analytics are unavailable or below the sample thresholds. See the raw metrics in Drive.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("draft", "preview", "compare"))
    parser.add_argument("pilot", choices=PILOTS)
    parser.add_argument("--output", type=Path, default=Path("pilot-preview"))
    parser.add_argument("--pilot-video-id", default="")
    parser.add_argument("--baseline-video-id", default="")
    parser.add_argument("--observation", default="")
    parser.add_argument("--decision", choices=DECISIONS)
    args = parser.parse_args()

    drive = get_drive_service()
    root_id = find_folder(drive, "FolioCase")
    state_id = find_folder(drive, "state", root_id) if root_id else None
    if not state_id:
        raise ValueError("Run M0 to initialize FolioCase state before using editorial pilots.")
    pilots_id = get_or_create_folder(drive, "pilots", root_id)
    args.previous_folder_id = find_folder(drive, "book_idea", pilots_id)
    if args.pilot == "original_mystery":
        first = optional_json(drive, COMPARISON_FILE, args.previous_folder_id)
        if first.get("decision") not in DECISIONS or not first.get("editorial_observation"):
            raise ValueError("Finish the book_idea comparison and record its editorial decision first.")

    book = {**PILOTS[args.pilot], "id": f"pilot_{args.pilot}", "pilot_format": args.pilot}
    if args.pilot == "book_idea":
        book["editorial_sources"] = [{
            "id": "mom-test",
            "reference": "Rob Fitzpatrick, The Mom Test (https://www.momtestbook.com/)",
        }]
    if args.action == "draft":
        folder_id = get_or_create_folder(drive, args.pilot, pilots_id)
        write_draft(drive, folder_id, args.pilot, book, read_json(drive, "brand.json", state_id))
        return
    folder_id = find_folder(drive, args.pilot, pilots_id)
    episode = optional_json(drive, "episode.json", folder_id)
    if episode.get("pilot") != args.pilot:
        raise ValueError("Run draft for this pilot first.")
    if args.action == "preview":
        render_preview(drive, state_id, folder_id, episode, book, read_json(drive, "brand.json", state_id), args.output)
    else:
        compare(drive, state_id, folder_id, episode, book, args)


if __name__ == "__main__":
    main()
