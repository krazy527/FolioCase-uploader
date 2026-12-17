import json
import math
import os
import shutil
import subprocess
import unittest
import wave
from array import array
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageChops

from foliocase.video import documentary_cards as cards
from foliocase.video import render_assets
from foliocase.pipeline import m2_render_upload as m2
from foliocase.video.caption_timing import speech_sentences
from foliocase.editorial.editorial_review import source_excerpts
from test_visual_pacing import create_brand, create_voice
from foliocase.video.visual_pacing import STORYBOARD_FILE, VisualShot, measure_speech, plan_visual_shots


SOURCES = [
    {"id": "ledger", "reference": "Fixture test ledger, page 2",
     "excerpt": "The independent retest covered about 12 samples."},
    {"id": "report", "reference": "Fixture quarterly report, page 9",
     "excerpt": "The published count covered 200 samples."},
    {"id": "letter", "reference": "Fixture review letter, archive 8 — https://example.com/letter",
     "excerpt": "Only the final records can settle the matter."},
    {"id": "first", "reference": "Fixture archive, hearing 1",
     "excerpt": "In June 2011, the team postponed the launch."},
    {"id": "second", "reference": "Fixture archive, hearing 2",
     "excerpt": "On 2013-09-03, the team opened the pilot site."},
]


def row(index, **fields):
    return {"source_id": SOURCES[index]["id"], "passage": SOURCES[index]["excerpt"], **fields}


def fixture_scene(kind, number=1):
    entries = {
        "stat": (
            "The independent retest covered about 12 samples. The room grew quiet before the next result.",
            "The independent retest covered", 1,
            [row(0, label="independent retest", value="about 12 samples")],
        ),
        "quote": (
            "The letter said, only the final records can settle the matter. The clerk then opened the file.",
            "The letter said,", 1,
            [row(2, quote="Only the final records can settle the matter")],
        ),
        "timeline": (
            "In June 2011 the team postponed the launch. On September 3, 2013 the team opened the pilot site.",
            "In June 2011", 2,
            [row(3, label="postponed the launch", value="June 2011"),
             row(4, label="opened the pilot site", value="2013-09-03")],
        ),
        "comparison": (
            "The published count covered 200 samples. The independent retest covered about 12 samples.",
            "The published count covered", 2,
            [row(1, label="published count", value="200 samples"),
             row(0, label="independent retest", value="about 12 samples")],
        ),
    }
    narration, anchor, count, rows = entries[kind]
    return {
        "scene_id": number, "chapter": "CASE RECORD", "narration": narration, "visual_basis": "book_case",
        "image_file": f"base{number}.jpg",
        "documentary_card": {"type": kind, "anchor": anchor, "sentences": count, "rows": rows},
    }


def speech_weights(text):
    return [sum(max(2, sum(char.isalnum() for char in word)) for word in sentence.split())
            for sentence in speech_sentences(text)]


def voiced_fixture(path, text):
    weights = speech_weights(text)
    tone = array("h", (round(8900 * math.sin(2 * math.pi * 232 * index / m2.PCM_RATE))
                       for index in range(m2.PCM_RATE)))
    with wave.open(str(path), "wb") as wav:
        wav.setparams((1, 2, m2.PCM_RATE, 0, "NONE", ""))
        for idx, weight in enumerate(weights):
            if idx:
                wav.writeframes(b"\0\0" * round(.45 * m2.PCM_RATE))
            seconds = 12.5 * weight / sum(weights)
            wav.writeframes((tone * math.ceil(seconds))[:round(seconds * m2.PCM_RATE)].tobytes())


