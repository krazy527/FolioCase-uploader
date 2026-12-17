import io
import json
import os
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from googleapiclient.errors import HttpError
from httplib2 import Response

from foliocase.services import drive_utils as drive
from foliocase.editorial import editorial_review
from foliocase.audio import elevenlabs_voice
from foliocase.publishing import production_review
from foliocase.audio import speech_pipeline
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m3_autonomous_loop as m3


def drive_error(status):
    return HttpError(Response({"status": str(status)}), b"{}")


def gemini_response(text):
    return io.BytesIO(json.dumps({
        "candidates": [{"finishReason": "STOP", "content": {"parts": [{"text": text}]}}],
    }).encode())


class ElevenLabsReliabilityTests(unittest.TestCase):
    def test_pasted_model_value_is_shared_by_preflight_and_render_receipts(self):
        with patch.dict(os.environ, {"FOLIOCASE_ELEVENLABS_MODEL": "\u200beleven_v3",
                                     "FOLIOCASE_ELEVENLABS_READY_MODEL": "eleven_multilingual_v2"}):
            self.assertEqual(elevenlabs_voice.elevenlabs_model_config({}, True), "eleven_v3")
            self.assertEqual(production_review.requested_voice()[1], "eleven_v3")
            details = speech_pipeline.voice_run_details("elevenlabs", {}, "voice")
            self.assertEqual(details["requested_model"], "eleven_v3")
            self.assertTrue(details["fallback"])

    def test_unsupported_model_keeps_clear_error_and_saved_upload_model_wins(self):
        with patch.dict(os.environ, {"FOLIOCASE_ELEVENLABS_MODEL": "\ufeffunsupported"}):
            with self.assertRaisesRegex(elevenlabs_voice.ElevenLabsModelConfigurationError, "FOLIOCASE_ELEVENLABS_MODEL"):
                elevenlabs_voice.elevenlabs_model_config({}, True)
            episode = {"youtube_upload": {"youtube_video_id": "saved", "voice_provider": "elevenlabs",
                                          "elevenlabs_model": "eleven_flash_v2_5"}}
            self.assertEqual(elevenlabs_voice.elevenlabs_model_config(episode, True), "eleven_flash_v2_5")


