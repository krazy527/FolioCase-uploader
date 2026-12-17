import copy
import unittest
from unittest.mock import Mock, patch

from googleapiclient.errors import HttpError
from httplib2 import Response

from foliocase.editorial import editorial_review as review
from foliocase.artwork import artwork_assets
from foliocase.editorial import buffer_editorial
from foliocase.channel import episode_queue
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.audio import background_music
from foliocase.audio.media_mix import BackgroundMusic, cinematic_music_sections
from foliocase.audio.soundtrack import MUSIC_OVERRIDE_ENV
from foliocase.services import drive_utils
from foliocase.video import render_assets
from foliocase.publishing.youtube_captions import attach_hinglish, retry_episode_captions


def finding(severity="major", scene_id=1, **evidence):
    return {
        "scene_id": scene_id, "kind": "evidence", "severity": severity,
        "issue": "unsupported material claim", "suggested_fix": "remove the claim",
        "evidence": {"status": "unverified", **evidence},
    }


def draft():
    return {
        "episode_id": "ep_book_test_p1", "book_title": "Test case", "author": "An Author",
        "category": "Business", "status": "awaiting_visuals",
        "script": {"opening_mode": "documented", "scenes": [
            {"scene_id": 1, "chapter": "Opening", "narration": "यह विवादित दावा है।"},
        ]},
    }


