"""Isolated FolioCase drafts and preview renders for internal evaluation."""

import asyncio
import http.client
import json
import os
import re
import tempfile
from copy import deepcopy
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from googleapiclient.errors import HttpError

from foliocase.channel.series import episode_series
from foliocase.channel.queue_submissions import hydrate as hydrate_submission
from foliocase.audio.media_mix import CINEMATIC_SFX_VERSION
from foliocase.publishing import production_review as review
from foliocase.services import cost_receipt as cost
from foliocase.channel.book_catalog import cached_catalog, lookup_catalog
from foliocase.services.drive_utils import (
    channel_drive_root,
    download_file, find_folder, get_drive_service, get_or_create_folder, list_file_metadata, list_files_in_folder,
    read_json, upload_review_asset, upsert_bytes, upsert_json,
)
from foliocase.services.model_endpoints import NVIDIA_IMAGE_MODELS, ModelUnavailable, nvidia_art
from foliocase.artwork.scene_direction import scene_anchor
from foliocase.artwork.visual_pool import allocated_frames, image_limit, ordered_pool, pool_visual, validate_pools
from foliocase.artwork.visual_direction import (
    STORY_CINEMATOGRAPHY, anonymous_art_prompt, normalize_visual_bible, scene_image_prompt, uses_anonymous_art,
    visual_character_entries,
)
from foliocase.video.visual_pacing import AUDIO_FIRST_VERSION, STORYBOARD_FILE, card_only_scenes
from foliocase.drafting.format_draft import format_draft
from foliocase.drafting.production_plan import PLAN_FILE, attach_plan, verify_plan
from foliocase.channel.channel_profile import authored_episode
from foliocase.artwork.artwork_providers import ASSET_STYLE, fitted_jpeg, flux_prompt, jpeg_bytes
from foliocase.channel.brand_copy import ending_invitation
from foliocase.editorial.buffer_editorial import apply_editorial_review
from foliocase.drafting.cinematic import VERSION as PERFORMANCE_VERSION, enabled as cinematic_enabled, short_story as validated_short_story
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE, TEMPLATE_VERSION
from foliocase.drafting.draft_generation import generate_hinglish_script
from foliocase.drafting.draft_validation import narration_word_count
from foliocase.editorial.editorial_review import source_excerpts
from foliocase.channel.episode_queue import archive_records, eligible_episode_books, optional_drive_json, recent_buffer_records
from foliocase.editorial.variation import compare_script, recent_episodes
from foliocase.publishing.publish_metadata import build_noir_thumbnail
from foliocase.video.render_assets import prepare_render_assets
from foliocase.video.render_long import render_long_video
from foliocase.video.render_settings import FONT_BOLD_PATH, FONT_HINDI_PATH
from foliocase.video.render_shared import drive_card_cache, narrator_avatar_allowed, select_narrator_avatar
from foliocase.video.render_short import build_vertical_short
from foliocase.audio.scene_sfx import SceneSoundCache
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge
from foliocase.audio.speech_pipeline import synthesize_batch, synthesize_episode
from foliocase.audio.speech_tracks import episode_voice_config, narration_holds, narration_tracks
from foliocase.audio.voice_catalog import CATALOG_PATH
from foliocase.video.context_labels import CONTEXT_LABEL_VERSION


EPISODE_ID = re.compile(r"ep_([A-Za-z0-9_-]+)_p([1-9][0-9]*)")
MAX_ART_CALLS = 6
TRIAL_ART_VERSION = 1
TRIAL_RENDER_VERSION = 2


def trial_state(drive):
    root = channel_drive_root(drive, find_folder)
    state = find_folder(drive, "state", root) if root else None
    if not state:
        raise ValueError("Initialize FolioCase with M0 before running a trial.")
    return root, state, read_json(drive, "brand.json", state)


