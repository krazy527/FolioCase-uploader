import base64
import io
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from PIL import Image

from foliocase.artwork import artwork_assets
from foliocase.artwork import artwork_providers
from foliocase.drafting import draft_progress
from foliocase.pipeline import render_queue
from foliocase.pipeline import render_workflow
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m2_render_upload as m2
from foliocase.services import model_endpoints
from foliocase.trials import trial_pipeline as trial


def episode():
    return {"episode_id": "ep_book_001_p1", "book_id": "book_001", "book_title": "Example", "author": "Author",
            "category": "Fiction", "script": {"opening_mode": "fiction", "scenes": [
                {"scene_id": 1, "chapter": "THE CHOICE", "narration": "अब उसे फैसला करना था।",
                 "visual_prompt": "An old desk", "character_ids": [], "setting_id": "office", "visual_basis": "fictional_scene"},
                {"scene_id": 2, "chapter": "THE CHOICE", "narration": "उसने दरवाजा खोला।",
                 "visual_prompt": "The same office", "character_ids": [], "setting_id": "office", "visual_basis": "fictional_scene",
                 "reuse_previous_frame": True},
                {"scene_id": 3, "chapter": "AFTERWARD", "narration": "फिर कहानी बदल गई।",
                 "visual_prompt": "An empty train platform", "character_ids": [], "visual_basis": "fictional_scene"},
            ]}}


