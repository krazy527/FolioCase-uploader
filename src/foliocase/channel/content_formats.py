"""Shared structure and review questions for non-book queue entries."""

from dataclasses import dataclass
import re

from foliocase.channel.story_profile import check_preset_genre, validate_preset_genre, validate_story_profile


@dataclass(frozen=True)
class Treatment:
    label: str
    opening: str
    writing: str
    review: str


FORMATS = {
    "original_story": Treatment(
        "Original story", "fiction",
        "Open on a specific action. Follow one person's choice and its consequence. "
        "Let one concrete detail return with a new meaning. End on the payoff without explaining the moral.",
        "Can a first-time listener follow the choice and feel its consequence?"),
    "poetry": Treatment(
        "Poetry", "poetry",
        "Open with the first image. Give each stanza its own scene and preserve verse breaks with newlines. "
        "Let sound, rhythm and stillness carry the turn. A deliberate refrain may repeat. Avoid a prose summary.",
        "Do line breaks, breath and the return of any refrain support the final image?"),
    "kids_story": Treatment(
        "Children’s story", "fiction",
        "Use simple concrete words, a reassuring arc and one playful action a child can anticipate. "
        "Avoid frightening surprises, dangerous imitation, commercial appeals and requests for personal details.",
        "Is the language age-appropriate and is the action safe for a child to imitate?"),
    "explainer": Treatment(
        "Factual explainer", "idea",
        "Start with the viewer's question and a concrete observation. Explain one cause or step at a time. "
        "Use only the provided excerpts for factual assertions. Preserve uncertainty, qualifications and attribution. "
        "Separate illustration from evidence. End with a useful answer.",
        "Does each claim follow from the cited excerpt with the original qualifications intact?"),
    "custom": Treatment(
        "Narration", "custom",
        "Use the creator's requested order and tone. Deliver the purpose in the brief. "
        "Do not impose a fictional conflict or invent factual material.",
        "Does this follow the supplied structure, purpose and tone?"),
}


def validate_snapshot(snapshot, preset):
    if (not isinstance(snapshot, dict) or snapshot.get("base") != preset
            or not isinstance(snapshot.get("id"), str) or not re.fullmatch(r"preset_[a-f0-9]{32}", snapshot["id"])
            or type(snapshot.get("version")) is not int or snapshot["version"] < 1
            or any(not isinstance(snapshot.get(key), str) or not snapshot[key].strip() or len(snapshot[key]) > limit
                   for key, limit in (("name", 60), ("writing", 1200), ("review", 300)))):
        raise ValueError("Invalid creative preset snapshot. Check the queue entry and its base format.")
    validate_preset_genre(snapshot, preset)


def resolve_format(entry, brand):
    submission = entry.get("content_submission")
    if submission is None:
        return "book_narration", "book"
    if not isinstance(submission, dict):
        raise ValueError("Enter an episode submission")
    kind = submission.get("input_kind", "authored")
    preset = submission.get("preset") or (brand.get("content") or {}).get("preset")
    if kind not in ("authored", "brief") or not isinstance(preset, str) or preset not in FORMATS:
        raise ValueError("Choose a supported format and input type")
    if kind == "brief" and ("scenes" in submission or "directions" in submission):
        raise ValueError("Use authored mode to preserve supplied scenes and sound direction")
    if "creative_preset" in submission:
        validate_snapshot(submission["creative_preset"], preset)
    return preset, kind


def story_profile(entry, brand, preset):
    """Validate the episode's saved genre profile. Entries without one keep the general original-story path."""
    submission = entry.get("content_submission") or {}
    profile = submission.get("story_profile")
    if profile is not None:
        made_for_kids = (brand.get("content") or {}).get("made_for_kids") is True
        profile = validate_story_profile(profile, preset=preset, made_for_kids=made_for_kids)
    check_preset_genre(submission.get("creative_preset"), profile)
    return profile
