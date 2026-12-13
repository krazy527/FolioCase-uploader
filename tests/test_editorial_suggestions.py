import copy
import os
import unittest
from unittest.mock import patch

import m1_write_buffer as m1
from editorial_suggestions import SUGGESTIONS_FILE, run_second_review, validate_suggestions
from model_endpoints import ModelUnavailable


def draft():
    return {"episode_id": "ep_book_005_p1", "book_id": "book_005", "book_title": "Example",
            "author": "Author", "category": "Fiction", "script": {"scenes": [
                {"scene_id": 1, "chapter": "THE DECISION", "narration": "अब उसे फैसला करना था।"},
            ]}}


def suggestions():
    return {"summary": "The promise can be more specific.", "suggestions": [
        {"scene_id": 1, "category": "hook", "priority": "high", "observation": "The stake arrives too late.",
         "suggested_change": "पहली लाइन में बताओ कि उसके फैसले से क्या बदल सकता है।"},
    ]}


class AdvisoryTests(unittest.TestCase):
    env = {"NVIDIA_REVIEW_ENDPOINT": "https://inference.example/v1/chat/completions",
           "NVIDIA_REVIEW_API_KEY": "production-key", "NVIDIA_API_KEY": "trial-key", "NVIDIA_REVIEW_MODEL": ""}

    def test_saves_separate_report_and_reuses_the_exact_input(self):
        episode = draft()
        before = copy.deepcopy(episode)
        saved = {}

        def write(_, filename, data, parent):
            self.assertEqual((filename, parent), (SUGGESTIONS_FILE, "episode"))
            saved.update(copy.deepcopy(data))

        with patch.dict(os.environ, self.env), \
                patch("editorial_suggestions.read_json", side_effect=lambda *_: copy.deepcopy(saved)), \
                patch("editorial_suggestions.upsert_json", side_effect=write), \
                patch("editorial_suggestions.ask_nvidia", return_value=suggestions()) as provider:
            first = run_second_review(None, "episode", episode, {}, {})
            replay = run_second_review(None, "episode", episode, {}, {})
            self.assertEqual(first, replay)
            provider.assert_called_once()
        self.assertEqual(before, episode)
        self.assertEqual(provider.call_args.args[0], "production-key")
        self.assertEqual(provider.call_args.kwargs["review_endpoint"], self.env["NVIDIA_REVIEW_ENDPOINT"])
        self.assertEqual(first["status"], "reviewed")

    def test_failure_is_cached_and_can_be_retried_explicitly(self):
        saved = {}
        with patch.dict(os.environ, self.env), \
                patch("editorial_suggestions.read_json", side_effect=lambda *_: copy.deepcopy(saved)), \
                patch("editorial_suggestions.upsert_json", side_effect=lambda _, __, data, ___: saved.update(data)), \
                patch("editorial_suggestions.ask_nvidia", side_effect=[ModelUnavailable("HTTP 429"), suggestions()]) as provider:
            self.assertEqual(run_second_review(None, "episode", draft(), {}, {})["status"], "unavailable")
            self.assertEqual(run_second_review(None, "episode", draft(), {}, {})["status"], "unavailable")
            self.assertEqual(run_second_review(None, "episode", draft(), {}, {}, retry=True)["status"], "reviewed")
        self.assertEqual(provider.call_count, 2)

    def test_trial_key_cannot_enable_a_production_review(self):
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "trial-key"}, clear=True), \
                patch("editorial_suggestions.ask_nvidia") as provider:
            self.assertIsNone(run_second_review(None, "episode", draft(), {}, {}))
        provider.assert_not_called()

    def test_invalid_scene_reference_is_rejected(self):
        result = suggestions()
        result["suggestions"][0]["scene_id"] = 99
        with self.assertRaisesRegex(ValueError, "existing scene ID"):
            validate_suggestions(result, {1})

    def test_high_priority_advice_does_not_block_the_primary_review(self):
        episode = draft()
        finished = {"final_sha256": "finished", "status": "reviewed", "issues": [], "revisions": []}
        with patch.object(m1, "read_json", side_effect=FileNotFoundError), \
                patch.object(m1, "upsert_json") as writes, patch.object(m1, "ScriptProgress"), \
                patch.object(m1, "build_review", return_value=(episode["script"], finished)), \
                patch.object(m1, "run_second_review", return_value=suggestions()) as advisory:
            allowed = m1.apply_editorial_review(None, "episode", episode, {}, "enforce")
        self.assertTrue(allowed)
        self.assertEqual(episode["editorial_review"]["status"], "reviewed")
        self.assertEqual([call.args[1] for call in writes.call_args_list], [
            "episode.json", "editorial_review.json", "episode.json",
        ])
        advisory.assert_called_once_with(None, "episode", episode, {}, finished)
