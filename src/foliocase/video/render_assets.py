"""Resolve artwork, brand clips and music for the current render."""

import http.client
import json
import math
import os
from pathlib import Path
import random
import subprocess

from googleapiclient.errors import HttpError

from foliocase.artwork.artwork_assets import upload_visuals
from foliocase.artwork.visual_pool import allocated_frames, image_limit, ordered_pool, validate_pools
from foliocase.audio.background_music import (
    catalog_matches, episode_music_profiles, files_with_suffix, match_filename, music_rank,
)
from foliocase.channel.categories import category_key
from foliocase.drafting import cinematic
from foliocase.drafting.cinematic import short_story as validated_short_story
from foliocase.services.drive_utils import download_file, find_folder, iter_file_metadata, list_files_in_folder, read_json
from foliocase.audio.media_mix import BackgroundMusic
from foliocase.audio.soundtrack import HORROR_PIANO, horror_piano_source, requested_music
from foliocase.video.media_tools import ffmpeg, media_duration
from foliocase.video.render_clips import normalize_brand_clip, render_brand_clip
from foliocase.video.visual_pacing import AUDIO_FIRST_VERSION, STORYBOARD_FILE, additional_art, card_only_scenes


def prepare_brand_clip(drive, state_files, work_dir, brand, kind):
    filename = f"{kind}.mp4"
    clip_path = os.path.join(work_dir, filename)
    if filename in state_files:
        source = os.path.join(work_dir, f"drive_{filename}")
        try:
            download_file(drive, state_files[filename], source)
            normalize_brand_clip(source, clip_path)
            if media_duration(clip_path) <= 0:
                raise ValueError("Empty video clip")
        except (HttpError, http.client.HTTPException, OSError, subprocess.CalledProcessError, ValueError):
            print(f"[Warn] Custom {kind} is unreadable. Using generated {kind}.")
        else:
            print(f"Loaded custom {filename} from Drive state/.")
            return clip_path
    render_brand_clip(clip_path, brand, outro=kind == "outro")
    print(f"Rendered generated {kind}.")
    return clip_path


BGM_READ_ERRORS = (HttpError, http.client.HTTPException, OSError, ValueError, subprocess.SubprocessError)


def load_background_music(drive, file_id, work_dir, volume, credit="", *, source="library", filename="", catalog=None):
    candidate = str(Path(work_dir, f"bgm_{file_id}.mp3").resolve())
    label = filename or "saved track"
    try:
        download_file(drive, file_id, candidate)
        ffmpeg("-xerror", "-i", candidate, "-map", "0:a:0", "-f", "null", "-")
    except BGM_READ_ERRORS as error:
        print(f"[Warn] BGM {label!r} is unusable ({type(error).__name__}).", flush=True)
        return None
    gain = f"{20 * math.log10(volume):.1f} dB" if volume > 0 else "muted"
    print(f"BGM loaded {source}: {label!r} ({gain}).", flush=True)
    return BackgroundMusic(candidate, file_id, volume, credit, source, filename, catalog)


def load_music_credit(drive, sidecars, filename, work_dir, *, required=False):
    candidates = match_filename(sidecars, filename.rsplit(".", 1)[0], ".txt")
    if not candidates:
        if required:
            print(f"[Warn] BGM {filename!r} needs an attribution sidecar with the same filename stem.", flush=True)
            return None
        return ""
    if len(candidates) > 1:
        print(f"[Warn] BGM {filename!r} has ambiguous attribution sidecars. Skipping.", flush=True)
        return None

    credit_path = Path(work_dir, "music_credit.txt")
    name, file_id = candidates[0]
    try:
        download_file(drive, file_id, str(credit_path))
        credit = credit_path.read_text(encoding="utf-8-sig").strip()
    except BGM_READ_ERRORS as error:
        print(f"[Warn] Could not read BGM attribution {name!r} ({type(error).__name__}).", flush=True)
        return None
    if not credit or len(credit) > 4800 or "<" in credit or ">" in credit:
        print(f"[Warn] BGM attribution {name!r} is invalid. Skipping {filename!r}.", flush=True)
        return None
    return credit


