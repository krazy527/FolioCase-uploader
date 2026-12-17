import base64
import io
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

from PIL import Image

from foliocase.services import cost_receipt as cost
from foliocase.audio import elevenlabs_voice
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m2_render_upload as m2


class CostReceiptTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        self.directory = Path(directory)
        self.summary = self.directory / "summary.md"
        self.enterContext(patch.object(cost, "_job", None))
        self.enterContext(patch.object(cost.atexit, "register"))
        self.enterContext(patch.dict(os.environ, {
            "GITHUB_STEP_SUMMARY": str(self.summary), "GITHUB_JOB": "render-and-upload",
            "GITHUB_RUN_ID": "120", "GITHUB_RUN_ATTEMPT": "2", "HF_VOICE_SHARD": "",
            "FOLIOCASE_JOB_STARTED_AT": "100", "FOLIOCASE_JOB_BUDGET_MINUTES": "2",
        }))
        cost.start("m2", "prod")
        cost.bind("ep_book_008_p1")

    def test_token_provenance_and_draft_plus_render_runner_minutes(self):
        attempt = cost.text_attempt("Gemini", "configured-model")
        cost.tokens(attempt, 42, prompt="private script")
        cost.tokens(attempt, answer="result")
        cost.text_attempt("Gemini", "configured-model", retry=True)
        cost.cache_hit("text", 2)
        cost.bind("ep_book_008_p1", "drive", "folder")
        current = cost.snapshot(cost._job, now=160)
        historical = {
            "cost_receipt_m1_prod_100_1_build-buffer.json": {**current, "stage": "m1", "run": "100", "runner_seconds": 120},
            "cost_receipt_m2_prod_120_2_hf-voice_1.json": {**current, "job": "hf-voice", "shard": "1", "runner_seconds": 180},
            "cost_receipt_m2_prod_119_1_production-review.json": {**current, "job": "production-review", "run": "119",
                                                              "runner_seconds": 30},
            "cost_receipt_m2_trial_120_2_render-trial.json": {**current, "mode": "trial", "runner_seconds": 600},
        }
        with (
            patch("foliocase.services.drive_utils.upsert_json", side_effect=lambda _drive, name, row, _folder: historical.update({name: row})),
            patch("foliocase.services.drive_utils.list_files_in_folder", return_value=historical),
            patch("foliocase.services.drive_utils.read_json", side_effect=lambda _drive, name, _folder: historical[name]),
            patch.object(cost.time, "time", return_value=160),
        ):
            cost.publish()
        summary = self.summary.read_text()
        self.assertIn("42 reported + unavailable for 1 request", summary)
        self.assertIn("2 estimated + unavailable for 1 request", summary)
        self.assertIn("2 attempts, 1 retries", summary)
        self.assertIn("6.50 recorded episode runner min across 4 M1/M2 jobs", summary)
        self.assertNotIn("private script", json.dumps(historical))
        self.assertIn("cost_receipt_m2_prod_120_2_render-and-upload.json", historical)

    def test_fresh_calls_and_cache_only_rerun_are_distinguishable(self):
        cost.elevenlabs_plan(3, 3, 10)
        timing_error = HTTPError("https://example.invalid", 404, "Unsupported", {}, io.BytesIO())
        with patch.object(elevenlabs_voice, "elevenlabs_request", side_effect=[timing_error, io.BytesIO(b"mp3")]):
            m2.synthesize_elevenlabs({"text": "abc"}, self.directory / "voice.mp3", "test", api_key="fake", timed=True)

        picture = io.BytesIO()
        Image.new("RGB", (10, 10)).save(picture, format="JPEG")
        output = json.dumps({"success": True, "result": {"image": base64.b64encode(picture.getvalue()).decode()}}).encode()
        with patch.object(m1.urllib.request, "urlopen", side_effect=[OSError(), io.BytesIO(output)]):
            with self.assertRaises(OSError):
                m1.fetch_cloudflare_flux_image("prompt", "style", 10, 10, "https://example.invalid", {},
                                               model="primary", seed=1)
            m1.fetch_cloudflare_flux_image("prompt", "style", 10, 10, "https://example.invalid", {},
                                          model="alternate", seed=1)
        fresh = cost.render_summary(cost.snapshot(cost._job, now=160))
        self.assertIn("6 chars sent in 2 attempts (1 retries)", fresh)
        self.assertIn("Cloudflare 2 inference attempts (1 retry/fallback attempts)", fresh)
        self.assertIn("chars sent vs forecast 6/3 **Review**", fresh)

        with patch.object(cost, "_job", None):
            cost.start("m2", "prod")
            cost.cache_hit("preview")
            cached = cost.render_summary(cost.snapshot(cost._job, now=110))
        self.assertIn("ElevenLabs 0 chars sent", cached)
        self.assertIn("Cloudflare 0 inference attempts", cached)
        self.assertIn("cache reuse without new requests", cached)

    def test_drive_receipt_failure_still_writes_job_summary(self):
        cost.bind("ep_book_008_p1", "drive", "folder")
        with patch("foliocase.services.drive_utils.upsert_json", side_effect=TimeoutError()):
            cost.publish()
        self.assertIn("Cost & Time Receipt · ep_book_008_p1", self.summary.read_text())

    def test_matrix_shards_use_distinct_receipt_filenames(self):
        row = cost.snapshot(cost._job)
        self.assertNotEqual(cost.receipt_filename({**row, "job": "hf-voice", "shard": "1"}),
                            cost.receipt_filename({**row, "job": "hf-voice", "shard": "2"}))
