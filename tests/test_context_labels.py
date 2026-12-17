import json
import shutil
import subprocess
import unittest
import wave
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image

from foliocase.video import context_labels as context
from foliocase.pipeline import m2_render_upload as m2
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from test_visual_pacing import aligned_text, create_brand, create_voice
from foliocase.video.visual_pacing import STORYBOARD_FILE, measure_speech


def scene(text, **extra):
    return {"scene_id": 1, "chapter": "THE FILE", "narration": text, "image_file": "base.jpg", **extra}


def plan(row, *, duration=14, words=(), **options):
    timing = measure_speech(row["narration"], duration, [], aligned_words=words)
    settings = {"start": 0, "previous": [], "limit": 16, **options}
    return context.plan_context_labels(row, timing, **settings)


class ContextLabelTests(unittest.TestCase):
    def test_inferring_specific_time_and_place_keeps_the_original_qualifier(self):
        examples = {
            "29 November 2012 was the date on the letter.": "29 November 2012",
            "Before 29 November 2012 the office had stayed closed.": "Before 29 November 2012",
            "Year 2012 marked the opening of the first shop.": "Year 2012",
            "Before 1990 people had learned to work in another way.": "Before 1990",
            "10 years ago we thought the office would stay empty.": "10 years ago",
            "USA, 1999 was the setting of their first meeting.": "USA, 1999",
            "The narrator moved to Delhi after leaving the old office.": "Delhi",
            "उस कहानी की एक तारीख़ थी, 29 नवंबर 2012, और बात यहीं से शुरू हुई।": "29 नवंबर 2012",
            "1990 से पहले कमरे का दरवाज़ा हमेशा बंद रहता था।": "1990 से पहले",
        }
        for sentence, expected in examples.items():
            with self.subTest(sentence=sentence):
                labels = plan(scene(sentence))
                self.assertEqual(labels[0]["text"], expected)
        self.assertEqual(plan(scene("The warehouse had 2012 boxes and the trucks were ready.")), [])
        self.assertEqual(plan(scene("The team brought in 2012 employees before the last review.")), [])

    def test_authored_place_is_rechecked_and_stale_words_are_not_shown(self):
        row = scene("Around the first bend they saw the village of Ranikhet ahead.",
                    context_labels=[{"anchor": "the first bend", "place": "Ranikhet"}])
        label = plan(row)[0]
        self.assertEqual(label["text"], "Ranikhet")
        self.assertEqual(label["origin"], "script")
        row["narration"] = row["narration"].replace("Ranikhet", "Almora")
        self.assertEqual(plan(row), [])

    def test_uses_word_alignment_at_the_second_part_of_a_combined_mark(self):
        text = "In 1999 the small team opened its office in USA near the old bridge."
        audio = aligned_text(text, .4, .55)
        labels = plan(scene(text), words=audio)
        self.assertEqual(labels[0]["text"], "USA, 1999")
        marker_start = next(start for word, start, _ in audio if word == "usa")
        self.assertAlmostEqual(labels[0]["start_seconds"], marker_start - context.LABEL_LEAD, delta=.041)
        self.assertEqual(labels[0]["alignment"], "word_alignment")

    def test_suppresses_repeated_or_obscured_label_and_short_beat(self):
        row = scene("Before 1990 the staff left the last office unopened.")
        self.assertEqual(plan(row, blocked=[(0, 5)]), [])
        self.assertEqual(plan(row, cut=.75), [])
        self.assertEqual(plan(row, duration=1.15), [])
        self.assertEqual(plan(row, previous=[{"text": "Before 1990", "end_seconds": 10}], start=25), [])

    def test_short_foley_is_local_quiet_and_never_stacks_at_a_reserved_cue(self):
        rows = [{"start_seconds": 1., "time": "1999"}, {"start_seconds": 3., "time": ""},
                {"start_seconds": 10., "time": ""}]
        with TemporaryDirectory() as directory:
            events = context.schedule_label_sounds(rows, directory, m2.PCM_RATE, limit=6, occupied=[(.8, 1.4)])
            self.assertNotIn("sound", rows[0])
            self.assertEqual(rows[1]["sound"], "pen")
            self.assertEqual(len(events), 2)
            with wave.open(events[0][0], "rb") as audio:
                self.assertAlmostEqual(audio.getnframes() / audio.getframerate(), .43, places=2)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class EncodedLabelTests(unittest.TestCase):
    def test_animated_corner_label_survives_wide_and_vertical_render(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            audio = str(root / "voice.wav")
            cta = str(root / "cta.wav")
            intro, outro = root / "intro.mp4", root / "outro.mp4"
            create_voice(audio, 2, voiced=5.3, pause=.40)
            create_voice(cta, 1, voiced=2.2)
            create_brand(intro, "blue", 3.2)
            create_brand(outro, "black", 3)
            row = scene("Year 2012 was the beginning of the case. The office was empty when it closed.")
            Image.new("RGB", (1280, 720), "#446835").save(root / row["image_file"])
            episode = {"episode_id": "context_fixture", "book_title": "Fixture", "category": "Fiction",
                       "script": {"scenes": [row]}}
            video, _, _, _ = m2.render_long_video(
                episode, [audio], directory, str(intro), outro_path=str(outro), trial=True,
            )
            short = m2.build_vertical_short(episode, {}, None, [audio], cta, directory)
            for output, manifest, point in (
                (video, STORYBOARD_FILE, (76, 570)), (short, SHORT_STORYBOARD_FILE, (50, 990)),
            ):
                label = json.loads((root / manifest).read_text())["context_labels"][0]
                self.assertEqual(label["text"], "Year 2012")
                self.assertEqual(label["sound"], "typewriter")

                def pixel(seconds):
                    x, y = point
                    return subprocess.check_output([
                        "ffmpeg", "-v", "error", "-ss", str(seconds), "-i", output, "-frames:v", "1",
                        "-vf", f"crop=2:2:{x}:{y},scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                    ])

                displayed = pixel(label["start_seconds"] + 1)
                artwork = pixel(label["end_seconds"] + .3)
                self.assertGreater(displayed[0], displayed[1] * 1.45)
                self.assertGreater(artwork[1], artwork[0])


if __name__ == "__main__":
    unittest.main()