class GeminiReliabilityTests(unittest.TestCase):
    def test_scene_validator_accepts_bare_array_without_relaxing_validation(self):
        scene = {
            "scene_id": 13,
            "chapter": "The turn",
            "narration": "अब कहानी का असली मोड़ सामने आया।",
            "visual_prompt": "A tense negotiation in a dim office",
            "character_ids": [],
        }
        self.assertEqual(
            m1.scene_list([scene], 13, 13, set()),
            [scene],
        )

    def test_scene_validator_rejects_invalid_bare_array_shape(self):
        with self.assertRaisesRegex(ValueError, "Expected scenes 13-13 in order"):
            m1.scene_list([{"scene_id": 12}], 13, 13, set())

    def test_editorial_schema_survives_fallback_and_overloaded_model_is_deprioritized(self):
        unavailable = HTTPError("https://example.invalid", 503, "Unavailable", {}, io.BytesIO())
        review = {"summary": "Checked.", "issues": [], "chapter_transitions": [], "claim_trace": []}
        schema = editorial_review.review_response_schema()
        cooldowns = {}
        with (
            patch.object(m1.urllib.request, "urlopen", side_effect=[
                unavailable, gemini_response(json.dumps(review)), gemini_response(json.dumps(review)),
            ]) as request,
            patch.object(m1.time, "monotonic", return_value=10),
        ):
            for _ in range(2):
                self.assertEqual(m1.ask_gemini(
                    "test", lambda result: editorial_review.validate_review(result, set(), []),
                    models=("preferred", "backup"), api_key="fake-token", schema=schema, model_cooldowns=cooldowns,
                ), review)
        requests = [call.args[0] for call in request.call_args_list]
        self.assertEqual([item.full_url.split("/")[-1] for item in requests],
                         ["preferred:generateContent", "backup:generateContent", "backup:generateContent"])
        for item in requests:
            generation = json.loads(item.data)["generationConfig"]
            self.assertEqual(generation["responseJsonSchema"]["required"],
                             ["summary", "issues", "chapter_transitions", "claim_trace"])

    def test_429_honors_server_delay_and_keeps_key_in_header(self):
        throttled = HTTPError("https://example.invalid", 429, "Throttled", {"Retry-After": "8"}, io.BytesIO())
        with (
            patch.object(m1.urllib.request, "urlopen", side_effect=[throttled, gemini_response('{"ok": true}')]) as request,
            patch.object(m1.time, "monotonic", return_value=10),
            patch.object(m1.time, "sleep") as wait,
        ):
            result = m1.ask_gemini("test", lambda _: None, models=("existing-model",), api_key="fake-token", timeout=30)
        self.assertEqual(result, {"ok": True})
        self.assertEqual(request.call_count, 2)
        for call in request.call_args_list:
            self.assertEqual(call.args[0].get_header("X-goog-api-key"), "fake-token")
            self.assertNotIn("fake-token", call.args[0].full_url)
        wait.assert_called_once_with(8)

    def test_gemini_retries_a_rejected_schema_in_json_mode_with_the_same_validator(self):
        rejected = HTTPError("https://example.invalid", 400, "Invalid argument", {}, io.BytesIO(
            b'{"error":{"message":"Response schema is too complex"}}',
        ))
        validate = Mock()
        with patch.object(m1.urllib.request, "urlopen", side_effect=[
            rejected, gemini_response('{"ok": true}'),
        ]) as request:
            self.assertEqual(m1.ask_gemini("test", validate, models=("existing-model",), api_key="fake-token",
                                          schema={"type": "object"}), {"ok": True})
        validate.assert_called_once_with({"ok": True})
        first, second = [json.loads(call.args[0].data)["generationConfig"] for call in request.call_args_list]
        self.assertIn("responseJsonSchema", first)
        self.assertNotIn("responseJsonSchema", second)
        self.assertEqual(second["responseMimeType"], "application/json")

    def test_retry_info_beyond_budget_does_not_send_another_request(self):
        payload = {"error": {"details": [{
            "@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "30s",
        }]}}
        throttled = HTTPError("https://example.invalid", 429, "Throttled", {}, io.BytesIO(json.dumps(payload).encode()))
        with (
            patch.object(m1.urllib.request, "urlopen", side_effect=throttled) as request,
            patch.object(m1.time, "sleep") as wait,
        ):
            with self.assertRaisesRegex(RuntimeError, "HTTP 429"):
                m1.ask_gemini("test", lambda _: None, models=("existing-model",), api_key="fake-token", timeout=10)
        request.assert_called_once()
        wait.assert_not_called()

    def test_invalid_output_retries_with_validation_feedback(self):
        def validate(result):
            if "ok" not in result:
                raise ValueError("Expected ok field.")

        with patch.object(m1.urllib.request, "urlopen",
                          side_effect=[gemini_response("{}"), gemini_response('{"ok": true}')]) as request:
            self.assertEqual(m1.ask_gemini("test", validate, models=("existing-model",), api_key="fake-token"), {"ok": True})
        self.assertIn("Expected ok field.", request.call_args.args[0].data.decode())

    def test_validation_failure_log_includes_bounded_exception_detail(self):
        output = io.StringIO()
        with patch.object(m1.urllib.request, "urlopen",
                          side_effect=[gemini_response("[]"), gemini_response("[]")]), \
                redirect_stdout(output), self.assertRaisesRegex(
                    RuntimeError, "list indices must be integers or slices",
                ):
            m1.ask_gemini(
                "test", lambda result: result["scenes"],
                models=("existing-model",), api_key="fake-token", stage="editorial_revision",
            )
        self.assertIn(
            "existing-model editorial_revision failed (TypeError: list indices must be integers or slices, not str",
            output.getvalue(),
        )

    def test_openai_incomplete_response_reports_provider_reason(self):
        response = io.BytesIO(json.dumps({
            "status": "incomplete",
            "incomplete_details": {"reason": "max_output_tokens"},
            "usage": {"input_tokens": 10, "output_tokens": 2400},
        }).encode())
        with patch.object(m1.urllib.request, "urlopen", return_value=response):
            with self.assertRaises(m1.OpenAIScriptError) as error:
                m1.ask_openai(
                    "fake-token", "existing-model", "test", lambda _: None,
                    timeout=10, max_output_tokens=2400,
                )
        self.assertIn("max_output_tokens", str(error.exception))

    def test_m3_keeps_queue_when_replenishment_is_throttled(self):
        queue = {"queue": [{"id": "book_001", "title": "Saved", "status": "pending"}]}
        with (
            patch.object(m3, "get_drive_service"),
            patch.object(m3, "get_or_create_folder", side_effect=["root", "state", "buffer", "archive"]),
            patch.object(m3, "read_json", side_effect=[{}, queue, {"uploaded": []}]),
            patch.object(m3, "available_pending_episodes", return_value=([], {}, [])),
            patch.object(m3, "generate_new_books", side_effect=RuntimeError("HTTP 429")),
            patch.object(m3, "prune_old_archive_images", return_value=0) as prune,
            patch.object(m3, "upsert_json") as save,
        ):
            m3.main()
        self.assertEqual(queue, {"queue": [{"id": "book_001", "title": "Saved", "status": "pending"}]})
        self.assertEqual([call.args[1] for call in save.call_args_list], ["history.json"])
        prune.assert_called_once()

    def test_m3_does_not_overwrite_a_book_added_while_gemini_was_running(self):
        original = {"queue": [{"id": "book_001", "title": "Saved"}]}
        latest = {"queue": [*original["queue"], {"id": "book_002", "title": "Added by editor"}]}
        with (
            patch.object(m3, "get_drive_service"),
            patch.object(m3, "get_or_create_folder", side_effect=["root", "state", "buffer", "archive"]),
            patch.object(m3, "read_json", side_effect=[{}, original, {"uploaded": []}, latest]),
            patch.object(m3, "available_pending_episodes", return_value=([], {}, [])),
            patch.object(m3, "generate_new_books", return_value=[
                {"id": "book_002", "title": "Added by editor", "category": "Fiction"},
                {"id": "book_003", "title": "New book", "category": "Finance"},
            ]),
            patch.object(m3, "prune_old_archive_images", return_value=0),
            patch.object(m3, "upsert_json") as save,
        ):
            m3.main()
        self.assertEqual([book["title"] for book in latest["queue"]], ["Saved", "Added by editor", "New book"])
        self.assertEqual(latest["queue"][-1]["id"], "book_003")
        self.assertEqual(save.call_args.args[2], latest)


