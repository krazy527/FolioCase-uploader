import csv
import hashlib
import io
import os
from datetime import datetime, time, timedelta, timezone
from time import monotonic
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from google.auth.transport.requests import AuthorizedSession

from foliocase.services.drive_utils import google_credentials


ANALYTICS_REPORTS_URL = "https://youtubeanalytics.googleapis.com/v2/reports"
REPORTING_JOBS_URL = "https://youtubereporting.googleapis.com/v1/jobs"
REACH_REPORT_TYPE = "channel_reach_basic_a1"
REPORT_TIMEZONE = ZoneInfo("America/Los_Angeles")
ANALYTICS_WINDOW_DAYS = 28
LAUNCH_WINDOW_DAYS = 7
LAUNCH_REPORT_LAG_DAYS = 2
WATCH_SYNC_SECONDS = 35
REACH_SYNC_SECONDS = 50
RETENTION_SYNC_SECONDS = 35
LAUNCH_SYNC_SECONDS = 60
WATCH_METRICS = "views,engagedViews,estimatedMinutesWatched,averageViewDuration,averageViewPercentage"
RETENTION_METRICS = "audienceWatchRatio,relativeRetentionPerformance"


def log_youtube_sync_failure(source, error):
    status = getattr(getattr(error, "response", None), "status_code", None)
    if status is None:
        status = getattr(getattr(error, "resp", None), "status", None)
    reason = f"HTTP {status}" if status else type(error).__name__
    print(f"{source} unavailable ({reason}). Continuing.")


def analytics_rows(request, start, end, **query):
    response = request(
        "GET", ANALYTICS_REPORTS_URL,
        params={"ids": "channel==MINE", "startDate": start, "endDate": end, **query},
    ).json()
    columns = [column["name"] for column in response.get("columnHeaders", [])]
    return [dict(zip(columns, row, strict=True)) for row in response.get("rows", [])]


def watch_time_by_video(request, video_ids, window):
    for index in range(0, len(video_ids), 50):
        batch = video_ids[index:index + 50]
        rows = analytics_rows(
            request, window["start_date"], window["end_date"], metrics=WATCH_METRICS,
            dimensions="video", filters=f"video=={','.join(batch)}", sort="-views", maxResults=len(batch),
        )
        for row in rows:
            video_id = row.pop("video")
            yield video_id, {**window, **row}


def reporting_pages(request, url, collection, **params):
    while True:
        page = request("GET", url, params=params).json()
        yield from page.get(collection, [])
        page_token = page.get("nextPageToken")
        if not page_token:
            return
        params["pageToken"] = page_token


def sync_thumbnail_reach(request, daily_reports, video_ids, start, end, *, create_job=True):
    now = datetime.now(REPORT_TIMEZONE)
    job = next((
        job for job in reporting_pages(request, REPORTING_JOBS_URL, "jobs")
        if job.get("reportTypeId") == REACH_REPORT_TYPE
        and (not job.get("expireTime") or datetime.fromisoformat(job["expireTime"]) > now)
    ), None)
    if job is None:
        if not create_job:
            return
        request("POST", REPORTING_JOBS_URL, json={
            "reportTypeId": REACH_REPORT_TYPE,
            "name": "FolioCase thumbnail reach",
        })
        print("YouTube thumbnail reach job created. Reports will be picked up when YouTube generates them.")
        return

    start_time = datetime.combine(start, time.min, REPORT_TIMEZONE).astimezone(timezone.utc).isoformat()
    end_time = datetime.combine(end + timedelta(days=1), time.min, REPORT_TIMEZONE).astimezone(timezone.utc).isoformat()
    reports_by_day = {}
    for report in reporting_pages(
        request, f"{REPORTING_JOBS_URL}/{job['id']}/reports", "reports",
        startTimeAtOrAfter=start_time, startTimeBefore=end_time,
    ):
        day = datetime.fromisoformat(report["startTime"]).astimezone(REPORT_TIMEZONE).date()
        if not start <= day <= end:
            continue
        previous = reports_by_day.get(day)
        # A backfill for the same day replaces the original report.
        if previous is None or datetime.fromisoformat(report["createTime"]) > datetime.fromisoformat(previous["createTime"]):
            reports_by_day[day] = report

    video_set_hash = hashlib.sha256(",".join(sorted(video_ids)).encode()).hexdigest()
    for day, report in sorted(reports_by_day.items(), reverse=True):
        day_key = day.isoformat()
        stored = daily_reports.get(day_key, {})
        if stored.get("report_id") == report["id"] and stored.get("video_set_hash") == video_set_hash:
            continue
        url = report["downloadUrl"]
        parsed = urlsplit(url)
        if parsed.scheme != "https" or parsed.netloc not in {"youtubereporting.googleapis.com", "www.googleapis.com"}:
            raise ValueError("Unexpected YouTube report download URL")
        response = request("GET", url)
        rows = csv.DictReader(io.StringIO(response.content.decode("utf-8-sig")))
        required = {"video_id", "video_thumbnail_impressions", "video_thumbnail_impressions_ctr"}
        if not required.issubset(rows.fieldnames or []):
            raise ValueError("YouTube reach report is missing expected columns")
        metrics = {}
        for row in rows:
            if row["video_id"] not in video_ids or not row["video_thumbnail_impressions"]:
                continue
            ctr = row["video_thumbnail_impressions_ctr"]
            metrics[row["video_id"]] = {
                "video_thumbnail_impressions": int(row["video_thumbnail_impressions"]),
                "video_thumbnail_impressions_ctr": float(ctr) if ctr else None,
            }
        daily_reports[day_key] = {"report_id": report["id"], "video_set_hash": video_set_hash, "videos": metrics}
    print(f"YouTube thumbnail reach available for {len(reports_by_day)} report days.")


