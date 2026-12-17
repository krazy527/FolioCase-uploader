"""Compatibility entry point for m2_render_upload."""

import sys

from foliocase.pipeline import m2_render_upload


if __name__ == "__main__":
    m2_render_upload.cli()
else:
    sys.modules[__name__] = m2_render_upload
