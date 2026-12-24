"""Depth parallax: one still split into far, middle and near layers that move with the camera.

The camera follows the same push, pull and pan as today's zoompan (``scene_motion`` and ``scene_picture_filter``),
so the edit keeps its feel. Each layer takes a share of the move: the near layer moves with the camera, the far
layer less, which reads as depth. Layers start aligned, and the difference between near and far is capped so the
filled-in edges behind people never show as halos.
"""

from functools import lru_cache
import math

FACTORS = (.35, .7, 1.0)  # far, middle, near: share of the camera's move
HALO_CAP = .025  # largest near-to-far displacement, as a share of the frame width
STATIC_DRIFT = .025  # a held shot still drifts a little, so its depth reads
FAR_QUANTILE, NEAR_QUANTILE = 40, 75  # depth percentiles that separate the layers
OVERSCAN = {False: 1.25, True: 1.5}  # zoompan scales 1280x720 frames from 1600x900, Shorts from 1080x1920


def ease(amount):
    amount = min(1., max(0., amount))
    return amount * amount * (3 - 2 * amount)


def camera_path(move, frames, *, vertical=False, fps=25):
    """Per frame (zoom, x) where x is the window's left edge as a share of the free width (0.5 is centred).

    Mirrors ``scene_motion`` and ``scene_picture_filter``: framing, direction, opening push, pooled holds and the
    reframe of a repeated base image.
    """
    framing, zoom_in = move.get("framing") or "", bool(move.get("zoom_in", True))
    pooled, reframe = bool(move.get("pooled")), bool(move.get("reframe"))
    path = []
    for frame in range(frames):
        progress = min(1., frame / max(1, frames - 1))
        x = .5
        if framing == "wide":
            zoom = 1.06
            start, delta = (.23, .54) if zoom_in else (.77, -.54)
            x = start + delta * progress
        elif framing == "interaction":
            zoom = 1.02 + .055 * progress
        elif framing in ("close_up", "detail"):
            zoom = 1.025
        else:
            amount = .13 if move.get("opening") or vertical else .105
            zoom = 1.025 + amount * (progress if zoom_in else 1 - progress)
            start, shift = (.40, .20) if zoom_in else (.60, -.20)
            x = start + shift * progress
        if pooled and frames > 4 * fps:
            zoom = 1 + .04 * progress if zoom_in else 1.04 - .04 * progress
        elif pooled and framing in ("close_up", "detail"):
            x = .25 if zoom_in else .75
        if reframe and framing != "wide":
            zoom += .20 if framing == "detail" else .13 if framing == "close_up" else .065
        path.append((zoom, x))
    if path and all(abs(zoom - path[0][0]) < 1e-9 and abs(x - path[0][1]) < 1e-9 for zoom, x in path):
        # A held shot: drift gently in the shot's direction so the layers separate.
        path = [(zoom + STATIC_DRIFT * (index / max(1, frames - 1) if zoom_in else 1 - index / max(1, frames - 1)), x)
                for index, (zoom, x) in enumerate(path)]
    return path


def layer_factors(path, size, canvas):
    """Each layer's share of the move, scaled down when the near-to-far difference would exceed the halo cap."""
    width = size[0]
    zoom0, x0 = path[0]
    largest = 0.
    for zoom, x in path:
        free = canvas[0] - canvas[0] / zoom
        pan = abs(x - x0) * free * width * zoom / canvas[0]
        push = abs(zoom - zoom0) * width / 2
        largest = max(largest, (pan + push) * (1 - FACTORS[0]))
    strength = min(1., HALO_CAP * width / largest) if largest > 0 else 1.
    return tuple(1 - strength * (1 - factor) for factor in FACTORS)


def window(zoom, x, canvas):
    width, height = canvas[0] / zoom, canvas[1] / zoom
    return (canvas[0] - width) * x, (canvas[1] - height) * .5, width, height


def affine(zoom, x, canvas, size):
    left, top, width, _ = window(zoom, x, canvas)
    scale = size[0] / width
    return [[scale, 0., -scale * left], [0., scale, -scale * top]]


@lru_cache(maxsize=6)
def _layers(key, rgb_bytes, depth_bytes, shape, canvas):
    import cv2
    import numpy as np

    rgb = np.frombuffer(rgb_bytes, np.uint8).reshape(shape + (3,))
    depth = np.frombuffer(depth_bytes, np.float32).reshape(shape)
    return prepare_layers(rgb, depth, canvas)


