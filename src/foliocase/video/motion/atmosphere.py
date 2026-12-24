"""Atmosphere over a moving picture: rain, dust in the light, a flickering flame, drifting fog and a vignette.

Chosen from the scene's own words (visual prompt, narration, Story Bible location and time) in Hindi or English.
Every pattern is seeded by the episode and scene, so a re-render produces the same frames.
"""

import hashlib
import random
import re

KEYWORDS = {
    "rain": ("बारिश", "बरसात", "बूँद", "बूंद", "मूसलाधार", "rain", "monsoon", "storm", "drizzle", "downpour"),
    "dust": ("धूल", "गोदाम", "पुरानी दुकान", "dust", "attic", "library", "archive", "storeroom", "sunbeam", "shaft of light"),
    "flicker": ("दीया", "दिया", "दीये", "मोमबत्ती", "लालटेन", "अंगीठी", "चूल्हा", "मशाल", "diya", "candle", "lantern",
                "lamp", "torch", "fireplace", "hearth", "bonfire"),
    "fog": ("कोहरा", "धुंध", "धुआँ", "धुआं", "fog", "mist", "haze", "smoke", "misty"),
}
STRONG_MOODS = {"eerie", "tense", "suspenseful", "tension"}


def scene_text(scene, extra=""):
    parts = [scene.get("visual_prompt"), scene.get("narration"), scene.get("visual_anchor"), extra]
    return " ".join(part for part in parts if isinstance(part, str)).casefold()


def effects_for(scene, extra=""):
    """Sorted effect names for a scene; the vignette is always on and not listed."""
    text = scene_text(scene, extra)
    found = []
    for name, words in KEYWORDS.items():
        if any(re.search(rf"(?<!\w){re.escape(word.casefold())}", text) for word in words):
            found.append(name)
    return tuple(sorted(found))


def mood_of(scene):
    values = {str(scene.get(key) or "") for key in ("mood", "music_mood", "emotion")}
    return "strong" if values & STRONG_MOODS else "soft"


class Atmosphere:
    """Draws the chosen effects onto BGR frames in place."""

    def __init__(self, effects, size, seed, *, mood="soft", fps=25):
        import cv2
        import numpy as np

        self.effects = set(effects)
        self.size = size
        self.fps = fps
        rng = random.Random(seed)
        width, height = size
        self.rain = [(rng.uniform(0, width), rng.uniform(0, height), rng.uniform(650, 950), rng.uniform(14, 30))
                     for _ in range(70)] if "rain" in self.effects else []
        self.dust = [(rng.uniform(0, width), rng.uniform(0, height), rng.uniform(5, 16), rng.uniform(2, 7),
                      rng.uniform(1., 2.4), rng.uniform(0, 6.3)) for _ in range(34)] if "dust" in self.effects else []
        self.flicker_phase = rng.uniform(0, 6.3)
        if "fog" in self.effects:
            numeric_seed = int(hashlib.sha256(str(seed).encode()).hexdigest()[:16], 16)
            noise = np.random.default_rng(numeric_seed).random((height // 16 + 2, width // 8 + 2)).astype(np.float32)
            fog = cv2.GaussianBlur(cv2.resize(noise, (width * 2, height), interpolation=cv2.INTER_CUBIC), (0, 0), 18)
            fog = (fog - fog.min()) / max(1e-6, float(fog.max() - fog.min()))
            self.fog = (fog * 255).astype(np.uint8)
        else:
            self.fog = None
        strength = .42 if mood == "strong" else .30
        xs = np.linspace(-1, 1, width, dtype=np.float32)[None, :]
        ys = np.linspace(-1, 1, height, dtype=np.float32)[:, None]
        falloff = np.clip(np.sqrt(xs * xs * .8 + ys * ys * 1.1) - .35, 0, 1)
        self.vignette = (1 - strength * falloff ** 1.6)[..., None].astype(np.float32)

    def apply_behind(self, frame, index):
        """Effects that belong to the distance, drawn on the far layer: rain stays outside, behind the people."""
        import cv2

        seconds = index / self.fps
        height, width = frame.shape[:2]
        for x0, y0, speed, length in self.rain:
            y = (y0 + seconds * speed) % height
            x = (x0 - seconds * speed * .12) % width
            cv2.line(frame, (int(x), int(y)), (int(x - 3), int(y + length)), (225, 214, 200), 1, cv2.LINE_AA)
        return frame

    def apply(self, frame, index):
        """Effects in front of everything: fog, dust in the light, flame flicker and the vignette."""
        import cv2
        import numpy as np

        seconds = index / self.fps
        height, width = frame.shape[:2]
        if self.fog is not None:
            offset = int(seconds * 14) % width
            layer = self.fog[:, offset:offset + width]
            tinted = cv2.merge([layer, layer, layer])
            cv2.addWeighted(frame, 1., tinted, .10, -10, dst=frame)
        for x0, y0, drift, rise, radius, phase in self.dust:
            x = (x0 + seconds * drift) % width
            y = (y0 - seconds * rise + 6 * np.sin(seconds * .7 + phase)) % height
            cv2.circle(frame, (int(x), int(y)), max(1, int(radius)), (170, 214, 245), -1, cv2.LINE_AA)
        if "flicker" in self.effects:
            gain = 1 + .035 * np.sin(seconds * 7.3 + self.flicker_phase) * np.sin(seconds * 2.1 + 1)
            cv2.convertScaleAbs(frame, dst=frame, alpha=gain)
        np.multiply(frame, self.vignette, out=frame, casting="unsafe")
        return frame
