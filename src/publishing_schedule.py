"""Reserve UTC release slots from the latest successful Long receipt."""

import os
from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


def policy(brand):
    config = brand.get("publishing") or {}
    if not isinstance(config, dict):
        raise ValueError("brand.publishing must be an object")
    try:
        interval = float(config.get("long_interval_hours", 48))
        lead = float(config.get("long_lead_hours", 48))
        short_delay = float(config.get("short_delay_hours", 12))
        zone = ZoneInfo(config.get("slot_timezone", "UTC"))
        slot = time.fromisoformat(config["slot_local_time"]) if config.get("slot_local_time") else None
        if (not all(1 <= hours <= 720 for hours in (interval, lead, short_delay))
                or slot and slot.tzinfo):
            raise ValueError("Enter a local time and hour values from 1 to 720")
    except (TypeError, ValueError, ZoneInfoNotFoundError) as error:
        raise ValueError(f"Invalid brand.publishing settings: {error}") from error
    return timedelta(hours=interval), timedelta(hours=lead), timedelta(hours=short_delay), zone, slot


def receipt_time(value):
    if not isinstance(value, str):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed.astimezone(timezone.utc) if parsed.tzinfo else None
    except ValueError:
        return None


def latest_long(history):
    return max((when for row in history.get("uploaded", []) if row.get("youtube_video_id")
                and (when := receipt_time(row.get("publish_at")))), default=None)


def next_long_slot(brand, history, now):
    interval, lead, _, zone, slot = policy(brand)
    earliest = now + lead
    previous = latest_long(history)
    if previous:
        earliest = max(earliest, previous + interval)
    if slot:
        day = earliest.astimezone(zone).date()
        candidate = datetime.combine(day, slot, zone).astimezone(timezone.utc)
        if candidate < earliest:
            candidate = datetime.combine(day + timedelta(days=1), slot, zone).astimezone(timezone.utc)
        earliest = candidate
    # Rounding down can violate fractional-hour spacing.
    if earliest.microsecond:
        earliest = earliest.replace(microsecond=0) + timedelta(seconds=1)
    return earliest.astimezone(timezone.utc)


def scheduled_slot_due(brand, history, now, *, prepare=False):
    if os.environ.get("GITHUB_EVENT_NAME") != "schedule":
        return True
    interval, lead, _, _, _ = policy(brand)
    last = latest_long(history)
    if not last:
        return True
    # The buffer runs 90 minutes before M2. Both polls tolerate runner jitter.
    return now + lead + timedelta(hours=3 if prepare else 1.5) >= last + interval


def short_slot(brand, long_publish_at, now, *, delay_hours=None):
    delay = policy(brand)[2] if delay_hours is None else timedelta(hours=delay_hours)
    return max(receipt_time(long_publish_at) + delay, now + timedelta(minutes=10))


def timestamp(when):
    return when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