def production_source(drive, root, episode_id):
    for name in ("buffer", "archive"):
        parent = find_folder(drive, name, root)
        folder = find_folder(drive, episode_id, parent) if parent else None
        if folder:
            try:
                episode = read_json(drive, "episode.json", folder)
            except FileNotFoundError:
                continue
            if episode.get("episode_id") == episode_id and episode.get("generation_mode") != "trial":
                return folder, episode
    return None


def prepare_trial(episode_id="", *, reuse_only=False):
    match = EPISODE_ID.fullmatch(episode_id) if episode_id else None
    if episode_id and not match:
        raise ValueError("Enter a FolioCase episode ID such as ep_book_005_p1.")
    drive = get_drive_service()
    root, state, brand = trial_state(drive)
    trials = get_or_create_folder(drive, "trials", root)
    books = read_json(drive, "books.json", state)
    book = None
    archived = history = None
    if not episode_id:
        archive = find_folder(drive, "archive", root)
        archived = archive_records(drive, archive, books["queue"]) if archive else []
        history = read_json(drive, "history.json", state)
        candidates, _ = eligible_episode_books(books, history, archived)
        if not candidates:
            raise ValueError("No pending trial candidate. Select an existing buffered or archived episode ID.")
        book = candidates[0]
        episode_id = f"ep_{book['id']}_p{book.get('parts_done', 0) + 1}"
    elif match:
        lookup = next((row for row in books["queue"] if row["id"] == match[1]), None)
        if lookup and int(match[2]) <= lookup.get("parts_total", 1):
            book = {**lookup, "parts_done": int(match[2]) - 1}

    if book:
        book = hydrate_submission(drive, state, book)
    folder = find_folder(drive, episode_id, trials)
    episode = optional_drive_json(drive, "episode.json", folder) if folder else {}
    if episode:
        cost.bind(episode_id, drive, folder)
        cost.cache_hit("text")
    if not episode:
        source = production_source(drive, root, episode_id)
        if not source and (reuse_only or not book):
            raise ValueError(f"No saved production story found for {episode_id}. Prepare it with M1 in trial mode.")
        folder = folder or get_or_create_folder(drive, episode_id, trials)
        cost.bind(episode_id, drive, folder)
        if source:
            origin, saved = source
            fields = ("episode_id", "book_title", "book_id", "author", "category", "part", "word_count", "script",
                      "documentary_sources", "content_profile", "production_plan", "variation_review")
            episode = {field: deepcopy(saved[field]) for field in fields if field in saved}
            episode["trial_source_folder"] = origin
        else:
            profile = {}
            if book.get("content_submission") is not None:
                if archived is None:
                    archive = find_folder(drive, "archive", root)
                    archived = archive_records(drive, archive, books["queue"]) if archive else []
                    history = optional_drive_json(drive, "history.json", state)
                buffer = find_folder(drive, "buffer", root)
                buffered = recent_buffer_records(drive, buffer) if buffer else []
                recent = list(recent_episodes(history, archived, buffered, episode_id))
                # Trials read the series cast and portraits but never write to the series folder.
                script, profile, sources = format_draft(book, brand, drive, folder, trial=True, recent=recent,
                                                         state_id=state, series=episode_series(drive, book, episode_id))
            elif not cached_catalog(book) and not any(row["excerpt"] for row in source_excerpts(book)):
                try:
                    book = {**book, "catalog_context": lookup_catalog(book)}
                except (OSError, ValueError, http.client.HTTPException):
                    print("Catalog lookup unavailable. Using the saved book brief.", flush=True)
            if not profile:
                script = generate_hinglish_script(book, brand, service=drive, folder_id=folder, trial=True)
            episode = {"episode_id": episode_id, "book_id": book["id"], "book_title": book["title"],
                       "author": book["author"], "category": book["category"], "script": script,
                       "documentary_sources": sources if profile else source_excerpts(book),
                       **({"content_profile": profile} if profile else {}),
                       "word_count": sum(narration_word_count(scene["narration"]) for scene in script["scenes"])}
            attach_plan(episode, book)
            if profile:
                episode["variation_review"] = compare_script(
                    script, recent, refrain=book["content_submission"].get("refrain", ""),
                )
        episode.update(generation_mode="trial", status="trial_ready")
        verify_plan(episode)
        upsert_json(drive, "episode.json", episode, folder)
    if episode.get("generation_mode") != "trial":
        raise ValueError(f"{episode_id} is missing the trial marker in its trial folder.")
    if "production_plan" in episode:
        verify_plan(episode)
        upsert_json(drive, PLAN_FILE, episode["production_plan"], folder)
    if book and not authored_episode(episode) and not episode.get("trial_source_folder") and not episode.get("editorial_review"):
        apply_editorial_review(drive, folder, episode, book, "report", trial=True)
    upsert_json(drive, "latest_trial.json", {"episode_id": episode_id}, trials)
    print(f"Trial script {episode_id} is ready in FolioCase/trials/{episode_id}.", flush=True)
    return episode_id


