"""Described custom sound cues: validation, the provider waterfall, caching and safe skips."""

import io
import json
import shutil
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from foliocase.audio import custom_sfx, scene_sfx
from foliocase.audio.media_mix import select_cinematic_effects
from foliocase.audio.scene_sfx import SceneSoundCache, sound_key
from foliocase.drafting import cinematic
from foliocase.drafting.production_plan import EFFECTS, attach_plan, verify_plan
from media_support import requires_media

CLAP = "Two crisp hollow hand claps echoing in a stone courtyard"


def plan_with(cue):
    episode = {"content_profile": {"preset": "poetry", "youtube_language": "hi"},
               "script": {"scenes": [{"scene_id": 1, "narration": "उसने दो तालियाँ बजाईं।"}]}}
    base = {"anchor": "तालियाँ", "occurrence": 1, "offset_ms": 100, "duration_ms": 900}
    attach_plan(episode, {"content_submission": {"directions": [
        {"cues": [{**base, **cue}], "protect": [], "silent": False}]}})
    return episode


def test_builtin_effects_need_no_description():
    verify_plan(plan_with({"kind": "glass_clink"}))


def test_custom_kind_needs_a_plain_english_description():
    verify_plan(plan_with({"kind": "hand_claps", "prompt": CLAP}))
    verify_plan(plan_with({"kind": "temple_bell", "prompt": "A distant brass temple bell", "source": "freesound",
                           "duration_ms": 4000}))
    for cue, message in (({"kind": "hand_claps"}, "Describe the custom sound"),
                         ({"kind": "hand_claps", "prompt": "दो ताली"}, "plain English"),
                         ({"kind": "hand_claps", "prompt": "ab"}, "plain English"),
                         ({"kind": "Hand-Claps", "prompt": CLAP}, "lowercase"),
                         ({"kind": "hand_claps", "prompt": CLAP, "source": "spotify"}, "auto, freesound"),
                         ({"kind": "glass_clink", "source": "elevenlabs"}, "only for a described sound")):
        with pytest.raises(ValueError, match=message):
            verify_plan(plan_with(cue))


def test_cache_key_is_stable_and_prompt_sensitive():
    first = custom_sfx.cache_name("hand_claps", CLAP, .9)
    assert first == custom_sfx.cache_name("hand_claps", CLAP.upper().lower(), .9)
    assert first.startswith("custom_hand_claps_") and len(first) == len("custom_hand_claps_") + 12
    assert first != custom_sfx.cache_name("hand_claps", CLAP + " twice", .9)
    assert first != custom_sfx.cache_name("hand_claps", CLAP, 1.2)


def test_paid_generation_is_only_for_production_with_the_paid_key(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_PAID_API_KEY", "key")
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "prod")
    assert custom_sfx.paid_sounds_allowed()
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "trial")
    assert not custom_sfx.paid_sounds_allowed()
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "preview")
    monkeypatch.delenv("ELEVENLABS_PAID_API_KEY")
    assert not custom_sfx.paid_sounds_allowed()
    assert custom_sfx.providers("auto", allow_paid=False) == ["freesound"]
    assert custom_sfx.providers("elevenlabs", allow_paid=False) == []
    assert custom_sfx.providers("auto", allow_paid=True) == ["freesound", "elevenlabs"]


class FakeResponse(io.BytesIO):
    headers = {}

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def test_freesound_picks_only_creative_commons_zero(monkeypatch):
    monkeypatch.setenv("FREESOUND_API_KEY", "fs-key")
    requests = []
    results = {"results": [
        {"id": 1, "license": "Attribution", "previews": {"preview-hq-mp3": "https://cdn/1.mp3"}},
        {"id": 2, "license": "http://creativecommons.org/publicdomain/zero/1.0/", "username": "foley_artist",
         "url": "https://freesound.org/s/2/", "previews": {"preview-hq-mp3": "https://cdn/2.mp3"}},
    ]}

    def opener(request, timeout):
        requests.append(request)
        return FakeResponse(json.dumps(results).encode() if "search" in request.full_url else b"MP3")

    with patch.object(custom_sfx.urllib.request, "urlopen", side_effect=opener):
        data, provenance = custom_sfx.freesound(CLAP, .9)
    assert data == b"MP3"
    assert requests[0].get_header("Authorization") == "Token fs-key"
    assert 'license:"Creative Commons 0"' in requests[0].full_url.replace("%22", '"').replace("%3A", ":").replace("+", " ")
    assert requests[1].full_url == "https://cdn/2.mp3"
    assert provenance == {"provider": "freesound", "license": "CC0-1.0", "source_id": "2",
                          "source": "https://freesound.org/s/2/", "creator": "foley_artist",
                          "credit": "foley_artist", "intended_use": CLAP}