class EditorialTests(unittest.TestCase):
    def test_major_claim_is_an_untruncated_blocker_but_minor_claim_is_not(self):
        issue = finding()
        issue["issue"] = "The unsupported description. " * 15 + "Here is the final detail."
        issue["suggested_fix"] = "Consider removing unsupported specifics. " * 13 + "Keep this final instruction."
        records = review.normalize_issues({"issues": [issue, finding("minor")]}, [])
        self.assertEqual(records[0]["issue"], issue["issue"])
        self.assertEqual(records[0]["suggested_fix"], issue["suggested_fix"])
        self.assertEqual([record["severity"] for record in records], ["blocker", "minor"])

    def test_exact_evidence_is_required_to_avoid_a_hold(self):
        source = {"id": "source", "reference": "p. 1", "excerpt": "The investigation began in 2015."}
        correct = finding(status="supported", source_id="source", passage=source["excerpt"])
        invented = finding(status="supported", source_id="source", passage="The investigation closed in 2015.")
        records = review.normalize_issues({"issues": [correct, invented]}, [source])
        self.assertEqual([record["severity"] for record in records], ["major", "blocker"])

    def test_report_mode_holds_an_episode_wide_claim_and_skips_unchanged_draft(self):
        package = draft()
        report = {"version": review.REVIEW_VERSION, "status": "reviewed", "revisions": [],
                  "issues": review.normalize_issues({"issues": [finding(scene_id=None)]}, []),
                  "mode": "report", "final_sha256": review.review_fingerprint(review.review_input(package, {}))}
        decision = {"approved": True, "script_sha256": report["final_sha256"]}
        with patch.object(buffer_editorial, "read_json", return_value=report), patch.object(buffer_editorial, "upsert_json"), \
                patch.object(buffer_editorial, "ScriptProgress"), patch.object(buffer_editorial, "optional_drive_json", return_value=decision):
            self.assertFalse(m1.apply_editorial_review(None, "folder", package, {}, "report"))
        self.assertTrue(package["editorial_review"]["claim_hold"])
        with patch.object(episode_queue, "optional_drive_json", return_value=package):
            self.assertTrue(m1.editorial_hold_is_waiting(None, "folder", {}))
            self.assertFalse(m1.editorial_hold_is_waiting(None, "folder", {"editorial_sources": [
                {"id": "source", "reference": "p. 1", "excerpt": "The investigation began in 2015."},
            ]}))

    def test_bounded_repair_clears_a_removed_claim_after_recheck(self):
        package = draft()
        fingerprint = review.review_fingerprint(review.review_input(package, {}))
        report = {"status": "reviewed", "final_sha256": fingerprint,
                  "issues": review.normalize_issues({"issues": [finding()]}, [])}
        revised = "रिकॉर्ड में जो बात साफ़ दिखती है, उसे समझते हैं।"

        def run(stage, prompt, validate, **kwargs):
            response = {"scenes": [{"scene_id": 1, "narration": revised, "asset_review": [], "reason": "removed"}]}
            if stage == "editorial_blocker_verification":
                response = {"summary": "reviewed", "issues": [], "chapter_transitions": [], "blocker_checks": [
                    {"id": 1, "resolved": True, "reason": "claim removed", "resolution": "removed"},
                ]}
            validate(response)
            return response

        progress = Mock()
        progress.run.side_effect = run
        updated, result = review.repair_blockers(package, {}, report, progress, lambda _: None, claims_only=True)
        self.assertEqual(updated["scenes"][0]["narration"], revised)
        self.assertFalse(review.has_claim_blockers(result))
        self.assertEqual(progress.run.call_count, 2)
        self.assertNotEqual(result["final_sha256"], fingerprint)

    def test_episode_wide_blocker_repairs_description_without_scene_targets(self):
        with self.assertRaisesRegex(ValueError, "corrected metadata fields"):
            review.validate_revision([], [], metadata_required=True)
        package = draft()
        issue = finding(scene_id=None)
        report = {"status": "reviewed", "final_sha256": review.review_fingerprint(review.review_input(package, {})),
                  "issues": review.normalize_issues({"issues": [issue]}, [])}
        description = "एक काल्पनिक उदाहरण से फैसले की कीमत समझिए।\nयह FolioCase की व्याख्या है।"

        def run(stage, prompt, validate, **kwargs):
            if stage == "editorial_blocker_revision":
                result = {"scenes": [], "metadata": {"youtube_description": description}}
            else:
                result = {"summary": "The unsupported attribution was removed.",
                          "issues": [], "chapter_transitions": [], "blocker_checks": [
                              {"id": 1, "resolved": True, "reason": "Attribution removed",
                               "resolution": "removed"},
                          ]}
            validate(result)
            return result

        progress = Mock()
        progress.run.side_effect = run
        updated_script, updated = review.repair_blockers(
            package, {}, report, progress, lambda _: None,
        )
        self.assertEqual(updated_script["youtube_description"], description)
        self.assertFalse(review.has_claim_blockers(updated))
        self.assertEqual(updated["blocker_repair"]["status"], "reviewed")

    def test_unsupported_retelling_is_reframed_once_before_visuals(self):
        package = draft()
        package["script"]["opening_mode"] = "idea"
        package["script"]["scenes"] = [{
            "scene_id": 1, "chapter": "THE CHOICE", "narration": "एक काल्पनिक मुश्किल फैसला सामने है।",
            "visual_prompt": "A tense hospital corridor", "character_ids": [],
        }]
        report = {
            "version": review.REVIEW_VERSION, "status": "reviewed", "mode": "report", "revisions": [],
            "issues": [{
                "id": 1, "scene_id": 1, "kind": "rights", "severity": "blocker",
                "issue": "Detailed retelling has no verified rights scope.",
                "suggested_fix": "Replace the retelling with original analysis.",
                "evidence": {"status": "unverified"},
            }],
            "final_sha256": review.review_fingerprint(review.review_input(package, {})),
        }
        reframed = {
            **package["script"],
            "scenes": [{
                **package["script"]["scenes"][0],
                "narration": "एक काल्पनिक कहानी में अचानक ऐसा राज़ खुलता है जिसने सब कुछ बदल दिया।",
            }],
        }
        final_report = {
            "version": review.REVIEW_VERSION, "status": "reviewed", "mode": "report",
            "issues": [], "revisions": [],
            "final_sha256": review.review_fingerprint(
                review.review_input({**package, "script": reframed}, {}),
            ),
        }
        brand = {"tagline": "Stories that stay"}

        with patch.object(buffer_editorial, "read_json", return_value=report), \
                patch.object(buffer_editorial, "reuse_review", return_value=True), \
                patch.object(buffer_editorial, "ScriptProgress"), patch.object(buffer_editorial, "upsert_json"), \
                patch.object(buffer_editorial, "cost") as cost, \
                patch.object(buffer_editorial, "generate_hinglish_script", return_value=reframed) as generate, \
                patch.object(buffer_editorial, "build_review", return_value=(reframed, final_report)) as rebuild, \
                patch.object(buffer_editorial, "scene_list", side_effect=lambda scenes, *args, **kwargs: scenes["scenes"]), \
                patch.object(buffer_editorial, "length_plan", return_value={"scene_count": 1}), \
                patch.object(buffer_editorial, "opening_issue", return_value=""), \
                patch.object(buffer_editorial, "run_second_review"):
            allowed = m1.apply_editorial_review(
                None, "folder", package, {"title": "Test case", "author": "An Author"}, "report",
                brand=brand, recent_example_names=("Meera",),
            )

        self.assertTrue(allowed)
        self.assertIn("काल्पनिक", package["script"]["scenes"][0]["narration"])
        generate.assert_called_once()
        self.assertTrue(generate.call_args.kwargs["recovery_reframe"])
        self.assertEqual(generate.call_args.kwargs["recent_example_names"], ("Meera",))
        rebuild.assert_called_once()
        self.assertTrue(package["editorial_review"]["auto_reframe_attempted"])


