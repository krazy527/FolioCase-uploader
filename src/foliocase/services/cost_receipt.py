"""Collect job-local provider usage and publish lightweight Actions receipts."""

import atexit
import os
import re
import time
from collections import Counter


_job = None


def start(stage, mode):
    global _job
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary or _job is not None:
        return
    now = time.time()
    started = os.environ.get("FOLIOCASE_JOB_STARTED_AT", "")
    budget = os.environ.get("FOLIOCASE_JOB_BUDGET_MINUTES", "")
    _job = {
        "stage": stage, "mode": mode, "summary": summary, "episode": None,
        "job": os.environ.get("GITHUB_JOB") or stage,
        "shard": os.environ.get("HF_VOICE_SHARD") or "",
        "run": os.environ.get("GITHUB_RUN_ID", ""),
        "attempt": os.environ.get("GITHUB_RUN_ATTEMPT", "1"),
        "started": int(started) if started.isdecimal() else now,
        "budget": int(budget) if budget.isdecimal() else None,
        "text": [], "media": Counter(), "cache": Counter(), "limits": {},
        "art_targets": set(), "drive": None, "folder": None,
    }
    atexit.register(publish)


def bind(episode_id, drive=None, folder=None):
    if _job is not None:
        if episode_id != _job["episode"]:
            _job["drive"], _job["folder"] = None, None
        _job["episode"] = episode_id
        if drive is not None and folder:
            _job["drive"], _job["folder"] = drive, folder


def text_attempt(provider, model, *, retry=False):
    if _job is None:
        return None
    row = {"provider": provider, "model": model, "retry": retry,
           "input": ["unavailable", 0], "output": ["unavailable", 0]}
    _job["text"].append(row)
    return row


