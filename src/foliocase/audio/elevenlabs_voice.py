"""Plan and request ElevenLabs narration."""

import base64
import hashlib
import http.client
import json
import math
import os
import re
import urllib.error
import urllib.request

from foliocase.channel.brand_copy import ending_invitation
from foliocase.drafting import cinematic
from foliocase.drafting.cinematic import short_story as validated_short_story
from foliocase.audio.pronunciation import voice_text
from foliocase.services import cost_receipt as cost
from foliocase.video.media_tools import ffmpeg
from foliocase.audio.narration_delivery import (
    DELIVERY, ELEVEN_FLASH, ELEVEN_MODELS, ELEVEN_MULTILINGUAL, ELEVEN_V3, elevenlabs_performance,
    multilingual_settings,
    configured_elevenlabs_model,
)
from foliocase.publishing import production_review as review
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge
from foliocase.audio.speech_audio import ELEVENLABS_FLASH_MASTER, ELEVENLABS_VOICE_MASTER, PCM_RATE
from foliocase.audio.speech_tracks import (
    REVIEW_VOICE_CACHE_VERSION, narration_holds, narration_tracks, performance_tracks, performance_units,
    voice_track_slot,
)
from foliocase.audio.story_sounds import hold_pieces
from foliocase.video.visual_pacing import provider_words
from foliocase.audio.voice_catalog import character_voice, default_narrator, registered_voice


ELEVENLABS_VOICES_BY_CATEGORY = {
    "general": "viraj",
    "entrepreneurship": "niraj",
    "productivity": "niraj",
    "critical thinking": "niraj",
    "personal finance": "niraj",
    "psychology": "niraj",
    "philosophy": "niraj",
    "philosophical fiction": "viraj",
    "fiction": "viraj",
    "romance": "viraj",
    "poetry": "viraj",
}
ELEVENLABS_CATEGORY_KEYWORDS = {
    "romance": {"romance", "romantic"},
    "poetry": {"poetry", "poem", "poems"},
    "fiction": {"fiction", "novel", "thriller", "mystery", "suspense", "crime"},
    "philosophy": {"philosophy", "philosophical"},
    "personal finance": {"finance", "investing", "investment", "wealth", "economics"},
    "entrepreneurship": {"entrepreneurship", "business", "startup", "startups"},
    "critical thinking": {"logic", "reasoning", "thinking"},
    "psychology": {"psychology", "behavior", "behaviour", "mindset"},
    "productivity": {"productivity", "habits", "habit"},
}
ELEVENLABS_CATEGORY_DELIVERY = {
    "philosophical fiction": (0.48, 0.96),
    "fiction": (0.48, 0.96),
    "entrepreneurship": (0.54, 1.0),
    "productivity": (0.52, 0.97),
    "critical thinking": (0.54, 0.98),
    "personal finance": (0.57, 0.98),
}
ELEVENLABS_SCENE_DELIVERY = {
    "curious": (-0.07, 0.01),
    "tense": (-0.10, -0.02),
    "reflective": (-0.04, -0.04),
    "chuckle": (-0.08, 0.0),
    "tearful": (-0.08, -0.04),
    "hmm": (-0.04, -0.03),
}


def elevenlabs_request(api_key, path, payload=None):
    request = urllib.request.Request(
        f"https://api.elevenlabs.io/v1/{path}",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8") if payload else None,
        headers={"xi-api-key": api_key, "Content-Type": "application/json"},
    )
    return urllib.request.urlopen(request, timeout=75)


def elevenlabs_subscription(api_key):
    with elevenlabs_request(api_key, "user/subscription") as response:
        subscription = json.load(response)
    tier = subscription.get("tier") if isinstance(subscription, dict) else None
    if not isinstance(tier, str) or not tier.strip():
        raise ValueError("ElevenLabs did not report a subscription tier.")
    return subscription


def elevenlabs_remaining_credits(subscription):
    used, limit = subscription.get("character_count"), subscription.get("character_limit")
    if type(used) is not int or type(limit) is not int or used < 0 or limit < 0:
        raise ValueError("ElevenLabs did not report a usable quota.")
    return max(0, limit - used)


