"""Approve and release previews, record upload receipts and archive episodes."""

from datetime import datetime, timezone
import os
from pathlib import Path
import tempfile

from googleapiclient.http import MediaFileUpload

from foliocase.channel.series import promote_release
from foliocase.publishing.series_playlist import add_to_series_playlist, link_short_to_long, with_series_links
from foliocase.audio.media_mix import CINEMATIC_SFX_VERSION
from foliocase.drafting import cinematic
from foliocase.channel.categories import category_label
from foliocase.channel.channel_profile import needs_preview, publication_mode, upload_profile, verify_youtube_channel
from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import (
    find_folder, get_drive_service, get_youtube_service, move_folder, read_json, upsert_bytes, upsert_json,
)
from foliocase.channel.episode_queue import episode_matches
from foliocase.publishing import production_review as review
from foliocase.publishing.publish_metadata import (
    ELEVENLABS_TITLE_CREDIT, UPLOAD_TITLE_LIMIT, get_or_create_playlist, long_title_suffix,
    preview_packaging,
)
from foliocase.publishing.publishing_schedule import next_long_slot, policy, short_slot, timestamp
from foliocase.pipeline.render_queue import m2_input, preview_only, work_ahead_candidates, work_ahead_enabled
from foliocase.audio.voice_catalog import CATALOG_PATH
from foliocase.publishing.youtube_captions import CAPTIONS_FILE, attach_hinglish
from foliocase.video.video_style import STYLES, channel_default, pin_video_style, releasing, video_style


def record_narration(receipt, output, voice, levels):
    receipt.setdefault("narration", {})[output] = voice
    if levels is not None:
        receipt.setdefault("audio_mix", {})[output] = levels
    if output == "long":
        receipt["voice_provider"] = voice["provider"]
        if voice["provider"] == "elevenlabs":
            receipt["elevenlabs_voice_id"] = voice["voice"]
            receipt["elevenlabs_model"] = voice["model"]


