"""Store a rendered review package and bind release to its exact inputs and media."""

import hashlib
import html
import http.client
import json
import os
import re
import subprocess
import tempfile
from contextlib import suppress
from difflib import SequenceMatcher
from pathlib import Path

from googleapiclient.errors import HttpError
from PIL import Image, ImageDraw, ImageOps

from foliocase.audio.background_music import CATALOG_PATH
from foliocase.audio.mastering import LOUDNESS_WINDOW, MASTER_SUMMARY, mastering_warnings
from foliocase.services.drive_utils import (
    download_file,
    find_folder,
    get_or_create_folder,
    iter_file_metadata,
    list_file_metadata,
    read_json,
    upload_review_asset,
    upsert_json,
)
from foliocase.editorial.editorial_review import REVIEW_FILE
from foliocase.video.video_style import MOTION_ENGINE_VERSION, video_style
from foliocase.channel.story_profile import review_questions
from foliocase.editorial.episode_packaging import TITLE_STYLES
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.audio.narration_delivery import configured_elevenlabs_model
from foliocase.audio.soundtrack import requested_music
from foliocase.video.narrator_avatar import AVATAR_EDIT_VERSION
from foliocase.video.visual_pacing import STORYBOARD_FILE, spoken_tokens
from foliocase.channel.content_formats import FORMATS


REVIEW_FOLDER = "production_review"
MANIFEST_FILE = "preview.json"
APPROVED_MANIFEST_FILE = "approved_preview.json"
APPROVAL_OPTIONS_FILE = "approval_options.json"
MOBILE_THUMBNAIL = "thumbnail_160px.jpg"
REVIEW_VERSION = 6
MEDIA_TYPES = {
    "episode.mp4": "video/mp4",
    "short.mp4": "video/mp4",
    "thumbnail.jpg": "image/jpeg",
    MOBILE_THUMBNAIL: "image/jpeg",
    "captions.srt": "application/octet-stream",
    "voice_sample.mp3": "audio/mpeg",
    "storyboard.jpg": "image/jpeg",
    STORYBOARD_FILE: "application/json",
    SHORT_STORYBOARD_FILE: "application/json",
}


def review_required():
    return os.environ.get("FOLIOCASE_REVIEW_REQUIRED", "").strip().casefold() == "true"


def review_voice_fallback():
    return os.environ.get("FOLIOCASE_REVIEW_ON_VOICE_FALLBACK", "").strip().casefold() == "true"


def digest(payload):
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()
    return hashlib.sha256(raw).hexdigest()


def file_digest(path):
    with open(path, "rb") as file:
        return hashlib.file_digest(file, "md5").hexdigest()


def requested_voice():
    return [os.environ.get("FOLIOCASE_TTS_PROVIDER") or "auto",
            configured_elevenlabs_model()]


TAKELAB_SELECTION = "takelab_preview"
TAKELAB_METADATA = "takelab"