def tokens(row, reported_input=None, reported_output=None, *, prompt=None, answer=None):
    if row is None:
        return
    for field, reported, text in (("input", reported_input, prompt), ("output", reported_output, answer)):
        if type(reported) is int and reported >= 0:
            row[field] = ["reported", reported]
        elif isinstance(text, str) and row[field][0] == "unavailable":
            row[field] = ["estimated", (len(text.encode("utf-8")) + 3) // 4]


def media_attempt(provider, *, characters=0, retry=False, target=None):
    if _job is None:
        return
    if target is not None:
        key = (provider, target)
        retry = retry or key in _job["art_targets"]
        _job["art_targets"].add(key)
    _job["media"][f"{provider}_attempts"] += 1
    if retry:
        _job["media"][f"{provider}_retries"] += 1
    if characters:
        _job["media"][f"{provider}_characters"] += characters


def cache_hit(kind, count=1):
    if _job is not None and count:
        _job["cache"][kind] += count


def limit(name, estimate, ceiling):
    if _job is not None:
        _job["limits"][name] = [estimate, ceiling]


def new_long_art(ceiling):
    if _job is not None:
        _job["media"]["new_long_art"] += 1
        limit("new long images vs cap", _job["media"]["new_long_art"], ceiling)


def elevenlabs_plan(characters, credits_needed, credits_available):
    if _job is not None:
        _job["elevenlabs_char_forecast"] = characters
        limit("ElevenLabs credits needed vs available", credits_needed, credits_available)


def snapshot(job, now=None):
    now = time.time() if now is None else now
    limits = dict(job["limits"])
    if "elevenlabs_char_forecast" in job:
        limits["ElevenLabs chars sent vs forecast"] = [
            job["media"]["elevenlabs_characters"], job["elevenlabs_char_forecast"],
        ]
    return {**{key: job[key] for key in ("stage", "mode", "episode", "job", "shard", "run", "attempt",
                                         "text", "media", "cache", "budget")},
            "limits": limits, "runner_seconds": round(max(0, now - job["started"]), 2)}


def receipt_prefix(row):
    return f"cost_receipt_{row['stage']}_{row['mode']}_"


def receipt_filename(row):
    suffix = "_".join((row["run"], row["attempt"], row["job"], row["shard"])).rstrip("_")
    return receipt_prefix(row) + re.sub(r"[^A-Za-z0-9_-]", "_", suffix) + ".json"


def combined_runtime(current, previous):
    rows = [current, *(row for row in previous if row["episode"] == current["episode"] and row["mode"] == current["mode"])]
    stages = {row["stage"] for row in rows}
    if not {"m1", "m2"} <= stages:
        return None
    return sum(row["runner_seconds"] for row in rows), len(rows)


def render_summary(row, combined=None):
    token_totals = {}
    for event in row["text"]:
        entry = token_totals.setdefault((event["provider"], event["model"]), Counter())
        entry["attempts"] += 1
        entry["retries"] += event["retry"]
        for direction in ("input", "output"):
            source, amount = event[direction]
            entry[direction, source] += amount if source != "unavailable" else 1

    def counts(entry, direction):
        values = [f"{entry[direction, label]:,} {label}" for label in ("reported", "estimated")
                  if (direction, label) in entry]
        if missing := entry[direction, "unavailable"]:
            values.append(f"unavailable for {missing} request(s)")
        return " + ".join(values)

    text_line = "; ".join(
        f"`{provider}/{model}` · in {counts(entry, 'input')} · out {counts(entry, 'output')} "
        f"· {entry['attempts']} attempts, {entry['retries']} retries"
        for (provider, model), entry in sorted(token_totals.items())
    ) or "No text-model requests"
    media, cache = Counter(row["media"]), Counter(row["cache"])
    media_line = (
        f"ElevenLabs {media['elevenlabs_characters']:,} chars sent in {media['elevenlabs_attempts']} attempts "
        f"({media['elevenlabs_retries']} retries); Cloudflare {media['cloudflare_attempts']} inference attempts "
        f"({media['cloudflare_retries']} retry/fallback attempts)"
    )
    for provider in ("nvidia_art", "pollinations"):
        if media[f"{provider}_attempts"]:
            media_line += f"; {provider.replace('_', ' ')} {media[f'{provider}_attempts']} attempts"
    media_line += (f"; cache hits · {cache['text']} text passes/reviews, {cache['art']} images, "
                   f"{cache['voice']} voice assets, {cache['preview']} previews")
    if sum(cache.values()) and not token_totals and not any(
        media[f"{provider}_attempts"] for provider in ("elevenlabs", "cloudflare", "nvidia_art", "pollinations")
    ):
        media_line += " · cache reuse without new requests to the measured providers"
    for name, (value, ceiling) in row["limits"].items():
        flag = " **Review**" if value > ceiling else ""
        media_line += f"; {name} {value:,}/{ceiling:,}{flag}"
    runtime = f"{row['runner_seconds'] / 60:.2f} runner min"
    if row["budget"]:
        runtime += f" / {row['budget']} min job budget"
        if row["runner_seconds"] >= row["budget"] * 60:
            runtime += " **Review**"
    if combined:
        seconds, jobs = combined
        runtime += f"; {seconds / 60:.2f} recorded episode runner min across {jobs} M1/M2 jobs"
    return (
        f"\n### Cost & Time Receipt · {row['episode'] or 'no episode selected'} · {row['mode']} · {row['stage']}\n\n"
        f"- **Text** · {text_line}\n- **Media** · {media_line}\n- **Runtime** · {runtime}\n"
    )


def publish():
    job = _job
    if job is None:
        return
    row = snapshot(job)
    combined = None
    drive, folder = job["drive"], job["folder"]
    if drive is not None and folder and row["run"].isdecimal() and row["attempt"].isdecimal():
        from foliocase.services.drive_utils import list_files_in_folder, read_json, upsert_json

        try:
            filename = receipt_filename(row)
            upsert_json(drive, filename, row, folder)
            prefixes = tuple(f"cost_receipt_{stage}_{row['mode']}_" for stage in ("m1", "m2"))
            previous = [read_json(drive, name, folder) for name in list_files_in_folder(drive, folder)
                        if name != filename and name.startswith(prefixes)]
            combined = combined_runtime(row, previous)
        except Exception as error:
            print(f"[Warn] Cost receipt could not be synced ({type(error).__name__}).", flush=True)
    try:
        with open(job["summary"], "a", encoding="utf-8") as summary:
            summary.write(render_summary(row, combined))
    except OSError as error:
        print(f"[Warn] Cost receipt summary unavailable ({type(error).__name__}).", flush=True)
