import wave

import numpy as np
import pytest

from foliocase.audio import takelab_mix as audio
from foliocase.trials import takelab, takelab_audio
from foliocase.video.media_tools import unsupported_media_tools


def test_foley_uses_exact_nonzero_shot_offset(tmp_path):
    clip = tmp_path / "foley.wav"
    samples = takelab.SAMPLES_PER_FRAME
    effect = np.zeros((samples, 2), dtype="<i2")
    effect[17] = [4096, -2048]
    with wave.open(str(clip), "wb") as wav:
        wav.setparams((2, 2, audio.RATE, 0, "NONE", "not compressed"))
        wav.writeframes(effect.tobytes())
    stem = np.zeros((samples * 5, 2), dtype=np.float32)
    shot = {"shot": "shot-002", "start_frame": 2, "end_frame": 3, "foley": clip.name, "foley_start_sample": 2 * samples,
            "foley_sha256": takelab.sha256(clip), "foley_review_sha256": "fixture-review"}
    report = takelab_audio.foley_stem(clip.parent, [shot], stem, -6)
    assert report[0]["start_sample"] == 4000
    assert np.flatnonzero(stem[:, 0]).tolist() == [4017]
    np.testing.assert_allclose(stem[4017], effect[17] * audio.linear(-6) / 32768)
    with pytest.raises(ValueError, match="shot boundary"):
        takelab_audio.foley_stem(clip.parent, [{**shot, "foley_start_sample": 4001}], stem, -6)


def test_room_impulse_preserves_dry_and_returns_a_stereo_reflection():
    voice = np.zeros((8000, 2), dtype=np.float32)
    voice[637] = [1, 1]
    impulse = np.zeros((1400, 2), dtype=np.float32)
    impulse[900, 0], impulse[1300, 1] = .4, .2
    wet = audio.room_wet(voice, impulse)
    assert len(wet) == len(voice)
    np.testing.assert_allclose(wet[637], [0, 0], atol=1e-7)
    assert np.argmax(wet[:, 0]) == 1537 and np.argmax(wet[:, 1]) == 1937
    np.testing.assert_allclose(wet[[1537, 1937], [0, 1]], [.4, .2], atol=1e-7)
    np.testing.assert_array_equal(voice[637], [1, 1])


@pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")
def test_speech_ducks_only_melody_mid_band_and_silence_recovers():
    secs = np.arange(audio.RATE * 4, dtype=np.float64) / audio.RATE
    bass = np.sin(2 * np.pi * 110 * secs)
    mid = np.sin(2 * np.pi * 2500 * secs)
    spectrum_probe = np.repeat((.1 * (bass + mid)).astype(np.float32)[:, None], 2, axis=1)
    voice = np.zeros_like(spectrum_probe)
    voice[audio.RATE:audio.RATE * 2] = .1
    out = audio.duck_melody(spectrum_probe, audio.control_envelope(voice))[:, 0]
    middle = slice(int(audio.RATE * 1.5), audio.RATE * 2)
    bass_ratio = np.dot(out[middle], bass[middle]) / np.dot(spectrum_probe[middle, 0], bass[middle])
    mid_ratio = np.dot(out[middle], mid[middle]) / np.dot(spectrum_probe[middle, 0], mid[middle])
    assert bass_ratio == pytest.approx(1.0, abs=.01)
    assert mid_ratio == pytest.approx(audio.linear(-5.5), abs=.03)
    np.testing.assert_array_equal(out[:audio.RATE - 240], spectrum_probe[:audio.RATE - 240, 0])
    np.testing.assert_allclose(out[-audio.RATE:], spectrum_probe[-audio.RATE:, 0], atol=.0003)


@pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")
def test_silent_and_one_frame_masters_keep_exact_length(tmp_path):
    source, target = tmp_path / "source.wav", tmp_path / "master.wav"
    samples = takelab.SAMPLES_PER_FRAME
    voice = np.zeros((samples, 2), dtype=np.float32)
    audio.write_stem(source, voice)
    report = audio.listening_master(source, target, samples, -13.5, silent=True)
    assert report["status"] == "silent" and report["output_lufs"] is None
    assert not np.any(audio.read_audio(target, samples))
    voice[450:550] = .9
    audio.write_stem(source, voice)
    report = audio.listening_master(source, target, samples, -13.5)
    assert report["status"] == "review_required" and report["output_true_peak_dbtp"] <= -1
    assert len(audio.read_audio(target, samples)) == samples
