import re
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from foliocase.video import render_shared
from foliocase.video.context_labels import write_context_ass
from foliocase.video.narrator_avatar import AVATAR_SIZE


def overlay_position(**kwargs):
    calls = []
    with patch.object(render_shared, "ffmpeg", side_effect=lambda *args, **_: calls.append(args)):
        render_shared.render_with_narrator(("-i", "in.png"), "[0:v]null[base]", ("out.mp4",), avatar_track="avatar.mov",
                                           avatar_input=1, cwd=".", **kwargs)
    graph = calls[0][calls[0].index("-filter_complex") + 1]
    return re.search(r"overlay=x=([^:]+):y=([^:]+):", graph).groups()


def speaker_top(short):
    with TemporaryDirectory() as folder:
        path = Path(folder, "labels.ass")
        write_context_ass(path, [{"kind": "dialogue_speaker", "corner": "speaker_right", "text": "सूत्रधार",
                                  "language": "hi", "start_seconds": 0, "end_seconds": 2}], short=short)
        return int(re.search(r"\\pos\(\d+,(\d+)\)", path.read_text(encoding="utf-8")).group(1))


class AvatarPlacementTests(unittest.TestCase):
    def test_long_avatar_sits_on_the_bottom_edge_in_every_mode(self):
        self.assertEqual(overlay_position(), ("W-w-22", "H-h"))
        self.assertEqual(overlay_position(dialogue_avatar=True), ("W-w-22", "H-h"))

    def test_short_avatar_stays_above_captions_and_the_shorts_interface(self):
        self.assertEqual(overlay_position(short=True), ("W-w-74", "H-h-405"))
        self.assertEqual(overlay_position(short=True, dialogue_avatar=True), ("W-w-74", "H-h-405"))

    def test_long_speaker_label_sits_just_above_the_portrait(self):
        top = speaker_top(short=False)
        label_bottom = top + 54
        portrait_top = 720 - (AVATAR_SIZE[1] - 10)
        self.assertLess(label_bottom, portrait_top)
        self.assertLessEqual(portrait_top - label_bottom, 40)
        self.assertEqual(speaker_top(short=True), 597)


if __name__ == "__main__":
    unittest.main()
