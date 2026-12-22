import subprocess
import unittest
from unittest.mock import patch

from foliocase.video import media_tools


def fake_versions(ffmpeg_line, ffprobe_line="ffprobe version 6.1.1 Copyright"):
    def run(command, **_):
        line = {"ffmpeg": ffmpeg_line, "ffprobe": ffprobe_line}[command[0]]
        if line is None:
            raise FileNotFoundError(command[0])
        return subprocess.CompletedProcess(command, 0, stdout=line + "\n", stderr="")
    return patch.object(media_tools.subprocess, "run", side_effect=run)


class MediaToolGuardTests(unittest.TestCase):
    def test_release_and_development_builds_are_read(self):
        with fake_versions("ffmpeg version 6.1.1-3ubuntu5 Copyright (c) 2000-2023"):
            self.assertEqual(media_tools.tool_version("ffmpeg"), (6, 1))
        with fake_versions("ffmpeg version n7.0.2-static https://johnvansickle.com"):
            self.assertEqual(media_tools.tool_version("ffmpeg"), (7, 0))
        with fake_versions("ffmpeg version N-118532-g1b2c3d4 Copyright"):
            self.assertIsNone(media_tools.tool_version("ffmpeg"))
            self.assertIsNone(media_tools.unsupported_media_tools())

    def test_old_or_missing_tools_explain_the_fix(self):
        with fake_versions("ffmpeg version 4.4.2-0ubuntu0.22.04.1 Copyright"):
            problem = media_tools.unsupported_media_tools()
        self.assertIn("FFmpeg 4.4 is too old", problem)
        self.assertIn("6.0 or newer", problem)
        with fake_versions("ffmpeg version 6.1.1", ffprobe_line=None):
            self.assertIn("ffprobe not found", media_tools.unsupported_media_tools())
        with fake_versions("ffmpeg version 6.1.1"):
            self.assertIsNone(media_tools.unsupported_media_tools())

    def test_m2_stops_before_rendering_on_old_ffmpeg(self):
        with fake_versions("ffmpeg version 4.4.2"), self.assertRaises(SystemExit) as stop:
            media_tools.require_media_tools()
        self.assertIn("[Error] FFmpeg 4.4 is too old", str(stop.exception))


if __name__ == "__main__":
    unittest.main()