def launch_window_dates(published_at):
    published = datetime.fromisoformat(published_at).astimezone(REPORT_TIMEZONE).date()
    start = published + timedelta(days=1)
    end = published + timedelta(days=LAUNCH_WINDOW_DAYS)
    return start, end, end + timedelta(days=LAUNCH_REPORT_LAG_DAYS + 1)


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


def record_packaging_reach(history, *, today=None):
    today = today or datetime.now(REPORT_TIMEZONE).date()
    daily = history.get("youtube_analytics", {}).get("reach_daily", {})
    for entry in history.get("uploaded", []):
        published = entry.get("published_at") or entry.get("publish_at")
        video_id = entry.get("youtube_video_id")
        if not (entry.get("packaging") and published and video_id
                and entry.get("stats", {}).get("privacy_status") == "public"):
            continue
        start, end, available = launch_window_dates(published)
        if today < available:
            continue
        start_date, end_date = start.isoformat(), end.isoformat()
        window = {day: report for day, report in daily.items() if start_date <= day <= end_date}
        metrics = thumbnail_metrics(window, video_id)
        previous = entry.get("packaging_reach", {})
        # A sliding report cache eventually drops this window. Keep the best saved coverage.
        if metrics["report_days"] and (previous.get("start_date") != start_date
                                       or metrics["report_days"] >= previous.get("report_days", 0)):
            entry["packaging_reach"] = {"start_date": start_date, "end_date": end_date, **metrics}