def documentary_card(chapter, anchor):
    image = Image.new("RGB", (1280, 720), (19, 19, 24))
    draw = ImageDraw.Draw(image)
    draw.rectangle((96, 190, 168, 195), fill=(196, 43, 63))
    heading = ImageFont.truetype(FONT_BOLD_PATH, 26)
    draw.text((96, 130), "FOLIOCASE", font=heading, fill=(197, 169, 152))
    text = anchor or chapter
    hindi = any("\u0900" <= char <= "\u097f" for char in text)
    path = FONT_HINDI_PATH if hindi and Path(FONT_HINDI_PATH).is_file() else FONT_BOLD_PATH
    font = ImageFont.truetype(path, 56)
    lines = []
    for word in text.split()[:14]:
        candidate = f"{lines[-1]} {word}" if lines else word
        if lines and draw.textlength(candidate, font=font) <= 1040:
            lines[-1] = candidate
        else:
            lines.append(word)
    draw.multiline_text((96, 260), "\n".join(lines[:3]), font=font, fill=(248, 233, 213), spacing=14)
    return jpeg_bytes(image)


def trial_artwork(drive, folder, episode, brand, work_dir, choice, *, originals=None, skip_scene_ids=(), shots=None,
                  allocated=None):
    script = episode["script"]
    scenes = script["scenes"]
    bible = normalize_visual_bible(script.get("visual_bible"))
    cast = {char["id"]: char["appearance"] for _, char in visual_character_entries(script.get("characters"))}
    origin = episode.get("trial_source_folder")
    if originals is None:
        originals = list_file_metadata(drive, origin) if origin else {}
    files = list_files_in_folder(drive, folder)
    style = brand.get("visual_style_suffix") if script.get("channel_copy") else None
    style = style or (STORY_CINEMATOGRAPHY if script.get("story_first") else brand.get("visual_style_suffix") or ASSET_STYLE)
    key = os.environ.get("NVIDIA_API_KEY", "").strip()
    remaining_calls = MAX_ART_CALLS
    model = "klein" if choice == "reuse" else choice
    preview_indices = {index * (len(scenes) - 1) // (MAX_ART_CALLS - 2) for index in range(MAX_ART_CALLS - 1)}

    def asset(visual, existing_name, slot, allow_model, *, allow_card=True):
        nonlocal key, remaining_calls
        anchor = scene_anchor(visual)
        chapter = visual.get("chapter", episode["book_title"])
        existing = originals.get(existing_name)
        if model in NVIDIA_IMAGE_MODELS and allow_model:
            safe = uses_anonymous_art(visual, script.get("opening_mode"), episode["category"])
            prompt = anonymous_art_prompt(visual) if safe else scene_image_prompt(visual, bible, cast)
            prompt = flux_prompt(prompt, style, 1280, 720)
            hash_value = review.digest([TRIAL_ART_VERSION, NVIDIA_IMAGE_MODELS[model], prompt, episode["episode_id"], slot])
            model_filename = f"trial_{slot}_{model}_{hash_value[:16]}.jpg"
        else:
            model_filename = None
        if choice == "reuse" and existing:
            model_filename = None
        if model_filename:
            model_path = Path(work_dir, model_filename)
            if model_filename in files:
                cost.cache_hit("art")
                return model_filename, f"nvidia/{model}"
            if key and remaining_calls:
                remaining_calls -= 1
                try:
                    image = fitted_jpeg(nvidia_art(key, model, prompt, int(hash_value[:7], 16)), 1280, 720)
                except (ModelUnavailable, OSError, ValueError) as error:
                    print(f"Trial image {slot}: {model} unavailable ({type(error).__name__}).", flush=True)
                    if str(error) != "image was unavailable or filtered":
                        key = ""
                else:
                    model_path.write_bytes(image)
                    upsert_bytes(drive, model_filename, image, "image/jpeg", folder)
                    return model_filename, f"nvidia/{model}"
        if existing and choice != "cards":
            signature = review.digest([TRIAL_ART_VERSION, existing["id"], existing.get("md5Checksum") or existing.get("version")])
            kind = "saved_art"
        else:
            if not allow_card:
                return None, "scene_reframe"
            signature = review.digest([TRIAL_ART_VERSION, chapter, anchor])
            kind = "documentary_card"
        filename = f"trial_{slot}_{kind}_{signature[:16]}.jpg"
        path = Path(work_dir, filename)
        if filename not in files:
            if kind == "saved_art":
                try:
                    download_file(drive, existing["id"], str(path))
                    picture = fitted_jpeg(path.read_bytes(), 1280, 720)
                except (HttpError, OSError, ValueError):
                    return asset(visual, None, slot, False, allow_card=allow_card)
                cost.cache_hit("art")
            else:
                picture = documentary_card(chapter, anchor)
            path.write_bytes(picture)
            upsert_bytes(drive, filename, picture, "image/jpeg", folder)
        else:
            cost.cache_hit("art")
        return filename, kind

    validate_pools(scenes)
    if allocated is None:
        allocated = allocated_frames(scenes, image_limit(brand, len(scenes)))
    sources = {}
    cover = {"visual_prompt": script.get("thumbnail_prompt") or "A closed book on a desk",
             "creator_setting": bool(script.get("content_format") and script.get("thumbnail_setting_id")),
             "visual_basis": script.get("thumbnail_visual_basis"), "setting_id": script.get("thumbnail_setting_id"),
             "anonymous_subject": script.get("thumbnail_anonymous_subject"),
             "character_ids": [script.get("thumbnail_character_id")]}
    script["thumbnail_image_file"], sources["thumbnail"] = asset(cover, script.get("thumbnail_image_file") or "thumbnail_base.jpg",
                                                               "thumbnail", True)
    for index, scene in enumerate(scenes):
        slot = f"scene_{scene['scene_id']:03d}"
        if scene["scene_id"] in skip_scene_ids:
            sources[slot] = "evidence_card"
            continue
        pool = ordered_pool(scene)
        base = pool_visual(scene, pool[0]) if pool else scene
        name = (pool and pool[0].get("image_file")) or scene.get("image_file") or f"{slot}.jpg"
        scene["image_file"], sources[slot] = asset(base, name, slot, index in preview_indices)
        if pool:
            pool[0]["image_file"] = scene["image_file"]
            for item in pool[1:]:
                key = item["visual_id"]
                if key not in allocated:
                    item["image_file"] = ""
                    continue
                filename, origin = asset(pool_visual(scene, item), item.get("image_file"), f"pool_{key}",
                                         True, allow_card=False)
                item["image_file"] = filename or ""
                sources[f"pool_{key}"] = origin
                if filename and not Path(work_dir, filename).is_file():
                    download_file(drive, files[filename], str(Path(work_dir, filename)))
    if shots is not None:
        for scene, plan in zip(scenes, shots, strict=True):
            for shot in plan:
                if not shot.intent or "asset_key" not in shot.intent or "visual_id" in shot.intent:
                    continue
                slot = shot.intent["asset_key"]
                visual = {**scene, "visual_prompt": shot.intent["visual_prompt"], "shot_type": shot.intent["shot_type"],
                          "visual_anchor": shot.intent["anchor"]}
                filename, origin = asset(visual, None, f"shot_{slot}", True,
                                         allow_card=not script.get("story_first"))
                if not filename:
                    sources[slot] = origin
                    continue
                path = Path(work_dir, filename)
                if not path.is_file():
                    download_file(drive, files[filename], str(path))
                sources[slot] = {"asset": filename, "source": origin}
    return sources


def render_trial(episode_id="", art="reuse", scene_id=None, *, takelab=False, takelab_drive=False):
    if takelab_drive and not episode_id:
        raise ValueError("Select the saved Trial episode to export to Drive.")
    takelab = takelab or takelab_drive
    if takelab and (type(scene_id) is not int or scene_id < 1):
        raise ValueError("Select one private Trial scene for TakeLab export.")
    if episode_id and not EPISODE_ID.fullmatch(episode_id):
        raise ValueError("Enter a valid episode ID for the trial preview.")
    drive = get_drive_service()
    root, state, brand = trial_state(drive)
    trials = find_folder(drive, "trials", root)
    if not episode_id and trials:
        episode_id = read_json(drive, "latest_trial.json", trials)["episode_id"]
    if not EPISODE_ID.fullmatch(episode_id):
        raise ValueError("Prepare a trial script with M1 or select a saved production episode ID.")
    folder = find_folder(drive, episode_id, trials) if trials else None
    if not folder:
        prepare_trial(episode_id, reuse_only=True)
        trials = find_folder(drive, "trials", root)
        folder = find_folder(drive, episode_id, trials)
    episode = read_json(drive, "episode.json", folder)
    if episode.get("generation_mode") != "trial" or episode.get("episode_id") != episode_id:
        raise ValueError("The selected folder does not contain this trial episode.")
    verify_plan(episode)
    cost.bind(episode_id, drive, folder)

    takelab_bundle = None
    with tempfile.TemporaryDirectory(prefix="foliocase_trial_") as work_dir:
        script = episode["script"]
        # A single-scene audition inherits its share of the full episode.
        allocated = None
        if any(scene.get("visual_pool") for scene in script["scenes"]):
            validate_pools(script["scenes"])
            allocated = allocated_frames(script["scenes"], image_limit(brand, len(script["scenes"])))
        if scene_id is not None:
            selected = [scene for scene in script["scenes"] if scene["scene_id"] == scene_id]
            if not selected:
                raise ValueError(f"Trial draft {episode_id} does not have scene {scene_id}.")
            script = {**script, "scenes": selected, "short_story": None, "short_image_files": []}
            episode["script"] = script
        scenes = script["scenes"]
        origin = episode.get("trial_source_folder")
        originals = list_file_metadata(drive, origin) if origin and art != "cards" else {}
        if STORYBOARD_FILE in originals:
            saved = read_json(drive, STORYBOARD_FILE, origin)
            if saved.get("episode_id") == episode_id:
                for scene in scenes:
                    name = saved.get("base_assets", {}).get(str(scene["scene_id"]))
                    if not scene.get("image_file") and name in originals:
                        scene["image_file"] = name
        short_names = (script.get("short_image_files") or [f"short_{index:03d}.jpg" for index in range(1, 4)]) if scene_id is None else []
        base_names = {script.get("thumbnail_image_file") or "thumbnail_base.jpg", *short_names,
                      *(item.get("image_file") for scene in scenes for item in scene.get("visual_pool", [])),
                      *(scene.get("image_file") or f"scene_{scene['scene_id']:03d}.jpg" for scene in scenes)}
        art_versions = {
            name: [file["id"], file.get("md5Checksum") or file.get("version")]
            for name, file in originals.items() if name in base_names
        }
        signature = review.digest([TRIAL_RENDER_VERSION, AUDIO_FIRST_VERSION, TEMPLATE_VERSION, CONTEXT_LABEL_VERSION,
                                   art, bool(os.environ.get("NVIDIA_API_KEY")),
                                   art_versions, review.file_digest(CATALOG_PATH),
                                   *([sorted(allocated)] if allocated else []),
                                   *(["continuous_sting"] if script.get("story_first") else []),
                                   CINEMATIC_SFX_VERSION,
                                   *((PERFORMANCE_VERSION, scene_id) if cinematic_enabled(script)
                                                   or scene_id is not None else ()),
                                   review.preview_source(
            drive, folder, state, episode, brand, voice_request=["trial", "edge"],
        )])
        renders = get_or_create_folder(drive, "renders", folder)
        rendered = get_or_create_folder(drive, signature[:20], renders)
        output = list_file_metadata(drive, rendered)
        manifest = read_json(drive, "preview.json", rendered) if "preview.json" in output else {}
        required = {"episode.mp4", "captions.srt", "thumbnail.jpg", STORYBOARD_FILE, "short.mp4", SHORT_STORYBOARD_FILE}
        checksums = manifest.get("checksums", {})
        cached_preview = (manifest.get("source_sha256") == signature and required <= output.keys()
                          and required <= checksums.keys()
                          and all(checksums[name] == output[name].get("md5Checksum") for name in required))
        if cached_preview:
            cost.cache_hit("preview")
            print("Reusing the cached trial preview.", flush=True)
        if takelab or not cached_preview:
            files = list_files_in_folder(drive, folder)
            story = validated_short_story(script)
            cinematic = cinematic_enabled(script)
            voice_cfg = episode_voice_config(episode, brand.get("voice", {}))
            if cinematic:
                audio, voice_provider = synthesize_episode(scenes, voice_cfg, work_dir, 0, 0, "edge-tts",
                                                           cinematic_script=script, cache=(drive, files, folder),
                                                           short_story=story,
                                                           short_cta=short_call_to_action(validated_short_bridge(script, story), script))
                episode["resolved_narration"] = {"provider": voice_provider}
            else:
                voice_provider = "edge"
                voice_tracks = narration_tracks(scenes, outro=ending_invitation(script), short_story=story,
                                                short_cta=short_call_to_action(validated_short_bridge(script, story), script))
                audio = asyncio.run(synthesize_batch(voice_tracks, voice_cfg, work_dir, "edge", cache=(drive, files, folder),
                                                     holds=narration_holds(scenes, short_story=story)))
            intro, outro, tracks = prepare_render_assets(drive, state, work_dir, brand, True, episode=episode)
            runtime, music, effects = {}, [], []
            sources = {}
            scene_audio = audio[:len(scenes)]
            cta_path, outro_voice, *story_audio = audio[len(scenes):]
            sound_cache = SceneSoundCache(drive, folder, work_dir)
            card_cache = drive_card_cache(drive, folder, files, work_dir)
            narrator = select_narrator_avatar(voice_provider, None, voice_cfg, cast_enabled=cinematic) \
                if narrator_avatar_allowed(episode, brand) else None

            def resolve_trial_visuals(plans):
                skipped = card_only_scenes(scenes, plans)
                skipped -= {scene["scene_id"] for scene in scenes[:2]}
                skipped -= {beat["scene_id"] for beat in story}
                sources.update(trial_artwork(drive, folder, episode, brand, work_dir, art,
                                             **({"allocated": allocated} if allocated else {}),
                                             originals=originals, skip_scene_ids=skipped,
                                             **({"shots": plans} if cinematic
                                                and (scene_id is not None or script.get("story_first")) else {})))
                names = {script["thumbnail_image_file"], *(scene["image_file"] for scene in scenes
                                                           if scene["scene_id"] not in skipped)}
                for name in names:
                    path = Path(work_dir, name)
                    if not path.is_file():
                        download_file(drive, files[name], str(path))
                return {key: value["asset"] for key, value in sources.items() if isinstance(value, dict)}

            render_options = {}
            if takelab:
                from foliocase.trials.takelab import export_scene

                def export_takelab(rendered_scene, voice, picture, native_plan, fps):
                    nonlocal takelab_bundle
                    storage = {"output_root": Path(work_dir) / "takelab"} if takelab_drive else {}
                    takelab_bundle = export_scene(episode, rendered_scene, voice, picture, native_plan=native_plan,
                                                  native_fps=fps, **storage)
                    if not takelab_drive:
                        print(f"TakeLab Trial bundle: {takelab_bundle}", flush=True)

                render_options["on_scene_rendered"] = export_takelab

            video, captions, chapters, _ = render_long_video(
                episode, scene_audio, work_dir, intro, tracks, outro_path=outro, outro_voice=outro_voice,
                sound_cache=sound_cache, music_report=music, sfx_report=effects,
                duration_report=runtime, trial=True, resolve_visuals=resolve_trial_visuals,
                card_cache=card_cache, narrator=narrator, **render_options,
            )
        if not cached_preview:
            thumbnail = str(Path(work_dir, "thumbnail.jpg"))
            build_noir_thumbnail(str(Path(work_dir, script["thumbnail_image_file"])), thumbnail,
                                 episode["book_title"], episode["category"], script.get("thumbnail_hook"),
                                 brand=brand, episode=episode)
            checksums = {}
            assets = [("episode.mp4", video, "video/mp4"), ("captions.srt", captions, "application/x-subrip"),
                      ("thumbnail.jpg", thumbnail, "image/jpeg"),
                      (STORYBOARD_FILE, Path(work_dir, STORYBOARD_FILE), "application/json")]
            short_files = {**files, **{name: originals[name]["id"] for name in short_names if name in originals}}
            short = build_vertical_short(episode, short_files, drive, scene_audio, cta_path, work_dir,
                                         tracks[0] if tracks else None, story_audio_paths=story_audio,
                                         card_cache=card_cache, sound_cache=sound_cache, narrator=narrator)
            assets.extend([("short.mp4", short, "video/mp4"),
                           (SHORT_STORYBOARD_FILE, Path(work_dir, SHORT_STORYBOARD_FILE), "application/json")])
            for name, path, mime in assets:
                stored = upload_review_asset(drive, name, path, mime, rendered, output.get(name, {}).get("id"))
                checksums[name] = review.file_digest(path)
                if stored.get("md5Checksum") != checksums[name]:
                    raise ValueError(f"Drive checksum mismatch for trial {name}.")
            scorecard = {}
            if script.get("story_first"):
                long_board = json.loads(Path(work_dir, STORYBOARD_FILE).read_text(encoding="utf-8"))
                short_path = Path(work_dir, SHORT_STORYBOARD_FILE)
                short_board = json.loads(short_path.read_text(encoding="utf-8")) if short_path.is_file() else {}
                scorecard["story_scorecard"] = review.story_scorecard(script, long_board, short_board)
            upsert_json(drive, "preview.json", {"episode_id": episode_id, "mode": "trial", "voice": voice_provider,
                                               "source_sha256": signature, "checksums": checksums,
                                               "duration": runtime, "art": sources, "chapters": chapters,
                                               **({"scene_id": scene_id} if scene_id is not None else {}),
                                               "music": music, "effects": effects, **scorecard}, rendered)
        if takelab_drive:
            from foliocase.trials.takelab_drive import save_bundle

            if takelab_bundle is None:
                raise ValueError("The selected scene did not produce a TakeLab bundle.")
            name = save_bundle(drive, folder, takelab_bundle, work_dir)
            print(f"TakeLab bundle saved in the Drive Trial's takelab folder: {name}", flush=True)
    url = f"https://drive.google.com/drive/folders/{rendered}"
    print(f"Trial preview for {episode_id}: {url}", flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as summary:
            print(f"### Private trial preview\n\n[Open {episode_id} in Drive]({url})", file=summary)
            if takelab_drive:
                print(f"\nTakeLab scene {scene_id} ZIP is in this episode's Drive Trial folder under `takelab`.", file=summary)