def synthesize_elevenlabs(payload, path, voice_id, *, api_key, timed=False):
    endpoint = f"text-to-speech/{voice_id}"
    fmt = "?output_format=mp3_44100_128"
    if timed:
        try:
            cost.media_attempt("elevenlabs", characters=len(payload["text"]))
            with elevenlabs_request(api_key, f"{endpoint}/with-timestamps{fmt}", payload) as response:
                result = json.load(response)
            path.write_bytes(base64.b64decode(result["audio_base64"], validate=True))
            return provider_words(result.get("alignment")) or provider_words(result.get("normalized_alignment"))
        except urllib.error.HTTPError as error:
            if error.code not in (400, 404, 405, 422, 501):
                raise
            error.close()
            print("[Warn] ElevenLabs timing endpoint unavailable. Using measured speech pauses.", flush=True)
    cost.media_attempt("elevenlabs", characters=len(payload["text"]), retry=timed)
    with elevenlabs_request(api_key, f"{endpoint}{fmt}", payload) as response:
        path.write_bytes(response.read())
    return []


def elevenlabs_quota_exceeded(error):
    if error.code == 402:
        return True
    try:
        payload = json.load(error)
    except (http.client.HTTPException, OSError, ValueError):
        return False
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if not isinstance(detail, dict):
        return False
    return (detail.get("code") or detail.get("status")) in ("insufficient_credits", "quota_exceeded")


def elevenlabs_category_profile(category):
    category = " ".join((category or "").casefold().split())
    if category in ELEVENLABS_VOICES_BY_CATEGORY:
        return category
    words = set(re.findall(r"[a-z]+", category))
    return next((profile for profile, keywords in ELEVENLABS_CATEGORY_KEYWORDS.items() if keywords & words), "")