class DriveReliabilityTests(unittest.TestCase):
    def test_lost_create_response_recovers_existing_file_without_second_create(self):
        service = Mock()
        files = service.files.return_value
        files.generateIds.return_value.execute.return_value = {"ids": ["issued-id"]}
        files.list.return_value.execute.return_value = {"files": []}
        files.create.return_value.execute.side_effect = TimeoutError()
        files.get.return_value.execute.return_value = {"id": "issued-id"}

        self.assertEqual(drive.upsert_bytes(service, "episode.json", b"{}", "application/json", "folder"), "issued-id")
        files.create.assert_called_once()
        self.assertEqual(files.create.call_args.kwargs["body"]["id"], "issued-id")
        files.get.assert_called_once_with(fileId="issued-id", fields="id")

    def test_retry_reuses_id_and_checks_conflict_before_returning(self):
        service = Mock()
        files = service.files.return_value
        files.generateIds.return_value.execute.return_value = {"ids": ["issued-id"]}
        files.create.return_value.execute.side_effect = [drive_error(503), drive_error(409)]
        files.get.return_value.execute.side_effect = [drive_error(404), {"id": "issued-id"}]
        files.list.return_value.execute.return_value = {"files": []}

        with patch.object(drive, "sleep") as wait:
            self.assertEqual(drive.get_or_create_folder(service, "Folders", "parent"), "issued-id")
        self.assertEqual([call.kwargs["body"]["id"] for call in files.create.call_args_list], ["issued-id"] * 2)
        files.generateIds.assert_called_once_with(count=1)
        wait.assert_called_once_with(1)

    def test_resumable_upload_recovers_a_committed_final_chunk(self):
        service = Mock()
        files = service.files.return_value
        files.generateIds.return_value.execute.return_value = {"ids": ["issued-id"]}
        files.create.return_value.next_chunk.side_effect = [(None, None), TimeoutError()]
        uploaded = {"id": "issued-id", "md5Checksum": "expected"}
        files.get.return_value.execute.return_value = uploaded

        with patch.object(drive, "MediaFileUpload"), patch.object(drive, "sleep") as wait:
            self.assertEqual(drive.upload_review_asset(service, "episode.mp4", "/temp/video", "video/mp4", "folder"),
                             uploaded)
        wait.assert_not_called()
        files.create.assert_called_once()
        files.get.assert_called_once_with(fileId="issued-id", fields="id,md5Checksum")

    def test_read_retries_transient_errors_but_not_denied_permissions(self):
        service = Mock()
        files = service.files.return_value
        execute = files.list.return_value.execute
        execute.side_effect = [drive_error(429), {"files": [{"id": "folder-id"}]}, drive_error(403)]
        with patch.object(drive, "sleep") as wait:
            self.assertEqual(drive.find_folder(service, "Folder"), "folder-id")
            with self.assertRaises(HttpError):
                drive.find_folder(service, "Folder")
        self.assertEqual(execute.call_count, 3)
        wait.assert_called_once_with(1)
