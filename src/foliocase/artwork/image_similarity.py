"""Perceptual similarity of rendered frames. A reviewer signal only, never an automatic creative judge."""

from itertools import combinations
from pathlib import Path

from PIL import Image, ImageOps

HASH_SIZE = 8
NEAR_DUPLICATE_BITS = 6  # Of 64. Lower means more alike; crops and grading changes usually stay above this.


def difference_hash(path):
    """64-bit dHash: compares neighbouring pixels of a small greyscale copy, so it survives resizing and JPEG noise."""
    with Image.open(path) as picture:
        small = ImageOps.grayscale(picture).resize((HASH_SIZE + 1, HASH_SIZE), Image.Resampling.LANCZOS)
    pixels = list(small.getdata())
    bits = 0
    for row in range(HASH_SIZE):
        for column in range(HASH_SIZE):
            left = pixels[row * (HASH_SIZE + 1) + column]
            bits = bits << 1 | (left > pixels[row * (HASH_SIZE + 1) + column + 1])
    return bits


def near_duplicates(paths, *, threshold=NEAR_DUPLICATE_BITS):
    """Return pairs of distinct files whose frames look nearly identical, with the bit distance."""
    hashes = {}
    for path in dict.fromkeys(Path(item) for item in paths):
        try:
            hashes[path.name] = difference_hash(path)
        except (OSError, ValueError):
            continue
    pairs = []
    for (left, a), (right, b) in combinations(sorted(hashes.items()), 2):
        distance = bin(a ^ b).count("1")
        if distance <= threshold:
            pairs.append({"assets": [left, right], "distance_bits": distance})
    return pairs


def frame_similarity(directory, shots):
    """Compare the distinct artwork assets of a timed storyboard and map each pair back to its scenes."""
    scenes = {}
    for shot in shots:
        asset = shot.get("asset")
        if isinstance(asset, str) and Path(asset).name == asset and shot.get("visual_type", "artwork") == "artwork":
            scenes.setdefault(asset, set()).add(shot.get("scene_id"))
    pairs = near_duplicates([Path(directory, asset) for asset in scenes])
    for pair in pairs:
        pair["scene_ids"] = sorted({scene for asset in pair["assets"] for scene in scenes[asset] if scene is not None})
    return {"compared_assets": len(scenes), "threshold_bits": NEAR_DUPLICATE_BITS, "near_duplicates": pairs}


# Look consistency: a recurring character's wardrobe and colouring should stay close between frames that show
# only that character. A colour-palette distance cannot recognise faces, so it only asks a human to look.
LOOK_BINS = 4  # per channel, 64 colour bins
LOOK_MIN_FRAMES = 3
LOOK_DISTANCE = .5  # half of the palette moved to other colours


def palette(path):
    """Normalised 64-bin colour histogram of the central region, where the subject usually stands."""
    with Image.open(path) as picture:
        width, height = picture.size
        centre = picture.convert("RGB").crop((width // 4, height // 6, width * 3 // 4, height * 5 // 6)).resize((48, 48))
    counts = [0] * LOOK_BINS ** 3
    step = 256 // LOOK_BINS
    for red, green, blue in centre.getdata():
        counts[(red // step) * LOOK_BINS ** 2 + (green // step) * LOOK_BINS + blue // step] += 1
    total = sum(counts) or 1
    return [count / total for count in counts]


def _distance(left, right):
    return sum(abs(a - b) for a, b in zip(left, right)) / 2


def single_character_assets(shots, scenes):
    """Artwork assets that show exactly one character, from the visual pool frame or the scene's cast."""
    frames = {item["visual_id"]: item.get("character_ids") or []
              for scene in scenes for item in scene.get("visual_pool") or [] if item.get("visual_id")}
    cast = {scene.get("scene_id"): scene.get("character_ids") or [] for scene in scenes}
    assets = {}
    for shot in shots:
        asset = shot.get("asset")
        if not isinstance(asset, str) or Path(asset).name != asset or shot.get("visual_type", "artwork") != "artwork":
            continue
        people = frames.get(shot.get("visual_id"), cast.get(shot.get("scene_id"), []))
        if len(people) == 1:
            entry = assets.setdefault(asset, {"character_id": people[0], "scene_ids": set()})
            entry["scene_ids"].add(shot.get("scene_id"))
    return assets


def look_consistency(directory, shots, scenes):
    """Frames whose colouring departs from the character's other frames. Uncertain by design: a human decides."""
    groups = {}
    for asset, entry in single_character_assets(shots, scenes).items():
        try:
            groups.setdefault(entry["character_id"], []).append((asset, entry["scene_ids"], palette(Path(directory, asset))))
        except (OSError, ValueError):
            continue
    checks = []
    checked = 0
    for character, rows in sorted(groups.items()):
        if len(rows) < LOOK_MIN_FRAMES:
            continue
        checked += 1
        for asset, scene_ids, own in rows:
            others = [values for name, _, values in rows if name != asset]
            mean = [sum(column) / len(others) for column in zip(*others)]
            distance = _distance(own, mean)
            if distance >= LOOK_DISTANCE:
                checks.append({"character_id": character, "asset": asset, "distance": round(distance, 3),
                               "scene_ids": sorted(scene for scene in scene_ids if scene is not None)})
    return {"checked_characters": checked, "threshold": LOOK_DISTANCE, "look_checks": checks,
            "method": "colour palette of single-character frames; faces are not compared"}
