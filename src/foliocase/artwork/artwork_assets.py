"""Generate, reuse and refresh artwork for buffered episodes."""

from collections import Counter
import hashlib
import http.client
import json
import os
from pathlib import Path
import time
import urllib.error
import urllib.parse
import urllib.request
from uuid import uuid4

from googleapiclient.errors import HttpError

from foliocase.video.shot_locks import locked_scene_ids
from foliocase.artwork.artwork_providers import (
    ASSET_STYLE, CLOUDFLARE_FALLBACK_MODEL, CLOUDFLARE_FLUX_MODEL, CLOUDFLARE_PREVIOUS_FRAME_REF,
    CLOUDFLARE_THUMBNAIL_MODEL, FLUX_MODEL, REFRESH_ASSETS, VISUAL_PROVIDER_ERRORS,
    check_cloudflare_subscriptions, cloudflare_account, cloudflare_image_reference,
    fetch_cloudflare_flux_image, fetch_flux_image, pollinations_quest_key,
)
from foliocase.artwork.image_qa import ImageChecker
from foliocase.services import cost_receipt as cost
from foliocase.services.drive_utils import get_or_create_folder, list_files_in_folder, read_json, upsert_bytes, upsert_json
from foliocase.channel.episode_queue import list_episode_folders
from foliocase.artwork.visual_direction import (
    VISUAL_PROMPT_VERSION, ANONYMOUS_ART_VERSION, STORY_CINEMATOGRAPHY, anonymous_art_prompt,
    category_cinematography, continues_previous_frame, normalize_visual_bible, scene_image_prompt,
    thumbnail_composition, uses_anonymous_art,
    visual_character_entries,
)
from foliocase.artwork.visual_pool import allocated_frames, image_limit, ordered_pool, pool_visual, validate_pools

QA_RETRY_SEED = 7919  # a different seed for the one regeneration after a failed image check


def scene_art_style(script, brand, category, bible, *, resume):
    if script.get("story_first"):
        if script.get("channel_copy"):
            return brand.get("visual_style_suffix") or STORY_CINEMATOGRAPHY
        return STORY_CINEMATOGRAPHY
    style = brand.get("visual_style_suffix") or ASSET_STYLE
    if not resume or script.get("visual_asset_cache") == 1 or script.get("visual_prompt_version") == VISUAL_PROMPT_VERSION or bible:
        return f"{style}. Cinematography: {category_cinematography(category)}"
    return style


def portrait_asset(character, scene_style, seed_base, position, *, retake=0):
    appearance = character["appearance"].rstrip(". ")
    prompt = (
        f"Head-and-shoulders character reference portrait of {appearance}. "
        "One subject, front-facing with a neutral expression, hair and clothing fully visible, "
        "plain background, no lettering."
    )
    seed = seed_base + 300 + position + 1000 * retake
    identity = hashlib.sha256(f"{FLUX_MODEL}\n{prompt}\n{scene_style}\n{seed}".encode()).hexdigest()[:10]
    return f"ref_{character['id']}_{identity}", prompt, seed


def episode_art_seed(episode_id):
    return int.from_bytes(hashlib.sha256(episode_id.encode()).digest()[:3], "big")


