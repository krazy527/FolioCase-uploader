"""Encoded audio, caption and asset-rights checks recorded in the private preview."""

import shutil
import subprocess

import pytest

from foliocase.publishing import production_review as review


@pytest.mark.skipif(not shutil.which("ffmpeg") or not shutil.which("ffprobe"), reason="FFmpeg is required")
def test_media_check_reports_loudness_and_true_peak(tmp_path):
    clip = tmp_path / "clip.mp4"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=#405060:s=320x240:d=6",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6", "-shortest",
                    "-c:v", "libx264", "-c:a", "aac", str(clip)], check=True, timeout=60)
    report = review.check_media(clip, short=True)
    assert -25 < report["integrated_lufs"] < -15 and -20 < report["true_peak_dbtp"] < -15
    assert report["audio_warnings"] == ["loudness_outside_range"]


def test_loudness_summary_flags_clipping_and_missing_measurements():
    summary = "Summary:\n  Integrated loudness:\n    I:         -14.2 LUFS\n  True peak:\n    Peak:       0.3 dBFS\n"
    assert review.loudness_report(summary) == {"integrated_lufs": -14.2, "true_peak_dbtp": 0.3,
                                               "audio_warnings": ["clipping_risk"]}
    assert review.loudness_report("no summary") == {"integrated_lufs": None, "true_peak_dbtp": None,
                                                    "audio_warnings": ["loudness_unmeasured"]}


def test_loudness_failure_is_reported_without_failing_the_media_check(tmp_path):
    assert review.measure_loudness(tmp_path / "missing.mp4")["audio_warnings"] == ["loudness_unmeasured"]


def test_caption_alignment_measures_coverage_and_timing(tmp_path):
    srt = tmp_path / "captions.srt"
    srt.write_text("1\n00:00:00,000 --> 00:00:02,000\nमीरा ने चिट्ठी खोली।\n\n"
                   "2\n00:00:02,000 --> 00:00:04,500\nबाहर कोई नहीं था।\n", encoding="utf-8")
    scenes = [{"narration": "मीरा ने चिट्ठी खोली। बाहर कोई नहीं था।"}, {"narration": "फिर सुबह हुई।"}]
    report = review.caption_alignment(srt, scenes, 4.2)
    assert report["cues"] == 2 and report["monotonic"] and report["within_cut"]
    assert report["narration_coverage"] == round(8 / 11, 4)
    assert not review.caption_alignment(srt, scenes, 3.0)["within_cut"]


def test_asset_rights_lists_licences_and_flags_unknown_sources():
    effects = [{"kind": "door_close", "status": "used", "provenance": {"source": "FolioCase local synthesis",
                                                                      "license": "Project-generated audio",
                                                                      "credit": "FolioCase"}},
               {"kind": "door_close", "status": "used", "provenance": {"source": "FolioCase local synthesis",
                                                                      "license": "Project-generated audio"}},
               {"kind": "rain", "status": "used", "provenance": {}},
               {"kind": "wind", "status": "skipped"}]
    rights = review.asset_rights({"source": "library", "filename": "Nocturne.mp3", "credit": "Asher Fulero"}, effects)
    assert [row["kind"] for row in rights["effects"]] == ["door_close", "rain"]
    assert rights["missing"] == ["rain"] and rights["music"]["credit"] == "Asher Fulero"
    assert review.asset_rights({}, [])["missing"] == ["background_music"]