def sync_optional_youtube_analytics(history_data):
    # Newest uploads first for per-video retention queries.
    video_ids = list(dict.fromkeys(
        entry[field]
        for entry in reversed(history_data.get("uploaded", []))
        for field in ("youtube_video_id", "short_video_id")
        if entry.get(field)
    ))
    if not video_ids:
        return
    token = (
        os.environ.get("GOOGLE_YT_ANALYTICS_REFRESH_TOKEN", "").strip()
        or os.environ.get("GOOGLE_YT_REFRESH_TOKEN", "").strip()
    )
    if not token:
        print("YouTube Analytics refresh token is missing. Continuing.")
        return

    end = datetime.now(REPORT_TIMEZONE).date() - timedelta(days=1)
    start = end - timedelta(days=ANALYTICS_WINDOW_DAYS - 1)
    window = {"start_date": start.isoformat(), "end_date": end.isoformat()}
    state = history_data.setdefault("youtube_analytics", {})
    videos = state.setdefault("videos", {})
    daily_reports = state.setdefault("reach_daily", {})
    for day in list(daily_reports):
        if day < window["start_date"]:
            del daily_reports[day]

    with AuthorizedSession(google_credentials(token), refresh_timeout=8) as session:
        deadline = monotonic() + WATCH_SYNC_SECONDS

        def request(method, url, **kwargs):
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError("YouTube analytics time limit reached")
            response = session.request(
                method, url, timeout=min(remaining, 8), max_allowed_time=remaining, **kwargs,
            )
            response.raise_for_status()
            return response

        active_videos = set()
        watch_complete = False
        try:
            for video_id, watch in watch_time_by_video(request, video_ids, window):
                videos.setdefault(video_id, {})["watch_time"] = watch
                if watch.get("views"):
                    active_videos.add(video_id)
            watch_complete = True
            print(f"YouTube watch-time data synced. Videos with views: {len(active_videos)}.")
        except Exception as error:
            log_youtube_sync_failure("YouTube watch-time data", error)

        deadline = monotonic() + REACH_SYNC_SECONDS
        try:
            sync_thumbnail_reach(request, daily_reports, set(video_ids), start, end)
        except Exception as error:
            log_youtube_sync_failure("YouTube thumbnail reach", error)

        deadline = monotonic() + RETENTION_SYNC_SECONDS
        try:
            for video_id in video_ids:
                if watch_complete and video_id not in active_videos:
                    continue
                rows = analytics_rows(
                    request, window["start_date"], window["end_date"], metrics=RETENTION_METRICS,
                    dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}",
                )
                if rows:
                    videos.setdefault(video_id, {})["retention"] = {**window, "points": rows}
        except Exception as error:
            log_youtube_sync_failure("YouTube audience retention", error)

        deadline = monotonic() + LAUNCH_SYNC_SECONDS
        try:
            sync_launch_metrics(request, history_data.get("uploaded", []), videos)
        except Exception as error:
            log_youtube_sync_failure("YouTube first-week analytics", error)

        deadline = monotonic() + LAUNCH_SYNC_SECONDS
        try:
            sync_subscriber_gains(request, history_data.get("uploaded", []), videos)
        except Exception as error:
            log_youtube_sync_failure("YouTube first-week subscriber change", error)


LAUNCH_CUTS = (("youtube_video_id", "published_at", "stats"), ("short_video_id", "short_published_at", "short_stats"))
SUBSCRIBER_METRICS = "subscribersGained,subscribersLost"


def launch_windows(uploads, today):
    """Public Long and Short uploads whose first-week window has closed, each with its own window.

    Every Long comes before any Short, so the shared time budget keeps Long analytics as complete as before.
    """
    for id_field, date_field, stats_field in LAUNCH_CUTS:
        for entry in uploads:
            video_id, published = entry.get(id_field), entry.get(date_field)
            if not video_id or not published or (entry.get(stats_field) or {}).get("privacy_status") != "public":
                continue
            try:
                start, end, available = launch_window_dates(published)
            except (TypeError, ValueError):
                continue
            if today >= available:
                yield video_id, {"start_date": start.isoformat(), "end_date": end.isoformat()}


def sync_subscriber_gains(request, uploads, videos, *, today=None):
    """Optional first-week subscriber change per video. A rejected query never affects other analytics."""
    today = today or datetime.now(REPORT_TIMEZONE).date()
    for video_id, window in launch_windows(uploads, today):
        launch = videos.setdefault(video_id, {}).setdefault("launch", {})
        saved = launch.get("subscribers") or {}
        if all(saved.get(field) == value for field, value in window.items()):
            continue
        rows = analytics_rows(request, window["start_date"], window["end_date"], metrics=SUBSCRIBER_METRICS,
                              dimensions="video", filters=f"video=={video_id}")
        if rows:
            launch["subscribers"] = {**window, **{key: value for key, value in rows[0].items() if key != "video"}}


def sync_launch_metrics(request, uploads, videos, *, today=None):
    """Capture comparable first-week windows separately from rolling analytics."""
    today = today or datetime.now(REPORT_TIMEZONE).date()
    for video_id, window in launch_windows(uploads, today):
        launch = videos.setdefault(video_id, {}).setdefault("launch", {})
        for metric in ("watch_time", "retention"):
            saved = launch.get(metric) or {}
            if all(saved.get(field) == value for field, value in window.items()):
                continue
            if metric == "watch_time":
                row = next(watch_time_by_video(request, [video_id], window), None)
                if row:
                    launch[metric] = row[1]
            else:
                rows = analytics_rows(
                    request, window["start_date"], window["end_date"], metrics=RETENTION_METRICS,
                    dimensions="elapsedVideoTimeRatio", filters=f"video=={video_id}",
                )
                if rows:
                    launch[metric] = {**window, "points": rows}
