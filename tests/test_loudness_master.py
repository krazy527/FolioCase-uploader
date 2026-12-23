"""Loudness mastering: every finished cut lands on streaming loudness with a safe true peak."""

from array import array
import hashlib
import json
import math
import subprocess
from unittest.mock import patch

import pytest

from foliocase.audio import mastering
from foliocase.audio.speech_audio import PCM_RATE
from media_support import requires_media

# Voiced harmonics with a syllable envelope; the first half is about 10 dB quieter than the second.
SPEECH_LIKE = ("aevalsrc='0.25*(sin(2*PI*140*t)+0.6*sin(2*PI*280*t)+0.4*sin(2*PI*420*t)+0.2*sin(2*PI*1200*t))"
               "*(0.1+0.9*pow(abs(sin(2*PI*2.2*t)),2))*if(lt(t,4),0.3,1)':s=44100:d=8")


def cut(path, level_db, source=SPEECH_LIKE):
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=black:s=160x90:r=25:d=8",
                    "-f", "lavfi", "-i", f"{source},volume={level_db}dB", "-shortest", "-c:v", "libx264",
                    "-preset", "ultrafast", "-c:a", "aac", "-b:a", "160k", str(path)], check=True, timeout=60)
    return path


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def samples(path):
    data = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(path), "-map", "0:a:0", "-ac", "1",
                                    "-ar", str(PCM_RATE), "-f", "f32le", "-"], timeout=60)
    return array("f", data)


def rms_db(values, start, end):
    window = values[round(start * PCM_RATE):round(end * PCM_RATE)]
    return 10 * math.log10(sum(v * v for v in window) / len(window))


def video_frames(path):
    probe = subprocess.check_output(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets",
                                     "-show_entries", "stream=codec_name,nb_read_packets", "-of", "json", str(path)],
                                    text=True)
    return json.loads(probe)["streams"][0]


@requires_media
@pytest.mark.parametrize("level_db", [0, 6])
def test_quiet_and_loud_cuts_land_in_the_window_with_a_safe_peak(tmp_path, level_db):
    path = cut(tmp_path / "episode.mp4", level_db)
    frames = video_frames(path)
    before = samples(path)
    report = mastering.master_loudness(path)
    assert report["status"] == "mastered" and report["encodes"] in (1, 2)
    loudness, peak = mastering.measure(path)
    assert mastering.LOUDNESS_WINDOW[0] <= loudness <= mastering.LOUDNESS_WINDOW[1]
    assert abs(loudness - mastering.TARGET_LUFS) <= .6 and peak <= mastering.TRUE_PEAK_CEILING
    assert (report["output_lufs"], report["output_true_peak_dbtp"]) == (loudness, peak)
    # The picture is copied untouched and the length does not change.
    assert video_frames(path) == frames
    after = samples(path)
    assert len(after) == pytest.approx(len(before), abs=PCM_RATE * .05)
    # One fixed gain: the quiet first half, below the limiter, rises by exactly that gain; only the loud half's
    # peaks are limited, so it rises by no more.
    assert rms_db(after, .5, 3.5) - rms_db(before, .5, 3.5) == pytest.approx(report["gain_db"], abs=.3)
    assert rms_db(after, 4.5, 7.5) - rms_db(before, 4.5, 7.5) <= report["gain_db"] + .3
    assert 0 <= report["limiter_loss_lu"] < 4
    # A mastered cut is left alone on the next run.
    stamp = digest(path)
    assert mastering.master_loudness(path)["status"] == "within_target" and digest(path) == stamp


@requires_media
def test_silence_switch_and_failures_keep_the_cut_as_rendered(tmp_path, monkeypatch):
    silent = cut(tmp_path / "silent.mp4", 0, source="anullsrc=r=44100:cl=stereo:d=8")
    stamp = digest(silent)
    assert mastering.master_loudness(silent)["status"] == "silent" and digest(silent) == stamp
    quiet = cut(tmp_path / "quiet.mp4", 0)
    stamp = digest(quiet)
    monkeypatch.setenv("FOLIOCASE_LOUDNESS_MASTER", "off")
    assert mastering.master_cut(quiet) == {"version": mastering.MASTER_VERSION, "status": "off"}
    monkeypatch.delenv("FOLIOCASE_LOUDNESS_MASTER")
    with patch.object(mastering, "render", side_effect=subprocess.CalledProcessError(1, "ffmpeg")):
        report = mastering.master_loudness(quiet)
    assert report["status"] == "failed" and digest(quiet) == stamp
    assert not list(tmp_path.glob("*.mastered.mp4")) and not list(tmp_path.glob("master_*"))
    assert mastering.master_loudness(tmp_path / "missing.mp4")["status"] == "unmeasured"


