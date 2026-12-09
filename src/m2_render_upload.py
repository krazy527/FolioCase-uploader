import asyncio
import json
import os
import shutil
import subprocess
import tempfile
import textwrap
from datetime import datetime, timedelta, timezone
import edge_tts
from googleapiclient.http import MediaFileUpload
from PIL import Image, ImageDraw, ImageFont
from drive_utils import (
    download_file,
    get_drive_service,
    get_or_create_folder,
    get_youtube_service,
    list_files_in_folder,
    list_subfolders,
    move_folder,
    read_json,
    upsert_json,
)

FONT_BOLD_PATH = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def format_srt_time(seconds):
    ms = int(round(seconds * 1000))
    hrs, rem = divmod(ms, 3_600_000)
    mins, rem = divmod(rem, 60_000)
    secs, millis = divmod(rem, 1000)
    return f"{hrs:02d}:{mins:02d}:{secs:02d},{millis:03d}"


def format_chapter_time(seconds):
    total_sec = int(seconds)
    mins, secs = divmod(total_sec, 60)
    hrs, mins = divmod(mins, 60)
    if hrs > 0:
        return f"{hrs}:{mins:02d}:{secs:02d}"
    return f"{mins:02d}:{secs:02d}"


def get_audio_duration(mp3_path):
    out = subprocess.check_output(
        [
            "ffprobe",
            "-v",
            "error",
            "-show_entries",
            "format=duration",
            "-of",
            "default=noprint_wrappers=1:nokey=1",
            mp3_path,
        ],
        text=True,
    )
    return max(1.0, float(out.strip()))


async def synthesize_all_scenes(scenes, voice_cfg, work_dir):
    voice_id = voice_cfg.get("voice_id", "hi-IN-MadhurNeural")
    rate = voice_cfg.get("rate", "+4%")
    pitch = voice_cfg.get("pitch", "-2Hz")

    audio_paths = []
    for idx, scene in enumerate(scenes, start=1):
        mp3_path = os.path.join(work_dir, f"scene_{idx:03d}.mp3")
        text = scene.get("narration", "").strip() or "..."
        comm = edge_tts.Communicate(text=text, voice=voice_id, rate=rate, pitch=pitch)
        await comm.save(mp3_path)
        audio_paths.append(mp3_path)
        print(f"Synthesized TTS {idx}/{len(scenes)}")
    return audio_paths


