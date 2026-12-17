"""Match the Drive music library to the catalog and rank tracks for each chapter."""

import json
import unicodedata
from collections import Counter
from dataclasses import dataclass
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from statistics import median

from foliocase.channel.categories import category_key
from foliocase.artwork.scene_direction import MUSIC_MOODS, cue_value, scene_tension


CATALOG_PATH = Path(__file__).with_name("youtube_audio_library.json")
GROUP_MOODS = {
    "hustle_and_momentum": ("momentum",),
    "high_stakes_risk": ("tension", "momentum"),
    "breakthrough_triumph": ("triumph", "momentum"),
    "deep_focus_flow": ("momentum", "reflective"),
    "urgency_and_execution": ("momentum", "tension"),
    "calm_clarity": ("reflective",),
    "investigative_mystery": ("investigative", "tension"),
    "contrarian_tension": ("tension", "investigative"),
    "analytical_depth": ("investigative", "reflective"),
    "modern_wealth_confidence": ("momentum", "investigative"),
    "market_crisis_and_risk": ("tension", "investigative"),
    "disciplined_growth": ("reflective", "momentum"),
    "dark_shadow_and_manipulation": ("tension", "investigative"),
    "rising_mental_tension": ("tension",),
    "emotional_introspection": ("reflective",),
    "existential_melancholy": ("reflective",),
    "deep_weight_and_stoicism": ("reflective", "tension"),
    "ethereal_reflection": ("reflective",),
    "cinematic_worldbuilding": ("momentum", "reflective"),
    "plot_twist_and_thriller": ("tension", "investigative"),
    "epic_climax_and_drama": ("triumph", "tension"),
}
INTENSITY = {"low": 1, "low_medium": 2, "medium": 3, "medium_high": 4, "high": 5, "very_high": 6}
DEFAULT_INTENSITY = {"tension": 5, "investigative": 4, "momentum": 3, "reflective": 2, "triumph": 5}
DELIVERY_MOODS = {
    "tense": "tension", "urgent": "tension", "reveal": "investigative", "curious": "investigative",
    "reflective": "reflective", "tender": "reflective", "sad": "reflective",
    "motivated": "momentum", "energetic": "momentum", "hopeful": "triumph", "triumphant": "triumph",
}


@dataclass(frozen=True)
class CatalogTrack:
    title: str
    artist: str
    category: str
    group: str
    moods: tuple
    intensity: int
    gain_db: float
    needs_credit: bool

    @property
    def stem(self):
        return f"{self.title} - {self.artist}"


@dataclass(frozen=True)
class MusicProfile:
    mood: str
    intensity: float
    preferred_group: str = ""


@lru_cache(maxsize=1)
def music_catalog():
    raw = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))
    return tuple(
        CatalogTrack(row["track"], row["artist"], category, group, GROUP_MOODS[group],
                     INTENSITY[row["intensity"]], row["recommended_gain_db"], row["attribution_required"])
        for category, groups in raw.items()
        for group, rows in groups.items()
        for row in rows
    )


def chapter_profiles(scenes, chapters, category, old_group=None):
    default_mood = next((track.moods[0] for track in music_catalog() if track.category == category), "investigative")
    old_moods = GROUP_MOODS.get(old_group, ()) if isinstance(old_group, str) else ()
    profiles = {}
    for _, rows in groupby(enumerate(scenes), key=lambda item: chapters[item[0]]):
        chapter = list(rows)
        index, opening = chapter[0]
        explicit = cue_value(opening, "music_mood", MUSIC_MOODS)
        if explicit == "subtle_suspense":
            explicit = "investigative"
        cues = Counter()
        for _, scene in chapter:
            for field in ("chapter_delivery", "emotion", "delivery"):
                cue = scene.get(field)
                if isinstance(cue, str) and cue in DELIVERY_MOODS:
                    cues[DELIVERY_MOODS[cue]] += 1
                    break
        inferred = cues.most_common(1)
        if explicit in DEFAULT_INTENSITY:
            mood = explicit
        elif old_moods:
            mood = old_moods[0]
        else:
            mood = inferred[0][0] if inferred and explicit != "steady" else default_mood
        tensions = [scene_tension(scene) for _, scene in chapter]
        levels = [level for level in tensions if level]
        intensity = median(levels) if levels else DEFAULT_INTENSITY[mood]
        # Suspense cues explicitly marked subtle fit a quieter track.
        if opening.get("music_mood") == "subtle_suspense":
            intensity = min(intensity, 4)
        prefer = old_group if old_moods and explicit not in DEFAULT_INTENSITY else ""
        profiles[index] = MusicProfile(mood, intensity, prefer)
    return profiles


def music_rank(track, profile, category):
    mood_rank = track.moods.index(profile.mood) if profile.mood in track.moods else 2
    return (
        mood_rank,
        bool(profile.preferred_group and track.group != profile.preferred_group),
        abs(track.intensity - profile.intensity),
        track.category != category,
    )


def normalized_name(name):
    text = unicodedata.normalize("NFKD", name.casefold())
    return "".join(char for char in text if char.isalnum())


def files_with_suffix(files, suffix):
    return tuple(
        (item["name"], item["id"]) for item in files
        if item["name"].strip().casefold().endswith(suffix)
    )


def match_filename(files, stem, suffix):
    full_name = (stem + suffix).casefold()
    exact = [(name, file_id) for name, file_id in files if name.casefold() == full_name]
    if exact:
        return exact
    key = normalized_name(stem)
    return [(name, file_id) for name, file_id in files if normalized_name(name.rsplit(".", 1)[0]) == key]


def catalog_matches(files):
    """Yield one result per catalog entry, keeping ambiguous results visible."""
    tracks = music_catalog()
    title_counts = Counter(normalized_name(track.title) for track in tracks)
    for track in tracks:
        matches = match_filename(files, track.stem, ".mp3")
        exact = matches and all(name.casefold() == (track.stem + ".mp3").casefold() for name, _ in matches)
        if not exact:
            reverse = match_filename(files, f"{track.artist} - {track.title}", ".mp3")
            matches = list(dict.fromkeys([*matches, *reverse]))
        if not matches and title_counts[normalized_name(track.title)] == 1:
            matches = match_filename(files, track.title, ".mp3")
        yield track, matches


def episode_music_profiles(episode):
    script = episode["script"]
    scenes = script["scenes"]
    chapters = [scene.get("chapter", f"Part {idx}").strip() for idx, scene in enumerate(scenes, 1)]
    category = category_key(episode.get("category"))
    return chapter_profiles(scenes, chapters, category, script.get("bgm_mood"))
