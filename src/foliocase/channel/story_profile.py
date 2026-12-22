"""Genre-aware creative profile for original fiction.

The profile is configuration for writing and review only. It never selects a renderer and never relaxes the
rights, audience or release checks of the underlying ``original_story`` format.
"""

import json
from pathlib import Path
import re

CATALOG = json.loads(Path(__file__).with_name("story_catalog.json").read_text(encoding="utf-8"))
GENRES = CATALOG["genres"]
PROFILE_VERSION = 1
STORY_FORMAT = "original_story"
ID = re.compile(r"[a-z][a-z0-9_]{0,31}")
TEXT_LIMITS = {"setting": 200, "period": 80, "region": 80, "main_character": 300, "must_include": 600,
               "avoid": 600, "content_boundaries": 400, "premise": 600}
TARGET_MINUTES = range(2, 21)

MYSTERY_WRITING = (
    "Open on a concrete anomaly, decision, threat, consequence or specific question. Establish the protagonist's "
    "immediate goal and what can be lost. Reveal information in a deliberate order. Every clue must be visible or "
    "audible before the solution uses it. Distinguish clue, suspicion and confirmed fact. Red herrings must be "
    "plausible and must not cheat the viewer. Escalate through consequences, decisions or new information, not only "
    "louder music or darker images. The protagonist's choices affect the outcome. Resolve the central promise "
    "clearly; keep an ambiguous ending only when the ambiguity is intentional and emotionally meaningful. Do not add a "
    "moral paragraph after the payoff. Keep the twist out of the title, thumbnail, opening and Short unless it is "
    "the deliberate hook."
)
MYSTERY_REVIEW = (
    "Can a first-time viewer state the central mystery?",
    "Does the protagonist have a clear reason to investigate or respond?",
    "Are clues introduced before the reveal uses them?",
    "Does each important clue have a source scene and a payoff scene?",
    "Are red herrings fair and distinguishable from missing information?",
    "Does the reveal explain the key events without introducing an unearned new fact?",
    "Does the ending answer the opening promise?",
    "Is the story materially different from recent channel episodes?",
)
THRILLER_REVIEW = (
    "Is there a meaningful stake or deadline?",
    "Does pressure increase through story events or decisions?",
    "Does the audience understand what happens if the protagonist fails?",
    "Are pauses and silence used deliberately?",
    "Do edits preserve important information and avoid revealing a twist too early?",
)
SUBGENRE_NOTES = {
    "detective_mystery": "Let the investigator reason from fair clues the viewer also receives.",
    "psychological_thriller": "Build pressure from perception, memory and choice; keep the explanation grounded.",
    "supernatural_mystery": "Define one coherent supernatural rule early and never break it to solve the story.",
    "crime_thriller": "Show consequences of each move. Do not glamorize violence or give imitable instructions.",
    "domestic_suspense": "Find the threat inside ordinary routines and relationships.",
    "survival_suspense": "Make the danger physical and specific, with a clear way to fail.",
}
WRITING = {"mystery_thriller_suspense": MYSTERY_WRITING}
REVIEW = {"mystery_thriller_suspense": MYSTERY_REVIEW + THRILLER_REVIEW}


def enabled_genres():
    return [key for key, genre in GENRES.items() if genre["enabled"]]


def _choice(profile, key, options, label, *, optional=False):
    value = profile.get(key, "" if optional else None)
    if optional and value in ("", None):
        return ""
    if not isinstance(value, str) or value not in options:
        raise ValueError(f"Choose a supported {label}")
    return value


