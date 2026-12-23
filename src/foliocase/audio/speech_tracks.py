"""Plan narration tracks, cast, delivery and measured performance."""

import hashlib
from itertools import groupby
import json
import math
from pathlib import Path
import re

from foliocase.channel.brand_copy import DEFAULT_SHORT_CTA, OUTRO_NARRATION, ending_invitation
from foliocase.video.caption_timing import speech_sentences
from foliocase.drafting import cinematic
from foliocase.audio.story_sounds import apply_holds, apply_trigger_holds, excerpt_holds
from foliocase.drafting.cinematic import short_story as validated_short_story
from foliocase.drafting.episode_opening import hook_sentence_count
from foliocase.audio.narration_delivery import DELIVERY, PAUSE_SCALE, pacing_tone, scene_delivery, sentence_delivery
from foliocase.publishing import production_review as review
from foliocase.video.render_settings import INTRO_DURATION, OUTRO_DURATION, SCENE_PAD
from foliocase.artwork.scene_direction import emotion_delivery, scene_tension
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge
from foliocase.audio.speech_audio import PCM_RATE, VOICE_MASTER
from foliocase.audio.speech_providers import (
    EDGE_NARRATOR, GEMINI_NARRATOR, GTTS_LANGUAGE, INDIC_CHAPTER_CONTINUITY, INDIC_CHAPTER_STYLES,
    INDIC_LINE_STYLES, INDIC_MODEL, NARRATOR, OPENING_DELIVERY_STYLES, SCENE_DELIVERY_STYLES,
    edge_delivery_voice_settings, indic_line_styles,
)
from foliocase.audio.voice_catalog import CATALOG, character_voice, edge_settings
from foliocase.audio.pronunciation import pin_pronunciations, voice_text


HF_AUDIO_CACHE_VERSION = 4
REVIEW_VOICE_CACHE_VERSION = 3


def narration_tracks(scenes, *, include_outro=True, short_story=(), adaptive=True, short_cta=DEFAULT_SHORT_CTA,
                     outro=(OUTRO_NARRATION, "")):
    tracks = []
    used = 0
    for _, chapter in groupby(scenes, key=lambda scene: scene.get("chapter")):
        chapter_scenes = list(chapter)
        implicit_delivery_used = False
        chapter_cues = (scene.get("chapter_delivery") for scene in chapter_scenes)
        chapter_style = next((
            INDIC_CHAPTER_STYLES[cue] for cue in chapter_cues
            if isinstance(cue, str) and cue in INDIC_CHAPTER_STYLES
        ), "")
        if chapter_style:
            chapter_style = f"{chapter_style} {INDIC_CHAPTER_CONTINUITY}"
        for scene in chapter_scenes:
            cue = scene.get("delivery")
            if not isinstance(cue, str):
                cue = ""
            if cue in OPENING_DELIVERY_STYLES and used < 3:
                used += 1
            elif cue not in SCENE_DELIVERY_STYLES or (not adaptive and cue not in {"curious", "tense", "reflective"}):
                cue = ""
            if not cue and not implicit_delivery_used:
                cue = emotion_delivery(scene)
                if adaptive and not cue:
                    candidate = scene_delivery(scene)
                    cue = candidate if candidate in SCENE_DELIVERY_STYLES else ""
                implicit_delivery_used = bool(cue)
            elif adaptive and not cue and scene_tension(scene) >= 4:
                candidate = scene_delivery(scene)
                cue = candidate if candidate in SCENE_DELIVERY_STYLES else ""
            narration = scene["narration"]
            line_styles = indic_line_styles(narration, scene.get("line_delivery"))
            if adaptive or not tracks:
                _, lines = sentence_delivery(narration, scene, opening=not tracks)
                hints = [INDIC_LINE_STYLES.get(tone, DELIVERY[tone].hint) if tone else "" for _, tone in lines]
                if any(hints):
                    line_styles = hints
            tracks.append((voice_text(scene), cue, chapter_style, line_styles))
    tracks.append((short_cta, "", "", []))
    if include_outro:
        tracks.append((*outro, "", []))
    by_id = {scene.get("scene_id"): scene for scene in scenes}
    for index, beat in enumerate(short_story):
        text = beat["narration"]
        scene = by_id.get(beat["scene_id"], {"chapter_delivery": "curious"})
        base, lines = sentence_delivery(text, scene, excerpt=True, opening=index == 0)
        hints = [DELIVERY[tone].hint if tone else "" for _, tone in lines]
        tracks.append((voice_text(beat), base, DELIVERY[base].hint, hints if any(hints) else []))
    return tracks