class ArtworkTests(unittest.TestCase):
    def test_documentary_uses_symbolic_images_and_does_not_reuse_old_assets(self):
        subject = "Elizabeth Holmes wearing a black turtleneck"
        script = {"opening_mode": "documented", "characters": [{"id": "char_1", "appearance": subject}],
                  "visual_bible": {"era_and_setting": subject}, "thumbnail_prompt": f"{subject} beside a vial",
                  "thumbnail_character_id": "char_1", "scenes": [{"scene_id": 1, "chapter": "Opening",
                  "visual_prompt": f"An empty courtroom beyond {subject}", "character_ids": ["char_1"],
                  "visual_basis": "book_case"}], "short_visuals": [{"visual_prompt": f"{subject} at a microphone",
                  "character_ids": ["char_1"]}] * 3}
        with patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
                patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
                patch.object(artwork_assets, "list_files_in_folder", return_value={"scene_001.jpg": "old"}), \
                patch.object(artwork_assets, "get_or_create_folder") as folders, \
                patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture") as generate, \
                patch.object(artwork_assets, "upsert_bytes", return_value="new"):
            m1.upload_visuals(None, "folder", script, {}, "ep_book_test_p1", category="Business", resume=True)
        folders.assert_not_called()
        self.assertEqual(generate.call_count, 5)
        for call in generate.call_args_list:
            self.assertNotIn(subject, call.args[0])
            self.assertNotIn("Show a face", call.args[0])
            self.assertEqual(call.kwargs["references"], ())
        self.assertIn("vial", generate.call_args_list[0].args[0])
        self.assertIn("courtroom", generate.call_args_list[1].args[0])
        self.assertIn("microphone", generate.call_args_list[2].args[0])
        self.assertTrue(script["scenes"][0]["image_file"].startswith("anonymous_v1_"))

    def test_fiction_keeps_character_portraits(self):
        scene = {"scene_id": 1, "chapter": "Opening", "visual_prompt": "A detective opens a door",
                 "character_ids": ["char_1"], "visual_basis": "fictional_scene"}
        script = {"opening_mode": "fiction", "characters": [{"id": "char_1", "appearance": "A fictional detective"}],
                  "thumbnail_prompt": "A closed door", "scenes": [copy.copy(scene)]}
        with patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
                patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
                patch.object(artwork_assets, "list_files_in_folder", return_value={}), \
                patch.object(artwork_assets, "get_or_create_folder", return_value="portraits"), \
                patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture") as generate, \
                patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"reference"), \
                patch.object(artwork_assets, "upsert_bytes", return_value="new"), patch.object(artwork_assets, "upsert_json"):
            m1.upload_visuals(None, "folder", script, {}, "ep_book_test_p1", category="Fiction", include_short=False)
        self.assertIn("character reference portrait", generate.call_args_list[0].args[0])
        self.assertEqual(generate.call_args_list[-1].kwargs["references"], (("char_1", b"reference"),))


    def test_refresh_saved_episode_with_a_missing_character_appearance(self):
        scene = {"scene_id": 1, "chapter": "Opening", "visual_prompt": "Two detectives open a red door",
                 "character_ids": ["char_1", "char_2"], "visual_basis": "fictional_scene"}
        cast = [{"id": "char_1", "name": "Asha"}, {"id": "char_2", "appearance": "A tall detective"}]
        script = {"opening_mode": "fiction", "characters": cast, "thumbnail_prompt": "A closed red door",
                  "scenes": [scene]}
        package = {"episode_id": "ep_original_test_p1", "status": "buffered", "category": "Fiction", "script": script}
        with (
            patch.object(artwork_assets, "list_episode_folders", return_value=[{"id": "ep", "name": package["episode_id"]}]),
            patch.object(artwork_assets, "read_json", return_value=package),
            patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})),
            patch.object(artwork_assets, "check_cloudflare_subscriptions"),
            patch.object(artwork_assets, "list_files_in_folder", return_value={}),
            patch.object(artwork_assets, "get_or_create_folder", return_value="portraits"),
            patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"picture") as generate,
            patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"reference"),
            patch.object(artwork_assets, "upsert_bytes", return_value="new"),
            patch.object(artwork_assets, "upsert_json") as save,
        ):
            artwork_assets.refresh_buffered_visuals(None, "buffer", package["episode_id"], {})

        portraits = [call for call in generate.call_args_list if "character reference portrait" in call.args[0]]
        self.assertEqual(len(portraits), 1)
        self.assertIn("A tall detective", portraits[0].args[0])
        refreshed_scene = next(call for call in generate.call_args_list if "Two detectives" in call.args[0])
        self.assertEqual(refreshed_scene.kwargs["references"], (("char_2", b"reference"),))
        self.assertEqual(cast[0], {"id": "char_1", "name": "Asha"})
        self.assertIn("reference", cast[1])
        self.assertTrue(scene["image_file"].startswith("refresh_"))
        self.assertEqual(len(script["short_image_files"]), 3)
        self.assertEqual(save.call_args.args, (None, "episode.json", package, "ep"))