def validate_story_profile(profile, *, preset, made_for_kids=False):
    """Return the normalized episode story profile or raise with a creator-facing reason."""
    if not isinstance(profile, dict) or profile.get("schema_version") != PROFILE_VERSION:
        raise ValueError("Update the story profile. Its schema version is missing or unsupported.")
    if preset != STORY_FORMAT:
        raise ValueError("A genre profile applies only to the Original story format")
    if made_for_kids:
        raise ValueError("Genre fiction uses a general audience. Use the Children's story format for Made for Kids.")
    genre = _choice(profile, "genre", GENRES, "genre")
    if not GENRES[genre]["enabled"]:
        raise ValueError(f"{GENRES[genre]['label']} is not enabled yet. Add its review fixture first.")
    result = {
        "schema_version": PROFILE_VERSION, "format": STORY_FORMAT, "genre": genre,
        "subgenre": _choice(profile, "subgenre", GENRES[genre]["subgenres"], "subgenre", optional=True),
        "tone": _choice(profile, "tone", CATALOG["tones"], "tone"),
        "mood": _choice(profile, "mood", CATALOG["moods"], "mood"),
        "audience_profile": _choice(profile, "audience_profile", CATALOG["audience_profiles"], "audience"),
        "visual_style": _choice(profile, "visual_style", CATALOG["visual_styles"], "visual style"),
        "intensity": _choice(profile, "intensity", CATALOG["intensities"], "intensity"),
        "ending_type": _choice(profile, "ending_type", CATALOG["ending_types"], "ending", optional=True),
        "publishing_mode": "creator_approval",
    }
    if profile.get("publishing_mode", "creator_approval") != "creator_approval":
        raise ValueError("Genre fiction needs creator approval before release")
    if result["audience_profile"] == "family_all_ages" and result["intensity"] == "high":
        raise ValueError("High intensity does not fit a family audience. Lower the intensity or change the audience.")
    delivery = profile.get("delivery", {"long": True, "short": True, "duration_mode": "story_decides"})
    if not isinstance(delivery, dict) or delivery.get("long") is not True or delivery.get("short") is not True:
        raise ValueError("Release receipts currently support a Long plus a Short. Long-only and Short-only are not available.")
    mode = _choice(delivery, "duration_mode", CATALOG["duration_modes"], "duration mode")
    result["delivery"] = {"long": True, "short": True, "duration_mode": mode}
    if mode == "target":
        minutes = delivery.get("target_minutes")
        if type(minutes) is not int or minutes not in TARGET_MINUTES:
            raise ValueError("Choose a target length from 2 to 20 minutes, or let the story decide")
        result["delivery"]["target_minutes"] = minutes
    series = profile.get("series_id", "")
    if series not in ("", None) and (not isinstance(series, str) or not ID.fullmatch(series)):
        raise ValueError("Use a lowercase series ID with letters, numbers and underscores")
    recurring = profile.get("recurring_character_ids", [])
    if (not isinstance(recurring, list) or len(recurring) > 5
            or any(not isinstance(item, str) or not ID.fullmatch(item) for item in recurring)
            or len(set(recurring)) != len(recurring)):
        raise ValueError("List up to five distinct recurring character IDs")
    number = profile.get("episode_number")
    if number is not None and (type(number) is not int or not 1 <= number <= 999):
        raise ValueError("Use a series episode number from 1 to 999")
    title = profile.get("series_title", "")
    if not isinstance(title, str) or len(title) > 100:
        raise ValueError("Keep the series title within 100 characters")
    if (recurring or result["ending_type"] == "series_cliffhanger" or number is not None or title.strip()) and not series:
        raise ValueError("Recurring characters, episode numbers, series titles and cliffhangers need a series ID")
    if series:
        result["series_id"] = series
    if number is not None:
        result["episode_number"] = number
    if title.strip():
        result["series_title"] = " ".join(title.split())
    if recurring:
        result["recurring_character_ids"] = recurring
    for key, limit in TEXT_LIMITS.items():
        value = profile.get(key, "")
        if not isinstance(value, str) or len(value) > limit:
            raise ValueError(f"Keep {key.replace('_', ' ')} within {limit} characters")
        if value.strip():
            result[key] = " ".join(value.split())
    if profile.get("originality_declared") is not True:
        raise ValueError("Confirm that the story is original or that you hold the rights to its source material")
    result["originality_declared"] = True
    return result


def check_preset_genre(snapshot, profile):
    """A preset that pins a genre must be paired with an episode profile using that genre."""
    genre = (snapshot or {}).get("genre")
    if genre and (not profile or profile["genre"] != genre):
        raise ValueError("The selected preset uses a different genre. Reload the preset and choose it again.")


def validate_preset_genre(snapshot, base):
    if "genre" not in snapshot:
        return
    genre = snapshot["genre"]
    if base != STORY_FORMAT or not isinstance(genre, str) or genre not in GENRES or not GENRES[genre]["enabled"]:
        raise ValueError("Invalid creative preset genre. Genre presets build on Original story.")
    subgenre = snapshot.get("subgenre", "")
    if subgenre and subgenre not in GENRES[genre]["subgenres"]:
        raise ValueError("Invalid creative preset subgenre")


def writing_brief(profile):
    """Writer instructions added to the brief prompt only when a genre profile is selected."""
    notes = [WRITING.get(profile["genre"], ""), SUBGENRE_NOTES.get(profile.get("subgenre"), "")]
    delivery = profile["delivery"]
    if delivery["duration_mode"] == "target":
        notes.append(f"Aim for about {delivery['target_minutes']} minutes of narration without filler scenes.")
    else:
        notes.append("Let the story decide its length. Never add a scene only to reach a runtime.")
    details = {key: profile[key] for key in ("genre", "subgenre", "tone", "mood", "audience_profile", "intensity",
                                             "ending_type", "series_id", "series_title", "episode_number",
                                             "recurring_character_ids", *TEXT_LIMITS)
               if profile.get(key)}
    return (" ".join(filter(None, notes)) + "\nStory profile, treated as creator direction: "
            + json.dumps(details, ensure_ascii=False, sort_keys=True))


def review_questions(profile):
    return REVIEW.get((profile or {}).get("genre"), ())


def uses_mystery_checks(profile):
    return bool(profile) and GENRES[profile["genre"]]["checks"] == "mystery"


def content_scope(profile):
    """Fields copied into the content profile so history, analytics and lessons can scope by genre."""
    if not profile:
        return {}
    scope = {"story_profile_version": PROFILE_VERSION, "genre": profile["genre"], "tone": profile["tone"],
             "audience_profile": profile["audience_profile"], "visual_style": profile["visual_style"]}
    if profile.get("subgenre"):
        scope["subgenre"] = profile["subgenre"]
    for key in ("series_id", "episode_number", "series_title"):
        if profile.get(key):
            scope[key] = profile[key]
    return scope
