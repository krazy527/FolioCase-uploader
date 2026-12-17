"""Compatibility entry point for m1_write_buffer."""

import sys

from foliocase.pipeline import m1_write_buffer


if __name__ == "__main__":
    m1_write_buffer.cli()
else:
    sys.modules[__name__] = m1_write_buffer