def upload_video(youtube, path, title, description, tags, publish_at, *, music_credit="",
                 category_id="27", language="hi", made_for_kids=False):
    if music_credit:
        credit_block = f"\n\nMusic credits\n{music_credit}"
        description = description[:4900 - len(credit_block)].rstrip() + credit_block
    body = {
        "snippet": {
            "title": title[:UPLOAD_TITLE_LIMIT], "description": description[:4900], "tags": tags[:15],
            "categoryId": category_id, "defaultLanguage": language,
        },
        "status": {
            "privacyStatus": "private", "publishAt": publish_at, "selfDeclaredMadeForKids": made_for_kids,
            "containsSyntheticMedia": True,
        },
    }
    media = MediaFileUpload(path, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
    request = youtube.videos().insert(part="snippet,status", body=body, media_body=media)
    response = None
    while response is None:
        _, response = request.next_chunk(num_retries=3)
    return response["id"]


def add_long_video_details(youtube, receipt, thumbnail, srt, category, *, profile=None):
    video_id = receipt["youtube_video_id"]
    try:
        youtube.thumbnails().set(
            videoId=video_id, media_body=MediaFileUpload(thumbnail, mimetype="image/jpeg"),
        ).execute()
    except Exception as error:
        print(f"[Warn] Custom thumbnail skipped: {error}")
        thumbnail_status = "failed"
    else:
        thumbnail_status = "set"
    if "packaging" in receipt:
        receipt["packaging"]["thumbnail_status"] = thumbnail_status
    try:
        language = (profile or {}).get("youtube_language", "hi")
        attach_hinglish(youtube, receipt, srt, **({"language": language} if language != "hi" else {}))
    except Exception as error:
        print(f"[Warn] Captions upload skipped: {error}")
    else:
        if receipt.get("captions", {}).get("status") == "attached":
            print(f"Hinglish captions attached to saved video {video_id}.", flush=True)
    try:
        channel = (profile or {}).get("channel_name", "FolioCase")
        playlist = get_or_create_playlist(youtube, f"{channel} — {category_label(category)}",
                                          **({"channel_name": channel} if profile else {}))
        youtube.playlistItems().insert(
            part="snippet",
            body={"snippet": {"playlistId": playlist, "resourceId": {"kind": "youtube#video", "videoId": video_id}}},
        ).execute()
    except Exception as error:
        print(f"[Warn] Playlist insert skipped: {error}")


def announce_short_release(receipt):
    long_id, short_id = receipt["youtube_video_id"], receipt["short_video_id"]
    print(f"Short {short_id} scheduled for {receipt['short_publish_at']}; related long video {long_id}.", flush=True)
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    try:
        with open(summary_path, "a", encoding="utf-8") as summary:
            print("\n### Shorts Related Video\n", file=summary)
            print(f"- Long target [`{long_id}`](https://www.youtube.com/watch?v={long_id}) · "
                  f"scheduled {receipt['publish_at']}", file=summary)
            print(f"- Short [`{short_id}`](https://studio.youtube.com/video/{short_id}/edit) · "
                  f"scheduled {receipt['short_publish_at']}", file=summary)
            print("\nOnce the long video is public or unlisted, add it as the Short’s Related Video in Studio. "
                  "Verify the target before the Short goes public. After verifying, you can add "
                  "“पूरा एपिसोड इस शॉर्ट के Related Video में देखिए।” to the Short description.", file=summary)
    except OSError as error:
        print(f"[Warn] Could not write the Shorts release summary ({type(error).__name__}).", flush=True)


def finalize_episode(drive, state_id, episode, folder_id, buffer_id, archive_id):
    history_data = read_json(drive, "history.json", state_id)
    uploaded = history_data.setdefault("uploaded", [])
    if not any(record.get("episode_id") == episode["episode_id"] for record in uploaded):
        uploaded.append({
            "episode_id": episode["episode_id"], "book_id": episode["book_id"], "book_title": episode["book_title"],
            "part": episode.get("part", 1), "category": episode["category"],
            "selection_theme": (episode.get("selection") or {}).get("theme"),
            **({"content_profile": episode["content_profile"]} if episode.get("content_profile") else {}),
            **episode["youtube_upload"],
        })
        upsert_json(drive, "history.json", history_data, state_id)

    books_data = read_json(drive, "books.json", state_id)
    for book in books_data.get("queue", []):
        if book["id"] == episode["book_id"]:
            parts_total = book.get("parts_total", 1)
            book["parts_done"] = max(book.get("parts_done", 0), episode.get("part", 1))
            if book.get("status") != "published":
                uploaded_all = all(
                    any(episode_matches(record, book["id"], book["title"], part) for record in uploaded)
                    for part in range(1, parts_total + 1)
                )
                if uploaded_all:
                    book["status"] = "published"
                else:
                    book["status"] = "buffered" if book["parts_done"] >= parts_total else "pending"
            upsert_json(drive, "books.json", books_data, state_id)
            break
    try:
        # Recurring characters get their canonical portraits only from a released, approved episode.
        promote_release(drive, episode, folder_id)
    except Exception as error:
        print(f"[Warn] Series portraits were not promoted ({type(error).__name__}). M3 retries from the archive; "
              "later series episodes wait for it.",
              flush=True)
    move_folder(drive, folder_id, buffer_id, archive_id)
    print(f"Archived {episode['episode_id']} and updated Drive state.")


def release_preview(drive, inputs, preview, *, review_folder=None):
    state_id, buffer_id, archive_id, brand, (episode_folder, episode) = inputs
    if preview_only():
        raise ValueError("This run can only save a Drive preview.")
    if publication_mode(brand) == "private":
        raise ValueError("The channel is configured for private previews.")
    fields = upload_profile(episode)
    if fields and any(any(preview["metadata"][cut].get(key) != value for key, value in fields.items())
                      for cut in ("long", "short")):
        raise ValueError("The preview does not match the episode’s declared upload settings.")
    cost.cache_hit("preview")
    receipt = episode.setdefault("youtube_upload", {})
    music_mix = preview["metadata"].get("background_music_mix") or {}
    voice = preview["metadata"].get("narration") or {}
    levels = preview["metadata"].get("audio_mix") or {}
    with tempfile.TemporaryDirectory(prefix="foliocase_release_") as directory:
        paths = {
            name: review.download_preview_asset(drive, preview, name, directory)
            for name in ("episode.mp4", "thumbnail.jpg", "captions.srt", "short.mp4")
            if name in preview["assets"] and (name == "short.mp4" or not receipt.get("youtube_video_id"))
        }
        youtube = get_youtube_service()
        pinned = verify_youtube_channel(youtube, brand, receipt.get("youtube_channel_id"))
        if pinned:
            receipt["youtube_channel_id"] = pinned
        # Persist the approval before uploading so a later run can retry the same package.
        if review_folder and receipt.get("approved_preview_sha256") != preview["preview_sha256"]:
            upsert_json(drive, review.APPROVED_MANIFEST_FILE, preview, review_folder)
        receipt["approved_preview_sha256"] = preview["preview_sha256"]
        if not receipt.get("youtube_video_id"):
            receipt["packaging"] = {
                "title": preview["metadata"]["long"]["title"],
                "title_id": preview["metadata"].get("packaging", {}).get("selected_title_id", "default"),
                "thumbnail_md5": preview["assets"]["thumbnail.jpg"]["md5Checksum"],
                **({"thumbnail_style": preview["metadata"]["thumbnail_style"]}
                   if preview["metadata"].get("thumbnail_style") else {}),
                "thumbnail_drive_id": preview["assets"]["thumbnail.jpg"]["id"],
                "thumbnail_status": "pending",
            }
            receipt["background_music"] = preview["metadata"].get("background_music")
            if review.TAKELAB_METADATA in preview["metadata"]:
                receipt[review.TAKELAB_METADATA] = preview["metadata"][review.TAKELAB_METADATA]
            if preview["metadata"].get("audio_signature"):
                receipt["audio_signature"] = preview["metadata"]["audio_signature"]
            if "sound_effects" in preview["metadata"]:
                receipt["sound_effects"] = preview["metadata"]["sound_effects"]
            if "duration" in preview["metadata"]:
                receipt["duration"] = preview["metadata"]["duration"]
            if "long" in music_mix:
                receipt.setdefault("background_music_mix", {})["long"] = music_mix["long"]
            receipt["voice_provider"] = preview["metadata"]["voice_provider"]
            if preview["metadata"].get("elevenlabs_voice_id"):
                receipt["elevenlabs_voice_id"] = preview["metadata"]["elevenlabs_voice_id"]
            if preview["metadata"].get("cinematic_cast_voices"):
                receipt["cinematic_cast_voices"] = preview["metadata"]["cinematic_cast_voices"]
            if "long" in voice:
                record_narration(receipt, "long", voice["long"], levels.get("long"))
        upsert_json(drive, "episode.json", episode, episode_folder)
        now = datetime.now(timezone.utc)
        if not receipt.get("youtube_video_id"):
            publish_at = timestamp(next_long_slot(brand, read_json(drive, "history.json", state_id), now))
            upsert_bytes(drive, CAPTIONS_FILE, Path(paths[CAPTIONS_FILE]).read_bytes(), "application/x-subrip", episode_folder)
            profile = episode.get("content_profile")
            video_id = upload_video(youtube, paths["episode.mp4"], publish_at=publish_at,
                                    **with_series_links(preview["metadata"]["long"], drive, profile, receipt, "long"))
            receipt.update(youtube_video_id=video_id, publish_at=publish_at, captions={"status": "pending"},
                           short_delay_hours=policy(brand)[2].total_seconds() / 3600)
            upsert_json(drive, "episode.json", episode, episode_folder)
            print(f"Uploaded approved long video {video_id}. Scheduled for {publish_at}.", flush=True)
            add_long_video_details(youtube, receipt, paths["thumbnail.jpg"], paths[CAPTIONS_FILE], episode["category"],
                                   **({"profile": profile} if profile else {}))
            add_to_series_playlist(youtube, drive, receipt, profile, episode["episode_id"])
            upsert_json(drive, "episode.json", episode, episode_folder)

        short_publish_at = timestamp(short_slot(brand, receipt["publish_at"], datetime.now(timezone.utc),
                                                 delay_hours=receipt.get("short_delay_hours")))
        short_id = upload_video(youtube, paths["short.mp4"], publish_at=short_publish_at,
                                **with_series_links(preview["metadata"]["short"], drive, episode.get("content_profile"),
                                                    receipt, "short", link_short=link_short_to_long(brand)))
        if "short" in music_mix:
            receipt.setdefault("background_music_mix", {})["short"] = music_mix["short"]
        if "short" in voice:
            record_narration(receipt, "short", voice["short"], levels.get("short"))
        receipt.update(short_video_id=short_id, short_publish_at=short_publish_at, short_status="uploaded")
        add_to_series_playlist(youtube, drive, receipt, episode.get("content_profile"), episode["episode_id"], cut="short")
        episode["status"] = "uploaded"
        upsert_json(drive, "episode.json", episode, episode_folder)
        announce_short_release(receipt)
        finalize_episode(drive, state_id, episode, episode_folder, buffer_id, archive_id)


def pending_review(drive, inputs, approval_code="", *, takelab_variant=None, takelab_export=False, takelab_native=False):
    state_id, buffer_id, archive_id, brand, (episode_folder, episode) = inputs
    receipt = episode.get("youtube_upload", {})
    forced_preview = preview_only()
    if (takelab_variant is not None or takelab_export or takelab_native) and not forced_preview:
        raise ValueError("TakeLab changes require Drive Preview mode.")
    if forced_preview and (approval_code or receipt.get("youtube_video_id") or receipt.get("approved_preview_sha256")
                           or receipt.get("short_status") in {"uploaded", "failed"}):
        raise ValueError("Drive Preview requires an episode without a saved release or approval.")
    if receipt.get("short_status") in {"uploaded", "failed"}:
        if approval_code:
            raise ValueError("This episode has already finished uploading.")
        finalize_episode(drive, state_id, episode, episode_folder, buffer_id, archive_id)
        return False, None

    private = forced_preview or publication_mode(brand) == "private"
    if private and approval_code:
        raise ValueError("The channel is configured for private previews.")
    if private and receipt.get("youtube_video_id"):
        print("Short release is paused while the channel is in private preview mode.", flush=True)
        return False, None
    folder, preview = review.existing_preview(drive, episode_folder)
    # The channel's video style is pinned before the first preview's fingerprint (docs/VIDEO_STYLE.md).
    if pin_video_style(episode, brand, has_preview=bool(preview)):
        upsert_json(drive, "episode.json", episode, episode_folder)
        print(f"Video style for this episode: {episode['video_style']} (channel default, pinned before the preview).",
              flush=True)
    approved = None if private else receipt.get("approved_preview_sha256")
    voice_request = preview["metadata"].get("voice_request") if preview and (approval_code or approved) else None
    avatar_mode = preview["metadata"].get("requested_avatar") if preview and (approval_code or approved) else None
    source = review.preview_source(drive, episode_folder, state_id, episode, brand, voice_request=voice_request,
                                   **({"avatar_mode": avatar_mode} if avatar_mode else {}))
    if takelab_export:
        return True, source
    video = video_style(episode) == "video"
    if video and takelab_native:
        raise ValueError("Choose Image or 2.5D in Buffer before building a native preview.")
    selected = episode.get(review.TAKELAB_SELECTION)
    requested = None if takelab_native else (takelab_variant if takelab_variant is not None else selected)
    current = preview and preview["source_sha256"] == source
    if current:
        current = (not video or bool(requested)) and preview["metadata"].get(review.TAKELAB_METADATA) == requested
        if (takelab_variant is not None or takelab_native) and selected != requested:
            current = False
        if (video and os.getenv("TAKELAB_DAILY_FULL_EPISODE") == "true" and not (approval_code or approved)
                and not receipt.get("youtube_video_id") and takelab_variant is None):
            current = current and (requested or {}).get("coverage") == "long_and_short"
    if current and not (approval_code or approved):
        catalog_checksum = preview["metadata"].get("voice_catalog_checksum")
        if catalog_checksum:
            current = catalog_checksum == review.file_digest(CATALOG_PATH)
        uses_sfx = cinematic.enabled(episode["script"]) or episode.get("production_plan") or preview["metadata"].get("sound_effects")
        if uses_sfx and preview["metadata"].get("cinematic_sfx_version") != CINEMATIC_SFX_VERSION:
            current = False
    if approved:
        uploaded_long = receipt.get("youtube_video_id")
        approved_preview = review.preview_for_approval(preview, approved)
        if approved_preview and (current or uploaded_long):
            if approval_code and approval_code != approved:
                raise ValueError("Approval code differs from this episode's saved approval.")
            release_preview(drive, inputs, approved_preview, review_folder=folder)
            return False, None
        if uploaded_long:
            raise ValueError("The approved Short changed after the long upload. Restore the reviewed files to resume.")
        if approval_code or selected:
            raise ValueError("The approved preview changed. Run M2 with a blank approval code to rebuild it.")
        del receipt["approved_preview_sha256"]
        upsert_json(drive, "episode.json", episode, episode_folder)

    approved_preview = review.preview_for_approval(preview, approval_code) if current else None
    if approval_code and not approved_preview:
        raise ValueError("Approval code is stale or belongs to another episode. Run M2 with a blank approval code.")
    if selected and not current and takelab_variant is None and not takelab_native and not video:
        raise ValueError("The selected TakeLab preview is stale or incomplete. Rebuild it in Drive Preview or select native playback.")
    if current and "thumbnail.jpg" in preview["assets"] and approved_preview is not preview:
        default_title = preview["metadata"]["long"]["title"]
        credit_suffix = long_title_suffix(brand, ELEVENLABS_TITLE_CREDIT)
        title_credit = ELEVENLABS_TITLE_CREDIT if default_title.endswith(credit_suffix) else ""
        packaging = preview_packaging(drive, episode_folder, episode, brand, default_title, title_credit)
        if approved_preview:
            if preview["metadata"]["packaging"] != packaging:
                raise ValueError("Title options changed. Run M2 with a blank approval code for fresh codes.")
        else:
            preview = review.refresh_preview_packaging(drive, folder, preview, packaging)
    if approved_preview:
        release_preview(drive, inputs, approved_preview, review_folder=folder)
        return False, None
    if current:
        cost.cache_hit("preview")
        review.announce_preview(folder, preview)
        return False, None
    return True, source


def takelab_wanted(drive, episode_folder, episode, brand):
    """True for a Video (TakeLab) episode: pinned, or the channel default before its first preview."""
    if video_style(episode) == "video":
        return True
    if episode.get("video_style") not in STYLES and not releasing(episode) and channel_default(episode, brand) == "video":
        _, preview = review.existing_preview(drive, episode_folder)
        return not preview
    return False


def prepare_ahead(drive):
    """On a scheduled day without a posting slot, advance the next animated episode with that day's free allowances.

    Only Video (TakeLab) episodes qualify: they take several days of free image quota, and their hosted job saves a
    Drive Preview, never a release. The first one in posting order whose preview is missing or stale is chosen.
    """
    if not work_ahead_enabled() or os.environ.get("FOLIOCASE_TAKELAB_DAILY") != "true":
        return None, None
    for inputs in work_ahead_candidates(drive, find_folder):
        brand, (episode_folder, episode) = inputs[-2:]
        if releasing(episode) or not takelab_wanted(drive, episode_folder, episode, brand):
            continue
        try:
            render, source = pending_review(drive, inputs)
        except ValueError as error:
            print(f"Work ahead skips {episode['episode_id']}: {error}", flush=True)
            continue
        if render:
            cost.bind(episode["episode_id"], drive, episode_folder)
            print(f"Working ahead on {episode['episode_id']}: its posting slot is not due yet, so today's free "
                  "allowances advance its animated preview.", flush=True)
            return inputs, source
    return None, None


def review_preflight(approval_code):
    recovery = bool(os.environ.get("TAKELAB_RETRY_SCENE") or os.environ.get("TAKELAB_RECOVER_HELD"))
    if recovery and (not preview_only() or approval_code or not os.environ.get("FOLIOCASE_M2_EPISODE", "").strip()):
        raise ValueError("Choose a buffered episode in Drive Preview for keyframe recovery.")
    drive = get_drive_service()
    inputs = m2_input(drive, find_folder)
    if not inputs and approval_code:
        raise ValueError("No eligible buffered episode for this approval code.")
    render = False
    takelab = False
    source = None
    ahead, ahead_source = prepare_ahead(drive) if not inputs and not (approval_code or recovery) else (None, None)
    if ahead:
        inputs, render, takelab, source = ahead, True, True, ahead_source
    elif inputs:
        brand, (episode_folder, episode) = inputs[-2:]
        receipt = episode.get("youtube_upload") or {}
        takelab = takelab_wanted(drive, episode_folder, episode, brand)
        configured_review = (takelab or preview_only() or episode.get(review.TAKELAB_SELECTION) or needs_preview(brand, episode)
                             or review.review_required() or review.review_voice_fallback())
        continuing = receipt.get("youtube_video_id") and not receipt.get("approved_preview_sha256")
        takelab = bool(takelab and not continuing)
        if approval_code or receipt.get("approved_preview_sha256") or (
            configured_review and (not continuing or preview_only() or publication_mode(brand) == "private")
        ):
            render, source = pending_review(drive, inputs, approval_code)
        else:
            render = True
        if render and takelab and os.environ.get("FOLIOCASE_TAKELAB_DAILY") != "true":
            raise ValueError("Video requires the hosted TakeLab motion setup and FOLIOCASE_TAKELAB_DAILY=true.")
        if not render and not (approval_code or recovery):
            # The due episode is waiting (for approval, say): use the day for the next animated episode instead.
            ahead, ahead_source = prepare_ahead(drive)
            if ahead:
                inputs, render, takelab, source = ahead, True, True, ahead_source
    if recovery and not (render and takelab and source):
        raise ValueError("Keyframe recovery needs a buffered Video episode with a pending animated preview.")
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as output:
            print(f"render={'true' if render else 'false'}", file=output)
            if render:
                print(f"episode_id={inputs[-1][1]['episode_id']}", file=output)
                if takelab:
                    print("takelab_requested=true", file=output)
                    print(f"takelab_source={source}", file=output)
