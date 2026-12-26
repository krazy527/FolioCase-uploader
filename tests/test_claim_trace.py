import unittest
from copy import deepcopy
from unittest.mock import Mock, patch

from foliocase.editorial import editorial_review as review
from foliocase.artwork import artwork_assets
from foliocase.editorial import buffer_editorial
from foliocase.pipeline import render_queue
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m2_render_upload as m2
from foliocase.editorial.claim_trace import claim_trace_report, current_claim_trace, normalize_trace, trace_input_sha256, trace_issues


def make_episode(lines, *, mode="documented", book_title="Test Book", author="Test Author"):
    return {
        "episode_id": "ep_book_test_p1", "book_id": "book_test", "book_title": book_title, "author": author,
        "category": "Business", "status": "buffered",
        "script": {"opening_mode": mode, "scenes": [
            {"scene_id": number, "chapter": "Opening", "narration": line,
             "visual_basis": "book_case" if mode == "documented" else "illustrative"}
            for number, line in enumerate(lines, 1)
        ]},
    }


def claim(spoken, *, kind="event", status="supported", evidence=(), sentence=1):
    return {"kind": kind, "sentence": sentence, "spoken": spoken, "status": status,
            "reason": "The supplied excerpt is the basis for this claim." if evidence else "No excerpt supports this.",
            "evidence": list(evidence)}


def row(scene_id, *claims, example=None):
    return {"scene_id": scene_id, "claims": list(claims), "example": example or {"status": "not_present"}}


def answer(*rows, issues=()):
    return {"summary": "Checked every scene.", "issues": list(issues), "chapter_transitions": [],
            "claim_trace": list(rows)}


def reviewed(result):
    progress = Mock()

    def run(stage, prompt, validate, **kwargs):
        validate(result)
        return result

    progress.run.side_effect = run
    return progress