def preview_source(drive, episode_folder, state_id, episode, brand, *, voice_request=None, avatar_mode=None):
    script = episode["script"]
    music = requested_music(episode)
    avatar_mode = avatar_mode or os.environ.get("FOLIOCASE_NARRATOR_AVATAR") or "auto"
    cinematic = script.get("presentation_profile") == "cinematic"
    names = [
        *(item["image_file"] for scene in script["scenes"] for item in scene.get("visual_pool", [])
          if item.get("image_file")),
        *(scene.get("image_file", f"scene_{index:03d}.jpg") for index, scene in enumerate(script["scenes"], 1)),
        *(script.get("short_image_files") or ["short_001.jpg", "short_002.jpg", "short_003.jpg"]),
        script.get("thumbnail_image_file") or "thumbnail_base.jpg",
    ]
    # Compare source content rather than Drive metadata such as folder descriptions or permissions.
    def versions(folder_id, names=None):
        return {
            name: [file["id"], file.get("md5Checksum") or file.get("version")]
            for name, file in list_file_metadata(drive, folder_id).items()
            if names is None or name in names
        }

    try:
        library_id = find_folder(drive, "bgm_library", state_id)
        library = {
            file["id"]: [file["name"], file.get("md5Checksum") or file.get("version")]
            for file in iter_file_metadata(drive, library_id)
        } if library_id else {}
    except (HttpError, http.client.HTTPException, OSError) as error:
        print(f"[Warn] BGM library could not be checked for this preview ({type(error).__name__}).", flush=True)
        library = None
    return digest({
        "version": REVIEW_VERSION,
        **({"opening": "continuous_sting"} if script.get("story_first") else {}),
        "episode": {key: value for key, value in episode.items()
                    # Shot locks pin what the preview already shows; changing them alone needs no new review.
                    if key not in ("status", "youtube_upload", "duration_review", "background_music_choice", "shot_locks",
                                   TAKELAB_SELECTION)},
        **({"background_music_choice": music} if music else {}),
        "brand": {key: value for key, value in brand.items() if key not in {"portal", "content"}},
        "requested_voice": voice_request or requested_voice(),
        **({"dialogue_avatar_version": AVATAR_EDIT_VERSION, "dialogue_avatar_mode": avatar_mode} if cinematic else {}),
        **({"narrator_avatar_mode": avatar_mode} if not cinematic and avatar_mode != "auto" else {}),
        **({"cast_voice_config": os.environ.get("ELEVENLABS_CAST_VOICE_IDS", "")}
           if script.get("presentation_profile") == "cinematic" and (voice_request or ["prod"])[0] != "trial" else {}),
        **({"motion_engine": MOTION_ENGINE_VERSION} if video_style(episode) == "2.5d" else {}),
        "episode_images": versions(episode_folder, names),
        "brand_media": versions(state_id, {"intro.mp4", "outro.mp4", "bgm.mp3"}),
        "bgm_catalog": file_digest(CATALOG_PATH),
        "bgm_library": library,
    })


def existing_preview(drive, episode_folder):
    folder = find_folder(drive, REVIEW_FOLDER, episode_folder)
    if not folder:
        return None, None
    try:
        preview = read_json(drive, MANIFEST_FILE, folder)
    except FileNotFoundError:
        return folder, None
    preview_sha = preview.get("preview_sha256")
    if preview_sha != digest({key: value for key, value in preview.items() if key != "preview_sha256"}):
        return folder, None
    files = list_file_metadata(drive, folder)
    if any(
        not files.get(name)
        or files[name]["id"] != asset["id"]
        or files[name].get("md5Checksum") != asset["md5Checksum"]
        for name, asset in preview["assets"].items()
    ):
        return folder, None
    return folder, preview


TRUE_PEAK_CEILING = -1.0
LOUDNESS_RANGE = LOUDNESS_WINDOW  # -15 to -12 LUFS; M2 masters each cut to -13.5