class TrialTests(unittest.TestCase):
    def test_trial_never_uses_production_text_keys(self):
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "trial-key", "GEMINI_TRIAL_API_KEY": "free-key",
                                    "OPENAI_API_KEY": "billable", "GEMINI_API_KEY": "billable"}), \
                patch.object(draft_progress, "ask_nvidia", side_effect=model_endpoints.ModelUnavailable("HTTP 429")) as nvidia, \
                patch.object(draft_progress, "ask_openai") as openai, patch.object(draft_progress, "ask_gemini", return_value={"ok": True}) as gemini:
            progress = m1.ScriptProgress(None, None, trial=True)
            self.assertEqual(progress.run("outline", "test", lambda _: None), {"ok": True})
            self.assertEqual(progress.run("outline", "test", lambda _: None), {"ok": True})
        openai.assert_not_called()
        nvidia.assert_called_once()
        self.assertEqual(nvidia.call_args.args[:2], ("trial-key", model_endpoints.NVIDIA_TEXT_MODEL))
        gemini.assert_called_once()
        self.assertEqual(gemini.call_args.kwargs["api_key"], "free-key")

    def test_production_uses_its_configured_models_separately_from_trial(self):
        with patch.dict(os.environ, {"NVIDIA_API_KEY": "trial-key", "OPENAI_API_KEY": "production-key",
                                    "ANTHROPIC_API_KEY": "older-key", "FOLIOCASE_SCRIPT_PROVIDER": "claude"}), \
                patch.object(draft_progress, "ask_nvidia") as trial_writer, patch.object(draft_progress, "ask_gemini") as fallback, \
                patch.object(draft_progress, "ask_openai", return_value={"ok": True}) as writer:
            progress = m1.ScriptProgress(None, None)
            progress.run("outline", "source-backed outline", lambda _: None, model=m1.OPENAI_OUTLINE_MODEL)
            progress.run("first_half", "first narration pass", lambda _: None)
            progress.run("second_half", "second narration pass", lambda _: None)
        trial_writer.assert_not_called()
        fallback.assert_not_called()
        self.assertEqual([call.args[:2] for call in writer.call_args_list], [
            ("production-key", m1.OPENAI_OUTLINE_MODEL),
            ("production-key", m1.OPENAI_SCRIPT_MODEL),
            ("production-key", m1.OPENAI_SCRIPT_MODEL),
        ])

    def test_production_fallback_reuses_the_successful_outline(self):
        outline = {"outline": "saved facts"}
        narration = {"scenes": []}
        with patch.dict(os.environ, {"OPENAI_API_KEY": "production-key"}), \
                patch.object(draft_progress, "ask_openai", side_effect=[outline, m1.OpenAIScriptError("timeout")]) as writer, \
                patch.object(draft_progress, "ask_gemini", return_value=narration) as fallback:
            progress = m1.ScriptProgress(None, None)
            self.assertEqual(progress.run("outline", "outline", lambda _: None, model=m1.OPENAI_OUTLINE_MODEL), outline)
            self.assertEqual(progress.run("first_half", "first", lambda _: None), narration)
            self.assertEqual(progress.run("second_half", "second", lambda _: None), narration)
            self.assertEqual(progress.run("outline", "outline", lambda _: None, model=m1.OPENAI_OUTLINE_MODEL), outline)
        self.assertEqual(writer.call_count, 2)
        self.assertEqual([call.args[0] for call in fallback.call_args_list], ["first", "second"])

    def test_independent_verification_can_use_openai_after_writer_fallback(self):
        with (
            patch.dict(os.environ, {"OPENAI_API_KEY": "production-key"}),
            patch.object(draft_progress, "ask_openai", return_value={"verified": True}) as openai,
            patch.object(draft_progress, "ask_gemini", return_value={"draft": True}) as gemini,
        ):
            progress = m1.ScriptProgress(None, None)
            progress.use_gemini()
            self.assertEqual(progress.run("first_half", "draft", lambda _: None), {"draft": True})
            self.assertEqual(progress.run("editorial_blocker_verification", "review", lambda _: None),
                             {"verified": True})
            self.assertTrue(progress.state["gemini_only"])
        openai.assert_called_once()
        gemini.assert_called_once()

    def test_copy_keeps_production_state_read_only(self):
        source = episode()
        source["youtube_upload"] = {"youtube_video_id": "already-live"}
        with patch.object(trial, "get_drive_service", return_value="drive"), \
                patch.object(trial, "trial_state", return_value=("root", "state", {})), \
                patch.object(trial, "get_or_create_folder", side_effect=["trials", "trial-episode"]), \
                patch.object(trial, "find_folder", return_value=None), \
                patch.object(trial, "read_json", return_value={"queue": []}), \
                patch.object(trial, "production_source", return_value=("prod-episode", source)), \
                patch.object(trial, "upsert_json") as writes, patch.object(trial, "generate_hinglish_script") as generate:
            self.assertEqual(trial.prepare_trial(source["episode_id"]), source["episode_id"])
        generate.assert_not_called()
        trial_copy = writes.call_args_list[0].args[2]
        self.assertEqual(trial_copy["generation_mode"], "trial")
        self.assertEqual(trial_copy["trial_source_folder"], "prod-episode")
        self.assertIsNot(trial_copy["script"], source["script"])
        self.assertNotIn("youtube_upload", trial_copy)
        self.assertEqual([call.args[-1] for call in writes.call_args_list], ["trial-episode", "trials"])

    def test_render_uses_edge_and_only_writes_the_trial_render(self):
        row = {**episode(), "generation_mode": "trial"}
        row["script"]["thumbnail_image_file"] = "cover.jpg"
        for index, scene in enumerate(row["script"]["scenes"], 1):
            scene["image_file"] = f"image-{index}.jpg"
        files = {name: name for name in ["cover.jpg", "image-1.jpg", "image-2.jpg", "image-3.jpg"]}
        manifest, outputs = {}, {}

        def upload(_, name, path, *args):
            outputs[name] = {"id": name, "md5Checksum": trial.review.file_digest(path)}
            return outputs[name]

        def save_manifest(_, name, data, folder):
            manifest.update(data)
            outputs[name] = {"id": name}

        def render(_, __, work_dir, *args, **kwargs):
            self.assertTrue(kwargs["trial"])
            kwargs["resolve_visuals"]([])
            video, captions = (Path(work_dir, name) for name in ("mock.mp4", "mock.srt"))
            video.write_bytes(b"video")
            captions.write_bytes(b"captions")
            Path(work_dir, trial.STORYBOARD_FILE).write_text("{}")
            return str(video), str(captions), ["00:00 THE CHOICE"], ""

        def render_short(_, __, ___, scene_audio, ____, work_dir, *args, **kwargs):
            self.assertEqual(scene_audio, ["a", "b", "c"])
            video = Path(work_dir, "mock-short.mp4")
            video.write_bytes(b"short")
            Path(work_dir, trial.SHORT_STORYBOARD_FILE).write_text("{}")
            return str(video)

        synthesize = AsyncMock(return_value=["a", "b", "c", "cta", "outro"])
        with patch.object(trial, "get_drive_service", return_value="drive"), \
                patch.object(trial, "trial_state", return_value=("root", "state", {})), \
                patch.object(trial, "find_folder", side_effect=["trials", "trial-episode"] * 2), \
                patch.object(trial, "read_json", side_effect=lambda _, name, __: row if name == "episode.json" else manifest), \
                patch.object(trial, "trial_artwork", return_value={}), \
                patch.object(trial.review, "preview_source", return_value="source"), \
                patch.object(trial, "get_or_create_folder", side_effect=["renders", "variant"] * 2), \
                patch.object(trial, "list_files_in_folder", return_value=files), \
                patch.object(trial, "list_file_metadata", side_effect=lambda *_: dict(outputs)), patch.object(trial, "download_file"), \
                patch.object(trial, "synthesize_batch", synthesize), \
                patch.object(trial, "prepare_render_assets", return_value=(None, None, ())), \
                patch.object(trial, "render_long_video", side_effect=render), \
                patch.object(trial, "build_vertical_short", side_effect=render_short) as shorts, \
                patch.object(trial, "build_noir_thumbnail", side_effect=lambda _, path, *args, **kwargs: Path(path).write_bytes(b"art")), \
                patch.object(render_workflow, "get_youtube_service") as youtube, patch.object(render_workflow, "prepare_episode_voice") as production_voice, \
                patch.object(trial, "upload_review_asset", side_effect=upload) as uploads, \
                patch.object(trial, "upsert_json", side_effect=save_manifest) as writes:
            trial.render_trial(row["episode_id"], "cards")
            trial.render_trial(row["episode_id"], "cards")
        youtube.assert_not_called()
        production_voice.assert_not_called()
        synthesize.assert_awaited_once()
        self.assertEqual(synthesize.call_args.args[-1], "edge")
        self.assertEqual(synthesize.call_args.kwargs["cache"][-1], "trial-episode")
        shorts.assert_called_once()
        self.assertEqual([call.args[4] for call in uploads.call_args_list], ["variant"] * 6)
        self.assertEqual(writes.call_args.args[-1], "variant")

    def test_takelab_export_keeps_the_cached_trial_preview(self):
        row = {**episode(), "generation_mode": "trial"}
        required = {"episode.mp4", "captions.srt", "thumbnail.jpg", trial.STORYBOARD_FILE,
                    "short.mp4", trial.SHORT_STORYBOARD_FILE}
        outputs = {name: {"md5Checksum": name} for name in required}
        outputs["preview.json"] = {"id": "saved-manifest"}
        manifest = {"source_sha256": "baseline", "checksums": {name: name for name in required}}
        native_plan = {"scene_id": 1}

        def render(selected, audio, *_args, **kwargs):
            self.assertEqual([scene["scene_id"] for scene in selected["script"]["scenes"]], [1])
            self.assertEqual(audio, ["dry.wav"])
            kwargs["on_scene_rendered"](1, "dry.wav", "scene.mp4", native_plan, 25)
            return "episode.mp4", "captions.srt", [], ""

        with patch.object(trial, "get_drive_service", return_value="drive"), \
                patch.object(trial, "trial_state", return_value=("root", "state", {})), \
                patch.object(trial, "find_folder", side_effect=["trials", "trial-episode"]), \
                patch.object(trial, "get_or_create_folder", side_effect=["renders", "variant"]), \
                patch.object(trial, "read_json", side_effect=lambda _, name, __: row if name == "episode.json" else manifest), \
                patch.object(trial, "list_file_metadata", return_value=outputs), \
                patch.object(trial, "list_files_in_folder", return_value={}), \
                patch.object(trial.review, "preview_source", return_value={}), \
                patch.object(trial.review, "digest", return_value="baseline"), \
                patch.object(trial, "synthesize_batch", AsyncMock(return_value=["dry.wav", "cta.wav", "outro.wav"])), \
                patch.object(trial, "prepare_render_assets", return_value=(None, None, ())), \
                patch.object(trial, "render_long_video", side_effect=render), \
                patch.object(trial, "build_vertical_short") as shorts, \
                patch.object(trial, "upload_review_asset") as uploads, \
                patch.object(trial, "upsert_json") as writes, \
                patch("foliocase.trials.takelab.export_scene", return_value=Path("bundle")) as export, \
                patch("foliocase.trials.takelab_drive.save_bundle", return_value="scene-1.zip") as save:
            trial.render_trial(row["episode_id"], "cards", 1, takelab_drive=True)

        self.assertEqual(export.call_args.args, (row, 1, "dry.wav", "scene.mp4"))
        self.assertEqual(export.call_args.kwargs["native_plan"], native_plan)
        self.assertEqual(export.call_args.kwargs["native_fps"], 25)
        self.assertEqual(export.call_args.kwargs["output_root"].name, "takelab")
        self.assertEqual(save.call_args.args[:3], ("drive", "trial-episode", Path("bundle")))
        self.assertEqual(Path(save.call_args.args[3]), export.call_args.kwargs["output_root"].parent)
        shorts.assert_not_called()
        uploads.assert_not_called()
        writes.assert_not_called()

    def test_production_selector_skips_a_trial_copied_into_its_buffer(self):
        row = {**episode(), "generation_mode": "trial", "status": "buffered"}
        with patch.object(render_queue, "archive_records", return_value=[]), \
                patch.object(render_queue, "list_episode_folders", return_value=[{"id": "trial", "name": row["episode_id"]}]), \
                patch.object(render_queue, "read_json", return_value=row):
            self.assertIsNone(m2.select_buffered_episode(None, "buffer", "archive", {}, {}))

    def test_image_endpoint_uses_documented_model_and_counts(self):
        with patch.object(model_endpoints, "post_json", return_value={"artifacts": [
            {"finishReason": "SUCCESS", "base64": base64.b64encode(b"art").decode()},
        ]}) as post:
            self.assertEqual(model_endpoints.nvidia_art("trial-key", "klein", "A blank page", 17), b"art")
        self.assertTrue(post.call_args.args[0].endswith("black-forest-labs/flux.2-klein-4b"))
        self.assertEqual(post.call_args.args[2]["steps"], 4)
        self.assertNotIn("image", post.call_args.args[2])

    def test_art_unavailable_falls_back_to_a_card_without_paid_calls(self):
        row = episode()
        with TemporaryDirectory() as work, patch.dict(os.environ, {"NVIDIA_API_KEY": "test", "POLLINATIONS_API_KEY": "paid"}), \
                patch.object(trial, "list_files_in_folder", return_value={}), \
                patch.object(trial, "nvidia_art", side_effect=model_endpoints.ModelUnavailable("HTTP 429")) as nvidia, \
                patch.object(trial, "upsert_bytes") as saved, patch.object(artwork_providers, "fetch_flux_image") as pollinations:
            sources = trial.trial_artwork(None, "trial-episode", row, {}, work, "klein")
        nvidia.assert_called_once()
        pollinations.assert_not_called()
        self.assertEqual(set(sources.values()), {"documentary_card"})
        image = Image.open(io.BytesIO(saved.call_args.args[2]))
        self.assertEqual(image.size, (1280, 720))


