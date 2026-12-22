"""Skip encoded media tests, with the reason, when FFmpeg is missing or too old."""

import unittest

from foliocase.video.media_tools import unsupported_media_tools

MEDIA_PROBLEM = unsupported_media_tools()
requires_media = unittest.skipIf(MEDIA_PROBLEM, MEDIA_PROBLEM or "")
