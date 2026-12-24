"""Depth maps for 2.5D: Depth Anything V2 Small (Apache-2.0), int8 ONNX, on the CPU.

The model is installed by scripts/install_motion_models.sh into FOLIOCASE_MOTION_MODELS. Depth is relative: 1 is the
nearest part of the picture, 0 the farthest. Maps are cached as 16-bit PNG by image hash, so a re-render, a retry or a
render shard never runs the model twice for the same picture.
"""

from functools import lru_cache
import hashlib
import os
from pathlib import Path

MODEL_FILE = "depth-anything-v2-small-int8.onnx"
MODEL_URL = ("https://huggingface.co/onnx-community/depth-anything-v2-small/resolve/"
             "4472b7362082ad9968fee890ca0f1e5aca36b93d/onnx/model_quantized.onnx")
MODEL_SHA256 = "fcf51f1b230362b28690bb9d1809bf0431f29cad20534e3f589bd7285547f20d"
INPUT_EDGE = 518  # the model's training size; both sides are rounded to multiples of 14
MEAN, STD = (0.485, 0.456, 0.406), (0.229, 0.224, 0.225)


def models_dir():
    return Path(os.environ.get("FOLIOCASE_MOTION_MODELS") or Path.home() / ".cache" / "foliocase" / "motion-models")


def model_path():
    return models_dir() / MODEL_FILE


def engine_status():
    """(available, reason): the depth engine needs numpy, OpenCV, onnxruntime and the installed model."""
    try:
        import cv2  # noqa: F401
        import numpy  # noqa: F401
        import onnxruntime  # noqa: F401
    except ImportError as error:
        return False, f"motion dependencies missing ({error.name})"
    if not model_path().is_file():
        return False, "depth model not installed (scripts/install_motion_models.sh)"
    return True, ""


@lru_cache(maxsize=1)
def session():
    import onnxruntime

    options = onnxruntime.SessionOptions()
    options.log_severity_level = 3
    return onnxruntime.InferenceSession(str(model_path()), options, providers=["CPUExecutionProvider"])


def estimate(rgb):
    """Relative depth of an RGB uint8 picture at its own size, float32 in [0, 1] with 1 nearest."""
    import cv2
    import numpy as np

    height, width = rgb.shape[:2]
    scale = INPUT_EDGE / max(width, height)
    size = (max(14, round(width * scale / 14) * 14), max(14, round(height * scale / 14) * 14))
    pixels = cv2.resize(rgb, size, interpolation=cv2.INTER_CUBIC).astype(np.float32) / 255
    pixels = ((pixels - MEAN) / STD).transpose(2, 0, 1)[None].astype(np.float32)
    raw = session().run(None, {session().get_inputs()[0].name: pixels})[0][0]
    low, high = np.percentile(raw, (2, 98))
    depth = np.clip((raw - low) / max(float(high - low), 1e-6), 0, 1).astype(np.float32)
    return cv2.resize(depth, (width, height), interpolation=cv2.INTER_LINEAR)


def file_digest(path):
    digest = hashlib.md5()
    with open(path, "rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def cached_depth(rgb, cache_dir, key, estimator=None):
    """The depth map for ``rgb``, read from or written to ``cache_dir/depth_<key>.png``."""
    import cv2
    import numpy as np

    path = Path(cache_dir) / f"depth_{key}.png"
    if path.is_file():
        stored = cv2.imread(str(path), cv2.IMREAD_UNCHANGED)
        if stored is not None and stored.shape[:2] == rgb.shape[:2]:
            return stored.astype(np.float32) / 65535
    depth = (estimator or estimate)(rgb)
    path.parent.mkdir(parents=True, exist_ok=True)
    # Parallel workers may map the same image; each writes its own file and the last complete one wins.
    temp = path.with_name(f"{path.stem}.{os.getpid()}.png")
    if cv2.imwrite(str(temp), np.round(depth * 65535).astype(np.uint16)):
        os.replace(temp, path)
    return depth
