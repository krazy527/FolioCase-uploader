"""Custom sound-effect cues described in words, resolved from free and paid providers on demand.

A cue may name any lowercase kind when it carries a short English description (``prompt``). Rendering tries the
Drive cache, the built-in sounds, a Creative Commons 0 recording from Freesound and finally ElevenLabs sound
generation (paid production runs only). Every failure is soft: the cue is reported as skipped.
"""

from hashlib import sha256
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

from foliocase.services import cost_receipt as cost

CUSTOM_KIND = re.compile(r"^[a-z][a-z0-9_]{1,31}$")
SOURCES = ("auto", "freesound", "elevenlabs")
PROMPT_LIMITS = (4, 200)
CUE_DURATION_MS = (150, 4000)
MAX_AI_SFX_PER_RUN = 12
MAX_DOWNLOAD_BYTES = 10_000_000
REQUEST_TIMEOUT = 10
FREESOUND_SEARCH = "https://freesound.org/apiv2/search/text/"
ELEVENLABS_SFX = "https://api.elevenlabs.io/v1/sound-generation"
USER_AGENT = "FolioCase/1.0 (custom sound cues)"

_ai_generations = 0


class SoundUnavailable(Exception):
    """A provider had nothing usable; try the next one."""


def clean_prompt(value):
    """Return a normalized plain-ASCII description, or None when it is not a usable prompt."""
    if not isinstance(value, str):
        return None
    text = " ".join(value.split())
    low, high = PROMPT_LIMITS
    if not low <= len(text) <= high or not text.isascii() or not text.isprintable() or not re.search(r"[A-Za-z]", text):
        return None
    return text


def custom_fields(cue, *, builtin):
    """Validate the custom-sound fields of one cue.

    Returns ``{}`` for a built-in cue without a description, ``{"prompt", "source"}`` for a custom sound, and
    raises ``ValueError`` for anything else.
    """
    kind = cue.get("kind")
    prompt, source = cue.get("prompt"), cue.get("source", "auto")
    if source not in SOURCES:
        raise ValueError("Sound source must be auto, freesound or elevenlabs")
    if not isinstance(kind, str) or not (kind in builtin or CUSTOM_KIND.fullmatch(kind)):
        raise ValueError("Sound kinds use 2-32 lowercase letters, digits or underscores")
    if prompt is None:
        if kind not in builtin:
            raise ValueError(f"Describe the custom sound {kind} in 4-200 English characters")
        if source != "auto":
            raise ValueError("Choose a source only for a described sound")
        return {}
    cleaned = clean_prompt(prompt)
    if not cleaned:
        raise ValueError(f"Describe the sound {kind} in 4-200 plain English characters")
    return {"prompt": cleaned, "source": source}


def cache_name(kind, prompt, seconds):
    digest = sha256(f"{kind}|{prompt.lower()}|{seconds:.2f}".encode()).hexdigest()[:12]
    return f"custom_{kind}_{digest}"


def target_seconds(duration_ms):
    low, high = CUE_DURATION_MS
    ms = duration_ms if isinstance(duration_ms, (int, float)) else 1500
    return round(max(low, min(high, ms)) / 1000, 2)


def _read(request):
    with urllib.request.urlopen(request, timeout=REQUEST_TIMEOUT) as response:
        if int(response.headers.get("Content-Length") or 0) > MAX_DOWNLOAD_BYTES:
            raise SoundUnavailable("download exceeds the size cap")
        data = response.read(MAX_DOWNLOAD_BYTES + 1)
    if not data or len(data) > MAX_DOWNLOAD_BYTES:
        raise SoundUnavailable("empty or oversized download")
    return data


def freesound(prompt, seconds):
    """Download the best Creative Commons 0 match. Returns (audio bytes, provenance)."""
    key = os.environ.get("FREESOUND_API_KEY", "").strip()
    if not key:
        raise SoundUnavailable("FREESOUND_API_KEY is not configured")
    query = urllib.parse.urlencode({
        "query": prompt, "page_size": 5, "sort": "score",
        "filter": f'license:"Creative Commons 0" duration:[0.2 TO {max(2.0, seconds * 2 + 1):.1f}]',
        "fields": "id,name,username,license,duration,previews,url",
    })
    request = urllib.request.Request(f"{FREESOUND_SEARCH}?{query}",
                                     headers={"Authorization": f"Token {key}", "User-Agent": USER_AGENT})
    results = json.loads(_read(request)).get("results") or []
    for match in results:
        previews = match.get("previews") or {}
        url = previews.get("preview-hq-mp3") or previews.get("preview-hq-ogg")
        licence = str(match.get("license", ""))
        if not url or ("Creative Commons 0" not in licence and "publicdomain/zero" not in licence):
            continue
        data = _read(urllib.request.Request(url, headers={"User-Agent": USER_AGENT}))
        cost.media_attempt("freesound")
        return data, {"provider": "freesound", "license": "CC0-1.0", "source_id": str(match.get("id")),
                      "source": match.get("url") or f"https://freesound.org/s/{match.get('id')}/",
                      "creator": str(match.get("username") or "Freesound contributor"),
                      "credit": str(match.get("username") or "Freesound contributor"),
                      "intended_use": prompt}
    raise SoundUnavailable("no Creative Commons 0 match")


def elevenlabs(prompt, seconds):
    """Generate a sound with the paid ElevenLabs key, within the per-run cap. Returns (audio bytes, provenance)."""
    global _ai_generations
    key = os.environ.get("ELEVENLABS_PAID_API_KEY", "").strip()
    if not key:
        raise SoundUnavailable("ELEVENLABS_PAID_API_KEY is not configured")
    if _ai_generations >= MAX_AI_SFX_PER_RUN:
        raise SoundUnavailable(f"AI sound limit of {MAX_AI_SFX_PER_RUN} per run reached")
    body = json.dumps({"text": prompt, "duration_seconds": max(.5, min(5.0, seconds)),
                       "prompt_influence": .45}).encode()
    request = urllib.request.Request(ELEVENLABS_SFX, data=body, method="POST", headers={
        "xi-api-key": key, "Content-Type": "application/json", "Accept": "audio/mpeg", "User-Agent": USER_AGENT})
    _ai_generations += 1
    cost.media_attempt("elevenlabs_sfx", characters=len(prompt))
    data = _read(request)
    return data, {"provider": "elevenlabs", "license": "ElevenLabs paid plan output", "source_id": None,
                  "source": "ElevenLabs sound generation", "creator": "ElevenLabs", "credit": "ElevenLabs",
                  "intended_use": prompt}


def providers(source, *, allow_paid):
    """Provider names in the order to try them."""
    if source == "freesound":
        return ["freesound"]
    if source == "elevenlabs":
        return ["elevenlabs"] if allow_paid else []
    return ["freesound", *(["elevenlabs"] if allow_paid else [])]


def fetch(provider, prompt, seconds):
    return {"freesound": freesound, "elevenlabs": elevenlabs}[provider](prompt, seconds)


def paid_sounds_allowed():
    """Paid generation only in production and Drive Preview renders that have the paid key."""
    return (os.environ.get("FOLIOCASE_M2_MODE", "prod") != "trial"
            and bool(os.environ.get("ELEVENLABS_PAID_API_KEY", "").strip()))


PROVIDER_ERRORS = (SoundUnavailable, urllib.error.URLError, OSError, ValueError, json.JSONDecodeError)
