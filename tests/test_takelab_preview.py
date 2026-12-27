from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import numpy as np
from PIL import Image
import pytest

from foliocase.audio import takelab_mix
from foliocase.audio.media_mix import select_cinematic_effects
from foliocase.audio.scene_sfx import replace_stock_foley
from foliocase.publishing import episode_release, production_review as review, takelab_preview
from foliocase.trials import takelab
from foliocase.video import render_clips
from foliocase.video.media_tools import unsupported_media_tools
from foliocase.video.motion import takelab_media
from foliocase.video.visual_pacing import VisualShot


def preview_package(provenance, *, source="current"):
    return review.set_preview_digest({
        "episode_id": "ep_preview_p1", "source_sha256": source,
        "assets": {name: {"id": name, "md5Checksum": name} for name in
                   ("episode.mp4", "short.mp4", "thumbnail.jpg", "captions.srt")},
        "metadata": {review.TAKELAB_METADATA: provenance, "voice_provider": "edge",
                     "packaging": {"title_options": []}, "long": {"title": "Long"}, "short": {"title": "Short"}},
    })


def test_creator_warning_visible_and_bound_to_approval(tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary))
    clean = preview_package({"scene_id": 1})
    warning = "shot-005 keyframe - Visual audit failed"
    pending = preview_package({"scene_id": 1, "creator_review": [warning]})
    assert review.preview_for_approval(pending, clean["preview_sha256"]) is None
    review.announce_preview("folder", {**pending, "media_checks": {}})
    assert warning in summary.read_text(encoding="utf-8")


def test_selected_takelab_preview_holds_on_stale_or_changed_receipts(monkeypatch):
    selected = {"scene_id": 2, "delivery_receipt_sha256": "receipt-A"}
    changed = {**selected, "delivery_receipt_sha256": "receipt-B"}
    episode = {"episode_id": "ep_preview_p1", "script": {}, review.TAKELAB_SELECTION: selected}
    inputs = ("state", "buffer", "archive", {"channel_name": "FolioCase"}, ("episode", episode))
    saved = preview_package(selected)
    monkeypatch.delenv("FOLIOCASE_M2_MODE", raising=False)
    with (patch.object(review, "existing_preview", return_value=("preview-folder", saved)) as existing,
          patch.object(review, "preview_source", return_value="current"),
          patch.object(episode_release, "pin_video_style", return_value=False),
          patch.object(episode_release, "release_preview") as release):
        wrong = preview_package(changed)
        with pytest.raises(ValueError, match="Approval code is stale"):
            episode_release.pending_review("drive", inputs, wrong["preview_sha256"])
        release.assert_not_called()
        assert episode_release.pending_review("drive", inputs, saved["preview_sha256"]) == (False, None)
        release.assert_called_once_with("drive", inputs, saved, review_folder="preview-folder")
        existing.return_value = ("preview-folder", None)
        with pytest.raises(ValueError, match="stale or incomplete"):
            episode_release.pending_review("drive", inputs)
        release.assert_called_once()
        existing.return_value = ("preview-folder", saved)
        monkeypatch.setenv("FOLIOCASE_M2_MODE", "preview")
        assert episode_release.pending_review("drive", inputs, takelab_variant=changed) == (True, "current")
        assert episode_release.pending_review("drive", inputs, takelab_native=True) == (True, "current")
        with patch.object(episode_release, "preview_packaging", return_value={"title_options": []}), \
                patch.object(review, "refresh_preview_packaging", return_value=saved), \
                patch.object(review, "announce_preview"):
            assert episode_release.pending_review("drive", inputs, takelab_variant=selected) == (False, None)