class TraceCoverageTests(unittest.TestCase):
    def test_story_led_bad_blood_outline_tracks_supported_claims_and_an_unattributed_motive(self):
        book = {"title": "Bad Blood", "author": "John Carreyrou"}
        lines = [
            "2011 में Walgreens ने Theranos की जाँच सेवा शुरू करने की तारीख टाली।",
            "Walgreens के प्रबंधकों को लगा कि सौदा उनके हाथ से निकल जाएगा।",
            "सितंबर 2013 में पालो आल्टो की एक Walgreens दुकान में pilot शुरू हुआ।",
        ]
        episode = make_episode(lines, book_title=book["title"], author=book["author"])
        sources = {source["id"]: source for source in review.source_excerpts(book)}

        def evidence(key):
            return [{"source_id": key, "passage": sources[key]["excerpt"]}]

        response = answer(
            row(1, claim(lines[0], evidence=evidence("walgreens-delay"))),
            row(2, claim(lines[1], kind="motive", evidence=evidence("walgreens-delay"))),
            row(3, claim(lines[2], evidence=evidence("walgreens-pilot"))),
        )
        progress = reviewed(response)
        _, report = review.build_review(episode, book, progress, "report", lambda _: None)
        trace = report["claim_trace"]
        self.assertEqual(trace["counts"], {"scenes_checked": 3, "supported": 2, "evidence_gaps": 0,
                                           "attribution_gaps": 1, "unlabeled_examples": 0})
        self.assertIn("p. 3", trace["scenes"][0]["claims"][0]["evidence"][0]["reference"])
        self.assertEqual(report["issues"][0]["scene_id"], 2)
        self.assertEqual(report["issues"][0]["claim_trace"]["spoken"], lines[1])
        self.assertTrue(review.has_claim_blockers(report))
        progress.run.assert_called_once()

    def test_concept_led_outline_tracks_spoken_example_and_links_a_finance_gap(self):
        lines = [
            "मान लीजिए कि एक दुकानदार हर खरीद पर हिसाब लिखता है।",
            "अगले दिन दुकानदार ने पुरानी रसीदें फिर देखीं।",
            "इस तरीके से हर साल 20 प्रतिशत मुनाफ़ा पक्का है।",
        ]
        episode = make_episode(lines, mode="idea")
        response = answer(
            row(1, example={"status": "labeled", "sentence": 1, "label_sentence": 1, "label": "मान लीजिए",
                            "spoken": "एक दुकानदार हर खरीद पर हिसाब लिखता है"}),
            row(2, example={"status": "continued", "sentence": 1, "from_scene_id": 1}),
            row(3, claim(lines[2], kind="finance", status="gap")),
        )
        progress = reviewed(response)
        _, report = review.build_review(episode, {}, progress, "report", lambda _: None)
        self.assertEqual(report["claim_trace"]["scenes"][1]["example"]["label_scene_id"], 1)
        self.assertFalse(report["claim_trace"]["scenes"][0]["claims"])
        self.assertEqual(report["claim_trace"]["counts"]["evidence_gaps"], 1)
        self.assertEqual([item["scene_id"] for item in report["issues"]], [3])
        progress.run.assert_called_once()

    def test_rejects_incomplete_coverage_and_a_claim_that_no_longer_matches_spoken_words(self):
        lines = ["रिपोर्ट में 200 नमूने दर्ज थे।", "इसके बाद टीम ने रिकॉर्ड की जाँच की।"]
        episode = make_episode(lines)
        scenes = episode["script"]["scenes"]
        with self.assertRaisesRegex(ValueError, "cover every"):
            normalize_trace(answer(row(1)), scenes, [])
        with self.assertRaisesRegex(ValueError, "quote the specified"):
            normalize_trace(answer(row(1, claim("20 नमूने दर्ज थे", status="gap")), row(2)), scenes, [])

    def test_exact_locator_and_number_checks_preserve_the_source_scope(self):
        text = "रिकॉर्ड में 200 नमूने दर्ज थे।"
        episode = make_episode([text])
        source = {"id": "ledger", "reference": "Sample register", "locator": "p. 14, table 2",
                  "excerpt": "The register lists 12 samples.", "scope": "This is the trial register only."}
        response = answer(row(1, claim(text, evidence=[{"source_id": "ledger", "passage": source["excerpt"]}])))
        rows = normalize_trace(response, episode["script"]["scenes"], [source])
        entry = rows[0]["claims"][0]
        self.assertEqual(entry["status"], "gap")
        self.assertEqual(entry["evidence"][0]["locator"], "p. 14, table 2")
        self.assertEqual(entry["evidence"][0]["scope"], source["scope"])
        self.assertIn("figure", entry["reason"])

    def test_money_or_percentage_omitted_from_case_review_is_flagged(self):
        episode = make_episode(["कंपनी ने 20 प्रतिशत की वृद्धि दर्ज की।"])
        trace = claim_trace_report(episode, [], normalize_trace(answer(row(1)), episode["script"]["scenes"], []))
        issue = next(trace_issues(trace))
        self.assertEqual(issue["claim_trace"]["kind"], "quantitative")
        self.assertEqual(issue["scene_id"], 1)

    def test_example_disclosure_after_the_invented_event_is_a_gap(self):
        episode = make_episode(["दुकानदार ने पैसे वापस किए। यह एक काल्पनिक मिसाल है।"], mode="idea")
        response = answer(row(1, example={"status": "labeled", "sentence": 1,
                                         "label_sentence": 2, "label": "एक काल्पनिक मिसाल",
                                         "spoken": "दुकानदार ने पैसे वापस किए"}))
        rows = normalize_trace(response, episode["script"]["scenes"], [])
        trace = claim_trace_report(episode, [], rows)
        self.assertEqual(list(trace_issues(trace))[0]["claim_trace"]["kind"], "original_example")

    def test_unlabeled_example_continuation_cannot_borrow_label_from_unrelated_scene(self):
        episode = make_episode(["मान लीजिए कि पहला पात्र घर लौटा।", "अब एक अलग बात समझते हैं।",
                                "रात को उसने उसी दुकान में लौटकर पैसे दिए।"], mode="idea")
        response = answer(
            row(1, example={"status": "labeled", "sentence": 1, "label_sentence": 1, "label": "मान लीजिए",
                            "spoken": "पहला पात्र घर लौटा"}),
            row(2), row(3, example={"status": "continued", "sentence": 1, "from_scene_id": 1}),
        )
        trace = claim_trace_report(episode, [], normalize_trace(response, episode["script"]["scenes"], []))
        self.assertEqual(trace["scenes"][2]["example"]["status"], "unlabeled")