def test_elevenlabs_respects_the_run_cap(monkeypatch):
    monkeypatch.setenv("ELEVENLABS_PAID_API_KEY", "el-key")
    monkeypatch.setattr(custom_sfx, "_ai_generations", 0)
    bodies = []

    def opener(request, timeout):
        bodies.append(json.loads(request.data))
        assert request.get_header("Xi-api-key") == "el-key"
        return FakeResponse(b"MP3")

    with patch.object(custom_sfx.urllib.request, "urlopen", side_effect=opener):
        for _ in range(custom_sfx.MAX_AI_SFX_PER_RUN):
            custom_sfx.elevenlabs(CLAP, 9)
        with pytest.raises(custom_sfx.SoundUnavailable, match="limit"):
            custom_sfx.elevenlabs(CLAP, 1)
    assert len(bodies) == custom_sfx.MAX_AI_SFX_PER_RUN
    assert bodies[0] == {"text": CLAP, "duration_seconds": 5.0, "prompt_influence": .45}


def tone(path, seconds=1.2):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", f"sine=frequency=880:duration={seconds}",
                    "-c:a", "libmp3lame", str(path)], check=True)
    return path.read_bytes()


class FakeDrive:
    def __init__(self, cached=None):
        self.cached = cached or {}
        self.saved = {}


def drive_patches(drive):
    def download(_, file_id, target):
        Path(target).write_bytes(drive.cached[file_id])

    return (
        patch.object(scene_sfx, "get_or_create_folder", return_value="sfx-folder"),
        patch.object(scene_sfx, "list_files_in_folder", side_effect=lambda *_: {name: name for name in drive.cached}),
        patch.object(scene_sfx, "download_file", side_effect=download),
        patch.object(scene_sfx, "read_json", side_effect=lambda _, name, __: json.loads(drive.cached[name])),
        patch.object(scene_sfx, "upsert_bytes", side_effect=lambda _, name, data, *__: drive.saved.update({name: data})),
        patch.object(scene_sfx, "upsert_json", side_effect=lambda _, name, data, __: drive.saved.update({name: data})),
    )


@requires_media
def test_freesound_result_is_normalized_cached_and_reused(tmp_path):
    raw = tone(tmp_path / "raw.mp3")
    drive = FakeDrive()
    patches = drive_patches(drive)
    calls = []

    def fake_freesound(prompt, seconds):
        calls.append((prompt, seconds))
        return raw, {"provider": "freesound", "license": "CC0-1.0", "source_id": "2"}

    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], \
            patch.object(custom_sfx, "freesound", side_effect=fake_freesound), \
            patch.object(custom_sfx, "elevenlabs", side_effect=AssertionError("paid provider must not run")):
        cache = SceneSoundCache(object(), "state", tmp_path)
        path, length = cache.get_custom("hand_claps", prompt=CLAP, duration_ms=900)
        assert .15 <= length <= 2.5 and Path(path).exists()
        assert cache.get_custom("hand_claps", prompt=CLAP, duration_ms=900) == (path, length)
    assert calls == [(CLAP, .9)]
    name = custom_sfx.cache_name("hand_claps", CLAP, .9)
    assert set(drive.saved) == {f"{name}.wav", f"{name}.json"}
    assert drive.saved[f"{name}.json"]["license"] == "CC0-1.0"
    assert drive.saved[f"{name}.json"]["prompt"] == CLAP

    # A later run finds the Drive copy and calls no provider.
    reused = tmp_path / "second"
    reused.mkdir()
    drive.cached = {f"{name}.wav": drive.saved[f"{name}.wav"], f"{name}.json": json.dumps(drive.saved[f"{name}.json"])}
    patches = drive_patches(drive)
    with patches[0], patches[1], patches[2], patches[3], patches[4], patches[5], \
            patch.object(custom_sfx, "freesound", side_effect=AssertionError("cache must be used")):
        cache = SceneSoundCache(object(), "state", reused)
        assert cache.get_custom("hand_claps", prompt=CLAP, duration_ms=900)
        assert cache.provenance[sound_key("hand_claps", CLAP)]["provider"] == "freesound"