def select_library_music(drive, files, episode, work_dir, *, needs_long):
    audio = files_with_suffix(files, ".mp3")
    sidecars = files_with_suffix(files, ".txt")
    book_id = episode.get("book_id")
    if book_id:
        matches = match_filename(audio, book_id, ".mp3")
        if len(matches) > 1:
            print(f"[Warn] Ambiguous BGM override for {book_id}. Trying the catalog.", flush=True)
        elif matches:
            name, file_id = matches[0]
            credit = load_music_credit(drive, sidecars, name, work_dir)
            if credit is not None:
                track = load_background_music(
                    drive, file_id, work_dir, 10 ** (-22 / 20), credit, source="book_override", filename=name,
                )
                if track:
                    return (track,)

    available, unmatched = [], []
    ambiguous = 0
    for track, matches in catalog_matches(audio):
        if len(matches) == 1:
            name, file_id = matches[0]
            available.append((track, name, file_id))
        elif matches:
            ambiguous += 1
            print(f"[Warn] Ambiguous BGM match for {track.stem!r}: {[name for name, _ in matches]!r}. Skipping.",
                  flush=True)
        else:
            unmatched.append(track.stem)

    print(f"BGM library: {len(available)} matched, {len(unmatched)} missing, {ambiguous} ambiguous catalog entries "
          f"across {len(audio)} Drive MP3s.", flush=True)
    if unmatched:
        examples = ", ".join(repr(name) for name in unmatched[:6])
        print(f"BGM unmatched catalog examples: {examples}.", flush=True)
    if not available:
        return ()

    profiles = list(dict.fromkeys(episode_music_profiles(episode).values()))
    limit = 3 if needs_long else 1
    category = category_key(episode.get("category"))
    random.Random(episode["episode_id"]).shuffle(available)
    selected, skipped, credits = {}, set(), set()
    for profile in profiles if needs_long else profiles[:1]:
        for track, name, file_id in sorted(available, key=lambda item: music_rank(item[0], profile, category)):
            if file_id in selected:
                if len(profiles) == 1:
                    continue
                break
            if file_id in skipped:
                continue
            credit = load_music_credit(drive, sidecars, name, work_dir, required=track.needs_credit)
            if credit is None:
                skipped.add(file_id)
                continue
            if credit and len("\n\n".join(credits | {credit})) > 4800:
                print(f"[Warn] BGM credits would exceed the description space. Skipping {name!r}.", flush=True)
                skipped.add(file_id)
                continue
            gain_db = max(-25, min(-22, track.gain_db - 2.5))
            bgm = load_background_music(drive, file_id, work_dir, 10 ** (gain_db / 20), credit,
                                        filename=name, catalog=track)
            if not bgm:
                skipped.add(file_id)
                continue
            selected[file_id] = bgm
            if credit:
                credits.add(credit)
            print(f"BGM matched {profile.mood} at intensity {profile.intensity:g}: {name!r}.", flush=True)
            if len(selected) == limit or len(profiles) > 1:
                break
        if len(selected) == limit:
            break
    return tuple(selected.values())