class DriveQueryTests(unittest.TestCase):
    def test_drive_literals_escape_apostrophes_and_backslashes(self):
        self.assertEqual(drive_utils.escape_drive_query_literal("The Emperor's Army"), "The Emperor\\'s Army")
        self.assertEqual(drive_utils.escape_drive_query_literal("In The Bushes Creepin'"), "In The Bushes Creepin\\'")
        self.assertEqual(drive_utils.escape_drive_query_literal(r"Rock\Roll"), r"Rock\\Roll")

    def test_find_folder_uses_escaped_name_and_parent(self):
        service = Mock()
        service.files.return_value.list.return_value.execute.return_value = {"files": [{"id": "folder-id"}]}
        folder = drive_utils.find_folder(service, "The Emperor's Army", r"Parent\One")
        query = service.files.return_value.list.call_args.kwargs["q"]
        self.assertEqual(folder, "folder-id")
        self.assertIn("name = 'The Emperor\\'s Army'", query)
        self.assertIn("'Parent\\\\One' in parents", query)

    def test_read_and_upsert_queries_escape_filename(self):
        service = Mock()
        service.files.return_value.list.return_value.execute.return_value = {"files": [{"id": "file-id"}]}
        service.files.return_value.get_media.return_value.execute.return_value = b'{"ok": true}'
        drive_utils.read_json(service, "In The Bushes Creepin'", "folder")
        read_query = service.files.return_value.list.call_args.kwargs["q"]
        self.assertIn("name = 'In The Bushes Creepin\\''", read_query)

        drive_utils.upsert_bytes(service, r"track\mix.mp3", b"bytes", "audio/mpeg", "folder")
        upsert_query = service.files.return_value.list.call_args.kwargs["q"]
        self.assertIn(r"name = 'track\\mix.mp3'", upsert_query)

    def test_bgm_normalized_matching_accepts_original_punctuation(self):
        files = [("The Emperor's Army.mp3", "army"), (r"In The Bushes Creepin'\Mix.mp3", "mix")]
        army = background_music.match_filename(files, "The Emperor's Army", ".mp3")
        mix = background_music.match_filename(files, r"In The Bushes Creepin'\Mix", ".mp3")
        self.assertEqual([name for name, _ in army], ["The Emperor's Army.mp3"])
        self.assertEqual([name for name, _ in mix], [r"In The Bushes Creepin'\Mix.mp3"])

    def test_explicit_soundtrack_uses_the_channel_library_and_stays_pinned(self):
        track = BackgroundMusic("/tmp/fixture.mp3", "music-fixture-01", .08, source="episode_override", filename="Dark Piano.mp3")
        files = [{"id": track.file_id, "name": track.filename}]
        args = ("drive", "state", {}, {"episode_id": "ep_book_test_p1"}, "/tmp")
        with patch.dict("os.environ", {MUSIC_OVERRIDE_ENV: "Dark Piano.mp3"}), \
                patch.object(render_assets, "find_folder", return_value="library"), \
                patch.object(render_assets, "iter_file_metadata", return_value=files), \
                patch.object(render_assets, "load_background_music", return_value=track) as load:
            self.assertEqual(render_assets.prepare_background_music(*args, needs_long=True), (track,))
            load.assert_called_once_with("drive", track.file_id, "/tmp", 10 ** (-22 / 20), "",
                                         source="episode_override", filename=track.filename)
            with patch.dict("os.environ", {MUSIC_OVERRIDE_ENV: "file:another-scope-01"}):
                with self.assertRaisesRegex(ValueError, "missing or ambiguous"):
                    render_assets.prepare_background_music(*args, needs_long=True)
        mood = {"status": "planned", "start_seconds": 4.0, "end_seconds": 12.0, "mood": "tension"}
        self.assertEqual(cinematic_music_sections([(30, track)], args[3], (), [mood], []), [(30, track)])
        self.assertEqual(mood["asset"]["file_id"], track.file_id)

    def test_dependencies_are_split_by_heavy_local_voice_stack(self):
        root = __import__("pathlib").Path(__file__).resolve().parents[1]
        lightweight = (root / "requirements.txt").read_text(encoding="utf-8")
        indic = (root / "requirements-indic.txt").read_text(encoding="utf-8")
        self.assertNotIn("torch", lightweight.casefold())
        self.assertNotIn("parler", lightweight.casefold())
        self.assertIn("torch", indic.casefold())
        self.assertIn("git+https://github.com/huggingface/parler-tts.git@", indic)