def select_elevenlabs_voice(episode):
    receipt = episode.get("youtube_upload", {})
    if receipt.get("voice_provider") == "elevenlabs" and receipt.get("elevenlabs_voice_id"):
        voice_id = receipt["elevenlabs_voice_id"]
    else:
        configured = json.loads(os.environ.get("ELEVENLABS_VOICE_IDS", "").strip() or "{}")
        if not isinstance(configured, dict):
            raise ValueError("ELEVENLABS_VOICE_IDS must be a JSON object.")
        voices = {" ".join(key.casefold().split()): value for key, value in configured.items()}
        book_id = (episode.get("book_id") or "").strip().casefold()
        category = " ".join((episode.get("category") or "").casefold().split())
        profile = elevenlabs_category_profile(category)
        preset = registered_voice("elevenlabs", ELEVENLABS_VOICES_BY_CATEGORY.get(profile))
        voice_id = (
            voices.get(book_id)
            or voices.get(category)
            or voices.get(profile)
            or (preset or {}).get("voice_ref")
            or os.environ.get("ELEVENLABS_VOICE_ID", "").strip()
            or default_narrator("elevenlabs")["voice_ref"]
        )
    if not isinstance(voice_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", voice_id.strip()):
        raise ValueError("Add a saved ElevenLabs voice ID to the M2 voice mapping or set ELEVENLABS_VOICE_ID.")
    return voice_id.strip()


def elevenlabs_audio_tracks(episode, voice_id, *, model=ELEVEN_FLASH, commercial=False, include_outro=True):
    script = episode["script"]
    category = elevenlabs_category_profile(episode.get("category"))
    stability, speed = ELEVENLABS_CATEGORY_DELIVERY.get(category, (0.52, 0.98))
    scenes = script["scenes"]
    short_beats = validated_short_story(script)
    narrations = narration_tracks(scenes, include_outro=include_outro, adaptive=model != ELEVEN_FLASH,
                                 short_cta=short_call_to_action(validated_short_bridge(script, short_beats), script),
                                 outro=ending_invitation(script))
    narrations.extend((voice_text(beat), "curious" if index == 0 else "", "", [])
                      for index, beat in enumerate(short_beats))
    holds = narration_holds(scenes, include_outro=include_outro, short_story=short_beats)
    short_count = len(short_beats)
    by_id = {scene.get("scene_id"): scene for scene in scenes}
    beat_tracks = performance_tracks(script, include_outro)
    cast_voices = cinematic_cast_voices(episode, voice_id) if cinematic.enabled(script) else {}
    tracks = {}
    for index, (narration, delivery, _, _) in enumerate(narrations, start=1):
        track_holds = holds[index - 1]
        long_opening = index == 1
        short_opening = bool(short_count and index == len(narrations) - short_count + 1)
        opening = long_opening or short_opening
        if beat_tracks[index - 1]:
            performance = []
            for unit, spoken in performance_units(beat_tracks[index - 1]):
                speaker, tone = unit["speaker"], unit["tone"]
                selected = cast_voices.get(speaker, voice_id)
                if model == ELEVEN_FLASH:
                    setting = DELIVERY[tone]
                    payload = {"text": spoken, "voice_settings": {
                        "stability": setting.stability, "speed": setting.speed, "similarity_boost": .75,
                    }}
                elif model == ELEVEN_V3:
                    tag = DELIVERY[tone].tag
                    payload = {"text": f"{tag} {spoken}" if tag else spoken,
                               "voice_settings": {"stability": DELIVERY[tone].stability, "similarity_boost": .75}}
                else:
                    payload = {"text": spoken, "voice_settings": multilingual_settings(tone, tone)}
                performance.append(({**payload, "_voice_id": selected, "_performance": {
                    **unit, "voice_id": selected, "intended_speaker": speaker,
                    "speaker": "narrator" if selected == voice_id else speaker,
                }}, unit["pause_ms"]))
            inputs = [model, PCM_RATE, ELEVENLABS_VOICE_MASTER, REVIEW_VOICE_CACHE_VERSION, cinematic.VERSION, performance]
        elif model == ELEVEN_FLASH and not opening:
            if not delivery and "?" in narration:
                delivery = "curious"
            change_stability, change_speed = ELEVENLABS_SCENE_DELIVERY.get(delivery, (0.0, 0.0))
            settings = {
                "stability": round(stability + change_stability, 2),
                "speed": round(speed + change_speed, 2),
                "similarity_boost": 0.75,
            }
            performance = [({"text": narration, "voice_settings": settings}, 0)]
            # Keep previously paid Flash tracks addressable by their original fingerprints.
            inputs = [model, voice_id, PCM_RATE, ELEVENLABS_FLASH_MASTER, narration, settings]
            if track_holds:
                # A story sound ends the request after its anchor; the hold is the pause before the next one.
                performance = [({"text": piece, "voice_settings": settings}, ms)
                               for piece, ms in hold_pieces(narration, track_holds)]
                inputs.append({"story_holds": track_holds})
        else:
            excerpt = index > len(narrations) - short_count
            before = after = ""
            if index <= len(scenes):
                scene = scenes[index - 1]
                chapter = scene.get("chapter")
                if index > 1 and scenes[index - 2].get("chapter") == chapter:
                    before = scenes[index - 2]["narration"]
                if index < len(scenes) and scenes[index].get("chapter") == chapter:
                    after = scenes[index]["narration"]
            elif excerpt:
                beat = short_beats[index - (len(narrations) - short_count) - 1]
                scene = by_id.get(beat["scene_id"], {"chapter_delivery": "curious"})
            else:
                scene = {"chapter_delivery": "tender"}
            performance = elevenlabs_performance(narration, scene, model, excerpt=excerpt, before=before, after=after,
                                                 opening=opening, holds=track_holds or None)
            master = ELEVENLABS_FLASH_MASTER if model == ELEVEN_FLASH else ELEVENLABS_VOICE_MASTER
            inputs = [model, voice_id, PCM_RATE, master, performance]
        if commercial:
            # Audio generated on a Free subscription is for noncommercial uploads.
            inputs.append("commercial")
        digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()[:20]
        slot = voice_track_slot(index, len(scenes), include_outro)
        tracks[f"eleven_voice_{slot:03d}_{digest}.flac"] = [
            ({**payload, "model_id": model}, pause) for payload, pause in performance
        ]
    return tracks


def cinematic_cast_voices(episode, narrator_id):
    receipt = episode.get("youtube_upload") or {}
    if receipt.get("youtube_video_id") and isinstance(receipt.get("cinematic_cast_voices"), dict):
        configured = receipt["cinematic_cast_voices"]
    elif receipt.get("youtube_video_id"):
        configured = {}
    else:
        try:
            configured = json.loads(os.environ.get("ELEVENLABS_CAST_VOICE_IDS") or "{}")
        except ValueError:
            print("[Warn] ELEVENLABS_CAST_VOICE_IDS is invalid JSON. Using the configured narrator.", flush=True)
            configured = {}
    configured = configured if isinstance(configured, dict) else {}
    cast = cinematic.safe_cast(episode["script"].get("cast"))
    voices = {"narrator": narrator_id}
    for speaker, actor in cast.items():
        if speaker == "narrator":
            continue
        preset = character_voice("elevenlabs", actor) if not receipt.get("youtube_video_id") else None
        value = configured.get(speaker, configured.get(actor["voice_role"], (preset or {}).get("voice_ref")))
        voices[speaker] = value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9]{20}", value) else narrator_id
    return voices


