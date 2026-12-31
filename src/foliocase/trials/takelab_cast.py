"""Resolve a buffered episode's canonical portraits for TakeLab keyframes."""

from copy import deepcopy
import re

from foliocase.artwork import artwork_assets, artwork_providers, cast_gate
from foliocase.artwork.visual_direction import visual_character_entries
from foliocase.services import drive_utils
from foliocase.trials import takelab_keyframes as keys


def load_episode_cast(episode_id, destination, *, cached_only=False):
    try:
        artwork_providers.cloudflare_account()
    except ValueError as error:
        print(f"[TakeLab] Drive reference keyframes unavailable. {error} Checking Modal configuration.", flush=True)
        return {}
    drive = drive_utils.get_drive_service()
    root = drive_utils.channel_drive_root(drive, drive_utils.find_folder)
    buffer = drive_utils.find_folder(drive, "buffer", root) if root else None
    state = drive_utils.find_folder(drive, "state", root) if root else None
    folder = drive_utils.find_folder(drive, episode_id, buffer) if buffer else None
    if not folder or not state:
        raise ValueError("TakeLab could not find the buffered episode's Drive folder.")
    episode = drive_utils.read_json(drive, "episode.json", folder)
    if episode["episode_id"] != episode_id:
        raise ValueError("The Drive folder contains a different episode.")
    brand = drive_utils.read_json(drive, "brand.json", state)
    return prepare_cast(drive, folder, episode, brand, destination, cached_only=cached_only)


def prepare_cast(drive, folder, episode, brand, destination, *, cached_only=False):
    script = deepcopy(episode["script"])
    cast = [character for _, character in visual_character_entries(script.get("characters"))]
    if not cast:
        return {}

    def portrait_ids():
        portraits = drive_utils.find_folder(drive, "character_references", folder)
        files = drive_utils.list_files_in_folder(drive, portraits) if portraits else {}
        found = {}
        for character in cast:
            name = character["id"]
            if not keys.CHARACTER_ID.fullmatch(name):
                raise ValueError("Invalid character ID in the buffered visual cast.")
            series = character.get("series_portrait") or {}
            reference = (character.get("reference") or {}).get("image_file", "")
            match = re.fullmatch(r"character_references/(ref_[A-Za-z0-9_.-]+\.jpg)", reference)
            if series.get("file_id"):
                found[name] = series["file_id"]
            elif match and match[1] in files:
                found[name] = files[match[1]]
        return found

    saved = portrait_ids()
    needs_portraits = {character["id"] for character in cast} - saved.keys()
    gated = bool(episode.get("cast_review")) or cast_gate.cast_approval_enabled(brand, script)
    if gated:
        rows = cast_gate.portrait_rows(script)
        try:
            decision = drive_utils.read_json(drive, cast_gate.CAST_DECISION_FILE, folder)
        except FileNotFoundError:
            decision = episode.get("cast_review")
        if needs_portraits or not cast_gate.cast_approved(rows, decision):
            raise ValueError("Open Buffer → Cast and approve the saved portraits for this episode.")
    elif needs_portraits:
        if cached_only:
            raise ValueError("Keyframe recovery needs all canonical portraits already saved in Drive.")
        artwork_assets.upload_visuals(drive, folder, script, brand, episode["episode_id"],
                                      category=episode.get("category", ""), resume=True, portraits_only=True,
                                      portrait_ids=needs_portraits)
        saved = portrait_ids()
        missing = sorted(needs_portraits - saved.keys())
        if missing:
            raise ValueError(f"TakeLab could not prepare Drive portraits for {', '.join(missing)}.")

    destination.mkdir(parents=True, exist_ok=True)
    references = {}
    for name, file_id in sorted(saved.items()):
        image = artwork_providers.cloudflare_image_reference(drive, file_id)
        keys.image_format(image)
        path = destination / f"{name}.jpg"
        path.write_bytes(image)
        references[name] = path
    print(f"[TakeLab] Loaded {len(references)} canonical Drive portraits.", flush=True)
    return references
