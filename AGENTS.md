# FolioCase

Start with [the module guide](docs/MODULE_GUIDE.md). Use its package map to find the owning module under `src/foliocase/` and the closest tests. Current state is in [status](docs/STATUS.md), next work in the [roadmap](docs/ROADMAP.md) and test setup in [testing](docs/TESTING.md).

- Keep `python src/m1_write_buffer.py` and `python src/m2_render_upload.py` callable with their existing flags. Application code imports the stage module it uses.
- Keep trial artifacts under the existing trial path. Preserve checkpoint names, cache keys, preview fingerprints and upload receipts when moving code.
- Release changes need coverage for exact preview approval, reuse of a saved YouTube ID and Long-before-Short order.
- Run `PYTHONPATH=src python -m pytest -q` with the repository's Python dependencies. The media tests use FFmpeg, FFprobe and a Devanagari font.
