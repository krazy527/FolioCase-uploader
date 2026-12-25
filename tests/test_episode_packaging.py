import tempfile
import unittest
from copy import deepcopy
from datetime import date
from pathlib import Path
from unittest.mock import DEFAULT, Mock, patch

from PIL import Image

from foliocase.audio.media_mix import BackgroundMusic, CINEMATIC_SFX_VERSION
from foliocase.audio.soundtrack import MUSIC_OVERRIDE_ENV
from foliocase.drafting import cinematic
from foliocase.editorial import episode_packaging as packaging
from foliocase.publishing import episode_release
from foliocase.publishing import publish_metadata
from foliocase.pipeline import m2_render_upload as m2
from foliocase.publishing import production_review as review
from foliocase.pipeline import render_workflow
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.editorial.editorial_review import review_fingerprint
from foliocase.video.visual_pacing import STORYBOARD_FILE
from foliocase.publishing.youtube_analytics import record_packaging_reach


def episode_fixture():
    return {
        "episode_id": "ep_book_test_p1",
        "book_title": "A Useful Book",
        "author": "Test Author",
        "category": "personal finance",
        "script": {
            "opening_mode": "idea",
            "youtube_title": "A Useful Book",
            "scenes": [
                {"scene_id": 1, "hook_sentence_count": 1,
                 "narration": "एक काल्पनिक मिसाल में, मीरा कल का किराया कैसे देगी? सुनिए उसकी कहानी।"},
                {"scene_id": 2, "narration": "मीरा ने किराये के पैसे अलग रखे।"},
            ],
        },
    }


def variants_fixture(episode):
    payload = packaging.title_review_input(episode, "FolioCase")
    return {
        "input_sha256": review_fingerprint(payload),
        "variants": [
            {"id": style, "headline": title, "hook_excerpt": "मीरा कल का किराया कैसे देगी",
             "payoff_scene_id": 2, "payoff_excerpt": "किराये के पैसे अलग रखे"}
            for style, title in [
                ("book", "A Useful Book: किराये की काल्पनिक मिसाल"),
                ("question", "काल्पनिक मिसाल: मीरा किराया कैसे देगी?"),
                ("dilemma", "किराया देने की आख़िरी रात — काल्पनिक मिसाल"),
            ]
        ],
    }