def check_media(path, *, short=False, brand_ranges=(), min_long_seconds=480, mastering=None):
    """Decoded media checks for one cut. ``mastering`` is the cut's ``loudness_master`` storyboard report."""
    report = json.loads(subprocess.check_output([
        "ffprobe", "-v", "error", "-show_entries", "format=duration:stream=codec_type", "-of", "json", str(path),
    ], text=True, timeout=30))
    if not {"video", "audio"}.issubset({stream["codec_type"] for stream in report["streams"]}):
        raise ValueError(f"{Path(path).name} needs playable video and audio streams.")
    duration = float(report["format"]["duration"])
    minimum, maximum = (5, 180) if short else (min_long_seconds, 20 * 60)
    if not minimum <= duration <= maximum:
        raise ValueError(f"{Path(path).name} duration {duration:.1f}s is outside {minimum}-{maximum}s.")
    decoded = subprocess.run([
        "ffmpeg", "-nostdin", "-hide_banner", "-xerror", "-i", str(path),
        "-vf", "blackdetect=d=2.5:pix_th=0.045", "-af", "silencedetect=n=-48dB:d=5",
        "-f", "null", "-",
    ], capture_output=True, text=True, check=True, timeout=600)
    black = [(float(a), float(b)) for a, b in re.findall(r"black_start:([\d.]+) black_end:([\d.]+)", decoded.stderr)]
    silence_starts = re.findall(r"silence_start: ([\d.]+)", decoded.stderr)
    silence_ends = re.findall(r"silence_end: ([\d.]+)", decoded.stderr)
    silence = [
        (float(start), float(silence_ends[i]) if i < len(silence_ends) else duration)
        for i, start in enumerate(silence_starts)
    ]

    def unexpected(intervals):
        return [
            (round(start, 2), round(end, 2)) for start, end in intervals
            if not any(start >= left - .5 and end <= right + .5 for left, right in brand_ranges)
        ]

    report = {"duration_seconds": round(duration, 2), "black_intervals_seconds": unexpected(black),
              "silence_intervals_seconds": unexpected(silence), **measure_loudness(path)}
    if isinstance(mastering, dict):
        report["loudness_master"] = {key: mastering[key] for key in MASTER_SUMMARY if key in mastering}
        report["audio_warnings"] = [*report["audio_warnings"], *mastering_warnings(mastering)]
    return report


AUDIO_WARNINGS = {
    "loudness_outside_range": "Loudness is outside −15 to −12 LUFS",
    "true_peak_above_ceiling": "True peak is above −1 dBTP",
    "clipping_risk": "The audio may clip",
    "loudness_unmeasured": "Loudness could not be measured",
    "heavy_limiting": "The limiter took more than 3 LU: the mix is peaky, listen before approving",
    "loudness_not_mastered": "Loudness mastering failed; the cut is at its mixed level",
}


def audio_summary(checks):
    """One line for the run summary: loudness, true peak and any audio warning in plain words."""
    level = checks.get("integrated_lufs")
    peak = checks.get("true_peak_dbtp")
    parts = [f"{level} LUFS" if level is not None else "loudness unmeasured",
             f"peak {peak} dBTP" if peak is not None else "peak unmeasured"]
    loss = (checks.get("loudness_master") or {}).get("limiter_loss_lu")
    if loss is not None:
        parts.append(f"limiter {loss} LU")
    warnings = [AUDIO_WARNINGS.get(row, row) for row in checks.get("audio_warnings", ())]
    return " · ".join(parts) + (f" · ⚠ {'; '.join(warnings)}" if warnings else "")


def measure_loudness(path):
    """A separate audio-only pass, so a loudness measurement failure can never fail the preview itself."""
    try:
        result = subprocess.run([
            "ffmpeg", "-nostdin", "-hide_banner", "-i", str(path), "-vn",
            "-af", "ebur128=peak=true:framelog=verbose", "-f", "null", "-",
        ], capture_output=True, text=True, check=True, timeout=300)
    except (subprocess.SubprocessError, OSError) as error:
        print(f"[Warn] Loudness was not measured for {Path(path).name} ({type(error).__name__}).", flush=True)
        return {"integrated_lufs": None, "true_peak_dbtp": None, "audio_warnings": ["loudness_unmeasured"]}
    return loudness_report(result.stderr)


def _summary_value(summary, label, unit):
    match = re.search(rf"{label}:\s+(-?[\d.]+|-inf)\s+{unit}", summary)
    return None if not match or match[1] == "-inf" else float(match[1])


def loudness_report(stderr):
    """Encoded loudness and true peak from FFmpeg's EBU R128 summary, measured after M2 mastered the cut."""
    summary = stderr.rsplit("Summary:", 1)[-1] if "Summary:" in stderr else ""
    integrated = _summary_value(summary, "I", "LUFS")
    peak = _summary_value(summary, "Peak", "dBFS")
    warnings = [] if integrated is not None or peak is not None else ["loudness_unmeasured"]
    if peak is not None and peak > TRUE_PEAK_CEILING:
        warnings.append("clipping_risk" if peak >= -0.1 else "true_peak_above_ceiling")
    if integrated is not None and not LOUDNESS_RANGE[0] <= integrated <= LOUDNESS_RANGE[1]:
        warnings.append("loudness_outside_range")
    return {"integrated_lufs": integrated, "true_peak_dbtp": peak, "audio_warnings": warnings}


