import json
import shutil
import subprocess
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from foliocase.pipeline import m2_render_upload as m2
from foliocase.video.context_labels import badges_can_share, chapter_overlay_window, plan_context_labels, schedule_label_sounds
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE, qualify_card
from foliocase.video.editorial_badges import EditorialCue, artwork_transitions, editorial_candidates
from test_context_labels import scene
from test_visual_pacing import aligned_text, create_brand, create_voice
from foliocase.video.visual_pacing import STORYBOARD_FILE, measure_speech


LEDGER = {"id": "ledger", "reference": "Ledger Office, Exhibit B — https://example.com/ledger",
          "excerpt": "The independent retest covered about 12 samples."}


def badge_plan(row, sources=(), *, previous=(), blocked=(), changes=(), duration=12, stat=False):
    speech = measure_speech(row["narration"], duration, [],
                            aligned_words=aligned_text(row["narration"], .3, .28))
    editorial = editorial_candidates(row, speech.sentences, sources, art_changes=changes,
                                     stat_card=qualify_card(row, sources) if stat else None)
    return plan_context_labels(row, speech, start=0, previous=previous, limit=10, blocked=blocked, editorial=editorial)


def roles_scene():
    return scene("Nila Rao, lead auditor, reported that the independent retest covered about 12 samples. "
                 "She kept the documents in the case file for the team to read.",
                 visual_basis="book_case", editorial_badges=[
                     {"type": "character", "anchor": "Nila Rao, lead", "name": "Nila Rao", "role": "lead auditor"},
                 ], documentary_card={"type": "stat", "presentation": "pill", "anchor": "Nila Rao, lead",
                                      "rows": [{"label": "independent retest", "value": "about 12 samples",
                                                "source_id": LEDGER["id"], "passage": LEDGER["excerpt"]}]})


def source_scene():
    return scene("According to Ledger Office, the independent retest covered about 12 samples.",
                 visual_basis="book_case", editorial_badges=[
                     {"type": "source", "anchor": "According to Ledger", "citation": "Ledger Office",
                      "source_id": LEDGER["id"], "passage": LEDGER["excerpt"]},
                 ])


