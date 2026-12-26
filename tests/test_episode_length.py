import copy
import json
import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from foliocase.drafting import draft_generation
from foliocase.drafting import draft_progress
from foliocase.pipeline import render_queue
from foliocase.pipeline import render_workflow
from foliocase.audio import speech_pipeline
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m2_render_upload as m2
from foliocase.drafting.episode_length import DurationNeedsReview, episode_length_plan, flexible_pace, pass_boundary
from foliocase.drafting.episode_opening import opening_issue
from foliocase.drafting.short_story import validated_short_story


def beats(chapter_sizes):
    chapters = [f"CHAPTER {chapter}" for chapter, size in enumerate(chapter_sizes, 1) for _ in range(size)]
    return [{"scene_id": index, "chapter": chapter, "beat": f"A different consequence {index}"}
            for index, chapter in enumerate(chapters, 1)]


def scenes_for(outline):
    return [
        {**beat, "narration": (f"इस मामले में फैसला {beat['scene_id']} लेने से कहानी का अगला कदम बदलता है। " * 8).strip(),
         "visual_prompt": "A document on a desk", "character_ids": []}
        for beat in outline
    ]


def outline_for(minutes, chapter_sizes):
    return {"opening_hook": "A costly decision", "viewer_question": "What changed?", "thumbnail_angle": "A closed book",
            "target_minutes": minutes, "length_reason": "The turns in the case determine its length.",
            "scenes": beats(chapter_sizes)}