def _srt_cues(path):
    cues = []
    for block in re.split(r"\n\s*\n", Path(path).read_text(encoding="utf-8").strip()):
        lines = block.strip().splitlines()
        timing = next((line for line in lines if "-->" in line), "")
        stamps = re.findall(r"(\d+):(\d+):(\d+)[,.](\d+)", timing)
        if len(stamps) == 2:
            start, end = (int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000 for h, m, sec, ms in stamps)
            cues.append((start, end, " ".join(lines[lines.index(timing) + 1:])))
    return cues


def caption_alignment(path, scenes, duration):
    """How much of the final narration the captions carry, and whether their timing fits the cut."""
    cues = _srt_cues(path)
    spoken = tuple(word for scene in scenes for word, *_ in spoken_tokens(scene["narration"]))
    shown = tuple(word for *_, text in cues for word, *_ in spoken_tokens(text))
    matched = sum(block.size for block in SequenceMatcher(None, spoken, shown, autojunk=False).get_matching_blocks())
    return {"cues": len(cues), "narration_coverage": round(matched / len(spoken), 4) if spoken else None,
            "monotonic": all(left[0] <= right[0] and left[0] < left[1] for left, right in zip(cues, cues[1:])),
            "last_end_seconds": round(cues[-1][1], 3) if cues else None,
            "within_cut": not cues or cues[-1][1] <= duration + .5}


def asset_rights(music, effects):
    """Provenance and licence of every music and effect asset heard in the cut. Missing entries need review."""
    rows = {}
    for row in effects or ():
        if isinstance(row, dict) and row.get("status") == "used":
            origin = row.get("provenance") or {}
            entry = {"kind": row.get("kind"), **{key: origin.get(key) for key in ("source", "license", "credit")}}
            if row.get("prompt"):
                # Custom sounds show what was asked for and who supplied it, so the reviewer can check the fit.
                entry.update(prompt=row["prompt"], provider=origin.get("provider"))
            rows.setdefault((entry["kind"], entry["source"]), entry)
    music = music or {}
    missing = [row["kind"] for row in rows.values() if not row["license"] or not row["source"]]
    if not music.get("source"):
        missing.append("background_music")
    return {"music": {key: music.get(key) for key in ("source", "filename", "credit")},
            "effects": list(rows.values()), "missing": missing}