class EditorialBadgeTests(unittest.TestCase):
    def test_distinct_role_and_stat_can_share_opposite_corners(self):
        labels = badge_plan(roles_scene(), [LEDGER], stat=True)
        role, stat = labels
        self.assertEqual((role["kind"], role["corner"], role["text"]),
                         ("character", "bottom_left", "Nila Rao • lead auditor"))
        self.assertEqual((stat["kind"], stat["corner"], stat["text"]),
                         ("stat", "top_right", "independent retest · about 12 samples"))
        self.assertEqual(stat["reference"], LEDGER["reference"])
        self.assertLess(stat["start_seconds"], role["end_seconds"])
        self.assertTrue(badges_can_share(role, stat))
        with TemporaryDirectory() as folder:
            self.assertEqual(schedule_label_sounds(labels, folder, 44100, limit=2), [])

    def test_character_appears_once_and_requires_the_role_spoken_as_true(self):
        row = roles_scene()
        original = badge_plan(row, [LEDGER])
        self.assertEqual(badge_plan(row, [LEDGER], previous=original), [])
        row["narration"] = "Nila Rao, lead auditor was a title she never used."
        self.assertEqual(badge_plan(row, [LEDGER]), [])
        row["narration"] = "Nila Rao, new to the team, brought the report."
        self.assertEqual(badge_plan(row, [LEDGER]), [])

    def test_stat_uses_the_spoken_measure_instead_of_an_earlier_equal_number(self):
        row = roles_scene()
        row["narration"] = ("Nila Rao, lead auditor, began around 12 o’clock and reported that the independent retest "
                            "covered about 12 samples. The team then returned to its notes.")
        tags = badge_plan(row, [LEDGER], stat=True)
        number = next(tag for tag in tags if tag["kind"] == "stat")
        alignment = aligned_text(row["narration"], .3, .28)
        occurrences = [start for token, start, _ in alignment if token == "12"]
        self.assertAlmostEqual(number["start_seconds"], occurrences[-1] - .08, delta=.041)

    def test_source_tag_requires_a_linked_excerpt_authority_and_compatible_claim(self):
        row = source_scene()
        result = badge_plan(row, [LEDGER])
        self.assertEqual(result[0]["text"], "SOURCE · Ledger Office")
        self.assertEqual(result[0]["passage"], LEDGER["excerpt"])
        self.assertEqual(badge_plan(row, [LEDGER], blocked=[(0, 10)]), [])
        self.assertEqual(badge_plan(row), [])
        row["narration"] = row["narration"].replace("12", "120")
        self.assertEqual(badge_plan(row, [LEDGER]), [])
        row = source_scene()
        row["editorial_badges"][0]["passage"] = "about 12 samples"
        self.assertEqual(badge_plan(row, [LEDGER]), [])

    def test_artwork_flag_starts_at_visual_change_and_can_repeat_after_a_real_beat(self):
        changes, previous = artwork_transitions([(0., 3., "illustrative"), (3., 5., "illustrative"),
                                                  (5., 8., "book_case"), (8., 12., "metaphor")])
        self.assertEqual(changes, [(0., 5., "illustrative"), (8., 12., "metaphor")])
        row = scene("मान लीजिए कि आप पहली बार इस दफ़्तर में आए हैं।", visual_basis="illustrative")
        labels = badge_plan(row, changes=changes)
        self.assertEqual([(label["corner"], label["text"]) for label in labels],
                         [("top_left", "काल्पनिक उदाहरण"), ("top_left", "रूपक दृश्य")])
        self.assertEqual(artwork_transitions([(0, 4, "metaphor")], previous), ([], "metaphor"))
        self.assertEqual(artwork_transitions([(0, 4, "illustrative")], cut=1)[0], [(1, 4, "illustrative")])

    def test_shared_policy_excludes_adjacent_and_related_badges_and_moves_chapter(self):
        row = scene("In 1999 the team moved to Delhi for the first visit.")
        speech = measure_speech(row["narration"], 10, [])
        editorial = [
            EditorialCue(0, 0, "SOURCE · Ledger", {"kind": "source", "source_id": "ledger"}),
            EditorialCue(0, 0, "12 samples", {"kind": "stat", "source_id": "ledger"}),
            EditorialCue(0, 0, "ILLUSTRATIVE VISUAL", {"kind": "disclaimer"}, 0, 4),
        ]
        planned = plan_context_labels(row, speech, start=0, previous=[], limit=8, editorial=editorial)
        self.assertEqual([label["kind"] for label in planned], ["disclaimer", "time_place"])
        self.assertLessEqual(planned[0]["end_seconds"], planned[1]["start_seconds"])
        chapter = chapter_overlay_window(10, planned)
        self.assertGreaterEqual(chapter[0], planned[0]["end_seconds"])
        self.assertFalse(badges_can_share({"kind": "source", "corner": "bottom_left", "source_id": "a"},
                                         {"kind": "stat", "corner": "top_right", "source_id": "a"}))


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class EncodedEditorialBadgesTests(unittest.TestCase):
    def test_wide_and_short_encode_badges_on_artwork(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            rows = [roles_scene(), source_scene(), scene("Imagine walking into the empty room for the first time.",
                                                       visual_basis="illustrative")]
            paths = []
            for index, row in enumerate(rows, 1):
                row.update(scene_id=index, image_file=f"scene_{index:03d}.jpg")
                Image.new("RGB", (1280, 720), "#446835").save(root / row["image_file"])
                path = str(root / f"voice{index}.wav")
                create_voice(path, 1, voiced=6.5)
                paths.append(path)
            cta = str(root / "cta.wav")
            create_voice(cta, 1, voiced=2.2)
            intro, outro = root / "intro.mp4", root / "outro.mp4"
            create_brand(intro, "blue", 3.2)
            create_brand(outro, "black", 3)
            episode = {"episode_id": "editorial_fixture", "book_title": "Fixture", "category": "Fiction",
                       "documentary_sources": [LEDGER], "script": {"scenes": rows}}
            video, _, _, _ = m2.render_long_video(episode, paths, directory, str(intro), outro_path=str(outro),
                                                   trial=True)
            short = m2.build_vertical_short(episode, {}, None, paths, cta, directory)
            for output, manifest, point in ((video, STORYBOARD_FILE, (76, 570)),
                                            (short, SHORT_STORYBOARD_FILE, (50, 990))):
                result = json.loads((root / manifest).read_text())
                labels = result["context_labels"]
                kinds = {label["kind"] for label in labels}
                self.assertTrue({"character", "source", "stat"} <= kinds)
                if manifest == STORYBOARD_FILE:
                    self.assertIn("disclaimer", kinds)
                    role = next(label for label in labels if label["kind"] == "character")
                    self.assertGreaterEqual(result["chapters"][0]["lower_third"]["start_seconds"], role["end_seconds"])
                self.assertTrue(all("sound" not in label for label in labels))
                self.assertTrue(all(shot["visual_type"] == "artwork" for shot in result["shots"]))
                role = next(label for label in labels if label["kind"] == "character")
                x, y = point
                displayed = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(role["start_seconds"] + .7), "-i", output, "-frames:v", "1",
                    "-vf", f"crop=2:2:{x}:{y},scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ])
                self.assertGreater(displayed[0], displayed[1] * 1.45)


if __name__ == "__main__":
    unittest.main()