def episode_for(book_id, scene_count=12):
    outline = beats([3] * (scene_count // 3))
    return {"episode_id": f"ep_{book_id}_p1", "book_id": book_id, "book_title": book_id, "category": "Business",
            "status": "buffered", "script": {"episode_length": episode_length_plan(9, scene_count, "One case."),
                                            "scenes": scenes_for(outline)}}


class PlanningTests(unittest.TestCase):
    def test_idea_opening_accepts_natural_fiction_labels_without_one_fixed_line(self):
        action = " मीरा के पास दुकान का किराया देने के लिए एक दिन बचा। अब वो पैसे कहाँ से लाएगी? मीरा दुकान की मालकिन है।"
        for cue in ("एक काल्पनिक मिसाल में,", "ये कहानी हमने गढ़ी है:", "इस कल्पित कहानी में,"):
            scene = {"hook_sentence_count": 2, "narration": cue + action}
            self.assertEqual(opening_issue(scene, "idea"), "")
            self.assertIn("source-supported", opening_issue(scene, "documented"))
        self.assertIn("on-screen disclosure", opening_issue(
            {"hook_sentence_count": 2, "narration": action.strip()}, "idea",
        ))
        self.assertEqual(opening_issue({"hook_sentence_count": 2, "narration": action.strip(),
                                        "visual_basis": "illustrative", "story_disclosure": "original_example"}, "idea"), "")

    def test_profiles_limit_scene_count_and_repeated_beats(self):
        for minutes, sizes, profile in ((8, [3] * 4, "Compact"), (11.5, [3] * 6, "Standard"),
                                        (15, [3, 3, 3, 4, 3, 3, 3], "Deep Dive")):
            outline = outline_for(minutes, sizes)
            m1.validate_outline(outline)
            plan = episode_length_plan(minutes, len(outline["scenes"]), outline["length_reason"])
            self.assertEqual(plan["profile"], profile)
            self.assertTrue(1200 <= plan["word_range"][0] < plan["word_range"][1] <= 2250)
        duplicate = outline_for(9, [3] * 4)
        duplicate["scenes"][10]["beat"] = duplicate["scenes"][3]["beat"]
        with self.assertRaisesRegex(ValueError, "distinct beat"):
            m1.validate_outline(duplicate)
        for minutes in (True, 7.5, 15.5, 10.3, "9"):
            with self.subTest(minutes=minutes), self.assertRaises(ValueError):
                episode_length_plan(minutes, 12, "Scope.")

    def test_uses_a_nearby_chapter_split_without_forcing_mid_chapter_transitions(self):
        self.assertEqual(pass_boundary(beats([4, 3, 3, 3])), 7)
        self.assertEqual(pass_boundary(beats([4, 8, 4, 2])), 9)

    def test_compact_and_deep_drafts_use_saved_plans_and_dynamic_short_ids(self):
        for minutes, sizes in ((9, [3] * 4), (14, [4, 4, 4, 3, 3, 3])):
            with self.subTest(minutes=minutes):
                outline = outline_for(minutes, sizes)
                split = pass_boundary(outline["scenes"])
                scenes = scenes_for(outline["scenes"])
                # Distinct first sentences remain valid Short excerpts after the episode is saved.
                short_ids = [1, split, len(scenes)]
                short = [{"scene_id": number, "narration": scenes[number - 1]["narration"].split("।")[0] + "।"}
                         for number in short_ids]
                saved = {"passes": {}, "length_mode": "flexible"}
                calls = []
                aired_question = "फ़ैसला बदलने के बाद उसने दुकान पर लौटकर क्या देखा?"

                def repair_opening(first_scenes, *_):
                    opening = first_scenes[0]
                    lead, rest = opening["narration"].split("।", 1)
                    opening.update(narration=f"{lead}। {aired_question} {rest.strip()}", hook_sentence_count=2)

                def ask(prompt, validator, **kwargs):
                    calls.append(prompt)
                    if prompt.startswith("Plan a FolioCase"):
                        result = outline
                    elif "with metadata" in prompt or f"scenes 1-{split} and metadata" in prompt:
                        result = {"characters": [], "short_visuals": [{"visual_prompt": "A room", "character_ids": []}] * 3,
                                  "youtube_title": "Title", "short_title": "Short", "youtube_description": "About this episode",
                                  "thumbnail_prompt": "A cover", "thumbnail_hook": "ONE CHOICE MATTERS",
                                  "example_character_names": [], "tags": [],
                                  "scenes": scenes[:split]}
                    elif f"scenes {split + 1}-{len(scenes)}" in prompt:
                        result = ({"scenes": scenes[split:], "short_story": short,
                                   "short_story_title_en": "The choice"}
                                  if minutes == 9 else scenes[split:])
                    else:
                        self.fail(f"Unexpected script provider call: {prompt[:160]}")
                    validator(result)
                    return copy.deepcopy(result)

                def save(_, __, value, ___):
                    saved.clear()
                    saved.update(copy.deepcopy(value))

                book = {"title": "Test", "author": "Author", "category": "Business"}
                if minutes == 9:
                    book["presentation_profile"] = "cinematic"
                    for scene in scenes:
                        scene["beats"] = [{"beat_id": "turn", "speaker": "narrator", "text": scene["narration"]}]
                        scene["micro_hook"] = {"beat_id": "turn", "payoff_scene_id": scene["scene_id"]}
                with patch.dict(os.environ, {"OPENAI_API_KEY": ""}), \
                        patch.object(draft_progress, "read_json", side_effect=lambda *_: copy.deepcopy(saved)), \
                        patch.object(draft_progress, "upsert_json", side_effect=save), patch.object(draft_progress, "ask_gemini", side_effect=ask), \
                        patch.object(draft_generation, "repair_cold_open", side_effect=repair_opening), patch.object(draft_generation, "opening_issue", return_value=None):
                    first = m1.generate_hinglish_script(
                        book, {"tagline": "Story"}, service="drive", folder_id="episode",
                        recent_example_names=["Meera"],
                    )
                    second = m1.generate_hinglish_script(
                        book, {"tagline": "Story"}, service="drive", folder_id="episode",
                        recent_example_names=["Meera"],
                    )
                self.assertEqual(len(calls), 3)
                self.assertTrue(any("Meera" in prompt for prompt in calls))
                self.assertEqual(first["story_spine"]["question"], aired_question)
                self.assertIn(f'"question": "{aired_question}"', calls[2])
                self.assertEqual(first, second)
                self.assertEqual(first["episode_length"]["scene_count"], len(scenes))
                self.assertEqual([scene["scene_id"] for scene in first["scenes"]],
                                 list(range(1, len(scenes) + 1)))
                if minutes == 9:
                    self.assertEqual([beat["scene_id"] for beat in validated_short_story(first)], short_ids)
                    self.assertEqual(first["presentation_profile"], "cinematic")
                    self.assertIn("90% story", calls[0])
                    self.assertIn("speaker", calls[2])
                    self.assertEqual(first["scenes"][1]["beats"][0]["beat_id"], "turn")

    def test_word_repair_does_not_add_an_existing_explanation(self):
        outline = outline_for(14, [4, 4, 4, 3, 3, 3])
        scenes = scenes_for(outline["scenes"])
        for scene in scenes:
            scene["narration"] = scene["narration"].split("।")[0] + "।"
        original = copy.deepcopy(scenes)
        requests = []

        class Provider:
            def run(self, stage, prompt, validate, **kwargs):
                requests.append(stage)
                inputs = json.loads(prompt.split("Input scenes: ", 1)[1])
                result = {"scenes": [{**scene, "narration": original[3]["narration"] * 12} for scene in inputs]}
                with self_test.assertRaisesRegex(ValueError, "repeated a spoken sentence"):
                    validate(result)
                raise RuntimeError("No usable script pass")

        self_test = self
        m1.fit_episode_word_count(scenes, "Test", "Stay with the established events", Provider(),
                                  plan=episode_length_plan(14, len(scenes), "Several necessary turns."), outline=outline)
        self.assertEqual(scenes, original)
        self.assertEqual(len(requests), 2)


class RenderTests(unittest.TestCase):
    def test_keeps_natural_runtime_and_bounds_tempo_near_edges(self):
        self.assertEqual(flexible_pace([40] * 12, 15, .16, 25)[0], 1.0)
        self.assertEqual(flexible_pace([36] * 22, 15, .16, 25)[0], 1.0)
        self.assertTrue(.94 <= flexible_pace([38] * 12, 15, .16, 25)[0] < 1)
        self.assertTrue(1 < flexible_pace([40] * 23, 15, .16, 25)[0] <= 1.08)
        with self.assertRaises(DurationNeedsReview) as held:
            flexible_pace([26] * 12, 15, .16, 25)
        self.assertEqual(held.exception.details["status"], "needs_review")
        self.assertEqual(held.exception.details["pace"], .94)
        with self.assertRaises(DurationNeedsReview):
            flexible_pace([49] * 23, 15, .16, 25)

    def test_hold_is_saved_before_youtube_and_next_draft_can_proceed(self):
        episode, following = episode_for("book_001"), episode_for("book_002")
        brand = {"voice": {}}
        files = {f"scene_{n:03d}.jpg": str(n) for n in range(1, 13)}
        initial = ("state", "buffer", "archive", brand, ("held", episode))
        clips = {"intro.mp4": ["clip", "one"]}
        with patch.object(render_workflow, "get_drive_service"), patch.object(render_workflow, "m2_input", return_value=initial), \
                patch.object(m2.review, "review_required", return_value=False), \
                patch.object(m2.review, "review_voice_fallback", return_value=False), \
                patch.object(render_workflow, "list_files_in_folder", return_value=files), patch.object(render_workflow, "download_file"), \
                patch.object(render_workflow, "prepare_render_assets", return_value=(None, None, ())), \
                patch.object(render_workflow, "prepare_episode_voice", return_value=(["voice"] * 14, "edge", None)), \
                patch.object(render_workflow, "select_narrator_avatar", return_value=None), \
                patch.object(render_workflow, "render_long_video", side_effect=DurationNeedsReview("Too short", natural_seconds=420)), \
                patch.object(render_workflow, "brand_clip_versions", return_value=clips), patch.object(render_workflow, "upsert_json") as save, \
                patch.object(render_workflow, "get_youtube_service") as youtube:
            m2.main()
        youtube.assert_not_called()
        self.assertEqual(save.call_args.args[2]["duration_review"]["natural_seconds"], 420)
        self.assertEqual(episode["status"], "buffered")
        folders = [{"id": "held", "name": episode["episode_id"]}, {"id": "next", "name": following["episode_id"]}]
        with patch.object(render_queue, "archive_records", return_value=[]), patch.object(render_queue, "list_episode_folders", return_value=folders), \
                patch.object(render_queue, "read_json", side_effect=lambda _, __, directory: episode if directory == "held" else following), \
                patch.object(render_queue, "brand_clip_versions", return_value=clips):
            self.assertEqual(m2.select_buffered_episode(None, "buffer", "archive", {}, {}, brand=brand)[0], "next")
            episode["script"]["scenes"][0]["narration"] += " अब अगला कदम सामने है।"
            self.assertEqual(m2.select_buffered_episode(None, "buffer", "archive", {}, {}, brand=brand)[0], "held")

    def test_legacy_pacing_and_short_cache_slots_remain_compatible(self):
        self.assertEqual(m2.narration_pace([27] * 24, 1470), 1.0)
        self.assertAlmostEqual(m2.narration_pace([33] * 24, 1930), 1.0)
        for count in (12, 21, 24):
            self.assertEqual(m2.voice_track_slot(count + 3, count, True),
                             m2.voice_track_slot(count + 2, count, False))

    def test_local_indic_restores_unchanged_audio_and_only_requests_missing_tracks(self):
        tracks = [("पहला वाक्य", "", "", []), ("दूसरा वाक्य", "", "", [])]
        with TemporaryDirectory() as directory, patch.object(speech_pipeline, "cached_narration", side_effect=["cached.wav", None]), \
                patch.object(m2.subprocess, "run") as worker, patch.object(speech_pipeline, "save_voice_track") as save:
            paths = m2.local_indic_episode(tracks, {}, directory, [1, 2], ("drive", {}, "episode"))
            command = worker.call_args.args[0]
            launcher = Path(__file__).resolve().parents[1] / "src" / "m2_render_upload.py"
            self.assertEqual(Path(command[1]).resolve(), launcher)
            self.assertEqual(command[2], "--indic-worker")
            request = json.loads(command[-1].read_text())
        self.assertEqual(request["texts"][0][0], tracks[1][0])
        self.assertEqual(len(request["texts"]), 1)
        self.assertEqual(paths[0], "cached.wav")
        save.assert_called_once()


if __name__ == "__main__":
    unittest.main()


class StoryFirstPlanningTests(unittest.TestCase):
    def test_new_draft_keeps_a_short_plot_and_uses_the_same_outro_text_across_render_paths(self):
        from foliocase.channel.brand_copy import ending_invitation
        from foliocase.trials.cinematic_audition import story_preview

        example, outline = story_preview()
        draft = example["script"]
        scenes = draft["scenes"]
        for scene in scenes:
            scene["character_ids"] = []
        outline["length_reason"] = "One phone call and one decision."
        split = pass_boundary(outline["scenes"])
        first = {
            "characters": [], "cast": draft["cast"], "scenes": scenes[:split],
            "short_visuals": [{"visual_prompt": "A counter in daylight", "character_ids": []}] * 3,
            "youtube_title": "A tiffin order", "short_title": "One order", "youtube_description": "A tiffin decision",
            "thumbnail_prompt": "A tiffin on a counter", "thumbnail_hook": "TWELVE TIFFINS", "tags": [],
            "example_character_names": [],
        }
        second = {"scenes": scenes[split:], "cast": draft["cast"], "short_story": draft["short_story"],
                  "ending_invitation": "takeaway"}
        drafts = iter((outline, first, second))

        def write(prompt, check, **kwargs):
            result = copy.deepcopy(next(drafts))
            check(result)
            return result

        book = {"title": "A book about customers", "author": "Test Author", "category": "Entrepreneurship"}
        with patch.dict(os.environ, {"OPENAI_API_KEY": ""}), patch.object(draft_progress, "ask_gemini", side_effect=write):
            script = m1.generate_hinglish_script(book, {"tagline": "Story"})
        self.assertEqual(len(script["scenes"]), 3)
        self.assertEqual(script["episode_length"]["target_minutes"], 1.5)
        self.assertEqual(script["scenes"][0]["narration"], scenes[0]["narration"])
        self.assertEqual(script["scenes"][0]["story_disclosure"], "original_example")
        self.assertEqual(script["hook_strategy"], "impossible_choice")
        self.assertEqual(script["book_bridge"], "theme_bridge")
        self.assertEqual(next(beat["speaker"] for beat in script["scenes"][0]["beats"]
                              if beat["beat_id"] == "meera_reacts"), "meera")
        self.assertEqual(len(validated_short_story(script)), 3)
        self.assertEqual(m2.narration_tracks(script["scenes"], outro=ending_invitation(script))[-1][0],
                         ending_invitation(script)[0])

    def test_sourced_outline_requires_exact_anchors_and_records_gaps(self):
        outline = outline_for(2, [2])
        sources = m1.source_excerpts({"title": "Shoe Dog", "author": "Phil Knight"})
        self.assertEqual(len(sources), 5)
        source = sources[0]
        anchor = {"claim": "The partners began Blue Ribbon Sports.",
                  "source_id": source["id"], "passage": source["excerpt"]}
        outline.update(hook_strategy="reversal", book_bridge="evidence_first",
                       hook_evidence=[anchor], evidence_gaps=["A private meeting motive is unsupported."])
        for scene in outline["scenes"]:
            scene["evidence"] = []
        m1.validate_outline(outline, story_first=True, excerpts=sources)
        anchor["passage"] = "Entirely invented passage"
        with self.assertRaisesRegex(ValueError, "exact supplied excerpt"):
            m1.validate_outline(outline, story_first=True, excerpts=sources)

    def test_narrated_hook_can_be_brief_or_long_without_spoken_disclosure(self):
        for hook in (
            "मीरा ने चालीस का ऑर्डर लौटा दिया।",
            "मीरा ने चालीस का ऑर्डर लौटा दिया। फ़ोन फिर बजा। "
            + " ".join(["इस बार ग्राहक सिर्फ़ सुबह का खाना माँग रहा था।"] * 4),
        ):
            from foliocase.video.caption_timing import speech_sentences

            scene = {"hook_sentence_count": len(speech_sentences(hook)),
                     "narration": hook + " इस फैसले में ग्राहक की ज़रूरत समझना सबसे ज़रूरी था।"}
            self.assertEqual(opening_issue(scene, "idea", flexible=True), "")
            scene["narration"] = "कल्पना करो, " + scene["narration"]
            self.assertTrue(opening_issue(scene, "idea", flexible=True))