class EvidenceTests(unittest.TestCase):
    def test_four_formats_preserve_their_source_references(self):
        for kind in cards.HEADINGS:
            with self.subTest(kind=kind):
                result = cards.qualify_card(fixture_scene(kind), SOURCES)
                self.assertEqual(result.data["type"], kind)
                self.assertTrue(all(row["evidence"]["reference"].startswith("Fixture") for row in result.data["rows"]))
        result = cards.qualify_card(fixture_scene("quote"), SOURCES)
        self.assertEqual(result.data["rows"][0]["attribution"], "Fixture review letter, archive 8")

    def test_reject_unverified_values_changed_text_and_illustrative_scenes(self):
        scene = fixture_scene("stat")
        scene["documentary_card"]["rows"][0]["value"] = "12 samples"
        self.assertIsNone(cards.qualify_card(scene, SOURCES))  # dropped qualifier
        scene = fixture_scene("stat")
        scene["narration"] = scene["narration"].replace("12 samples", "120 samples")
        self.assertIsNone(cards.qualify_card(scene, SOURCES))
        scene = fixture_scene("stat")
        scene["narration"] = scene["narration"].replace("12 samples", "12 tests")
        self.assertIsNone(cards.qualify_card(scene, SOURCES))
        scene = fixture_scene("stat")
        scene["narration"] = scene["narration"].replace("about 12 samples", "12 samples")
        self.assertIsNone(cards.qualify_card(scene, SOURCES))
        scene = fixture_scene("quote")
        scene["documentary_card"]["rows"][0]["quote"] = "Only the final records can prove the matter"
        self.assertIsNone(cards.qualify_card(scene, SOURCES))
        scene = fixture_scene("timeline")
        scene["visual_basis"] = "illustrative"
        self.assertIsNone(cards.qualify_card(scene, SOURCES))

    def test_two_column_counts_cannot_be_swapped_or_used_from_one_ambiguous_clause(self):
        scene = fixture_scene("comparison")
        rows = scene["documentary_card"]["rows"]
        rows[0]["value"], rows[1]["value"] = rows[1]["value"], rows[0]["value"]
        self.assertIsNone(cards.qualify_card(scene, SOURCES))
        scene = fixture_scene("comparison")
        source = deepcopy(SOURCES[0])
        source["excerpt"] = "The published count was 200 samples but the retest covered about 12 samples."
        scene["documentary_card"]["rows"][0].update(source_id=source["id"], passage=source["excerpt"])
        self.assertIsNone(cards.qualify_card(scene, [source, *SOURCES[1:]]))

    def test_bundled_bad_blood_timeline_and_missing_valuation_evidence(self):
        sources = source_excerpts({"title": "Bad Blood", "author": "John Carreyrou"})
        postponed = next(item for item in sources if item["id"] == "walgreens-delay")
        pilot = next(item for item in sources if item["id"] == "walgreens-pilot")
        scene = {"narration": "अदालत के आदेश में जून 2011 की देरी दर्ज है। उसी मामले में सितंबर 2013 का pilot दर्ज है।",
                 "visual_basis": "book_case", "documentary_card": {
                     "type": "timeline", "anchor": "अदालत के आदेश में", "sentences": 2, "rows": [
                         {"source_id": postponed["id"], "passage": postponed["excerpt"], "value": "June 2011",
                          "label": "postponed the launch of Theranos testing"},
                         {"source_id": pilot["id"], "passage": pilot["excerpt"], "value": "September 2013",
                          "label": "launched a pilot in a Palo Alto Walgreens store"},
                     ],
                 }}
        result = cards.qualify_card(scene, sources)
        self.assertEqual(result.data["language"], "hi")
        scene["documentary_card"]["rows"].reverse()
        self.assertIsNone(cards.qualify_card(scene, sources))
        scene = fixture_scene("stat")
        scene["narration"] = "The company reportedly reached a $9 billion valuation. The story then took a turn."
        scene["documentary_card"] = {"type": "stat", "anchor": "The company reportedly reached", "rows": [{
            "source_id": postponed["id"], "passage": "The company reportedly reached a $9 billion valuation.",
            "value": "$9 billion", "label": "valuation",
        }]}
        self.assertIsNone(cards.qualify_card(scene, sources))

    def test_short_excerpt_must_speak_the_entire_card_beat(self):
        scene = fixture_scene("comparison")
        self.assertIsNotNone(cards.qualify_card(scene, SOURCES))
        self.assertIsNone(cards.qualify_card(scene, SOURCES, narration="The published count covered 200 samples."))

    def test_cut_requires_measured_time_and_avoids_crossing_the_bumper(self):
        scene = fixture_scene("timeline")
        card = cards.qualify_card(scene, SOURCES)
        weights = speech_weights(scene["narration"])
        start = 12.5 * weights[0] / sum(weights)
        speech = measure_speech(scene["narration"], 13, [(start, start + .5)])
        self.assertEqual(speech.starts, {0: 0.0, 1: start + .5})
        normal = plan_visual_shots(scene, speech, 329, 25, card=card)
        self.assertTrue(any(shot.card for shot in normal))
        self.assertFalse(any(shot.card for shot in plan_visual_shots(scene, speech, 329, 25, card=card, bumper_cut=160)))
        self.assertIsNone(cards.card_window(card, {0: 0}, 329, 25, minimum_edge=4))

    def test_late_card_replaces_only_the_anchored_shot(self):
        scene = fixture_scene("stat")
        scene["narration"] = "The search started with the report on the desk. " + scene["narration"]
        weights = speech_weights(scene["narration"])
        clause_lengths = [18 * weight / sum(weights) for weight in weights]
        left = clause_lengths[0]
        right = left + .4 + clause_lengths[1]
        speech = measure_speech(scene["narration"], 18.8, [(left, left + .4), (right, right + .4)])
        cue = cards.qualify_card(scene, SOURCES)
        plan = plan_visual_shots(scene, speech, 474, 25, card=cue)
        shot = next(shot for shot in plan if shot.card)
        self.assertEqual(shot.sentence_index, 1)
        self.assertAlmostEqual(shot.start_frame / 25, left + .4, delta=.04)
        self.assertIsNone(plan[0].card)