class EpisodePackagingTests(unittest.TestCase):
    def test_alternatives_require_distinct_headlines_fiction_framing_and_current_excerpts(self):
        episode = episode_fixture()
        payload = packaging.title_review_input(episode, "FolioCase")
        saved = variants_fixture(episode)
        self.assertEqual(len(packaging.current_title_variants(saved, payload)), 3)
        for edit in (
            {"headline": "मीरा कल दुकान का किराया कैसे देगी?"},
            {"headline": saved["variants"][0]["headline"] + "?"},
            {"payoff_excerpt": "मीरा ने शेयर बेच दिये"},
        ):
            with self.subTest(edit=edit):
                invalid = deepcopy(saved)
                invalid["variants"][1].update(edit)
                self.assertEqual(packaging.current_title_variants(invalid, payload), [])
        episode["script"]["scenes"][1]["narration"] = "एक बदला हुआ अंत।"
        self.assertEqual(packaging.current_title_variants(
            saved, packaging.title_review_input(episode, "FolioCase"),
        ), [])

    def test_legacy_preview_gets_mobile_copy_without_replacing_full_size_image(self):
        preview = review.set_preview_digest({
            "episode_id": "ep_book_test_p1", "source_sha256": "source", "media_checks": {},
            "metadata": {"long": {"title": "Existing title"}},
            "assets": {"thumbnail.jpg": {"id": "full", "md5Checksum": "full-md5"}},
        })
        with tempfile.TemporaryDirectory() as directory:
            full = Path(directory, "thumbnail.jpg")
            Image.new("RGB", (1280, 720), "orange").save(full)
            original = full.read_bytes()

            def upload(_drive, name, path, _mime, _folder, _existing):
                self.assertEqual(name, review.MOBILE_THUMBNAIL)
                with Image.open(path) as mobile:
                    self.assertEqual(mobile.size, (160, 90))
                return {"id": "mobile", "md5Checksum": review.file_digest(path)}

            with (
                patch.object(review, "download_preview_asset", return_value=full),
                patch.object(review, "upload_review_asset", side_effect=upload) as upload_small,
                patch.object(review, "list_file_metadata", return_value={}),
                patch.object(review, "upsert_json") as save,
            ):
                options = {"selected_title_id": "default", "title_options": []}
                refreshed = review.refresh_preview_packaging("drive", "folder", preview, options)
                self.assertIs(review.refresh_preview_packaging("drive", "folder", refreshed, options), refreshed)
                self.assertEqual(refreshed["assets"]["thumbnail.jpg"], preview["assets"]["thumbnail.jpg"])
                self.assertEqual(full.read_bytes(), original)
                save.assert_called_once()
                upload_small.assert_called_once()

    def test_approval_selects_exact_title_and_resumes_same_choice(self):
        episode, brand = episode_fixture(), {"channel_name": "FolioCase"}
        default = "A Useful Book | FolioCase | 11.ai"
        inputs = ("state", "buffer", "archive", brand, ("folder", episode))
        with patch.object(publish_metadata, "read_json", return_value=variants_fixture(episode)) as read:
            options = m2.preview_packaging("drive", "folder", episode, brand, default, " | 11.ai")
            preview = review.set_preview_digest({
                "episode_id": episode["episode_id"], "source_sha256": "source",
                "assets": {"thumbnail.jpg": {"id": "full", "md5Checksum": "full-md5"}},
                "metadata": {"long": {"title": default}, "packaging": options},
            })
            choice = review.preview_with_title(preview, options["title_options"][1])
            code = choice["preview_sha256"]
            with (
                patch.object(review, "existing_preview", return_value=("review", preview)),
                patch.object(review, "preview_source", return_value="source"),
                patch.object(episode_release, "release_preview") as release,
            ):
                self.assertEqual(m2.pending_review("drive", inputs, code), (False, None))
                approved = release.call_args.args[-1]
                self.assertTrue(approved["metadata"]["long"]["title"].endswith(" | FolioCase | 11.ai"))
                self.assertEqual(approved["metadata"]["packaging"]["selected_title_id"], "question")
                self.assertEqual(approved["assets"], preview["assets"])
                read.return_value = {}
                with self.assertRaisesRegex(ValueError, "Title options changed"):
                    m2.pending_review("drive", inputs, code)
                episode["youtube_upload"] = {"approved_preview_sha256": code, "youtube_video_id": "long"}
                self.assertEqual(m2.pending_review("drive", inputs), (False, None))
                self.assertEqual(release.call_args.args[-1], approved)
                with self.assertRaisesRegex(ValueError, "differs"):
                    m2.pending_review("drive", inputs, preview["preview_sha256"])

    def test_cinematic_preview_refreshes_old_mix_and_preserves_exact_approval(self):
        episode = episode_fixture()
        episode["script"].update(presentation_profile="cinematic", performance_schema_version=cinematic.VERSION)
        inputs = ("state", "buffer", "archive", {}, ("folder", episode))
        preview = review.set_preview_digest({"episode_id": episode["episode_id"], "source_sha256": "source",
                                             "assets": {}, "metadata": {}})
        with (
            patch.object(review, "existing_preview", return_value=("review", preview)) as existing,
            patch.object(review, "preview_source", return_value="source"),
            patch.object(review, "announce_preview") as announce,
            patch.object(episode_release, "release_preview") as release,
        ):
            self.assertEqual(m2.pending_review("drive", inputs), (True, "source"))
            release.assert_not_called()
            self.assertEqual(m2.pending_review("drive", inputs, preview["preview_sha256"]), (False, None))
            self.assertEqual(release.call_args.args[-1], preview)
            existing.return_value = ("review", review.set_preview_digest({**preview,
                "metadata": {"cinematic_sfx_version": CINEMATIC_SFX_VERSION}}))
            self.assertEqual(m2.pending_review("drive", inputs), (False, None))
            announce.assert_called_once()

    def test_old_manual_and_automatic_sfx_mixes_refresh_only_on_new_preview(self):
        episode = episode_fixture()
        inputs = ("state", "buffer", "archive", {}, ("folder", episode))
        for manual in (False, True):
            with self.subTest(manual=manual):
                if manual:
                    episode["production_plan"] = {"schema_version": 1}
                preview = review.set_preview_digest({
                    "episode_id": episode["episode_id"], "source_sha256": "source", "assets": {},
                    "metadata": {"sound_effects": [] if manual else [{"status": "used"}]},
                })
                with (
                    patch.object(review, "existing_preview", return_value=("review", preview)),
                    patch.object(review, "preview_source", return_value="source"),
                    patch.object(episode_release, "release_preview") as release,
                ):
                    self.assertEqual(m2.pending_review("drive", inputs), (True, "source"))
                    release.assert_not_called()
                    self.assertEqual(m2.pending_review("drive", inputs, preview["preview_sha256"]), (False, None))
                    self.assertIs(release.call_args.args[-1], preview)

    def test_forced_preview_runs_both_production_cuts_before_saving_to_drive(self):
        self._check_forced_preview()

    def test_takelab_preview_reuses_native_packaging_with_its_exact_provenance(self):
        self._check_forced_preview(takelab=True)

    def _check_forced_preview(self, *, takelab=False):
        episode = episode_fixture()
        inputs = ("state", "buffer", "archive", {"channel_name": "FolioCase"}, ("folder", episode))
        scene_audio = ["scene-1.wav", "scene-2.wav"]
        track = BackgroundMusic("score.mp3", "drive-track-01", .07, source="episode_override", filename="score.mp3")
        variant = Mock(provenance={"scene_id": 2, "delivery_receipt_sha256": "receipt"}, used=True)
        pending = Mock(return_value=(True, "fingerprint"))

        def render_long(_, audio, directory, *args, **kwargs):
            self.assertEqual(audio, scene_audio)
            self.assertEqual(kwargs["outro_voice"], "outro.wav")
            self.assertIs(kwargs.get("take_lab_delivery"), variant if takelab else None)
            Path(directory, STORYBOARD_FILE).write_text("{}")
            return "long.mp4", "captions.srt", [], ""

        def render_short(_, __, ___, audio, cta, directory, *args, **kwargs):
            self.assertEqual(audio, scene_audio)
            self.assertEqual(cta, "cta.wav")
            Path(directory, SHORT_STORYBOARD_FILE).write_text("{}")
            return "short.mp4"

        with (
            patch.dict("os.environ", {"FOLIOCASE_M2_MODE": "preview", MUSIC_OVERRIDE_ENV: "file:drive-track-01"}),
            patch.multiple(
                render_workflow, get_drive_service=Mock(return_value="drive"), m2_input=Mock(return_value=inputs),
                pending_review=pending,
                list_files_in_folder=Mock(return_value={"thumbnail_base.jpg": "art"}),
                prepare_render_assets=Mock(return_value=(None, None, (track,))),
                prepare_episode_voice=Mock(return_value=([*scene_audio, "cta.wav", "outro.wav"], "edge", None)),
                voice_run_details=Mock(return_value={}), select_narrator_avatar=Mock(return_value=None),
                render_long_video=DEFAULT, build_vertical_short=DEFAULT, download_file=DEFAULT, upsert_bytes=DEFAULT, upsert_json=DEFAULT,
                build_noir_thumbnail=DEFAULT, measure_mix=DEFAULT, ffmpeg=DEFAULT,
                long_upload_metadata=Mock(return_value=("Long title", "Long description")),
                short_upload_description=Mock(return_value="Short description"), preview_packaging=Mock(return_value={}),
                get_youtube_service=DEFAULT, finalize_episode=DEFAULT,
            ) as renderer,
            patch.multiple(review, check_media=DEFAULT, build_mobile_thumbnail=DEFAULT, build_storyboard=DEFAULT,
                           save_preview=DEFAULT) as package,
            patch.multiple(render_workflow.takelab_preview, SceneDelivery=Mock(return_value=variant),
                           save_selection=DEFAULT) as bridge,
        ):
            renderer["render_long_video"].side_effect = render_long
            renderer["build_vertical_short"].side_effect = render_short
            package["check_media"].return_value = {"integrated_lufs": -13.5, "true_peak_dbtp": -1.5}
            if takelab:
                m2.main(takelab_delivery_path="receipt.json")
            else:
                m2.main()
        renderer["render_long_video"].assert_called_once()
        renderer["build_vertical_short"].assert_called_once()
        self.assertEqual(renderer["render_long_video"].call_args.args[4], (track,))
        self.assertIs(renderer["build_vertical_short"].call_args.args[6], track)
        renderer["upsert_json"].assert_called_once_with("drive", "episode.json", episode, "folder")
        self.assertEqual(episode["background_music_choice"], "file:drive-track-01")
        self.assertNotIn("trial", renderer["render_long_video"].call_args.kwargs)
        self.assertEqual(package["check_media"].call_count, 2)
        saved = package["save_preview"].call_args.args
        self.assertEqual(saved[3], "fingerprint")
        self.assertEqual(saved[5]["background_music"]["filename"], "score.mp3")
        self.assertTrue({"episode.mp4", "short.mp4", "captions.srt", "thumbnail.jpg"} <= saved[4].keys())
        if takelab:
            bridge["save_selection"].assert_called_once_with("drive", "folder", episode, variant.provenance)
            self.assertEqual(saved[5][review.TAKELAB_METADATA], variant.provenance)
            self.assertEqual(pending.call_args.kwargs["takelab_variant"], variant.provenance)
        else:
            bridge["save_selection"].assert_not_called()
        renderer["get_youtube_service"].assert_not_called()
        renderer["finalize_episode"].assert_not_called()

    def test_soundtrack_request_stays_bound_to_the_preview_after_saving(self):
        episode = episode_fixture()
        arguments = ("drive", "folder", "state", episode, {})
        with patch.object(review, "find_folder", return_value=None), patch.object(review, "list_file_metadata", return_value={}):
            with patch.dict("os.environ", {MUSIC_OVERRIDE_ENV: "horror_piano"}):
                rendered = review.preview_source(*arguments)
            with patch.dict("os.environ", {MUSIC_OVERRIDE_ENV: ""}):
                self.assertNotEqual(review.preview_source(*arguments), rendered)
                episode["background_music_choice"] = "horror_piano"
                self.assertEqual(review.preview_source(*arguments), rendered)
            with patch.dict("os.environ", {MUSIC_OVERRIDE_ENV: "auto"}):
                self.assertNotEqual(review.preview_source(*arguments), rendered)

    def test_release_uploads_selected_title_and_full_thumbnail(self):
        episode = episode_fixture()
        media = ("episode.mp4", "short.mp4", "thumbnail.jpg", "captions.srt", review.MOBILE_THUMBNAIL)
        preview = review.set_preview_digest({
            "assets": {name: {"id": name, "md5Checksum": name + "-md5"} for name in media},
            "metadata": {"long": {"title": "Default"}, "short": {"title": "Short"}, "voice_provider": "edge",
                         "packaging": {"selected_title_id": "default", "title_options": []}},
        })
        selected = review.preview_with_title(preview, {"id": "question", "title": "Selected | FolioCase"})

        def download(_drive, _preview, name, directory):
            path = Path(directory, name)
            path.write_bytes(b"fixture")
            return str(path)

        with (
            patch.object(review, "download_preview_asset", side_effect=download) as assets,
            patch.object(episode_release, "get_youtube_service", return_value="youtube"),
            patch.object(episode_release, "read_json", return_value={"uploaded": []}),
            patch.object(episode_release, "upsert_json") as save, patch.object(episode_release, "upsert_bytes"),
            patch.object(episode_release, "upload_video", side_effect=["long-id", "short-id"]) as upload,
            patch.object(episode_release, "add_long_video_details") as details,
            patch.object(episode_release, "finalize_episode"),
        ):
            m2.release_preview("drive", ("state", "buffer", "archive", {}, ("folder", episode)), selected,
                               review_folder="review")

        self.assertEqual(upload.call_args_list[0].kwargs["title"], "Selected | FolioCase")
        self.assertEqual(upload.call_args_list[1].kwargs["title"], "Short")
        self.assertEqual(Path(details.call_args.args[2]).name, "thumbnail.jpg")
        self.assertEqual(save.call_args_list[0].args, ("drive", review.APPROVED_MANIFEST_FILE, selected, "review"))
        self.assertNotIn(review.MOBILE_THUMBNAIL, [call.args[2] for call in assets.call_args_list])
        receipt = episode["youtube_upload"]
        self.assertEqual(receipt["approved_preview_sha256"], selected["preview_sha256"])
        self.assertEqual(receipt["packaging"]["thumbnail_md5"], "thumbnail.jpg-md5")

    def test_launch_reach_weights_ctr_and_retains_coverage_as_reports_age_out(self):
        upload = {"youtube_video_id": "long", "published_at": "2026-12-01T20:00:00Z",
                  "stats": {"privacy_status": "public"}, "packaging": {"title": "Selected"}}
        daily = {
            "2026-12-01": {"videos": {"long": {"video_thumbnail_impressions": 900, "video_thumbnail_impressions_ctr": .9}}},
            "2026-12-02": {"videos": {"long": {"video_thumbnail_impressions": 100, "video_thumbnail_impressions_ctr": .02}}},
            "2026-12-08": {"videos": {"long": {"video_thumbnail_impressions": 300, "video_thumbnail_impressions_ctr": .06}}},
        }
        history = {"uploaded": [upload], "youtube_analytics": {"reach_daily": daily}}
        record_packaging_reach(history, today=date(2026, 12, 10))
        self.assertNotIn("packaging_reach", upload)
        record_packaging_reach(history, today=date(2026, 12, 11))
        self.assertEqual(upload["packaging_reach"]["impressions"], 400)
        self.assertEqual(upload["packaging_reach"]["impression_weighted_ctr"], .05)
        del daily["2026-12-02"]
        record_packaging_reach(history, today=date(2027, 1, 1))
        self.assertEqual(upload["packaging_reach"]["report_days"], 2)