def narration_holds(scenes, *, include_outro=True, short_story=()):
    """Story-sound holds for each track of ``narration_tracks``, in the same order.

    Scene tracks carry their saved ``story_holds``; Short beats carry them remapped to the beat's words and
    shortened; the call to action and the outro carry none. Kept apart from the tracks so that tracks, their
    cache names and duration fingerprints stay exactly as they were for scenes without story sounds.
    """
    holds = [list(scene.get("story_holds") or ()) for scene in scenes]
    holds.extend([[]] * (1 + include_outro))
    by_id = {scene.get("scene_id"): scene for scene in scenes}
    for beat in short_story:
        scene = by_id.get(beat["scene_id"]) or {}
        holds.append(excerpt_holds(scene.get("story_holds"), scene.get("narration", ""), beat["narration"]))
    return holds


def held_track(track, holds):
    """The cache identity of a narration track: unchanged without holds, extended when the voice stops."""
    return (*track, {"story_holds": holds}) if holds else tuple(track)


def voice_track_slot(index, scene_count, include_outro):
    # The optional outro reserves its original slot so Shorts keep their cached names on upload retries.
    return index + (not include_outro and index > scene_count + 1)


def speech_voice_config(voice_cfg):
    return {key: value for key, value in voice_cfg.items() if key not in {"episode_edge_cast", "episode_indic_cast"}}


def provider_voice_cache_key(provider, config):
    if provider == "edge":
        return [[key, value] for key, value in EDGE_NARRATOR.items() if key not in config]
    if provider == "indic" and not config.get("indic_description"):
        return [NARRATOR]
    if provider == "gemini":
        return [config.get("gemini_voice", GEMINI_NARRATOR)]
    if provider == "gtts":
        return [config.get("gtts_language", GTTS_LANGUAGE)]
    return []


def narration_cache_filename(provider, voice_cfg, track, slot):
    config = speech_voice_config(voice_cfg)
    digest = review.digest([
        REVIEW_VOICE_CACHE_VERSION, provider, config, VOICE_MASTER, *provider_voice_cache_key(provider, config), *track,
    ])[:20]
    return f"review_{provider}_{slot:03d}_{digest}.flac"


MIN_BEAT_PAUSE_MS = 140


def breathe(beats, scene):
    """Slow story tones leave more room between beats than the 140 ms minimum; other scenes are unchanged."""
    scale = PAUSE_SCALE.get(pacing_tone(scene), 1)
    if scale > 1:
        floor = round(MIN_BEAT_PAUSE_MS * scale)
        for beat in beats:
            beat["pause_after_ms"] = max(beat.get("pause_after_ms") or 0, floor)


def performance_tracks(script, include_outro=True):
    scenes = script["scenes"]
    def track(scene, excerpt=None, *, opening):
        beats = cinematic.scene_beats(script, scene, excerpt)
        if excerpt is None and beats:
            # Story sounds: the narrator stops after the anchor so the sound has its own moment.
            apply_trigger_holds(beats)
            apply_holds(beats, scene.get("story_holds"), scene["narration"])
            breathe(beats, scene)
        if opening and beats and beats[0]["speaker"] == "narrator" and beats[0]["purpose"] == "story":
            if not script.get("story_first") or not beats[0]["performance_tags"]:
                beats[0]["cold_open"] = True
        if opening and excerpt is None and script.get("story_first") and beats:
            sentences = speech_sentences(scene["narration"])
            count = hook_sentence_count(scene, sentences, flexible=True)
            if count:
                prefix = " ".join(sentences[:count])
                position = 0
                for beat in beats:
                    end = position + len(beat["text"])
                    if position < len(prefix) <= end:
                        if end == len(prefix):
                            beat["pause_after_ms"] = max(beat["pause_after_ms"], 210)
                        else:
                            anchor = beat["text"][:len(prefix) - position].rstrip()
                            beat["inline_cues"] = [*beat["inline_cues"], {"after": anchor, "duration_ms": 210}]
                        break
                    position = end + 1
        pin_pronunciations(beats, scene.get("voice_dictionary"), field="text")
        return beats

    def short_track(scene, narration, index):
        beats = (track(scene, narration, opening=index == 0)
                 or adapted_performance(script, scene, narration, index))
        if beats:
            # The Short keeps its story sounds with a shorter hold.
            apply_trigger_holds(beats, short=True)
            apply_holds(beats, excerpt_holds(scene.get("story_holds"), scene["narration"], narration), narration)
        return beats

    tracks = [track(scene, opening=index == 0) for index, scene in enumerate(scenes)]
    tracks.extend([[]] * (1 + include_outro))
    by_id = {scene["scene_id"]: scene for scene in scenes}
    tracks.extend(short_track(by_id[beat["scene_id"]], beat["narration"], index)
                  for index, beat in enumerate(validated_short_story(script)))
    return tracks