def build_storyboard(scenes, directory):
    directory = Path(directory)
    timing = directory / STORYBOARD_FILE
    shots = json.loads(timing.read_text(encoding="utf-8"))["shots"] if timing.is_file() else []
    first_asset = {}
    for shot in shots:
        first_asset.setdefault(shot["scene_id"], shot["asset"])
    columns, tile_width, tile_height = 4, 320, 210
    board = Image.new("RGB", (columns * tile_width, ((len(scenes) + columns - 1) // columns) * tile_height),
                      color="#15131a")
    draw = ImageDraw.Draw(board)
    for index, scene in enumerate(scenes):
        x, y = (index % columns) * tile_width, (index // columns) * tile_height
        name = scene.get("image_file", f"scene_{index + 1:03d}.jpg")
        with Image.open(directory / first_asset.get(scene["scene_id"], name)) as picture:
            board.paste(ImageOps.fit(picture.convert("RGB"), (304, 171)), (x + 8, y + 8))
        draw.text((x + 8, y + 187), f"{scene['scene_id']:02d}  {scene['chapter'][:36]}", fill="white")
    output = Path(directory) / "storyboard.jpg"
    board.save(output, quality=86)
    return output


def build_mobile_thumbnail(path, directory):
    output = Path(directory) / MOBILE_THUMBNAIL
    with Image.open(path) as picture:
        height = max(1, round(picture.height * 160 / picture.width))
        preview = picture.convert("RGB").resize((160, height), Image.Resampling.LANCZOS)
        preview.save(output, quality=90, optimize=True)
    return output


def set_preview_digest(preview):
    preview["preview_sha256"] = digest({key: value for key, value in preview.items() if key != "preview_sha256"})
    return preview


def preview_with_title(preview, option):
    metadata = preview["metadata"]
    return set_preview_digest({
        **preview,
        "metadata": {
            **metadata,
            "long": {**metadata["long"], "title": option["title"]},
            "packaging": {**metadata["packaging"], "selected_title_id": option["id"]},
        },
    })


def preview_for_approval(preview, code):
    if not preview or not code:
        return None
    if code == preview["preview_sha256"]:
        return preview
    for option in preview["metadata"].get("packaging", {}).get("title_options", []):
        candidate = preview_with_title(preview, option)
        if code == candidate["preview_sha256"]:
            return candidate
    return None


def save_approval_options(drive, folder, preview):
    options = preview["metadata"].get("packaging", {}).get("title_options", [])
    if options:
        upsert_json(drive, APPROVAL_OPTIONS_FILE, {
            "preview_sha256": preview["preview_sha256"],
            "titles": [{"title": item["title"], "code": preview_with_title(preview, item)["preview_sha256"]}
                       for item in options],
        }, folder)


def preview_asset(drive, folder, name, path, cached):
    checksum = file_digest(path)
    asset = cached if cached.get("md5Checksum") == checksum else upload_review_asset(
        drive, name, path, MEDIA_TYPES[name], folder, cached.get("id"),
    )
    if asset.get("md5Checksum") != checksum:
        raise ValueError(f"Drive checksum mismatch for {name}.")
    return {key: asset[key] for key in ("id", "md5Checksum")}


def refresh_preview_packaging(drive, folder, preview, packaging):
    """Refresh an unapproved package using its checksummed full-size artwork."""
    if preview["metadata"].get("packaging") == packaging and MOBILE_THUMBNAIL in preview["assets"]:
        return preview
    assets = dict(preview["assets"])
    if MOBILE_THUMBNAIL not in assets:
        with tempfile.TemporaryDirectory(prefix="foliocase_packaging_") as directory:
            thumbnail = download_preview_asset(drive, preview, "thumbnail.jpg", directory)
            mobile = build_mobile_thumbnail(thumbnail, directory)
            cached = list_file_metadata(drive, folder).get(MOBILE_THUMBNAIL, {})
            assets[MOBILE_THUMBNAIL] = preview_asset(drive, folder, MOBILE_THUMBNAIL, mobile, cached)
    updated = set_preview_digest({
        **preview, "assets": assets, "metadata": {**preview["metadata"], "packaging": packaging},
    })
    upsert_json(drive, MANIFEST_FILE, updated, folder)
    save_approval_options(drive, folder, updated)
    return updated


def save_preview(drive, episode_folder, episode, source, media, metadata, qa):
    if episode.get("creator_edit_id"):
        metadata = {**metadata, "creator_edit_id": episode["creator_edit_id"]}
    folder = get_or_create_folder(drive, REVIEW_FOLDER, episode_folder)
    files = list_file_metadata(drive, folder)
    assets = {name: preview_asset(drive, folder, name, path, files.get(name, {})) for name, path in media.items()}
    preview = set_preview_digest({
        "episode_id": episode["episode_id"], "source_sha256": source, "assets": assets,
        "metadata": metadata, "media_checks": qa,
    })
    upsert_json(drive, "script.json", episode["script"], folder)
    with suppress(FileNotFoundError):
        plan = episode["script"].get("format_outline") or read_json(
            drive, "script_progress.json", episode_folder).get("passes", {}).get("outline", {}).get("result")
        if plan:
            upsert_json(drive, "outline.json", plan, folder)
    with suppress(FileNotFoundError):
        upsert_json(drive, REVIEW_FILE, read_json(drive, REVIEW_FILE, episode_folder), folder)
    upsert_json(drive, MANIFEST_FILE, preview, folder)
    save_approval_options(drive, folder, preview)
    announce_preview(folder, preview)


def announce_preview(folder, preview):
    url = f"https://drive.google.com/drive/folders/{folder}"
    preview_sha = preview["preview_sha256"]
    warnings = (preview.get("metadata", {}).get(TAKELAB_METADATA) or {}).get("creator_review", [])
    for warning in warnings:
        print(f"[TakeLab] Check before approving: {warning}", flush=True)
    print(f"Preview ready for {preview['episode_id']}. Review {url} and use approval code {preview_sha}.", flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"### Review {preview['episode_id']}\n\n[Open the preview package in Drive]({url})", file=summary)
            if warnings:
                print("\n### TakeLab checks before approval", file=summary)
                for warning in warnings:
                    print(f"- {html.escape(warning)}", file=summary)
            print(f"\nApproval code\n\n`{preview_sha}`", file=summary)
            if MOBILE_THUMBNAIL in preview["assets"]:
                thumbnail = preview["assets"][MOBILE_THUMBNAIL]["id"]
                print(f"\n### Title and thumbnail\n\n[Open the 160 px thumbnail](https://drive.google.com/file/d/{thumbnail}/view)",
                      file=summary)
                print("\nCheck mobile readability, the focal subject, and whether the title matches the picture.", file=summary)
                title = html.escape(preview["metadata"]["long"]["title"])
                print(f"\n- **Current title** <code>{title}</code> · `{preview_sha}`", file=summary)
                for option in preview["metadata"]["packaging"]["title_options"]:
                    approved = preview_with_title(preview, option)
                    title = html.escape(option["title"])
                    print(f"- **{TITLE_STYLES[option['id']]}** <code>{title}</code> · "
                          f"`{approved['preview_sha256']}`", file=summary)
            runtime = preview["metadata"].get("duration")
            if runtime:
                target = (f"target {runtime['target_minutes']} min" if "target_minutes" in runtime
                          else f"minimum {runtime['min_seconds']} seconds")
                print(f"\n{runtime['profile']} · {target} · "
                      f"rendered {runtime['duration_seconds'] / 60:.2f} min · tempo {runtime['pace']:.3f}×", file=summary)
            for name, checks in preview["media_checks"].items():
                audio = f" · {audio_summary(checks)}" if "audio_warnings" in checks else ""
                print(f"\n- {name} · {checks['duration_seconds']} seconds · "
                      f"black {checks['black_intervals_seconds']} · silence {checks['silence_intervals_seconds']}"
                      f"{audio}", file=summary)


def download_preview_asset(drive, preview, name, directory):
    asset = preview["assets"][name]
    path = str(Path(directory) / name)
    download_file(drive, asset["id"], path)
    if file_digest(path) != asset["md5Checksum"]:
        raise ValueError(f"Reviewed asset {name} changed. Create a new preview.")
    return path


def story_scorecard(script, long_board, short_board):
    """Give the reviewer playback anchors without grading subjective quality automatically."""
    long_turns = [turn for scene in long_board.get("performance", ()) for turn in scene["measured_turns"]]
    dialogue = next((turn for turn in long_turns
                     if turn.get("intended_speaker", turn.get("speaker")) != "narrator"), {})
    opening = next(iter(long_turns), {})
    close = next((row for row in long_board.get("brand", ()) if row["type"] == "outro"), {})
    action = next((row for row in long_board.get("sound_effects", ()) if row["status"] == "used"), {})
    pictures = long_board.get("shots", ())
    fallbacks = [row for row in pictures if row.get("fallback_reason")]
    holds = [row for row in pictures if row["end_seconds"] - row["start_seconds"] >= 15]
    long_disclosure = next((row for row in long_board.get("context_labels", ())
                            if row.get("origin") == "story_disclosure"), {})
    short_disclosure = next((row for row in short_board.get("context_labels", ())
                             if row.get("origin") == "story_disclosure"), {})

    def item(question, row=None, **data):
        return {"question": question, "timestamp_seconds": (row or {}).get("start_seconds"),
                "decision": None, "observation": "", **data}

    treatment = FORMATS.get(script.get("content_format"))
    outline = script.get("format_outline") or {}
    language = script.get("spoken_language")
    if treatment and not opening:
        opening = next(iter(pictures), {})
    return {
        "hook": item("Does the opening fit the intended audience and format?" if treatment else
                     "Did the story create and answer a specific reason to keep watching?", opening,
                     strategy=script.get("hook_strategy"),
                     promise=outline.get("promise") or script.get("story_spine", {}).get("question")),
        "story_clarity": item(treatment.review if treatment else
                              "Can a first-time listener explain the problem, decision and payoff?", opening),
        **({"creator_review": item(script["format_review_question"], opening)}
           if script.get("format_review_question") else {}),
        "narrator": item("Do emphasis, pace, weight and pauses fit the moment?", opening),
        "character_voices": item("Can a listener follow the distinct voices on phone speakers?", dialogue,
                                 fallbacks=[row for scene in long_board.get("performance", ())
                                            for row in scene.get("voice_fallbacks", ())]),
        "voice_joins": item("Are changes of speaker and scene comfortable to hear?", dialogue),
        "visual_relevance": item("Does the frame follow the spoken beat?", (fallbacks or holds or list(pictures) or [{}])[0],
                                 holds=holds, fallbacks=fallbacks),
        "sound": item("Do the room and action sounds support intelligible speech?", action),
        "language": item(f"Is the spoken language ({language}) natural and easy to follow?" if language else
                         "Is the Hindi easy to follow aloud?", opening),
        "tone_and_colour": item("Does each shot's light and mood fit its setting?", next(iter(pictures), {})),
        "length": item("Does the final cut keep the needed context and dialogue?", close),
        "ending": item("Does the final line have room to land before the invitation?" if treatment else
                       "Does the emotional payoff land before the invitation?", close,
                       invitation=script.get("ending_invitation")),
        "integrity": item("Are original examples disclosed and material factual claims supported?",
                          long_disclosure, short_disclosure_seconds=short_disclosure.get("start_seconds")),
        **story_items(script, item, opening, pictures),
    }


def story_items(script, item, opening, pictures):
    """Genre questions and Story Bible continuity checks. Absent for drafts without a story profile."""
    if not script.get("story_bible"):
        return {}
    fallbacks = [row for row in pictures if row.get("fallback_reason")]
    unplaced = {scene["scene_id"]: scene["unplaced_shot_ids"] for scene in script["scenes"]
                if scene.get("unplaced_shot_ids")}
    rendered = {(row.get("scene_id"), row.get("intent_id")) for row in pictures if row.get("intent_id")}
    # A planned action that never reached the cut is reported, not silently replaced by a crop.
    missing = [{"scene_id": scene["scene_id"], "shot_id": shot["shot_id"], "action": shot["action"]}
               for scene in script["scenes"] for shot in scene.get("shot_plan", [])
               if pictures and (scene["scene_id"], shot["shot_id"]) not in rendered]
    items = {"story_continuity": item(
        "Do faces, wardrobe, props, locations and time of day stay consistent unless the story changes them?",
        (fallbacks or list(pictures) or [{}])[0], fallbacks=fallbacks, unplaced_shots=unplaced,
        missing_actions=missing, cast=[row["id"] for row in script["story_bible"]["characters"]])}
    if script.get("dialogue_voice_note"):
        items["dialogue_voices"] = item(script["dialogue_voice_note"], opening)
    if script.get("short_plan"):
        items["standalone_short"] = item("Would a viewer who has not seen the Long understand and enjoy this Short?",
                                         roles=[beat["role"] for beat in script["short_plan"]["beats"]])
    for index, question in enumerate(review_questions(script.get("story_profile")), 1):
        items[f"genre_{index:02d}"] = item(question, opening)
    return items