def prepare_layers(rgb, depth, canvas):
    """Far, middle and near layers at canvas size: (BGR image, alpha or None)."""
    import cv2
    import numpy as np

    bgr = cv2.resize(cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR), canvas, interpolation=cv2.INTER_AREA)
    depth = cv2.resize(depth, canvas, interpolation=cv2.INTER_LINEAR)
    far_q, near_q = np.percentile(depth, (FAR_QUANTILE, NEAR_QUANTILE))
    sigma = canvas[0] / 320

    def soft(threshold):
        ramp = np.clip((depth - (threshold - .06)) / .12, 0, 1)
        mask = ramp * ramp * (3 - 2 * ramp)
        return cv2.GaussianBlur(mask.astype(np.float32), (0, 0), sigma)

    near, middle = soft(near_q), soft(far_q)
    middle = np.maximum(middle, near)

    def filled(mask):
        """The picture with the area under ``mask`` painted from its surroundings."""
        hole = cv2.dilate((mask > .35).astype(np.uint8) * 255, np.ones((9, 9), np.uint8))
        if not hole.any():
            return bgr
        small = (canvas[0] // 2, canvas[1] // 2)
        painted = cv2.inpaint(cv2.resize(bgr, small, interpolation=cv2.INTER_AREA),
                              cv2.resize(hole, small, interpolation=cv2.INTER_NEAREST), 6, cv2.INPAINT_TELEA)
        painted = cv2.GaussianBlur(cv2.resize(painted, canvas, interpolation=cv2.INTER_LINEAR), (0, 0), 2)
        weight = cv2.GaussianBlur(hole.astype(np.float32) / 255, (0, 0), sigma)[..., None]
        return (painted * weight + bgr * (1 - weight)).astype(np.uint8)

    return [(filled(middle), None), (filled(near), middle), (bgr, near)]


def render_frames(rgb, depth, move, frames, size, *, vertical=False, atmosphere=None, fps=25):
    """BGR uint8 frames of the shot at ``size``."""
    import cv2
    import numpy as np

    canvas = (round(size[0] * OVERSCAN[vertical]), round(size[1] * OVERSCAN[vertical]))
    layers = _layers((rgb.shape, canvas), rgb.tobytes(), depth.astype(np.float32).tobytes(), rgb.shape[:2], canvas)
    path = camera_path(move, frames, vertical=vertical, fps=fps)
    factors = layer_factors(path, size, canvas)
    zoom0, x0 = path[0]
    for index, (zoom, x) in enumerate(path):
        frame = None
        for (image, alpha), factor in zip(layers, factors, strict=True):
            matrix = np.float32(affine(zoom0 + (zoom - zoom0) * factor, x0 + (x - x0) * factor, canvas, size))
            warped = cv2.warpAffine(image, matrix, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REFLECT)
            if frame is None or alpha is None:
                frame = warped
                if atmosphere is not None:
                    atmosphere.apply_behind(frame, index)
                continue
            weight = cv2.warpAffine(alpha, matrix, size, flags=cv2.INTER_LINEAR, borderMode=cv2.BORDER_REPLICATE)
            frame = cv2.blendLinear(warped, frame, weight, 1 - weight)
        if atmosphere is not None:
            atmosphere.apply(frame, index)
        yield frame


def displacement(move, frames, size, *, vertical=False):
    """Largest near-to-far displacement in pixels for a move, after the halo cap (for tests and reports)."""
    canvas = (round(size[0] * OVERSCAN[vertical]), round(size[1] * OVERSCAN[vertical]))
    path = camera_path(move, frames, vertical=vertical)
    factors = layer_factors(path, size, canvas)
    zoom0, x0 = path[0]
    largest = 0.
    for zoom, x in path:
        near = affine(zoom0 + (zoom - zoom0) * factors[2], x0 + (x - x0) * factors[2], canvas, size)
        far = affine(zoom0 + (zoom - zoom0) * factors[0], x0 + (x - x0) * factors[0], canvas, size)
        for px in (0, size[0] / 2, size[0]):
            # Where one canvas point lands in each layer: the difference is the visible slip.
            source = (px - near[0][2]) / near[0][0]
            largest = max(largest, abs(far[0][0] * source + far[0][2] - px))
    return largest if not math.isnan(largest) else 0.