def upload_visuals(service, folder_id, script, brand, episode_id, *, category="", prefix="", resume=False,
                   include_short=True, scene_id=None, asset=None, defer_long=False, long_only=False, extra_art=None,
                   skip_scene_ids=(), base_intents=None, portraits_only=False, portrait_retakes=None, portrait_ids=None):
    if asset is not None and asset not in REFRESH_ASSETS:
        raise ValueError(f"Unknown image refresh target {asset!r}.")
    if scene_id is not None and asset is not None:
        raise ValueError("Choose a scene or a thumbnail/Short image for the refresh.")
    validate_pools(script["scenes"])
    limit = image_limit(brand, len(script["scenes"]))
    allocated = allocated_frames(script["scenes"], limit) if not asset else set()
    if not asset:
        requested = sum(max(1, len(scene.get("visual_pool", []))) for scene in script["scenes"])
        print(f"Long artwork: {requested} planned frames across {len(script['scenes'])} scenes, "
              f"shared budget including headroom {limit}.")
    cloudflare_reason = ""
    try:
        account_url, headers = cloudflare_account()
        cloudflare_available = True
    except ValueError as error:
        cloudflare_reason = str(error)
        cloudflare_available = False
    cloudflare_checked = False
    pollinations_key = None
    provider_counts = Counter()
    unavailable_models = set()
    existing_files = list_files_in_folder(service, folder_id) if resume else {}
    content_cache = script.get("visual_asset_cache") == 1
    reused = 0
    style = brand.get("visual_style_suffix") or ASSET_STYLE
    bible = normalize_visual_bible(script.get("visual_bible"))
    scene_style = scene_art_style(script, brand, category, bible, resume=resume)
    seed_base = episode_art_seed(episode_id)
    # Bound provider requests and Drive uploads together.
    deadline = time.monotonic() + 18 * 60
    cast = visual_character_entries(script.get("characters"))
    characters = {character["id"]: character["appearance"] for _, character in cast}
    # New story episodes state the head count, each age and a style lock, and check each new frame.
    people = ({character["id"]: {"id": character["id"], "name": character.get("name") or character["id"],
                                 **({"age_band": character["age_band"]} if character.get("age_band") else {})}
               for _, character in cast} if script.get("visual_continuity") == 1 else None)
    checker = ImageChecker(script, people or {})
    portrait_images = {}

    def generate_picture(filename, prompt, seed, width, height, render_style, *, thumbnail, references):
        nonlocal cloudflare_available, cloudflare_checked, pollinations_key
        if cloudflare_available and not cloudflare_checked:
            try:
                check_cloudflare_subscriptions(account_url, headers)
                cloudflare_checked = True
                print("Cloudflare Workers Free plan checked. Using Klein for artwork.", flush=True)
            except (RuntimeError, *VISUAL_PROVIDER_ERRORS) as error:
                cloudflare_available = False
                reason = str(error) if isinstance(error, (RuntimeError, ValueError)) else type(error).__name__
                print(f"[Warn] Cloudflare preflight failed. {reason} Trying Pollinations Quest credits.", flush=True)
        if cloudflare_available:
            models = (CLOUDFLARE_FLUX_MODEL, CLOUDFLARE_FALLBACK_MODEL)
            if thumbnail:
                models = (CLOUDFLARE_THUMBNAIL_MODEL, *models)
            for model in models:
                if model in unavailable_models:
                    continue
                try:
                    picture = fetch_cloudflare_flux_image(
                        prompt, render_style, width, height, account_url, headers, model=model, seed=seed,
                        references=references if model != CLOUDFLARE_FALLBACK_MODEL else (),
                    )
                    return picture, model
                except VISUAL_PROVIDER_ERRORS as error:
                    code = error.code if isinstance(error, urllib.error.HTTPError) else None
                    if isinstance(error, urllib.error.HTTPError):
                        error.close()
                    reason = {401: "token rejected", 402: "billing required", 403: "model request denied",
                              429: "quota or rate limit"}.get(code, "")
                    status = f"HTTP {code}" if code else type(error).__name__
                    detail = f"{status}, {reason}" if reason else status
                    print(f"[Warn] Cloudflare inference for {filename} on {model} failed ({detail}).", flush=True)
                    if code in (401, 402, 429):
                        cloudflare_available = False
                        break
                    if code in (403, 404, 410):
                        unavailable_models.add(model)
        if pollinations_key is None:
            if cloudflare_reason:
                print(f"[Warn] Cloudflare configuration unavailable. {cloudflare_reason}", flush=True)
            key = os.environ.get("POLLINATIONS_API_KEY", "").strip()
            if not key or not pollinations_quest_key(key):
                raise RuntimeError(
                    "Cloudflare image generation is unavailable. Configure CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN "
                    "for a Workers Free account with Billing Read, or set POLLINATIONS_API_KEY "
                    "to a valid Quest-balance-only Pollinations key."
                )
            pollinations_key = key
            print("Generating Flux artwork using Pollinations Quest credits.")
        try:
            return fetch_flux_image(prompt, render_style, seed, width, height, pollinations_key), FLUX_MODEL
        except urllib.error.HTTPError as error:
            if error.code == 402:
                raise RuntimeError("Pollinations declined Flux generation. Check the available Quest credits.") from error
            raise RuntimeError(f"Pollinations could not generate {filename} (HTTP {error.code}).") from error
        except (OSError, ValueError, http.client.HTTPException) as error:
            raise RuntimeError(f"Flux did not return a usable image for {filename}.") from error

    def save_picture(filename, prompt, seed, width, height, *, target_folder=folder_id, render_style=scene_style,
                     thumbnail=False, references=(), qa_visual=None):
        nonlocal reused
        if target_folder == folder_id and filename in existing_files:
            reused += 1
            cost.cache_hit("art")
            return None, existing_files[filename]
        if time.monotonic() >= deadline:
            raise RuntimeError(f"Flux generation timed out before {filename}.")
        picture, model = generate_picture(filename, prompt, seed, width, height, render_style,
                                          thumbnail=thumbnail, references=references)
        if qa_visual is not None:
            def regenerate():
                print(f"Image check flagged {filename}. Generating one alternative.", flush=True)
                retry, retry_model = generate_picture(filename, prompt, seed + QA_RETRY_SEED, width, height, render_style,
                                                      thumbnail=thumbnail, references=references)
                provider_counts[retry_model] += 1
                if width == 1280 and not thumbnail:
                    cost.new_long_art(limit)  # the retry is a new Long image too
                return retry
            picture = checker.review(filename, picture, prompt, qa_visual, regenerate)
        file_id = upsert_bytes(service, filename, picture, "image/jpeg", target_folder)
        if target_folder == folder_id:
            existing_files[filename] = file_id
        provider_counts[model] += 1
        count = len(references) if model in {CLOUDFLARE_FLUX_MODEL, CLOUDFLARE_THUMBNAIL_MODEL} else 0
        print(f"Generated {filename} with {model} ({count} image references).", flush=True)
        return model, file_id

    def references_for(visual):
        if anonymous(visual) or visual.get("visual_basis") in ("illustrative", "metaphor"):
            return ()
        return tuple((char_id, portrait_images[char_id])
                     for char_id in dict.fromkeys(char_id for char_id in (visual.get("character_ids") or [])
                                                  if isinstance(char_id, str))
                     if char_id in portrait_images)

    def cached_image_name(filename, prompt, seed, width, height, render_style, references):
        if not content_cache or selected_visual is not None:
            return filename
        reference_hashes = [(slot, hashlib.sha256(data).hexdigest()) for slot, data in references]
        request = [1, filename, prompt, seed, width, height, render_style, reference_hashes,
                   CLOUDFLARE_FLUX_MODEL, CLOUDFLARE_THUMBNAIL_MODEL, CLOUDFLARE_FALLBACK_MODEL, FLUX_MODEL]
        signature = hashlib.sha256(json.dumps(request, ensure_ascii=False).encode("utf-8")).hexdigest()[:20]
        return f"{Path(filename).stem}_{signature}.jpg"

    thumbnail = {
        "visual_prompt": script.get("thumbnail_prompt", ""),
        "visual_basis": script.get("thumbnail_visual_basis"),
        "setting_id": script.get("thumbnail_setting_id"),
        "creator_setting": bool(script.get("content_format") and script.get("thumbnail_setting_id")),
        "character_ids": [script.get("thumbnail_character_id")],
        "anonymous_subject": script.get("thumbnail_anonymous_subject"),
    }
    short_visuals = script.get("short_visuals") or []
    if (include_short or asset in REFRESH_ASSETS[1:]) and len(short_visuals) < 3:
        fallback = [{"visual_prompt": prompt} for prompt in script.get("short_visual_prompts") or []]
        fallback = fallback or script["scenes"][:3]
        short_visuals = [*short_visuals, *(fallback[index % len(fallback)] for index in range(len(short_visuals), 3))]
    selected_scene = next((scene for scene in script["scenes"] if scene["scene_id"] == scene_id), None)
    long_scenes = [scene for scene in script["scenes"] if scene["scene_id"] not in skip_scene_ids]
    if scene_id is not None and selected_scene is None:
        raise ValueError(f"No scene {scene_id} in {episode_id}.")
    selected_short = REFRESH_ASSETS.index(asset) - 1 if asset in REFRESH_ASSETS[1:] else None
    selected_visual = selected_scene
    if asset == "thumbnail":
        selected_visual = thumbnail
    elif selected_short is not None:
        selected_visual = short_visuals[selected_short]

    def anonymous(visual):
        return uses_anonymous_art(visual, script.get("opening_mode"), category)

    targets = [selected_visual] if selected_visual is not None else []
    if selected_visual is None and not long_only:
        targets.append(thumbnail)
    if selected_visual is None:
        targets.extend(scene for scene in long_scenes if not defer_long and not scene.get("visual_pool"))
    pool_scenes = [selected_scene] if selected_scene else long_scenes
    for scene in pool_scenes:
        targets.extend(pool_visual(scene, item) for item in scene.get("visual_pool", [])
                       if item["visual_id"] in allocated)
    if selected_visual is None and include_short and not long_only:
        targets.extend(short_visuals)
    if any(anonymous(visual) for visual in targets):
        prefix = f"{prefix}{ANONYMOUS_ART_VERSION}"
    chosen_ids = {
        char_id for visual in targets
        if not anonymous(visual) and visual.get("visual_basis") not in ("illustrative", "metaphor")
        for char_id in (visual.get("character_ids") or []) if isinstance(char_id, str)
    }
    if portraits_only and portrait_ids is not None:
        chosen_ids = set(portrait_ids)
    needed_cast = [(position, character) for position, character in cast if character["id"] in chosen_ids]
    missing_appearances = chosen_ids - characters.keys()
    if missing_appearances:
        print(f"[Warn] {len(missing_appearances)} visual characters lack a saved appearance. Using scene prompts.",
              flush=True)

    if selected_visual is None and not defer_long and not long_only and portrait_ids is None:
        for _, character in cast:
            if character["id"] not in chosen_ids:
                character.pop("reference", None)

    if needed_cast:
        # The archive cleanup prunes JPGs in the episode folder and leaves this subfolder intact.
        ref_folder = get_or_create_folder(service, "character_references", folder_id)
        files = list_files_in_folder(service, ref_folder)
        generated_portraits = 0
        reused_portraits = 0
        for index, character in needed_cast:
            char_id = character["id"]
            appearance = character["appearance"]
            series_portrait = character.get("series_portrait") or {}
            if series_portrait.get("file_id"):
                # A recurring series character keeps the canonical portrait from its first released episode.
                reused_portraits += 1
                cost.cache_hit("art")
                if cloudflare_available:
                    try:
                        portrait_images[char_id] = cloudflare_image_reference(service, series_portrait["file_id"])
                    except (HttpError, OSError, ValueError, http.client.HTTPException) as error:
                        print(f"[Warn] Series portrait unavailable for {char_id} ({type(error).__name__}). "
                              "Using text.", flush=True)
                character["reference"] = {"image_file": series_portrait["image_file"], "series": True}
                continue
            basename, prompt, seed = portrait_asset(character, scene_style, seed_base, index,
                                                     retake=(portrait_retakes or {}).get(char_id, 0))
            image_name, details_name = f"{basename}.jpg", f"{basename}.json"
            model = None
            file_id = files.get(image_name)
            if not file_id:
                try:
                    model, file_id = save_picture(image_name, prompt, seed, 640, 640, target_folder=ref_folder)
                except (RuntimeError, HttpError, *VISUAL_PROVIDER_ERRORS) as error:
                    if not allocated:
                        raise
                    print(f"[Warn] Portrait unavailable for {char_id} ({type(error).__name__}). Using text.")
                    continue
                generated_portraits += 1
            if cloudflare_available and file_id:
                try:
                    portrait_images[char_id] = cloudflare_image_reference(service, file_id)
                except (HttpError, OSError, ValueError, http.client.HTTPException) as error:
                    print(f"[Warn] Character portrait unavailable for {char_id} ({type(error).__name__}). Using text.")
            if details_name not in files:
                details = {
                    "character_id": char_id, "appearance": appearance, "image_file": image_name,
                    "portrait_prompt": prompt, "visual_style": scene_style,
                }
                if model:
                    details["model"] = model
                if model and model != CLOUDFLARE_FALLBACK_MODEL:
                    details["seed"] = seed
                upsert_json(service, details_name, details, ref_folder)
            character["reference"] = {
                "image_file": f"character_references/{image_name}",
                "details_file": f"character_references/{details_name}",
            }
        print(f"Character references saved: {len(needed_cast)} ({generated_portraits} new portraits, "
              f"{reused_portraits} series portraits reused).")
    if portraits_only:
        return

    def save_scene(visual, filename, seed, width, height, *, previous_frame=None, asset=None):
        """``asset`` (``short_1``…) labels the image check of a Short frame; Long frames carry their scene."""
        prompt = (anonymous_art_prompt(visual) if anonymous(visual)
                  else scene_image_prompt(visual, bible, characters, people=people))
        references = references_for(visual)
        if previous_frame:
            references = (*references[:3], (CLOUDFLARE_PREVIOUS_FRAME_REF, previous_frame))
        filename = cached_image_name(filename, prompt, seed, width, height, scene_style, references)
        model, file_id = save_picture(filename, prompt, seed, width, height, references=references,
                                      qa_visual=None if anonymous(visual) else {**visual, **({"asset": asset} if asset else {})})
        if model and width == 1280:
            cost.new_long_art(limit)
        return filename, model, file_id

    def save_pool(scene, tag):
        nonlocal reused
        pool = ordered_pool(scene)
        old_base = scene.get("image_file")
        for position, item in enumerate(pool, 1):
            key = item["visual_id"]
            pinned = item.get("image_file") or (old_base if position == 1 else None)
            if resume and pinned in existing_files:
                item["image_file"] = pinned
                reused += 1
                cost.cache_hit("art")
                continue
            if key not in allocated:
                item.setdefault("image_file", "")
                print(f"[Warn] {key} exceeds the visual budget. Using fallback.")
                continue
            filename = f"{tag}scene_{scene['scene_id']:03d}_v{position:02d}.jpg"
            salt = int(hashlib.sha256((tag + key).encode()).hexdigest()[:6], 16)
            try:
                item["image_file"], _, _ = save_scene({**pool_visual(scene, item), "visual_id": key}, filename,
                                                       seed_base + salt, 1280, 720)
            except (RuntimeError, HttpError, *VISUAL_PROVIDER_ERRORS) as error:
                item["image_file"] = item.get("image_file") or ""
                print(f"[Warn] {key} unavailable ({type(error).__name__}). Using fallback.")
        scene["image_file"] = (pool[0].get("image_file") or old_base or
                               f"scene_{scene['scene_id']:03d}.jpg")

    def previous_reference(previous, scene, file_id):
        if (not anonymous(scene) and not (previous and anonymous(previous)) and cloudflare_available
                and CLOUDFLARE_FLUX_MODEL not in unavailable_models and file_id
                and continues_previous_frame(previous, scene)):
            try:
                return cloudflare_image_reference(service, file_id)
            except (HttpError, *VISUAL_PROVIDER_ERRORS) as error:
                print(f"[Warn] Previous frame unavailable for scene {scene['scene_id']} ({type(error).__name__}).",
                      flush=True)
        return None

    def save_thumbnail(filename, seed):
        symbolic = anonymous(thumbnail)
        base = anonymous_art_prompt(thumbnail) if symbolic else scene_image_prompt(thumbnail, bible, characters,
                                                                                    people=people)
        prompt = thumbnail_composition(base, anonymous=symbolic)
        references = references_for(thumbnail)
        filename = cached_image_name(filename, prompt, seed, 1280, 720, style, references)
        save_picture(filename, prompt, seed, 1280, 720, render_style=style, thumbnail=True, references=references,
                     qa_visual=None if symbolic else {**thumbnail, "asset": "thumbnail"})
        return filename

    if selected_visual is not None:
        tag = uuid4().hex[:12]
        seed = int(tag[:6], 16)
        if selected_scene and selected_scene.get("visual_pool"):
            save_pool(selected_scene, f"refresh_{tag}_")
        elif selected_scene is not None:
            filename = f"scene_{scene_id:03d}_{tag}.jpg"
            previous = next((scene for scene in script["scenes"] if scene["scene_id"] == scene_id - 1), None)
            reference = None
            if not anonymous(selected_scene) and cloudflare_available and continues_previous_frame(previous, selected_scene):
                files = list_files_in_folder(service, folder_id)
                previous_name = previous.get("image_file") or f"scene_{scene_id - 1:03d}.jpg"
                reference = previous_reference(previous, selected_scene, files.get(previous_name))
            save_scene(selected_scene, filename, seed, 1280, 720, previous_frame=reference)
            selected_scene["image_file"] = filename
        elif asset == "thumbnail":
            filename = f"thumbnail_{tag}.jpg"
            save_thumbnail(filename, seed)
            script["thumbnail_image_file"] = filename
        else:
            filename = f"short_{selected_short + 1:03d}_{tag}.jpg"
            names = list(script.get("short_image_files") or [])
            names.extend(f"short_{index:03d}.jpg" for index in range(len(names) + 1, 4))
            names[selected_short] = filename
            save_scene(selected_visual, filename, seed, 720, 1280, asset=f"short_{selected_short + 1}")
            script["short_image_files"] = names
        print(f"Visuals ready: {dict(provider_counts)}, targeted refresh.", flush=True)
        return

    if not long_only:
        script["thumbnail_image_file"] = save_thumbnail(f"{prefix}thumbnail_base.jpg", seed_base + 900)

    previous_scene, previous_file = None, None
    base_visuals = {}
    for scene in long_scenes:
        index = scene["scene_id"]
        if scene.get("visual_pool"):
            save_pool(scene, prefix)
            previous_scene, previous_file = scene, existing_files.get(scene["image_file"])
            continue
        if defer_long:
            continue
        pinned = scene.get("image_file")
        if long_only and pinned in existing_files:
            base_visuals[index] = scene
            previous_scene, previous_file = scene, existing_files[pinned]
            reused += 1
            cost.cache_hit("art")
            continue
        filename = f"{prefix}scene_{index:03d}.jpg"
        previous_frame = None
        if content_cache or filename not in existing_files:
            previous_frame = previous_reference(previous_scene, scene, previous_file)
        intent = (base_intents or {}).get(index)
        visual = {**scene, "visual_prompt": intent["visual_prompt"], "shot_type": intent["shot_type"]} if intent else scene
        try:
            scene["image_file"], model, previous_file = save_scene(
                visual, filename, seed_base + index, 1280, 720, previous_frame=previous_frame,
            )
        except (RuntimeError, *VISUAL_PROVIDER_ERRORS) as error:
            if not (long_only and script.get("story_first")):
                raise
            scene["image_file"] = filename
            scene["art_fallback_reason"] = f"Scene artwork generation unavailable ({type(error).__name__})"
            previous_scene, previous_file = None, None
            continue
        base_visuals[index] = visual
        if previous_frame and model == CLOUDFLARE_FLUX_MODEL:
            print(f"Scene {index}: reused the preceding frame for setting continuity.", flush=True)
        previous_scene = scene
    if include_short and not long_only:
        script["short_image_files"] = []
        for index, visual in enumerate(short_visuals, start=1):
            filename = f"{prefix}short_{index:03d}.jpg"
            filename, _, _ = save_scene(visual, filename, seed_base + 100 + index, 720, 1280, asset=f"short_{index}")
            script["short_image_files"].append(filename)
    resolved_extra = {}
    for scene in long_scenes:
        index = scene["scene_id"]
        candidates = [(key, intent) for key, intent in (extra_art or {}).items()
                      if key == index or isinstance(key, str) and key.startswith(f"{index}_")]
        for key, intent in candidates:
            # Inherit the setting, cast and redaction policy of the approved scene.
            visual = {**scene, "visual_prompt": intent["visual_prompt"], "shot_type": intent["shot_type"]}
            base_visual = base_visuals.get(index)
            if base_visual and all(base_visual.get(field) == visual.get(field) for field in ("visual_prompt", "shot_type")):
                resolved_extra[key] = scene["image_file"]
                continue
            if anonymous(visual):
                visual.pop("anonymous_subject", None)
            try:
                reference = None
                if (not anonymous(scene) and cloudflare_available and CLOUDFLARE_FLUX_MODEL not in unavailable_models
                        and scene["image_file"] in existing_files):
                    try:
                        reference = cloudflare_image_reference(service, existing_files[scene["image_file"]])
                    except (HttpError, *VISUAL_PROVIDER_ERRORS) as error:
                        print(f"[Warn] Additional shot for scene {index} is using its character and setting references "
                              f"({type(error).__name__}).", flush=True)
                label = key.split("_", 1)[1] if isinstance(key, str) else "detail"
                salt = int(hashlib.sha256(label.encode()).hexdigest()[:4], 16) if isinstance(key, str) else 0
                filename, _, _ = save_scene(visual, f"{prefix}scene_{index:03d}_{label}.jpg",
                                            seed_base + 1200 + index + salt, 1280, 720, previous_frame=reference)
                resolved_extra[key] = filename
            except (RuntimeError, *VISUAL_PROVIDER_ERRORS) as error:
                print(f"[Warn] Additional artwork unavailable for scene {index} ({error}). Reframing its base image.",
                      flush=True)
                break
    print(
        f"Visuals ready: {dict(provider_counts)}, {reused} existing episode images reused."
    )
    return resolved_extra