@pytest.mark.parametrize("saved_long", [None, "existing-long"])
@pytest.mark.parametrize("style", ["image", "video"])
@pytest.mark.parametrize("full_animation", [False, True])
def test_takelab_release_uses_saved_approval_and_uploads_long_before_short(monkeypatch, saved_long, style, full_animation):
    monkeypatch.delenv("FOLIOCASE_M2_MODE", raising=False)
    provenance = {"scene_id": 2, "delivery_receipt_sha256": "receipt"}
    if full_animation:
        provenance = {"coverage": "long_and_short", "scenes": [{"scene_id": 1}, {"scene_id": 2}],
                      "episode_delivery_sha256": "complete"}
    saved = preview_package(provenance)
    episode = {"episode_id": "ep_preview_p1", "script": {}, "category": "fiction", "video_style": style,
               review.TAKELAB_SELECTION: provenance}
    if saved_long:
        episode["youtube_upload"] = {"youtube_video_id": saved_long, "publish_at": "2027-01-01T12:00:00Z",
                                     "approved_preview_sha256": saved["preview_sha256"], review.TAKELAB_METADATA: provenance}
    inputs = ("state", "buffer", "archive", {}, ("episode-folder", episode))
    events = []

    def upload(_, path, *, title, **options):
        events.append((path, title, episode["youtube_upload"].get("youtube_video_id")))
        return "new-long" if title == "Long" else "short-id"

    with (patch.object(review, "existing_preview", return_value=("preview-folder", saved)),
          patch.object(review, "preview_source", return_value="current"),
          patch.object(review, "download_preview_asset", side_effect=lambda *args: args[2]) as download,
          patch.object(episode_release, "pin_video_style", return_value=False),
          patch.object(episode_release, "get_youtube_service", return_value="youtube"),
          patch.object(episode_release, "verify_youtube_channel", return_value="channel"),
          patch.object(episode_release, "read_json", return_value={"uploaded": []}),
          patch.object(episode_release, "upsert_json") as save,
          patch.object(Path, "read_bytes", return_value=b"captions"),
          patch.object(episode_release, "upsert_bytes"),
          patch.object(episode_release, "upload_video", side_effect=upload),
          patch.object(episode_release, "add_long_video_details"),
          patch.object(episode_release, "add_to_series_playlist"),
          patch.object(episode_release, "announce_short_release"),
          patch.object(episode_release, "finalize_episode")):
        code = "" if saved_long else saved["preview_sha256"]
        assert episode_release.pending_review("drive", inputs, code) == (False, None)
    calls = [call.args[2] for call in download.call_args_list]
    if saved_long:
        assert calls == ["short.mp4"] and events == [("short.mp4", "Short", saved_long)]
    else:
        assert calls == ["episode.mp4", "thumbnail.jpg", "captions.srt", "short.mp4"]
        assert events == [("episode.mp4", "Long", None), ("short.mp4", "Short", "new-long")]
        assert save.call_args_list[0].args[1] == review.APPROVED_MANIFEST_FILE
    receipt = episode["youtube_upload"]
    assert receipt["approved_preview_sha256"] == saved["preview_sha256"]
    assert receipt[review.TAKELAB_METADATA] == provenance and receipt["short_video_id"] == "short-id"


def test_video_needs_takelab_provenance_even_with_an_exact_native_approval(monkeypatch):
    monkeypatch.setenv("FOLIOCASE_M2_MODE", "prod")
    episode = {"episode_id": "ep_preview_p1", "script": {}, "video_style": "video"}
    inputs = ("state", "buffer", "archive", {}, ("episode-folder", episode))
    saved = preview_package(None)
    with (patch.object(review, "existing_preview", return_value=("preview-folder", saved)),
          patch.object(review, "preview_source", return_value="current"),
          patch.object(episode_release, "release_preview") as release):
        with pytest.raises(ValueError, match="Approval code is stale"):
            episode_release.pending_review("drive", inputs, saved["preview_sha256"])
        release.assert_not_called()


def test_preview_selection_refuses_to_overwrite_a_started_release_or_new_script():
    episode = {"episode_id": "ep_preview_p1", "script": {"scenes": []}}
    newer = deepcopy(episode)
    newer["script"]["scenes"].append({"scene_id": 1})
    with patch.object(takelab_preview, "read_json", return_value=newer) as read, \
            patch.object(takelab_preview, "upsert_json") as save:
        with pytest.raises(ValueError, match="changed during rendering"):
            takelab_preview.save_selection("drive", "episode", episode, {"scene_id": 1})
        read.return_value = {**episode, "youtube_upload": {"approved_preview_sha256": "approved"}}
        with pytest.raises(ValueError, match="release started"):
            takelab_preview.save_selection("drive", "episode", episode, None)
        save.assert_not_called()


@pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")
@pytest.mark.parametrize("interpolate", [False, True])
@pytest.mark.parametrize("full_animation", [False, True])
def test_native_scene_uses_verified_picture_and_foley(tmp_path, interpolate, full_animation):
    still, card = tmp_path / "scene.png", tmp_path / "card.png"
    Image.new("RGB", (1280, 720), (190, 20, 20)).save(still)
    Image.new("RGB", (1280, 720), (20, 180, 20)).save(card)
    voice, foley = tmp_path / "voice.wav", tmp_path / "foley.wav"
    fixture = np.zeros((48_000, 2), dtype=np.float32)
    amplitude = .14 * np.sin(np.arange(8_000) * .1)
    fixture[8000:16000, :] = amplitude[:, None]
    takelab_mix.write_stem(voice, fixture)
    fixture.fill(0)
    fixture[28_000:36_000, :] = amplitude[:, None]
    takelab_mix.write_stem(foley, fixture)
    picture, target = tmp_path / "reviewed.mp4", tmp_path / "native.mp4"
    takelab_media.run_ffmpeg("-f", "lavfi", "-i", "color=blue:s=1920x1080:r=24:d=1",
                           "-f", "lavfi", "-i", "color=yellow:s=1920x1080:r=24:d=1",
                           "-filter_complex", "[0:v][1:v]concat=n=2:v=1:a=0", "-c:v", "libx264", "-threads", "2", picture)
    shots = [(VisualShot(1, 0, 14, "wide"), still, "wide"),
             (VisualShot(2, 14, 25, "wide", card={"type": "quote"}), card, "wide")]
    if full_animation:
        still.unlink()
        card.unlink()
        plan = {"scene_id": 2, "frames": 25, "shots": [
            {"number": 1, "start_frame": 0, "end_frame": 14},
            {"number": 2, "start_frame": 14, "end_frame": 25},
        ]}
        frames = takelab_preview.animated_storyboard_frames(tmp_path, picture, plan, 25)
        assert len(frames) == 2
    render_clips.render_scene_clip(str(still), str(voice), str(target), 1, pictures=shots,
                                  scene_picture=picture, scene_picture_frames=24, scene_foley=foley,
                                  scene_picture_interpolate=interpolate, scene_picture_required=full_animation)
    stream = takelab_media.streams(target, count=True)[0]
    assert stream["avg_frame_rate"] == "25/1" and stream["nb_read_frames"] == "25"
    raw = takelab_media.run_ffmpeg("-i", target, "-vf", "select='eq(n,7)+eq(n,20)',scale=1:1", "-fps_mode", "vfr",
                                  "-pix_fmt", "rgb24", "-f", "rawvideo", "-").stdout
    generated, preserved = np.frombuffer(raw, dtype=np.uint8).reshape(2, 3)
    assert np.argmax(generated) == 2 and np.argmax(preserved) == (2 if full_animation else 1)
    samples = takelab_mix.read_audio(target, takelab.SAMPLE_RATE)
    assert np.max(np.abs(samples[9_000:15_000])) > .1
    assert np.max(np.abs(samples[29_000:35_000])) > .1
    assert np.max(np.abs(samples[18_000:24_000])) < .002


def test_foley_replaces_only_its_explicit_stock_effect_inside_the_shot():
    windows = [(2.0, 4.0, ["footsteps", "room_tone"])]
    cue = {"status": "planned", "kind": "footsteps", "start": 13.0, "origin": "inferred"}
    playback = lambda at, **_: at + 10
    kept = [{**cue, "start": 14.0}, {**cue, "kind": "room_tone"}, {**cue, "kind": "knock"},
            {**cue, "origin": "authored"}, {**cue, "priority": "story"}]
    for row in [cue, *kept]:
        replace_stock_foley(row, windows, playback)
    assert cue["status"] == "skipped"
    assert all(row["status"] == "planned" for row in kept)


def test_custom_crowd_ambience_can_share_a_beat_with_footsteps():
    ambience = {"status": "planned", "kind": "crowd_murmur", "priority": "ambience",
                "start_seconds": 2.0, "duration_seconds": 2.0}
    contact = {"status": "planned", "kind": "footsteps", "priority": "action",
               "start_seconds": 2.15, "duration_seconds": .4}
    cache = {"crowd_murmur": ("crowd.wav", 2.0), "footsteps": ("steps.wav", .4)}
    assert len(select_cinematic_effects([ambience, contact], cache)) == 2
    assert ambience["status"] == contact["status"] == "used"


@pytest.mark.parametrize("field", ["black_intervals_seconds", "silence_intervals_seconds"])
def test_take_lab_final_preview_blocks_unexpected_black_or_silence(field):
    good = {"integrated_lufs": -13.5, "true_peak_dbtp": -1.2}
    checks = {"episode.mp4": good.copy(), "short.mp4": good.copy()}
    takelab_preview.verify_final_preview(checks)
    checks["short.mp4"][field] = [(10.0, 16.0)]
    with pytest.raises(ValueError, match="Unexpected"):
        takelab_preview.verify_final_preview(checks)