def prepare_background_music(drive, state_id, state_files, episode, work_dir, *, needs_long):
    receipt = episode.get("youtube_upload") or {}
    saved = receipt.get("background_music")
    uploaded = receipt.get("youtube_video_id") or receipt.get("short_video_id")
    if "background_music" in receipt and uploaded:
        if saved and saved.get("source") == HORROR_PIANO:
            return (horror_piano_track(),)
        if saved and saved.get("file_id"):
            bgm = load_background_music(
                drive, saved["file_id"], work_dir, min(saved["volume"], 10 ** (-22 / 20)), saved.get("credit", ""),
                source=saved.get("source", "saved_track"), filename=saved.get("filename", ""),
            )
            if bgm:
                return (bgm,)
        reason = "saved track unavailable" if saved and saved.get("file_id") else "saved upload used synth"
        print(f"BGM source: synth ({reason}).", flush=True)
        return ()

    choice = requested_music(episode)
    if choice == HORROR_PIANO:
        print("BGM selected: Horror piano (local synthesis).", flush=True)
        return (horror_piano_track(),)
    if choice:
        library_id = find_folder(drive, "bgm_library", state_id)
        files = tuple(iter_file_metadata(drive, library_id)) if library_id else ()
        selected_id = choice.removeprefix("file:") if choice.startswith("file:") else ""
        matches = [(name, file_id) for name, file_id in files_with_suffix(files, ".mp3")
                   if (file_id == selected_id if selected_id else name.casefold() == choice.casefold())]
        if len(matches) != 1:
            raise ValueError("The selected MP3 is missing or ambiguous in Drive's bgm_library. Choose an exact track.")
        name, file_id = matches[0]
        required = any(track.needs_credit and catalog_files for track, catalog_files in catalog_matches(matches))
        credit = load_music_credit(drive, files_with_suffix(files, ".txt"), name, work_dir, required=required)
        if credit is None:
            raise ValueError(f"Add a valid attribution file for {name} in Drive's bgm_library.")
        track = load_background_music(drive, file_id, work_dir, 10 ** (-22 / 20), credit,
                                      source="episode_override", filename=name)
        if track is None:
            raise ValueError(f"The selected background track {name} could not be decoded.")
        return (track,)

    try:
        library_id = find_folder(drive, "bgm_library", state_id)
        if library_id:
            files = tuple(iter_file_metadata(drive, library_id))
            tracks = select_library_music(drive, files, episode, work_dir, needs_long=needs_long)
            if tracks:
                return tracks
        else:
            print("[Warn] BGM folder FolioCase/state/bgm_library is missing.", flush=True)
    except BGM_READ_ERRORS as error:
        print(f"[Warn] BGM library could not be loaded ({type(error).__name__}).", flush=True)

    if "bgm.mp3" in state_files:
        bgm = load_background_music(
            drive, state_files["bgm.mp3"], work_dir, 10 ** (-23 / 20), source="custom", filename="bgm.mp3",
        )
        if bgm:
            return (bgm,)
    print("BGM source: synth (no playable library track or state/bgm.mp3).", flush=True)
    return ()


def horror_piano_track():
    return BackgroundMusic(horror_piano_source(), "", .78, source=HORROR_PIANO, filename="Horror piano")


def prepare_render_assets(drive, state_id, work_dir, brand, needs_brand_clips, *, episode):
    state_files = list_files_in_folder(drive, state_id)
    tracks = prepare_background_music(
        drive, state_id, state_files, episode, work_dir, needs_long=needs_brand_clips,
    )

    intro_path = outro_path = None
    if needs_brand_clips:
        clip_brand = brand if episode.get("content_profile") else {key: value for key, value in brand.items() if key != "content"}
        if not episode.get("script", {}).get("story_first"):
            intro_path = prepare_brand_clip(drive, state_files, work_dir, clip_brand, "intro")
        outro_path = prepare_brand_clip(drive, state_files, work_dir, clip_brand, "outro")
    return intro_path, outro_path, tracks