def render_scene_clip(img_path, mp3_path, clip_path, duration, zoom_in=True):
    fps = 24
    total_frames = max(24, int(round(duration * fps)))
    if zoom_in:
        zoom_expr = "min(zoom+0.0005,1.12)"
    else:
        zoom_expr = "max(1.12-0.0005*on,1.0)"

    vf = (
        f"scale=1920:1080,"
        f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)':"
        f"d={total_frames}:s=1280x720:fps={fps},"
        f"format=yuv420p"
    )

    cmd = [
        "ffmpeg",
        "-y",
        "-loop",
        "1",
        "-t",
        f"{duration:.3f}",
        "-i",
        img_path,
        "-i",
        mp3_path,
        "-vf",
        vf,
        "-af",
        "apad=pad_dur=0.35",
        "-t",
        f"{duration:.3f}",
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "22",
        "-c:a",
        "aac",
        "-b:a",
        "128k",
        "-ar",
        "44100",
        "-ac",
        "2",
        clip_path,
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def build_noir_thumbnail(base_path, out_path, book_title, category):
    img = Image.open(base_path).convert("RGBA").resize((1280, 720), Image.Resampling.LANCZOS)

    # Dark Recap Noir gradient overlay at bottom
    overlay = Image.new("RGBA", (1280, 720), (0, 0, 0, 0))
    odraw = ImageDraw.Draw(overlay)
    for y in range(280, 720):
        alpha = int(((y - 280) / 440) * 235)
        odraw.line([(0, y), (1280, y)], fill=(18, 18, 18, alpha))
    img = Image.alpha_composite(img, overlay)

    draw = ImageDraw.Draw(img)
    try:
        title_font = ImageFont.truetype(FONT_BOLD_PATH, 62)
        badge_font = ImageFont.truetype(FONT_BOLD_PATH, 26)
    except OSError:
        title_font = ImageFont.load_default()
        badge_font = ImageFont.load_default()

    # Crimson accent bar + category pill
    draw.rectangle([64, 415, 76, 650], fill=(239, 68, 68, 255))
    draw.rectangle([96, 415, 420, 455], fill=(239, 68, 68, 255))
    draw.text((110, 421), f"FOLIOCASE | {category.upper()[:18]}", font=badge_font, fill=(250, 245, 239, 255))

    wrapped = textwrap.fill(book_title.upper(), width=24)
    lines = wrapped.split("\n")[:2]
    y_cursor = 475
    for line in lines:
        draw.text((96, y_cursor), line, font=title_font, fill=(250, 245, 239, 255))
        y_cursor += 74

    img.convert("RGB").save(out_path, format="JPEG", quality=92)


def get_or_create_playlist(youtube, title):
    res = youtube.playlists().list(part="snippet", mine=True, maxResults=50).execute()
    for item in res.get("items", []):
        if item["snippet"]["title"].lower() == title.lower():
            return item["id"]

    created = youtube.playlists().insert(
        part="snippet,status",
        body={
            "snippet": {
                "title": title,
                "description": f"{title} — Movie-recap style Hinglish book breakdowns by FolioCase.",
            },
            "status": {"privacyStatus": "public"},
        },
    ).execute()
    return created["id"]


def main():
    drive = get_drive_service()
    root_id = get_or_create_folder(drive, "FolioCase")
    state_id = get_or_create_folder(drive, "state", root_id)
    buffer_id = get_or_create_folder(drive, "buffer", root_id)
    archive_id = get_or_create_folder(drive, "archive", root_id)

    buffered_folders = list_subfolders(drive, buffer_id)
    if not buffered_folders:
        print("No buffered episodes found in FolioCase/buffer. Render skipped.")
        return

    target_folder = buffered_folders[0]
    ep_folder_id = target_folder["id"]
    ep_folder_name = target_folder["name"]
    print(f"Processing buffered episode: {ep_folder_name}")

    brand = read_json(drive, "brand.json", state_id)
    books_data = read_json(drive, "books.json", state_id)
    history_data = read_json(drive, "history.json", state_id)

    work_dir = tempfile.mkdtemp(prefix="foliocase_")
    try:
        files_map = list_files_in_folder(drive, ep_folder_id)
        ep_json_path = os.path.join(work_dir, "episode.json")
        download_file(drive, files_map["episode.json"], ep_json_path)
        with open(ep_json_path, "r", encoding="utf-8") as fh:
            episode = json.load(fh)

        thumb_base_path = os.path.join(work_dir, "thumbnail_base.jpg")
        download_file(drive, files_map["thumbnail_base.jpg"], thumb_base_path)

        scenes = episode["script"]["scenes"]
        for idx, scene in enumerate(scenes, start=1):
            img_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
            download_file(drive, files_map[img_name], os.path.join(work_dir, img_name))

        # 1. Generate Hinglish TTS for all scenes
        audio_paths = asyncio.run(synthesize_all_scenes(scenes, brand.get("voice", {}), work_dir))

        # 2. Render Ken Burns clips + build SRT & chapter list
        clip_paths = []
        srt_blocks = []
        chapter_lines = []
        seen_chapters = set()
        cursor = 0.0

        for idx, (scene, mp3_path) in enumerate(zip(scenes, audio_paths), start=1):
            audio_dur = get_audio_duration(mp3_path)
            clip_dur = round(audio_dur + 0.30, 3)

            chap = scene.get("chapter", f"Part {idx}").strip()
            if chap not in seen_chapters:
                seen_chapters.add(chap)
                chapter_lines.append(f"{format_chapter_time(cursor)} {chap}")

            srt_blocks.append(
                f"{idx}\n"
                f"{format_srt_time(cursor)} --> {format_srt_time(cursor + audio_dur)}\n"
                f"{scene.get('narration', '').strip()}\n"
            )

            img_name = scene.get("image_file", f"scene_{idx:03d}.jpg")
            clip_path = os.path.join(work_dir, f"clip_{idx:03d}.mp4")
            render_scene_clip(
                os.path.join(work_dir, img_name),
                mp3_path,
                clip_path,
                duration=clip_dur,
                zoom_in=(idx % 2 == 1),
            )
            clip_paths.append(clip_path)
            cursor += clip_dur
            print(f"Rendered clip {idx}/{len(scenes)} ({clip_dur:.1f}s)")

        srt_path = os.path.join(work_dir, "captions.srt")
        with open(srt_path, "w", encoding="utf-8") as fh:
            fh.write("\n".join(srt_blocks))

        concat_txt = os.path.join(work_dir, "concat.txt")
        with open(concat_txt, "w", encoding="utf-8") as fh:
            for cp in clip_paths:
                fh.write(f"file '{cp}'\n")

        final_mp4 = os.path.join(work_dir, "final_video.mp4")
        subprocess.run(
            ["ffmpeg", "-y", "-f", "concat", "-safe", "0", "-i", concat_txt, "-c", "copy", final_mp4],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        print(f"Final video assembled: {cursor / 60:.1f} mins")

        # 3. Build Recap Noir branded thumbnail
        final_thumb = os.path.join(work_dir, "thumbnail.jpg")
        build_noir_thumbnail(thumb_base_path, final_thumb, episode["book_title"], episode["category"])

        # 4. Upload to YouTube scheduled +48h as Private
        youtube = get_youtube_service()
        publish_dt = datetime.now(timezone.utc) + timedelta(hours=48)
        publish_iso = publish_dt.strftime("%Y-%m-%dT%H:%M:%SZ")

        script_meta = episode["script"]
        chapters_block = "\n".join(chapter_lines)
        full_description = (
            f"{script_meta.get('youtube_description', '')}\n\n"
            f"Chapters:\n{chapters_block}\n\n"
            f"Book: {episode['book_title']} by {episode['author']}\n"
            f"Channel: {brand['channel_name']} — {brand['tagline']}"
        ).strip()

        video_body = {
            "snippet": {
                "title": script_meta["youtube_title"][:95],
                "description": full_description[:4900],
                "tags": script_meta.get("tags", ["FolioCase", "Book Summary Hindi"])[:15],
                "categoryId": "27",  # Education
                "defaultLanguage": "hi",
            },
            "status": {
                "privacyStatus": "private",
                "publishAt": publish_iso,
                "selfDeclaredMadeForKids": False,
            },
        }

        media = MediaFileUpload(final_mp4, mimetype="video/mp4", chunksize=8 * 1024 * 1024, resumable=True)
        insert_req = youtube.videos().insert(part="snippet,status", body=video_body, media_body=media)
        response = None
        while response is None:
            _, response = insert_req.next_chunk()

        video_id = response["id"]
        print(f"Uploaded to YouTube! Video ID: {video_id} | Scheduled: {publish_iso}")

        # Upload custom thumbnail (non-fatal if channel verification pending)
        try:
            youtube.thumbnails().set(
                videoId=video_id,
                media_body=MediaFileUpload(final_thumb, mimetype="image/jpeg"),
            ).execute()
            print("Custom thumbnail uploaded.")
        except Exception as thumb_err:
            print(f"[Warn] Custom thumbnail skipped: {thumb_err}")

        # Upload SRT captions (non-fatal)
        try:
            youtube.captions().insert(
                part="snippet",
                body={
                    "snippet": {
                        "videoId": video_id,
                        "language": "hi",
                        "name": "Hinglish",
                        "isDraft": False,
                    }
                },
                media_body=MediaFileUpload(srt_path, mimetype="application/octet-stream"),
            ).execute()
            print("Captions (.srt) uploaded.")
        except Exception as cap_err:
            print(f"[Warn] Captions upload skipped: {cap_err}")

        # Add to category playlist (non-fatal)
        try:
            pl_id = get_or_create_playlist(youtube, f"FolioCase — {episode['category']}")
            youtube.playlistItems().insert(
                part="snippet",
                body={
                    "snippet": {
                        "playlistId": pl_id,
                        "resourceId": {"kind": "youtube#video", "videoId": video_id},
                    }
                },
            ).execute()
            print(f"Added to playlist: FolioCase — {episode['category']}")
        except Exception as pl_err:
            print(f"[Warn] Playlist insert skipped: {pl_err}")

        # 5. Move buffered folder to archive/ and update state JSONs
        move_folder(drive, ep_folder_id, buffer_id, archive_id)

        for b in books_data.get("queue", []):
            if b["id"] == episode["book_id"]:
                if b.get("parts_done", 0) >= b.get("parts_total", 1):
                    b["status"] = "published"
                else:
                    b["status"] = "pending"

        history_data.setdefault("uploaded", []).append(
            {
                "episode_id": episode["episode_id"],
                "book_id": episode["book_id"],
                "book_title": episode["book_title"],
                "category": episode["category"],
                "youtube_video_id": video_id,
                "publish_at": publish_iso,
            }
        )

        upsert_json(drive, "books.json", books_data, state_id)
        upsert_json(drive, "history.json", history_data, state_id)
        print(f"M2 Complete! {ep_folder_name} archived and state updated.")

    finally:
        shutil.rmtree(work_dir, ignore_errors=True)


if __name__ == "__main__":
    main()