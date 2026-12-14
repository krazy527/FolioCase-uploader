import copy
import io
import json
import os
import unittest
from unittest.mock import patch
from urllib.error import URLError

import m1_write_buffer as m1
import model_endpoints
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

    def test_hosted_nemotron_disables_thinking_and_uses_fallback_for_invalid_answers(self):
        outputs = [
            {"choices": [{"message": {"content": None, "reasoning_content": "internal"}}]},
            {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(suggestions())}}]},
        ]
        with (
            patch.dict(os.environ, {**self.env, "NVIDIA_REVIEW_ENDPOINT": model_endpoints.NVIDIA_TRIAL_CHAT}),
            patch("editorial_suggestions.read_json", side_effect=FileNotFoundError),
            patch("editorial_suggestions.upsert_json"),
            patch("editorial_suggestions.time.sleep"),
            patch.object(model_endpoints, "post_json", side_effect=outputs) as post,
        ):
            report = run_second_review(None, "episode", draft(), {}, {})
        self.assertEqual(report["status"], "reviewed")
        self.assertEqual(report["suggestions"], suggestions()["suggestions"])
        self.assertEqual(post.call_count, 2)
        self.assertEqual([call.args[2]["model"] for call in post.call_args_list],
                         [model_endpoints.NVIDIA_TEXT_MODEL, model_endpoints.NVIDIA_HOSTED_ADVISORY_FALLBACK])
        for call in post.call_args_list:
            self.assertEqual(call.args[2]["chat_template_kwargs"], {"enable_thinking": False})
            self.assertFalse(call.kwargs["follow_redirects"])

    def test_hosted_ultra_timeout_recovers_with_a_different_model_on_the_same_endpoint(self):
        output = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(suggestions())}}]}
        with (
            patch.dict(os.environ, {**self.env, "NVIDIA_REVIEW_ENDPOINT": model_endpoints.NVIDIA_TRIAL_CHAT}),
            patch("editorial_suggestions.read_json", side_effect=FileNotFoundError),
            patch("editorial_suggestions.upsert_json"),
            patch("editorial_suggestions.time.sleep"),
            patch("editorial_suggestions.time.monotonic", side_effect=[0, 40]),
            patch.object(model_endpoints.urllib.request, "build_opener") as opener,
        ):
            send = opener.return_value.open
            send.side_effect = [URLError(TimeoutError()), io.BytesIO(json.dumps(output).encode())]
            report = run_second_review(None, "episode", draft(), {}, {})
        calls = send.call_args_list
        self.assertEqual([json.loads(call.args[0].data)["model"] for call in calls],
                         [model_endpoints.NVIDIA_TEXT_MODEL, model_endpoints.NVIDIA_HOSTED_ADVISORY_FALLBACK])
        self.assertEqual([call.kwargs["timeout"] for call in calls], [40, 48])
        for call in calls:
            self.assertEqual(call.args[0].full_url, model_endpoints.NVIDIA_TRIAL_CHAT)
            self.assertEqual(call.args[0].get_header("Authorization"), "Bearer production-key")
            self.assertEqual(json.loads(call.args[0].data)["chat_template_kwargs"], {"enable_thinking": False})
        self.assertEqual(report["status"], "reviewed")
        self.assertEqual(report["model"], model_endpoints.NVIDIA_HOSTED_ADVISORY_FALLBACK)
        self.assertEqual(report["suggestions"], suggestions()["suggestions"])

    def test_an_overlong_summary_keeps_valid_suggestions_without_another_request(self):
        response = suggestions()
        response["summary"] = ("दुकान का शुरुआती संकट थोड़ा और साफ़ सुनना चाहिए। " * 20).strip()
        output = {"choices": [{"finish_reason": "stop", "message": {"content": json.dumps(response)}}]}
        with (
            patch.dict(os.environ, {**self.env, "NVIDIA_REVIEW_ENDPOINT": model_endpoints.NVIDIA_TRIAL_CHAT}),
            patch("editorial_suggestions.read_json", side_effect=FileNotFoundError),
            patch("editorial_suggestions.upsert_json"),
            patch.object(model_endpoints, "post_json", return_value=output) as post,
        ):
            report = run_second_review(None, "episode", draft(), {}, {})
        post.assert_called_once()
        self.assertEqual(report["status"], "reviewed")
        self.assertEqual(report["model"], model_endpoints.NVIDIA_TEXT_MODEL)
        self.assertEqual(report["suggestions"], response["suggestions"])
        self.assertLessEqual(len(report["summary"]), 650)
        self.assertTrue(response["summary"].startswith(report["summary"].removesuffix("…")))

    def test_custom_endpoint_keeps_its_configured_model_after_a_timeout(self):
        with (
            patch.dict(os.environ, {**self.env, "NVIDIA_REVIEW_MODEL": "deployment-model"}),
            patch("editorial_suggestions.read_json", side_effect=FileNotFoundError),
            patch("editorial_suggestions.upsert_json"),
            patch("editorial_suggestions.time.sleep"),
            patch("editorial_suggestions.ask_nvidia", side_effect=[
                ModelUnavailable("TimeoutError", transport_failure=True), suggestions(),
            ]) as provider,
        ):
            report = run_second_review(None, "episode", draft(), {}, {})
        self.assertEqual([call.args[1] for call in provider.call_args_list], ["deployment-model", "deployment-model"])
        self.assertEqual(report["model"], "deployment-model")

    def test_truncated_advisory_exposes_the_actual_reason(self):
        with (
            patch.dict(os.environ, self.env),
            patch("editorial_suggestions.read_json", side_effect=FileNotFoundError),
            patch("editorial_suggestions.upsert_json"),
            patch.object(model_endpoints, "post_json", return_value={
                "choices": [{"finish_reason": "length", "message": {"content": "{\"summ"}}],
            }) as post,
            patch("builtins.print") as log,
        ):
            result = run_second_review(None, "episode", draft(), {}, {})
        self.assertEqual(result["status"], "unavailable")
        self.assertIn("2800-token limit", result["summary"])
        self.assertTrue(any("2800-token limit" in call.args[0] for call in log.call_args_list))
        self.assertNotIn("chat_template_kwargs", post.call_args.args[2])
        post.assert_called_once()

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