QUOTES = "“”\"'‘’"


def adapted_performance(script, scene, narration, index):
    """Voice the scene's exact dialogue lines inside an adapted Short beat; the narrator reads everything else.

    Returns [] (plain narrator) when the beat quotes no dialogue line, so older Shorts render as before.
    """
    if not cinematic.enabled(script):
        return []
    lines = []
    for beat in cinematic.scene_beats(script, scene):
        spoken = beat["text"].strip(QUOTES + " ")
        if beat["speaker"] != "narrator" and len(spoken.split()) >= 2:
            lines.append((spoken, beat))
    text = " ".join(narration.split())
    matches = []
    for spoken, beat in lines:
        at = text.find(spoken)
        if at >= 0 and text.count(spoken) == 1 and not any(at < end and at + len(spoken) > start for start, end, _ in matches):
            matches.append((at, at + len(spoken), beat))
    if not matches:
        return []
    def narrator(words, number):
        return {"beat_id": f"short{index + 1}_n{number}", "speaker": "narrator", "text": words, "performance_tags": [],
                "purpose": "story", "mood": None, "pause_after_ms": 0, "inline_cues": [], "sfx_triggers": [],
                "skipped_sfx": []}
    beats, cursor = [], 0
    for number, (start, end, beat) in enumerate(sorted(matches, key=lambda row: row[0]), 1):
        # Opening and closing quotation marks stay with the spoken line, so the joined text is unchanged.
        while start > cursor and text[start - 1] in QUOTES:
            start -= 1
        while end < len(text) and text[end] in QUOTES:
            end += 1
        if before := text[cursor:start].strip():
            beats.append(narrator(before, number))
        beats.append({**beat, "beat_id": f"short{index + 1}_{beat['beat_id']}", "text": text[start:end].strip(),
                      "inline_cues": [], "sfx_triggers": [], "skipped_sfx": []})
        cursor = end
    if after := text[cursor:].strip():
        if beats and not any(char.isalnum() for char in after):
            beats[-1] = {**beats[-1], "text": beats[-1]["text"] + after}  # trailing danda or full stop
        else:
            beats.append(narrator(after, len(matches) + 1))
    return beats if " ".join(beat["text"] for beat in beats).replace(" ।", "।") == text.replace(" ।", "।") else []


def performance_units(beats):
    """Keep caption, pause and SFX anchors in the transcript while correcting the voice request."""
    defaults = {beat["beat_id"]: beat["voice_dictionary"] for beat in beats if beat.get("voice_dictionary")}
    for unit in cinematic.units(beats):
        dictionary = defaults.get(unit["beat_id"], {})
        yield unit, voice_text({"narration": unit["text"], "voice_dictionary": dictionary})


def performance_path(path):
    return Path(path).with_suffix(".performance.json")