class TraceResumeTests(unittest.TestCase):
    def test_revised_scene_is_rechecked_without_spending_an_extra_pass_on_other_scenes(self):
        episode = make_episode(["यह पहला विचार है।", "यह दूसरा विचार है।"], mode="idea")
        updated_narration = "यह विचार रोज़ की बातचीत से शुरू होता है।"
        finding = {"scene_id": 1, "kind": "clarity", "severity": "minor", "issue": "Explain the transition",
                   "suggested_fix": "Add a conversational lead", "evidence": {"status": "not_applicable"}}
        original = answer(row(1), row(2), issues=[finding])
        edits = {"scenes": [{"scene_id": 1, "narration": updated_narration, "reason": "lead", "asset_review": []}]}
        responses = [original, edits, {"claim_trace": [row(1)]}]
        stages = []
        progress = Mock()

        def run(stage, prompt, validate, **kwargs):
            stages.append((stage, prompt))
            result = responses.pop(0)
            validate(result)
            return result

        progress.run.side_effect = run
        script, report = review.build_review(episode, {}, progress, "revise", lambda _: None)
        self.assertEqual(script["scenes"][0]["narration"], updated_narration)
        self.assertNotIn("यह दूसरा विचार है।", stages[-1][1])
        self.assertEqual(report["revisions"][0]["status"], "applied")
        self.assertEqual(report["claim_trace"]["counts"]["scenes_checked"], 2)

    def test_revision_is_discarded_if_a_new_claim_does_not_pass_its_recheck(self):
        episode = make_episode(["एक आम सवाल से बात शुरू होती है।"], mode="idea")
        changed = "यह निवेश हर साल 20 प्रतिशत मुनाफ़ा देता है।"
        responses = [
            answer(row(1), issues=[{"scene_id": 1, "kind": "clarity", "severity": "minor", "issue": "Improve clarity",
                                   "suggested_fix": "Shorten the lead", "evidence": {"status": "not_applicable"}}]),
            {"scenes": [{"scene_id": 1, "narration": changed, "reason": "lead", "asset_review": []}]},
            {"claim_trace": [row(1, claim(changed, kind="finance", status="gap"))]},
        ]
        progress = Mock()

        def run(stage, prompt, validate, **kwargs):
            result = responses.pop(0)
            validate(result)
            return result

        progress.run.side_effect = run
        script, report = review.build_review(episode, {}, progress, "revise", lambda _: None)
        self.assertEqual(script, episode["script"])
        self.assertEqual(report["revision_status"], "claim_recheck_rejected")
        self.assertEqual(report["claim_trace"]["counts"]["evidence_gaps"], 0)

    def test_explicit_retry_accepts_a_bare_scene_array_and_regenerates_the_trace(self):
        text = "कंपनी ने सभी ग्राहकों को 20 प्रतिशत मुनाफ़े की गारंटी दी।"
        episode = make_episode([text])
        initial = answer(row(1, claim(text, kind="finance", status="gap")))
        _, report = review.build_review(episode, {}, reviewed(initial), "report", lambda _: None)
        report["blocker_repair"] = {"status": "unchanged"}
        corrected = "आइए अब इस सवाल को रिकॉर्ड के आधार पर समझें।"
        progress = Mock()

        def run(stage, prompt, validate, **kwargs):
            self.assertFalse(kwargs["reuse_saved"])
            if stage == "editorial_blocker_revision":
                result = [{"scene_id": 1, "narration": corrected, "reason": "Removed", "asset_review": []}]
            else:
                result = {**answer(row(1)), "blocker_checks": [
                    {"id": 1, "resolved": True, "reason": "Removed", "resolution": "removed"},
                ]}
            validate(result)
            return result

        progress.run.side_effect = run
        self.assertEqual(review.repair_blockers(episode, {}, report, progress, lambda _: None), (episode["script"], report))
        progress.run.assert_not_called()
        script, updated = review.repair_blockers(
            episode, {}, report, progress, lambda _: None, claims_only=True, retry_unchanged=True,
        )
        self.assertEqual(script["scenes"][0]["narration"], corrected)
        self.assertFalse(review.has_claim_blockers(updated))
        self.assertNotEqual(report["claim_trace"]["input_sha256"], updated["claim_trace"]["input_sha256"])
        self.assertEqual(updated["claim_trace"]["scenes"][0]["claims"], [])

    def test_one_verified_screen_label_clears_a_chain_without_rewriting_the_narration(self):
        first = "एक दुकानदार ने पुरानी रसीद निकाली।"
        closing = "कंपनी ने 20 प्रतिशत मुनाफ़े की गारंटी दी।"
        lines = [first, *["अगले दिन उसने फिर रसीद देखी।"] * 5, closing]
        episode = make_episode(lines, mode="idea")
        continuations = [
            row(scene_id, example={"status": "continued", "sentence": 1, "from_scene_id": scene_id - 1})
            for scene_id in range(2, 7)
        ]
        unframed = row(1, example={"status": "unlabeled", "sentence": 1, "spoken": first})
        gap = row(7, claim(closing, kind="finance", status="gap"))
        original = answer(unframed, *continuations, gap)
        _, report = review.build_review(episode, {}, reviewed(original), "report", lambda _: None)
        checks = [{"id": index, "resolved": True, "reason": "The example now has an on-screen disclosure.",
                   "resolution": "framed"} for index in range(1, 7)]
        progress = Mock()

        def run(stage, prompt, validate, **kwargs):
            if stage == "editorial_blocker_revision":
                self.assertEqual(review.blocker_repair_targets(report, claims_only=True), [1, 7])
                result = {"scenes": [
                    {"scene_id": 1, "narration": first, "story_disclosure": "original_example", "reason": "Framed", "asset_review": []},
                    {"scene_id": 7, "narration": closing, "reason": "No verified correction", "asset_review": []},
                ]}
            else:
                with self.assertRaisesRegex(ValueError, "verified framing"):
                    validate({**answer(row(1), *continuations, gap), "blocker_checks": checks})
                result = {**original, "blocker_checks": checks}
            validate(result)
            return result

        progress.run.side_effect = run
        revised, verified = review.repair_blockers(episode, {}, report, progress, lambda _: None, claims_only=True)
        self.assertEqual([scene["narration"] for scene in revised["scenes"]], lines)
        self.assertEqual(revised["scenes"][0]["story_disclosure"], "original_example")
        self.assertEqual(verified["claim_trace"]["scenes"][0]["example"]["label_origin"], "on_screen")
        self.assertEqual(verified["claim_trace"]["counts"]["unlabeled_examples"], 0)
        self.assertEqual([issue["scene_id"] for issue in verified["issues"]], [7])
        self.assertTrue(review.has_claim_blockers(verified))

    def test_revision_rejects_new_spoken_prompts_but_accepts_a_direct_edit(self):
        original = make_episode(["रोहन ने सैलरी का दसवाँ हिस्सा अलग रखा।"], mode="idea")["script"]
        for lead in ("सोचिए, ", "समझिए, ", "एक काल्पनिक मिसाल में, ", "मान लीजिए, "):
            candidate, changes = review.apply_revision(original, {"scenes": [{
                "scene_id": 1, "narration": lead + original["scenes"][0]["narration"], "asset_review": [],
            }]}, lambda _: None)
            self.assertEqual(candidate, original)
            self.assertEqual(changes[0]["status"], "rejected")
        direct = "सैलरी आते ही रोहन ने उसका दसवाँ हिस्सा अलग रखा।"
        candidate, changes = review.apply_revision(original, {"scenes": [{
            "scene_id": 1, "narration": direct, "asset_review": [],
        }]}, lambda _: None)
        self.assertEqual(candidate["scenes"][0]["narration"], direct)
        self.assertEqual(changes[0]["status"], "applied")

    def test_explicit_disclosure_is_fingerprinted_without_invalidating_legacy_reviews(self):
        episode = make_episode(["एक दुकानदार ने रसीद निकाली।"], mode="idea")
        scene = episode["script"]["scenes"][0]
        scene["story_disclosure"] = "original_example"
        episode["editorial_review"] = {"claim_trace": {"version": 1,
            "input_sha256": trace_input_sha256(episode, include_legacy_disclosure=False)}}
        self.assertTrue(current_claim_trace(episode))
        episode["editorial_review"]["claim_trace"] = claim_trace_report(episode, [], [])
        self.assertTrue(current_claim_trace(episode))
        del scene["story_disclosure"]
        self.assertFalse(current_claim_trace(episode))

    def test_held_evidence_recheck_verifies_saved_narration_without_retrying_edits(self):
        episode = make_episode(["तो क्या आप आज से अपनी कमाई का दसवाँ हिस्सा अलग रखने के लिए तैयार हैं?"])
        episode.update(status="awaiting_visuals", editorial_review={"status": "held", "claim_hold": True})
        folders = {"FolioCase": "root", "buffer": "buffer", episode["episode_id"]: "episode", "state": "state"}
        with (
            patch.object(buffer_editorial, "get_drive_service", return_value=None),
            patch.object(buffer_editorial, "find_folder", side_effect=lambda service, name, *parents: folders.get(name)),
            patch.object(buffer_editorial, "read_json", return_value=episode),
            patch.object(buffer_editorial, "optional_drive_json", return_value={}),
            patch.object(buffer_editorial, "apply_editorial_review", return_value=True) as run,
        ):
            buffer_editorial.review_saved_episode(episode["episode_id"])
        self.assertEqual(run.call_args.args[-1], "report")
        self.assertEqual(run.call_args.kwargs, {"saved": True, "recheck": True})

    def test_buffer_check_reuses_traced_art_changes_and_skips_edited_narration(self):
        old = make_episode(["रिपोर्ट में यह पुराना ब्योरा है।"])
        trace = claim_trace_report(old, [], normalize_trace(answer(row(1)), old["script"]["scenes"], []))
        old["editorial_review"] = {"claim_trace": trace}
        old["documentary_sources"] = []
        changed_image = deepcopy(old)
        changed_image["script"]["scenes"][0]["image_file"] = "refresh_100.jpg"
        self.assertTrue(current_claim_trace(changed_image))
        old["script"]["scenes"][0]["narration"] = "यह जाँच का नया ब्योरा है।"
        self.assertFalse(current_claim_trace(old))
        other = {**make_episode(["दूसरी कहानी शुरू होती है।"], mode="idea"), "book_id": "book_other",
                 "episode_id": "ep_book_other_p1"}
        folders = [{"id": "stale", "name": old["episode_id"]}, {"id": "other", "name": other["episode_id"]}]
        with (
            patch.object(render_queue, "archive_records", return_value=[]),
            patch.object(render_queue, "list_episode_folders", return_value=folders),
            patch.object(render_queue, "read_json", side_effect=[old, other]),
        ):
            self.assertEqual(m2.select_buffered_episode(None, "buffer", "archive", {}, {}), ("other", other))

    def test_saved_review_renews_stale_claim_ledger_without_rewriting_the_buffer(self):
        episode = make_episode(["यह बदला हुआ दृश्य है।"])
        episode["editorial_review"] = {"claim_trace": {"input_sha256": "old"}}
        lookup = {"FolioCase": "root", "buffer": "buffer", episode["episode_id"]: "episode", "state": "state"}
        with (
            patch.object(buffer_editorial, "get_drive_service", return_value=None),
            patch.object(buffer_editorial, "find_folder", side_effect=lambda service, name, *parent: lookup.get(name)),
            patch.object(buffer_editorial, "read_json", return_value=episode),
            patch.object(buffer_editorial, "optional_drive_json", return_value={}),
            patch.object(buffer_editorial, "apply_editorial_review", return_value=True) as run,
            patch.object(buffer_editorial, "run_second_review") as advisory,
        ):
            m1.review_saved_episode(episode["episode_id"])
        self.assertTrue(run.call_args.kwargs["saved"])
        advisory.assert_not_called()

    def test_saved_review_can_retry_a_held_draft_without_starting_visuals(self):
        episode = make_episode(["यह रुका हुआ दृश्य है।"])
        episode.update(status="awaiting_visuals", editorial_review={"status": "held", "mode": "revise"})
        lookup = {"FolioCase": "root", "buffer": "buffer", episode["episode_id"]: "episode", "state": "state"}
        with (
            patch.object(buffer_editorial, "get_drive_service", return_value=None),
            patch.object(buffer_editorial, "find_folder", side_effect=lambda service, name, *parent: lookup.get(name)),
            patch.object(buffer_editorial, "read_json", return_value=episode),
            patch.object(buffer_editorial, "optional_drive_json", return_value={}),
            patch.object(buffer_editorial, "apply_editorial_review", return_value=True) as run,
            patch.object(buffer_editorial, "run_second_review") as advisory,
            patch.object(artwork_assets, "upload_visuals") as visuals,
        ):
            m1.review_saved_episode(episode["episode_id"])
            advisory.assert_called_once()
            run.assert_not_called()
            advisory.reset_mock()
            m1.review_saved_episode(episode["episode_id"], retry_held=True)
        run.assert_called_once()
        self.assertEqual(run.call_args.args[-1], "revise")
        self.assertFalse(run.call_args.kwargs.get("saved", False))
        self.assertTrue(run.call_args.kwargs["retry_unchanged"])
        advisory.assert_not_called()
        visuals.assert_not_called()


if __name__ == "__main__":
    unittest.main()
