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