def performance_rows(units, chunks, offsets, provider):
    return [
        {**unit, "provider": provider, "start_seconds": (offset + leading) / PCM_RATE,
         "end_seconds": (offset + len(data) // 2 - trailing) / PCM_RATE}
        for unit, ((data, leading, trailing, *_), _), offset in zip(units, chunks, offsets, strict=True)
    ]


def read_performance(path, pace=1):
    try:
        rows = json.loads(performance_path(path).read_text(encoding="utf-8"))
        return [{**row, "start_seconds": row["start_seconds"] / pace, "end_seconds": row["end_seconds"] / pace}
                for row in rows]
    except (OSError, ValueError, TypeError, KeyError):
        return []


def measured_performance(path, narration, pace):
    rows = read_performance(path, pace)
    if not rows or any(not isinstance(row.get("text"), str) or not isinstance(row.get("speaker"), str)
                       for row in rows):
        return []
    if " ".join(row["text"] for row in rows) != cinematic.text(narration):
        return []
    if any(not 0 <= row["start_seconds"] < row["end_seconds"] < math.inf
           or not row.get("beat_id") for row in rows):
        return []
    return rows


def performance_report(scene, beats, performance, playback_time, *, cut=(), voice=None):
    actual = []
    for row in performance:
        start, end = row["start_seconds"], row["end_seconds"]
        edges = [start, *(edge for edge in cut if start < edge < end), end]
        actual.extend({**row, "start_seconds": playback_time(left),
                       "end_seconds": playback_time(right, ending=True), "timing": "measured_turn"}
                      for left, right in zip(edges, edges[1:]))
    teaching = {beat["beat_id"] for beat in beats if beat["purpose"] == "teaching"}
    hook = scene.get("micro_hook")
    return {
        "scene_id": scene["scene_id"], "micro_hook": hook if isinstance(hook, dict) else None,
        "timing_status": "measured_turns" if actual else "narration_alignment_only",
        "planned_turns": [{"beat_id": beat["beat_id"], "speaker": beat["speaker"], "purpose": beat["purpose"]}
                          for beat in beats],
        "voice": voice, "measured_turns": actual,
        "voice_fallbacks": [
            {"beat_id": row["beat_id"], "intended_speaker": row["intended_speaker"],
             "start_seconds": row["start_seconds"],
             "reason": row.get("fallback_reason", "Character turn used the narrator voice")}
            for row in actual if row.get("fallback_reason") or row.get("intended_speaker", row["speaker"]) != row["speaker"]
        ],
        "measured_teaching_seconds": round(sum(row["end_seconds"] - row["start_seconds"] for row in actual
                                          if row["beat_id"] in teaching), 6) if actual else None,
    }


def cinematic_render_summary(performance, shots):
    measured = [turn for scene in performance for turn in scene["measured_turns"]]
    seconds = sum(row["end_seconds"] - row["start_seconds"] for row in measured)
    teaching = sum(scene["measured_teaching_seconds"] or 0 for scene in performance)
    return {
        "measured_scenes": sum(bool(scene["measured_turns"]) for scene in performance),
        "total_scenes": len(performance), "teaching_share_of_measured_speech": round(teaching / seconds, 4) if seconds else None,
        "hooks_to_review": [scene["scene_id"] for scene in performance
                           if (scene["micro_hook"] or {}).get("status") == "needs_editorial_review"
                           or not scene["micro_hook"]],
        "long_artwork_holds": [
            {"scene_id": shot["scene_id"], "shot_id": shot["shot_id"],
             "seconds": round(shot["end_seconds"] - shot["start_seconds"], 2)}
            for shot in shots if shot["visual_type"] == "artwork" and shot["end_seconds"] - shot["start_seconds"] > 15
        ],
    }


def edge_cast_settings(voice_cfg, actor):
    preset = character_voice("edge", actor)
    if preset:
        return edge_settings(preset)
    return {key: voice_cfg.get(key, default) for key, default in EDGE_NARRATOR.items()}


def indic_narrator(voice_cfg):
    description = voice_cfg.get("indic_description") or NARRATOR
    speakers = [voice["voice_ref"] for voice in CATALOG["indic"]["voices"]] + ["Bikram"]
    voice_ref = next((name for name in speakers if re.match(rf"\s*{re.escape(name)}\b", description, re.I)), None)
    return {"voice_ref": voice_ref, "description": description}


def indic_cast_settings(cast, voice_cfg, *, narrator_only=False):
    narrator = indic_narrator(voice_cfg)
    resolved = {"narrator": narrator}
    for speaker, actor in cast.items():
        if speaker == "narrator":
            continue
        preset = None if narrator_only else character_voice("indic", actor, avoid_voice_ref=narrator["voice_ref"])
        resolved[speaker] = {"voice_ref": preset["voice_ref"], "description": preset["description"]} if (
            preset and preset["voice_ref"] != narrator["voice_ref"]
        ) else narrator
    return resolved


def indic_track_cast(resolved, beats):
    """Only rekey tracks that actually use a different speaker description."""
    narrator = resolved["narrator"]
    return {speaker: resolved[speaker] for speaker in sorted({beat["speaker"] for beat in beats})
            if speaker in resolved and resolved[speaker] != narrator}


def episode_voice_config(episode, voice_cfg):
    if not cinematic.enabled(episode["script"]):
        return voice_cfg
    receipt = episode.get("youtube_upload") or {}
    saved = receipt.get("narration", {}).get("long", {}) if receipt.get("youtube_video_id") else {}
    voice_cfg = {**voice_cfg, **saved.get("narrator_settings", {})}
    cast = cinematic.safe_cast(episode["script"].get("cast"))
    edge_cast = saved.get("edge_cast")
    if edge_cast:
        voice_cfg.update(edge_cast["narrator"])
    else:
        edge_cast = {speaker: edge_cast_settings(voice_cfg, actor) for speaker, actor in cast.items()}
    legacy_indic = bool(receipt.get("youtube_video_id") and receipt.get("voice_provider") == "indic")
    indic_cast = saved.get("indic_cast")
    if indic_cast:
        voice_cfg["indic_description"] = indic_cast["narrator"]["description"]
    else:
        indic_cast = indic_cast_settings(cast, voice_cfg, narrator_only=legacy_indic)
    return {**voice_cfg, "episode_edge_cast": edge_cast, "episode_indic_cast": indic_cast}


def edge_cast_voice(voice_cfg, actor, tone, *, saved=None):
    settings = saved or edge_cast_settings(voice_cfg, actor)
    voice, rate, pitch = (settings[key] for key in ("voice_id", "rate", "pitch"))
    rate, pitch = edge_delivery_voice_settings(rate, pitch, tone)
    return {**speech_voice_config(voice_cfg), "voice_id": voice, "rate": rate, "pitch": pitch}


def narration_pace(durations, word_count, brand_clip_duration=INTRO_DURATION + OUTRO_DURATION):
    if word_count < 1800:
        return 1.0  # Leave earlier buffered scripts at their recorded pace.
    speech_seconds = sum(durations)
    overhead = len(durations) * SCENE_PAD + brand_clip_duration
    target = min(895.0, max(785.0, speech_seconds + overhead))
    if overhead >= target:
        raise ValueError("The intro and outro leave no room for narration within 15 minutes")
    pace = speech_seconds / (target - overhead)
    if not .78 <= pace <= 1.22:
        raise ValueError(f"Narration length {speech_seconds:.1f}s is outside the usable range for a 13-15 minute episode")
    return pace


def hf_audio_tracks(script, voice_cfg, *, include_outro=True):
    description = voice_cfg.get("indic_description") or NARRATOR
    scenes = script["scenes"]
    story = validated_short_story(script)
    narrations = narration_tracks(scenes, include_outro=include_outro, short_story=story,
                                 short_cta=short_call_to_action(validated_short_bridge(script, story), script),
                              outro=ending_invitation(script))
    holds = narration_holds(scenes, include_outro=include_outro, short_story=story)
    beats = performance_tracks(script, include_outro)
    resolved = voice_cfg.get("episode_indic_cast") or indic_cast_settings(cinematic.safe_cast(script.get("cast")), voice_cfg)
    tracks = {}
    for index, (narration, cue, chapter_style, line_styles) in enumerate(narrations, start=1):
        inputs = [HF_AUDIO_CACHE_VERSION, INDIC_MODEL, PCM_RATE, VOICE_MASTER, description, narration, cue]
        if chapter_style:
            inputs.append(chapter_style)
        if line_styles:
            inputs.append(line_styles)
        if beats[index - 1]:
            inputs.extend([cinematic.VERSION, beats[index - 1]])
            if selection := indic_track_cast(resolved, beats[index - 1]):
                inputs.append(selection)
        elif holds[index - 1]:
            inputs.append({"story_holds": holds[index - 1]})
        digest = hashlib.sha256(json.dumps(inputs, ensure_ascii=False).encode()).hexdigest()[:20]
        slot = voice_track_slot(index, len(scenes), include_outro)
        tracks[f"hf_voice_{slot:03d}_{digest}.flac"] = (
            narration, cue, chapter_style, line_styles, *([beats[index - 1]] if beats[index - 1] else []),
            *([] if beats[index - 1] or not holds[index - 1] else [{"story_holds": holds[index - 1]}]),
        )
    return tracks