def refresh_buffered_visuals(service, buffer_id, episode_id, brand, *, scene_id=None, asset=None):
    folders = [folder for folder in list_episode_folders(service, buffer_id) if folder["name"] == episode_id]
    if len(folders) != 1:
        raise ValueError(f"Expected one buffered folder named {episode_id}, found {len(folders)}.")
    folder_id = folders[0]["id"]
    package = read_json(service, "episode.json", folder_id)
    if package.get("episode_id") != episode_id or package.get("status") != "buffered" or package.get("youtube_upload"):
        raise ValueError(f"{episode_id} must be buffered and awaiting upload to replace its visuals.")
    cost.bind(episode_id, service, folder_id)
    script = package["script"]
    locked = locked_scene_ids(package)
    if scene_id is not None and scene_id in locked:
        raise ValueError(f"Scene {scene_id} of {episode_id} has locked shots. Unlock it in Buffer before refreshing its art.")
    if locked and scene_id is None and asset in (None, "all"):
        print(f"Keeping the artwork of locked scenes {', '.join(map(str, locked))}.", flush=True)
    # Write the replacement assets under unused names before switching the episode to them.
    prefix = f"refresh_{uuid4().hex[:12]}_"
    upload_visuals(service, folder_id, script, brand, episode_id, category=package.get("category", ""),
                   prefix=prefix, scene_id=scene_id, asset=asset,
                   **({"skip_scene_ids": tuple(locked)} if locked and scene_id is None else {}))
    upsert_json(service, "episode.json", package, folder_id)
    detail = f"scene {scene_id}" if scene_id is not None else asset or "visuals"
    print(f"Refreshed {episode_id} {detail} using the existing script.")
