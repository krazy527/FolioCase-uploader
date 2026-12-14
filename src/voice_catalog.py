"""Provider-specific presets for the existing FolioCase speech adapters."""

import json
from pathlib import Path


CATALOG_PATH = Path(__file__).with_name("voice_catalog.json")
CATALOG = json.loads(CATALOG_PATH.read_text(encoding="utf-8"))["providers"]


def registered_voice(provider, voice_id):
    return next((voice for voice in CATALOG[provider]["voices"] if voice["id"] == voice_id), None)


def default_narrator(provider):
    return registered_voice(provider, CATALOG[provider]["default_narrator"])


def character_voice(provider, actor):
    role = actor.get("voice_role")
    if provider not in {"elevenlabs", "edge"}:
        return None
    for compatible_role in (role, "male") if role == "male_firm" else (role,):
        candidates = [
            voice for voice in CATALOG[provider]["voices"]
            if voice.get("casting_enabled") and compatible_role in voice["roles"]
            and voice["language"].casefold().split("-", 1)[0] == "hi"
        ]
        if candidates:
            return max(candidates, key=lambda voice: sum(
                actor.get(field) is not None and actor[field] == voice.get(field)
                for field in ("perceived_age", "style")
            ))
    return None


def edge_settings(voice):
    return {"voice_id": voice["voice_ref"], "rate": voice.get("rate", "+0%"), "pitch": voice.get("pitch", "+0Hz")}