class CaptionTests(unittest.TestCase):
    def test_existing_track_is_reused_for_the_saved_video(self):
        youtube = Mock()
        api = youtube.captions.return_value
        api.list.return_value.execute.return_value = {"items": [
            {"id": "track", "snippet": {"name": "Hinglish", "language": "hi"}},
        ]}
        receipt = {"youtube_video_id": "saved"}
        attach_hinglish(youtube, receipt, "unused.srt")
        api.list.assert_called_once_with(part="snippet", videoId="saved")
        api.insert.assert_not_called()
        self.assertEqual(receipt["captions"]["track_id"], "track")

    def test_missing_scope_keeps_receipt_pending(self):
        youtube = Mock()
        api = youtube.captions.return_value
        api.list.return_value.execute.side_effect = HttpError(Response({"status": 403}), b"{}")
        receipt = {"youtube_video_id": "saved", "captions": {"status": "pending"}}
        with self.assertRaisesRegex(RuntimeError, "youtube.force-ssl"):
            attach_hinglish(youtube, receipt, "unused.srt")
        api.insert.assert_not_called()
        self.assertEqual(receipt["captions"]["status"], "pending")

    def test_retry_uses_the_archived_episode_and_its_saved_srt(self):
        episode = {"episode_id": "ep_book_test_p1", "youtube_upload": {"youtube_video_id": "saved"}}
        with patch("foliocase.publishing.youtube_captions.get_drive_service", return_value="drive"), \
                patch("foliocase.publishing.youtube_captions.find_folder", side_effect=["root", "buffer", "archive", None, "episode"]), \
                patch("foliocase.publishing.youtube_captions.read_json", return_value=episode), \
                patch("foliocase.publishing.youtube_captions.list_files_in_folder", return_value={"captions.srt": "srt-file"}), \
                patch("foliocase.publishing.youtube_captions.download_file") as download, \
                patch("foliocase.publishing.youtube_captions.get_youtube_service", return_value="youtube"), \
                patch("foliocase.publishing.youtube_captions.attach_hinglish") as attach, patch("foliocase.publishing.youtube_captions.upsert_json") as save:
            retry_episode_captions(episode["episode_id"])
        download.assert_called_once()
        self.assertEqual(download.call_args.args[:2], ("drive", "srt-file"))
        attach.assert_called_once_with("youtube", episode["youtube_upload"], download.call_args.args[2])
        save.assert_called_once_with("drive", "episode.json", episode, "episode")


if __name__ == "__main__":
    unittest.main()