def resolve_long_art(drive, folder, episode, brand, work_dir, files, shot_plans=None):
    """Materialize the render's art without changing the reviewable script in Drive."""
    script = episode["script"]
    scenes = script["scenes"]
    audio_first = episode.get("audio_first_visuals") == AUDIO_FIRST_VERSION
    alternate = {}
    # Keep bases that the independent Short edit may need, even when the long
    # edit uses a card for an entire scene.
    short_scenes = {scene["scene_id"] for scene in scenes[:2]}
    short_scenes.update(beat["scene_id"] for beat in validated_short_story(script))
    skipped = card_only_scenes(scenes, shot_plans) - short_scenes if shot_plans is not None else set()
    validate_pools(scenes)
    limit = image_limit(brand, len(scenes))
    pooled = [scene for scene in scenes if scene.get("visual_pool") and scene["scene_id"] not in skipped]
    allocated = allocated_frames(scenes, limit) if pooled and shot_plans is not None else set()
    for scene in pooled:
        first = ordered_pool(scene)[0]
        if first.get("image_file") in files:
            scene["image_file"] = first["image_file"]
        elif scene.get("image_file") in files:
            first["image_file"] = scene["image_file"]
    if (audio_first or pooled) and shot_plans is not None:
        remaining_scenes = [scene for scene in scenes if scene["scene_id"] not in skipped]
        missing = [scene for scene in remaining_scenes if scene.get("image_file") not in files]
        extras = additional_art(scenes, shot_plans, limit=limit) if audio_first else {}
        missing_pool = any(item["visual_id"] in allocated and item.get("image_file") not in files
                           for scene in pooled for item in scene["visual_pool"])
        print(f"Artwork plan for {episode['episode_id']}: {len(remaining_scenes) - len(missing)} saved scene images, "
              f"{len(missing)} scene images to resolve, {len(extras)} timed detail requests.", flush=True)
        if missing or extras or missing_pool:
            base_intents = {scene["scene_id"]: shots[0].intent for scene, shots in zip(scenes, shot_plans, strict=True)
                            if not scene.get("visual_pool") and shots and shots[0].intent and "asset_key" in shots[0].intent}
            alternate = upload_visuals(
                drive, folder, script, brand, episode["episode_id"], category=episode.get("category", ""),
                resume=True, include_short=False, long_only=True, extra_art=extras,
                skip_scene_ids=skipped, **({"base_intents": base_intents} if base_intents else {}),
            )
            files.update(list_files_in_folder(drive, folder))
    if (audio_first or pooled) and shot_plans is None:
        # On a Short-only resume, recover the actual base frames from the successful long render.
        # The Short may use its vertical art first, so a missing audit file is tolerable here.
        if STORYBOARD_FILE in files:
            saved = read_json(drive, STORYBOARD_FILE, folder)
            if saved.get("episode_id") == episode["episode_id"]:
                if cinematic.enabled(script):
                    Path(work_dir, STORYBOARD_FILE).write_text(json.dumps(saved, ensure_ascii=False), encoding="utf-8")
                    alternate = {f'{shot["scene_id"]}_{shot["intent_id"]}': shot["asset"]
                                 for shot in saved.get("shots", [])
                                 if shot.get("intent_id") and shot.get("asset") in files
                                 and Path(shot["asset"]).name == shot["asset"]}
                for scene in scenes:
                    name = saved.get("base_assets", {}).get(str(scene["scene_id"]))
                    if name in files:
                        scene["image_file"] = name
    alternate.update({item["visual_id"]: item["image_file"] for scene in pooled
                      for item in scene["visual_pool"] if item.get("image_file") in files})
    optional = {scene.get("image_file") for scene in pooled} | set(alternate.values())
    names = {scene.get("image_file") or f"scene_{index:03d}.jpg" for index, scene in enumerate(scenes, 1)
             if scene["scene_id"] not in skipped}
    for name in sorted(names | set(alternate.values())):
        if name not in files:
            if name in optional or script.get("story_first") or audio_first and shot_plans is None:
                continue
            raise FileNotFoundError(f"Visual asset {name} is missing for {episode['episode_id']}.")
        try:
            download_file(drive, files[name], str(Path(work_dir, name)))
        except (HttpError, OSError, ValueError):
            if name not in optional and not script.get("story_first"):
                raise
            Path(work_dir, name).unlink(missing_ok=True)
    return alternate
