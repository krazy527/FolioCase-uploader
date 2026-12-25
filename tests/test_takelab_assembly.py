import pytest

from foliocase.video.media_tools import unsupported_media_tools
from foliocase.video.motion import takelab_assembly as media


pytestmark = pytest.mark.skipif(unsupported_media_tools() is not None, reason="requires FFmpeg and FFprobe")


def fixture_picture(path, pattern, count, *, extra=()):
    separator = ":" if "=" in pattern else "="
    media.ffmpeg("-f", "lavfi", "-i", f"{pattern}{separator}s=1920x1080:r=24", "-frames:v", count, "-an", *media.VIDEO_ENCODE,
                 *extra, "-video_track_timescale", 24000, path)


def test_join_copies_compatible_packets_and_normalizes_incompatible_headers(tmp_path):
    original = tmp_path / "copy's source.mp4"
    other = tmp_path / "incompatible.mp4"
    joined = tmp_path / "joined.mp4"
    fixture_picture(original, "testsrc2", 13)
    segments = [(original, 13)] * 3
    report = media.join_picture(segments, joined, tmp_path)
    assert report == {"method": "stream_copy", "frames": 39}
    assert media.video_packets(joined, 39) == media.video_packets(original, 13) * 3
    fixture_picture(other, "testsrc2", 19, extra=("-bf", "0", "-level", "4.2", "-colorspace", "smpte170m",
                                               "-color_primaries", "smpte170m", "-color_trc", "smpte170m"))
    report = media.join_picture([(original, 13), (other, 19)], joined, tmp_path)
    assert report == {"method": "normalized_join", "reason": "incompatible_segment_headers", "frames": 32}
    assert media.locked_video(joined, 32, count=True)["color_space"] == "bt709"


def test_black_intervals_require_an_authored_card_window(tmp_path):
    picture = tmp_path / "black.mp4"
    fixture_picture(picture, "color=c=black", 24)
    with pytest.raises(ValueError, match="Unplanned black interval"):
        media.black_intervals(picture, [(1, 24)])
    spans = media.black_intervals(picture, [(0, 16), (16, 24)])
    assert len(spans) == 1 and spans[0]["start_frame"] == 0
    assert spans[0]["end_frame"] == 24