def test_an_encoder_overshoot_lowers_the_limiter_for_one_more_encode(tmp_path):
    path = tmp_path / "episode.mp4"
    path.write_bytes(b"cut")
    readings = iter([(-19.0, -1.5), (-13.6, -0.6), (-13.7, -1.2)])
    renders = []

    def fake_run(command, **_):
        if "pcm_f32le" in command:
            return None
        raise AssertionError(command)

    with patch.object(mastering, "measure", side_effect=lambda *_: next(readings)), \
            patch.object(mastering, "fit_gain", side_effect=lambda _, loudness, ceiling: mastering.TARGET_LUFS - loudness), \
            patch.object(mastering, "render", side_effect=lambda source, target, gain, ceiling: (
                renders.append(ceiling), target.write_bytes(b"mastered"))), \
            patch.object(mastering.subprocess, "run", side_effect=fake_run):
        report = mastering.master_loudness(path)
    assert renders == [mastering.LIMITER_CEILING_DB, pytest.approx(mastering.LIMITER_CEILING_DB - .4 - .3)]
    assert report["status"] == "mastered" and report["encodes"] == 2 and path.read_bytes() == b"mastered"


def test_master_filter_oversamples_around_the_limiter():
    chain = mastering.master_filter(4.25, -2.5)
    assert chain.startswith(f"aresample={4 * PCM_RATE},volume=4.25dB,alimiter=limit=0.7499")
    assert chain.endswith(f"aresample={PCM_RATE}")


def test_heavy_limiting_and_failed_mastering_become_preview_warnings():
    assert mastering.mastering_warnings({"status": "mastered", "limiter_loss_lu": 3.4}) == ["heavy_limiting"]
    assert mastering.mastering_warnings({"status": "mastered", "limiter_loss_lu": 2.9}) == []
    assert mastering.mastering_warnings({"status": "failed"}) == ["loudness_not_mastered"]
    assert mastering.mastering_warnings({"status": "off"}) == mastering.mastering_warnings(None) == []


@requires_media
def test_the_preview_check_records_the_mastering_report_and_its_warning(tmp_path):
    from foliocase.publishing import production_review as review

    path = cut(tmp_path / "short.mp4", 0)
    master = {"status": "mastered", "input_lufs": -19.0, "output_lufs": -13.6, "gain_db": 7.9,
              "limiter_loss_lu": 3.4, "limiter_ceiling_db": -2.5, "encodes": 1}
    report = review.check_media(path, short=True, mastering=master)
    assert report["loudness_master"] == {"status": "mastered", "input_lufs": -19.0, "output_lufs": -13.6,
                                         "gain_db": 7.9, "limiter_loss_lu": 3.4}
    assert report["audio_warnings"][-1] == "heavy_limiting"
    line = review.audio_summary(report)
    assert "limiter 3.4 LU" in line and "listen before approving" in line
    plain = review.check_media(path, short=True)
    assert "loudness_master" not in plain and "heavy_limiting" not in plain["audio_warnings"]


def test_the_reported_ceiling_is_the_one_last_used(tmp_path):
    path = tmp_path / "episode.mp4"
    path.write_bytes(b"cut")
    readings = iter([(-19.0, -1.5), (-13.6, -0.6), (-13.7, -0.8)])
    renders = []
    with patch.object(mastering, "measure", side_effect=lambda *_: next(readings)), \
            patch.object(mastering, "fit_gain", side_effect=lambda _, loudness, ceiling: mastering.TARGET_LUFS - loudness), \
            patch.object(mastering, "render", side_effect=lambda source, target, gain, ceiling: (
                renders.append(ceiling), target.write_bytes(b"mastered"))), \
            patch.object(mastering.subprocess, "run", return_value=None):
        report = mastering.master_loudness(path)
    assert report["status"] == "outside_target" and report["limiter_ceiling_db"] == round(renders[-1], 2)