class ElevenLabsModelConfigurationError(ValueError):
    """The configured model is outside the supported set."""


def elevenlabs_model_config(episode, commercial):
    receipt = episode.get("youtube_upload") or {}
    if receipt.get("youtube_video_id") and receipt.get("voice_provider") == "elevenlabs":
        return receipt.get("elevenlabs_model") or ELEVEN_FLASH
    model = configured_elevenlabs_model()
    if model == "auto":
        return ELEVEN_MULTILINGUAL if commercial else ELEVEN_FLASH
    if model not in ELEVEN_MODELS:
        raise ElevenLabsModelConfigurationError(
            "Set FOLIOCASE_ELEVENLABS_MODEL to auto, eleven_multilingual_v2, eleven_v3 or eleven_flash_v2_5."
        )
    return model


def elevenlabs_model_rates(api_key, preferred, *, can_switch):
    with elevenlabs_request(api_key, "models") as response:
        rows = json.load(response)
    if not isinstance(rows, list):
        raise ValueError("ElevenLabs did not return a model list.")
    models = {row.get("model_id"): row for row in rows
              if isinstance(row, dict) and isinstance(row.get("model_id"), str) and row.get("can_do_text_to_speech")}
    choices = (preferred, ELEVEN_MULTILINGUAL) if preferred == ELEVEN_V3 and can_switch else (preferred,)
    for model in choices:
        row = models.get(model)
        if not row:
            continue
        rates = row.get("model_rates")
        rates = rates if isinstance(rates, dict) else {}
        factor = rates.get("character_cost_multiplier")
        if factor is None:
            factor = row.get("token_cost_factor")
        if type(factor) not in (float, int) or not math.isfinite(factor) or factor <= 0:
            print(f"[Warn] ElevenLabs did not report a usable credit rate for {model}.", flush=True)
            continue
        # Use the undiscounted rate as the preflight ceiling.
        return model, factor, row.get("maximum_text_length_per_request")
    raise ValueError(f"ElevenLabs model {preferred} is unavailable for this account.")


def elevenlabs_part_name(payload, voice_id, commercial):
    request, actor_voice = elevenlabs_voice_request(payload, voice_id)
    digest = review.digest([actor_voice, commercial, PCM_RATE, request])[:24]
    return f"eleven_part_{digest}.flac"


def elevenlabs_track_parts(track, voice_id, commercial):
    if len(track) < 2 and "_performance" not in track[0][0]:
        return {}
    return {elevenlabs_part_name(payload, voice_id, commercial): payload for payload, _ in track}


def elevenlabs_voice_request(payload, voice_id):
    return ({key: value for key, value in payload.items() if not key.startswith("_")},
            payload.get("_voice_id", voice_id))


def decode_elevenlabs_part(payload, voice_id, api_key, wav, *, timed=False):
    raw = wav.with_suffix(".mp3")
    payload, voice_id = elevenlabs_voice_request(payload, voice_id)
    words = synthesize_elevenlabs(payload, raw, voice_id, api_key=api_key, timed=timed)
    ffmpeg("-xerror", "-i", str(raw), "-ac", "1", "-ar", str(PCM_RATE), "-c:a", "pcm_s16le", str(wav))
    return words