class LayoutAndCacheTests(unittest.TestCase):
    def test_all_types_render_native_safe_areas_and_reuse_pngs(self):
        with TemporaryDirectory() as folder:
            paths = {}
            cache = cards.CardCache(folder)
            for kind in cards.HEADINGS:
                cue = cards.qualify_card(fixture_scene(kind), SOURCES)
                for frame, size in cards.FRAME_SIZES.items():
                    with self.subTest(kind=kind, frame=frame):
                        path = cache.materialize(cue.data, frame)
                        self.assertIsNotNone(path)
                        self.assertNotIn(path, paths.values())
                        paths[kind, frame] = path
                        with Image.open(path) as image:
                            self.assertEqual(image.size, size)
                            # Right-side long avatar and the vertical caption region remain free of copy.
                            x, y = (700, 840) if frame == "vertical" else (1100, 420)
                            self.assertEqual(image.getpixel((x, y)), image.getpixel((5, y)))
            with patch.object(cards, "card_image", side_effect=AssertionError("cache should be reused")):
                self.assertEqual(cache.materialize(cue.data, "vertical"), paths[kind, "vertical"])

    def test_corrupt_cached_png_is_rebuilt_without_an_image_provider(self):
        data = cards.qualify_card(fixture_scene("stat"), SOURCES).data
        with TemporaryDirectory() as folder:
            cache = cards.CardCache(folder)
            path = cache.materialize(data, "wide")
            expected = path.read_bytes()
            path.write_bytes(b"partially cached file")
            self.assertEqual(cache.materialize(data, "wide"), path)
            self.assertEqual(path.read_bytes(), expected)

    def test_hindi_headline_uses_real_devanagari_font_and_fits_both_ratios(self):
        font_dir = Path(os.environ.get("FOLIOCASE_TEST_HINDI_FONTS", cards.HINDI_FONT_DIR))
        if not (font_dir / "NotoSansDevanagari-Regular.ttf").is_file():
            self.skipTest("Noto Sans Devanagari font required")
        cue = cards.qualify_card(fixture_scene("timeline"), SOURCES)
        hindi = deepcopy(cue.data)
        hindi["language"] = "hi"
        hindi["rows"][0].update(label="काम की शुरुआत टाली गई", value="जून 2011")
        hindi["rows"][1].update(label="पहली दुकान में सेवा शुरू हुई", value="3 सितंबर 2013")
        cards.card_font.cache_clear()
        try:
            with patch.object(cards, "HINDI_FONT_DIR", font_dir):
                for frame in cards.FRAME_SIZES:
                    shaped = cards.card_image(hindi, frame)
                    english = cards.card_image(cue.data, frame)
                    self.assertIsNotNone(ImageChops.difference(shaped, english).getbbox())
        finally:
            cards.card_font.cache_clear()

    def test_card_only_scene_can_skip_art_request_while_short_bases_remain(self):
        four = [fixture_scene("stat", index) for index in range(1, 5)]
        episode = {"episode_id": "test", "audio_first_visuals": 1, "script": {"scenes": four}}
        data = cards.qualify_card(four[0], SOURCES).data
        plans = [[VisualShot(1, 0, 150, "fixed", card=data)] for _ in four]
        files = {scene["image_file"]: scene["image_file"] for scene in four[:2]}
        with TemporaryDirectory() as folder, patch.object(render_assets, "upload_visuals", return_value={}) as generate, \
                patch.object(render_assets, "list_files_in_folder", return_value=files), patch.object(render_assets, "download_file") as download:
            m2.resolve_long_art(None, "buffer", episode, {}, folder, files, plans)
            generate.assert_not_called()
            self.assertEqual(download.call_count, 2)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class EncodedCardsTests(unittest.TestCase):
    def test_long_and_short_show_native_cards_on_measured_beats(self):
        with TemporaryDirectory() as folder:
            root = Path(folder)
            intro, outro = root / "intro.mp4", root / "outro.mp4"
            create_brand(intro, "green", 3.2)
            create_brand(outro, "black", 4)
            scenes, voice = [], []
            for index, kind in enumerate(("stat", "quote", "timeline", "comparison"), 1):
                scene = fixture_scene(kind, index)
                scenes.append(scene)
                Image.new("RGB", (1280, 720), "#a81728").save(root / scene["image_file"])
                audio = root / f"voice{index}.wav"
                voiced_fixture(audio, scene["narration"])
                voice.append(str(audio))
            cta = root / "cta.wav"
            create_voice(cta, 1, voiced=2.6)
            episode = {"episode_id": "cards_fixture", "book_title": "Fixture File", "category": "Fiction",
                       "documentary_sources": SOURCES, "script": {"scenes": scenes}}
            video, _, _, _ = m2.render_long_video(
                episode, voice, folder, str(intro), outro_path=str(outro), trial=True,
            )
            short = m2.build_vertical_short(episode, {}, None, voice, str(cta), folder)
            long_timing = json.loads((root / STORYBOARD_FILE).read_text())
            short_timing = json.loads((root / cards.SHORT_STORYBOARD_FILE).read_text())
            self.assertEqual({shot["visual_type"] for shot in long_timing["shots"] if "evidence" in shot}, set(cards.HEADINGS))
            # The excerpt-style Short uses only scenes 1 and 2; it cannot inherit later evidence.
            self.assertEqual({shot["visual_type"] for shot in short_timing["shots"] if "evidence" in shot}, {"stat", "quote"})
            for output, report, prefix in ((video, long_timing, "wide"), (short, short_timing, "vertical")):
                shot = next(item for item in report["shots"] if item["visual_type"] == "stat")
                self.assertGreaterEqual(shot["end_seconds"] - shot["start_seconds"], 4.5)
                self.assertEqual(shot["evidence"][0]["source_id"], "ledger")
                self.assertTrue(shot["asset"].startswith(f"card_{prefix}_"))
                # The upper panel in the encoded output should be dark; fallback art is bright red.
                pixel = subprocess.check_output([
                    "ffmpeg", "-v", "error", "-ss", str(shot["start_seconds"] + 1), "-i", output, "-frames:v", "1",
                    "-vf", "crop=2:2:280:170,scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-",
                ])
                self.assertEqual(len(pixel), 3)
                self.assertLess(pixel[0], 70)


if __name__ == "__main__":
    unittest.main()