@requires_media
def test_paid_generation_runs_only_after_a_freesound_miss_and_when_allowed(tmp_path):
    raw = tone(tmp_path / "raw.mp3")
    miss = patch.object(custom_sfx, "freesound", side_effect=custom_sfx.SoundUnavailable("no match"))
    generate = patch.object(custom_sfx, "elevenlabs", return_value=(raw, {"provider": "elevenlabs"}))
    with miss, generate as paid:
        trial = SceneSoundCache(None, None, tmp_path)
        assert trial.get_custom("ghost_hum", prompt="A low ghostly hum in an empty hall", duration_ms=800) is None
        assert "freesound: no match" in trial.provenance[sound_key("ghost_hum", "A low ghostly hum in an empty hall")]["skipped"]
        assert paid.call_count == 0
        production = SceneSoundCache(None, None, tmp_path, allow_paid=True)
        assert production.get_custom("ghost_hum", prompt="A low ghostly hum in an empty hall", duration_ms=800)
        assert paid.call_count == 1


def test_builtin_kind_with_description_uses_the_free_sound_first(tmp_path):
    cache = SceneSoundCache(None, None, tmp_path)
    with patch.object(cache, "get", return_value=("clink.wav", .4)) as builtin, \
            patch.object(custom_sfx, "freesound", side_effect=AssertionError("built-in first")):
        assert cache.get_custom("glass_clink", prompt="A light glass clink", duration_ms=400) == ("clink.wav", .4)
    builtin.assert_called_once_with("glass_clink")


def test_mixer_reports_why_a_custom_sound_was_skipped(tmp_path):
    cache = SceneSoundCache(None, None, tmp_path)
    row = {"kind": "ghost_hum", "prompt": "A low ghostly hum", "status": "planned", "priority": "action",
           "start_seconds": 1.0, "duration_seconds": .8}
    with patch.object(custom_sfx, "freesound", side_effect=custom_sfx.SoundUnavailable("FREESOUND_API_KEY is not configured")):
        assert select_cinematic_effects([row], cache) == []
    assert row["status"] == "skipped"
    assert "FREESOUND_API_KEY is not configured" in row["reason"]


def test_imported_cinematic_beats_keep_described_sounds():
    script = {"presentation_profile": "cinematic", "performance_schema_version": cinematic.VERSION,
              "scenes": [{"scene_id": 1, "narration": "उसने दो तालियाँ बजाईं।"}]}
    beats = cinematic.scene_beats(script, {"scene_id": 1, "narration": "उसने दो तालियाँ बजाईं।", "beats": [{
        "beat_id": "b1", "speaker": "narrator", "text": "उसने दो तालियाँ बजाईं।",
        "sfx_triggers": [
            {"kind": "hand_claps", "anchor": "दो तालियाँ", "duration_seconds": .9, "prompt": CLAP},
            {"kind": "hand_claps", "anchor": "दो तालियाँ", "duration_seconds": .9},
            {"kind": "door_close", "anchor": "बजाईं", "duration_seconds": .5},
        ]}]})
    triggers = beats[0]["sfx_triggers"]
    assert [row["kind"] for row in triggers] == ["hand_claps", "door_close"]
    assert triggers[0]["prompt"] == CLAP and triggers[0]["source"] == "auto"
    assert "prompt" not in triggers[1]
    assert beats[0]["skipped_sfx"][0]["kind"] == "hand_claps"
    assert EFFECTS <= cinematic.FOLEY | cinematic.ACCENTS | EFFECTS


def test_review_shows_custom_sound_prompt_provider_and_licence():
    from foliocase.publishing import production_review as review
    rights = review.asset_rights({"source": "library"}, [
        {"status": "used", "kind": "hand_claps", "prompt": CLAP, "provenance": {
            "provider": "freesound", "source": "https://freesound.org/s/2/", "license": "CC0-1.0", "credit": "foley"}},
        {"status": "used", "kind": "glass_clink", "provenance": {"source": "local", "license": "Project", "credit": "x"}},
    ])
    assert rights["effects"][0] == {"kind": "hand_claps", "source": "https://freesound.org/s/2/", "license": "CC0-1.0",
                                    "credit": "foley", "prompt": CLAP, "provider": "freesound"}
    assert "prompt" not in rights["effects"][1]
    assert rights["missing"] == []