class ProductionArtworkTests(unittest.TestCase):
    def test_edit_invalidates_only_itself_and_an_explicit_continuity_reference(self):
        row = episode()
        script = row["script"]
        script["visual_asset_cache"] = 1
        files = {}

        def save(_, filename, data, mime, __):
            files[filename] = filename
            return filename

        with patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
                patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
                patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"image") as images, \
                patch.object(artwork_assets, "list_files_in_folder", side_effect=lambda *_: dict(files)), \
                patch.object(artwork_assets, "cloudflare_image_reference", side_effect=lambda _, name: name.encode()), \
                patch.object(artwork_assets, "upsert_bytes", side_effect=save):
            m1.upload_visuals(None, "prod", script, {}, row["episode_id"], include_short=False)
            self.assertEqual(images.call_count, 4)
            before = [scene["image_file"] for scene in script["scenes"]]
            m1.upload_visuals(None, "prod", script, {}, row["episode_id"], include_short=False, resume=True)
            self.assertEqual(images.call_count, 4)
            script["scenes"][0]["visual_prompt"] = "A different angle on the same desk"
            m1.upload_visuals(None, "prod", script, {}, row["episode_id"], include_short=False, resume=True)
        after = [scene["image_file"] for scene in script["scenes"]]
        self.assertEqual([left != right for left, right in zip(before, after)], [True, True, False])
        self.assertEqual(images.call_count, 6)
