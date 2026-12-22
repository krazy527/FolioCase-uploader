import io
import json
import math
import shutil
import subprocess
import unittest
from urllib.error import HTTPError
import wave
from array import array
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from PIL import Image, ImageDraw

from foliocase.artwork import artwork_assets
from foliocase.audio import elevenlabs_voice
from foliocase.video import render_assets
from foliocase.pipeline import m1_write_buffer as m1
from foliocase.pipeline import m2_render_upload as m2
from foliocase.artwork.scene_direction import clean_scene_direction
from foliocase.video.visual_pacing import (
    STORYBOARD_FILE, VisualShot, additional_art, measure_speech, plan_visual_shots, provider_words, spoken_tokens,
)
from media_support import requires_media


LINES = [
    "The doctor opened the door and saw the empty room.",
    "One letter on the table explained why everyone left.",
    "An old clock on the wall kept counting the hours.",
    "The young clerk remembered a promise from that morning.",
    "The room grew quiet as the visitor turned away.",
    "A small key in his pocket still opened the gate.",
]


def example_scene(index=1, *, tension=1, chapter="THE ROOM"):
    return {
        "scene_id": index, "chapter": chapter, "narration": " ".join(LINES), "tension": tension,
        "shot_type": "wide", "visual_prompt": "Wide frame of an empty doctor’s office", "character_ids": [],
        "shot_intent": {"anchor": "One letter on the table", "shot_type": "detail",
                        "visual_prompt": "Close view of a closed letter on the wooden table"},
    }


def aligned_text(text, start, size):
    tokens = list(spoken_tokens(text))
    return [(word, start + index * size, start + (index + .8) * size)
            for index, (word, _, _) in enumerate(tokens)]


class TimingTests(unittest.TestCase):
    def test_provider_characters_tags_unicode_and_tempo(self):
        text = "[calm] दरवाज़ा खुला। अब twist शुरू हुआ।"
        step = .16
        words = provider_words({
            "characters": list(text), "character_start_times_seconds": [i * step for i in range(len(text))],
            "character_end_times_seconds": [(i + 1) * step for i in range(len(text))],
        })
        timing = measure_speech("दरवाज़ा खुला। अब twist शुरू हुआ।", 8, [], aligned_words=words, tempo=1.04)
        self.assertEqual(timing.provider_sentences, {0, 1})
        self.assertAlmostEqual(timing.starts[0], text.index("द") * step / 1.04)
        self.assertAlmostEqual(timing.starts[1], text.index("अ") * step / 1.04)
        self.assertEqual(timing.words[3][0], "twist")
        cues = list(timing.captions(0, 2, 0, 8))
        self.assertEqual([cue.text for cue in cues], ["दरवाज़ा खुला।", "अब twist शुरू हुआ।"])
        self.assertAlmostEqual(cues[1].start, timing.starts[1])

    def test_unreliable_timing_holds_existing_art(self):
        scene = example_scene()
        speech = measure_speech(scene["narration"], 32, [], aligned_words=[("different", 0, 1)])
        shots = plan_visual_shots(scene, speech, 804, 25)
        self.assertEqual(len(shots), 1)
        self.assertEqual(shots[0].alignment, "scene_hold")
        self.assertFalse(shots[0].intent)
        self.assertTrue(list(speech.captions(0, 6, 0, 32)))

    def test_selects_faster_cuts_for_tension_and_avoids_a_second_bumper_cut(self):
        words = [word for index, line in enumerate(LINES) for word in aligned_text(line, index * 5.4, .36)]
        scene = example_scene(tension=5)
        timing = measure_speech(scene["narration"], 32.4, [], aligned_words=words)
        self.assertEqual(len(timing.provider_sentences), 6)
        tense = plan_visual_shots(scene, timing, 814, 25, opening=True, bumper_cut=131)
        steady = plan_visual_shots(example_scene(), timing, 814, 25)
        self.assertGreaterEqual(len(tense), 5)
        self.assertLessEqual(len(tense), 6)
        self.assertLess(len(steady), len(tense))
        self.assertEqual(sum(shot.frames for shot in tense), 814)
        self.assertEqual(tense[1].start_frame, 131)
        self.assertTrue(tense[1].intent)
        self.assertTrue(all(100 <= shot.frames <= 375 for shot in tense))

    def test_optional_shot_intent_needs_a_unique_later_sentence_start(self):
        scene = example_scene()
        clean_scene_direction(scene)
        self.assertIn("shot_intent", scene)
        scene["shot_intent"]["anchor"] = "on the table explained"
        clean_scene_direction(scene)
        self.assertNotIn("shot_intent", scene)

    def test_join_keeps_trimmed_audio_and_provider_words_on_same_clock(self):
        silence = m2.PCM_RATE // 10
        sample = b"\xff\x3f" * (m2.PCM_RATE // 2)
        complete = b"\0\0" * silence + sample + b"\0\0" * silence
        frames = m2.trim_speech_edges(complete, report_trim=True)
        with TemporaryDirectory() as directory:
            path = Path(directory, "joined.wav")
            offsets = m2.write_joined_voice(path, [(frames[:3], 300), (frames[:3], 0)])
        words = m2.join_voice_timing([frames, frames], offsets, [[("one", .10, .58)], [("two", .10, .58)]])
        self.assertAlmostEqual(words[0][1], .025, delta=1 / m2.PCM_RATE)
        self.assertAlmostEqual(words[1][1], .825, delta=2 / m2.PCM_RATE)

    def test_elevenlabs_returns_audio_and_alignment_in_one_request(self):
        package = {"audio_base64": "YXVkaW8=", "alignment": {
            "characters": ["a"], "character_start_times_seconds": [.1], "character_end_times_seconds": [.4],
        }}
        with TemporaryDirectory() as directory:
            target = Path(directory, "voice.mp3")
            with patch.object(elevenlabs_voice, "elevenlabs_request", return_value=io.BytesIO(json.dumps(package).encode())) as fetch:
                result = m2.synthesize_elevenlabs({"text": "a"}, target, "voice", api_key="test", timed=True)
            fetch.assert_called_once()
            self.assertIn("/with-timestamps?", fetch.call_args.args[1])
            self.assertEqual(target.read_bytes(), b"audio")
        self.assertEqual(result, [("a", .1, .4)])

    def test_timing_endpoint_rejection_keeps_original_voice_available(self):
        denied = HTTPError("https://example.com", 422, "timing unavailable", {}, io.BytesIO())
        with TemporaryDirectory() as directory:
            target = Path(directory, "voice.mp3")
            with patch.object(elevenlabs_voice, "elevenlabs_request", side_effect=[denied, io.BytesIO(b"audio")]) as fetch:
                result = m2.synthesize_elevenlabs({"text": "a"}, target, "voice", api_key="test", timed=True)
            self.assertEqual(fetch.call_count, 2)
            self.assertNotIn("/with-timestamps?", fetch.call_args.args[1])
            self.assertEqual(target.read_bytes(), b"audio")
        self.assertEqual(result, [])


class ArtworkHandoffTests(unittest.TestCase):
    def test_deferred_base_and_optional_art_reuse_exact_cached_requests(self):
        script = {"visual_asset_cache": 1, "scenes": [example_scene(), example_scene(2)]}
        files = {}

        def save(_, name, data, mime, folder):
            files[name] = name
            return name

        with patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})), \
                patch.object(artwork_assets, "check_cloudflare_subscriptions"), \
                patch.object(artwork_assets, "cloudflare_image_reference", side_effect=lambda _, name: name.encode()), \
                patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"test-art") as fetch, \
                patch.object(artwork_assets, "list_files_in_folder", side_effect=lambda *_: dict(files)), \
                patch.object(artwork_assets, "upsert_bytes", side_effect=save):
            m1.upload_visuals(None, "buffer", script, {}, "ep", defer_long=True)
            self.assertEqual(fetch.call_count, 4)
            self.assertFalse(any("image_file" in scene for scene in script["scenes"]))
            for _ in range(2):
                copy = deepcopy(script)
                extras = m1.upload_visuals(None, "buffer", copy, {}, "ep", long_only=True, resume=True,
                                           extra_art={1: script["scenes"][0]["shot_intent"]})
                self.assertEqual(len(extras), 1)
                self.assertIn(extras[1], files)
            self.assertEqual(fetch.call_count, 7)
            self.assertEqual(copy["thumbnail_image_file"], script["thumbnail_image_file"])

    def test_m2_reuses_m1_refresh_bases_and_only_generates_distinct_timed_art(self):
        scene = example_scene()
        episode = {"episode_id": "ep_book_test_p1", "status": "buffered", "category": "Fiction",
                   "audio_first_visuals": 1, "script": {"visual_asset_cache": 1, "scenes": [scene]}}
        files = {}

        def save(_, name, data, mime, folder):
            files[name] = name
            return name

        matching = {"asset_key": "1_match", "visual_prompt": scene["visual_prompt"], "shot_type": scene["shot_type"]}
        distinct = {**scene["shot_intent"], "asset_key": "1_detail"}
        base = VisualShot(1, 0, 125, "wide", None)
        plans = [
            [base],
            [base, VisualShot(2, 125, 200, "wide", 1, intent=matching),
             VisualShot(3, 200, 300, "detail", 2, intent=distinct)],
        ]
        with (
            TemporaryDirectory() as directory,
            patch.object(artwork_assets, "list_episode_folders", return_value=[{"id": "ep", "name": episode["episode_id"]}]),
            patch.object(artwork_assets, "read_json", return_value=episode),
            patch.object(artwork_assets, "upsert_json"),
            patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})) as account,
            patch.object(artwork_assets, "check_cloudflare_subscriptions"),
            patch.object(artwork_assets, "cloudflare_image_reference", return_value=b"base-frame"),
            patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"art") as fetch,
            patch.object(artwork_assets, "list_files_in_folder", side_effect=lambda *_: dict(files)),
            patch.object(render_assets, "list_files_in_folder", side_effect=lambda *_: dict(files)),
            patch.object(render_assets, "download_file"),
            patch.object(artwork_assets, "upsert_bytes", side_effect=save),
        ):
            artwork_assets.refresh_buffered_visuals(None, "buffer", episode["episode_id"], {})
            pinned = scene["image_file"]
            self.assertTrue(pinned.startswith("refresh_"))
            self.assertEqual(fetch.call_count, 5)
            account.reset_mock()

            m2.resolve_long_art(None, "ep", deepcopy(episode), {}, directory, dict(files), [plans[0]])
            account.assert_not_called()
            for _ in range(2):
                result = m2.resolve_long_art(None, "ep", deepcopy(episode), {}, directory, dict(files), [plans[1]])
                self.assertEqual(result["1_match"], pinned)
                self.assertNotEqual(result["1_detail"], pinned)
            self.assertEqual(fetch.call_count, 6)

    def test_targeted_refresh_can_fill_any_short_slot_in_an_older_partial_episode(self):
        for index in range(3):
            with (
                self.subTest(index=index),
                patch.object(artwork_assets, "cloudflare_account", return_value=("url", {})),
                patch.object(artwork_assets, "check_cloudflare_subscriptions"),
                patch.object(artwork_assets, "fetch_cloudflare_flux_image", return_value=b"art") as fetch,
                patch.object(artwork_assets, "upsert_bytes", return_value="asset"),
            ):
                script = {"scenes": [example_scene()], "short_visuals": [{"visual_prompt": "Saved prompt"}],
                          "short_image_files": ["saved.jpg"], "thumbnail_image_file": "original.jpg"}
                artwork_assets.upload_visuals(None, "ep", script, {}, "ep", asset=f"short_{index + 1}")
                fetch.assert_called_once()
                self.assertTrue(script["short_image_files"][index].startswith(f"short_{index + 1:03d}_"))
                self.assertEqual(script["thumbnail_image_file"], "original.jpg")
                if index:
                    self.assertEqual(script["short_image_files"][0], "saved.jpg")

    def test_art_budget_and_legacy_art_download_do_not_call_providers(self):
        scenes = [example_scene(index) for index in range(1, 25)]
        scenes[20]["tension"] = 5
        plan = [[VisualShot(2, 126, 300, "detail", 1, intent=scene["shot_intent"])] for scene in scenes]
        self.assertEqual(len(additional_art(scenes, plan)), 24)
        self.assertEqual(additional_art(scenes, plan, limit=24), {})
        self.assertEqual(set(additional_art(scenes[:21], plan[:21], limit=24)), {1, 2, 21})
        distributed_scenes = [example_scene(index) for index in range(1, 5)]
        distributed_plans = [
            [
                VisualShot(2, 100, 200, "detail", 1,
                           intent={"asset_key": f"{scene['scene_id']}_first"}),
                VisualShot(3, 200, 300, "detail", 2,
                           intent={"asset_key": f"{scene['scene_id']}_second"}),
            ]
            for scene in distributed_scenes
        ]
        selected = additional_art(distributed_scenes, distributed_plans)
        self.assertEqual(len(selected), 8)
        self.assertEqual(
            list(selected),
            ["1_first", "2_first", "3_first", "4_first", "1_second", "2_second", "3_second", "4_second"],
        )
        episode = {"episode_id": "legacy", "script": {"scenes": [scenes[0]]}}
        with TemporaryDirectory() as directory, patch.object(render_assets, "download_file") as download, \
                patch.object(render_assets, "upload_visuals") as generate:
            m2.resolve_long_art(None, "old", episode, {}, directory, {"scene_001.jpg": "existing"}, plan[:1])
            generate.assert_not_called()
            download.assert_called_once_with(None, "existing", str(Path(directory, "scene_001.jpg")))

    def test_short_only_resume_reads_saved_long_assets_without_an_image_request(self):
        episode = {"episode_id": "new", "audio_first_visuals": 1, "script": {"scenes": [example_scene()]}}
        files = {STORYBOARD_FILE: "timing", "scene_001_hashed.jpg": "existing"}
        storyboard = {"episode_id": "new", "base_assets": {"1": "scene_001_hashed.jpg"}}
        with TemporaryDirectory() as directory, patch.object(render_assets, "download_file") as download, \
                patch.object(render_assets, "upload_visuals") as generate, patch.object(render_assets, "read_json", return_value=storyboard):
            m2.resolve_long_art(None, "buffer", episode, {}, directory, files)
            generate.assert_not_called()
            download.assert_called_once_with(None, "existing", str(Path(directory, "scene_001_hashed.jpg")))


def create_voice(path, sentences, *, voiced=4.98, pause=.42):
    rate = m2.PCM_RATE
    unit = array("h", (round(9200 * math.sin(2 * math.pi * 232 * index / rate)) for index in range(rate)))
    voice = (unit * math.ceil(voiced))[:round(voiced * rate)]
    silence = array("h", [0]) * round(pause * rate)
    with wave.open(str(path), "wb") as output:
        output.setparams((1, 2, rate, 0, "NONE", ""))
        for index in range(sentences):
            if index:
                output.writeframes(silence.tobytes())
            output.writeframes(voice.tobytes())


def create_brand(path, color, seconds):
    m2.ffmpeg("-f", "lavfi", "-i", f"color={color}:s=1280x720:r=25:d={seconds}", "-f", "lavfi", "-i",
              f"anullsrc=r={m2.PCM_RATE}:cl=stereo", "-shortest", "-c:v", "libx264", "-preset", "ultrafast",
              "-pix_fmt", "yuv420p", "-c:a", "aac", str(path))


@requires_media
class RenderedTimelineTests(unittest.TestCase):
    def test_render_has_continuous_opening_sting_and_aligned_captions_and_chapters(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            intro, outro = root / "intro.mp4", root / "outro.mp4"
            create_brand(intro, "green", 3.2)
            create_brand(outro, "black", 4)
            scenes = []
            paths = []
            for index, color in enumerate(("#a81728", "#207723", "#6b3349"), 1):
                scene = example_scene(index, tension=4 if index == 1 else 2, chapter="OPENING" if index < 3 else "THE TURN")
                scene["narration"] = " ".join(LINES[:3])
                scene["image_file"] = f"scene_{index:03d}.jpg"
                scenes.append(scene)
                art = Image.new("RGB", (1280, 720), color)
                ImageDraw.Draw(art).ellipse((520, 250, 760, 470), fill="#fff0db")
                art.save(root / scene["image_file"])
                paths.append(str(root / f"voice{index}.wav"))
                create_voice(paths[-1], 3)
            scenes[0]["hook_sentence_count"] = 1
            scenes[0]["sfx"] = {"kind": "clock_tick", "beat": "action", "anchor": "An old clock on the wall"}
            effect = str(root / "clock.wav")
            create_voice(effect, 1, voiced=.35)
            Image.new("RGB", (1280, 720), "#0d30bb").save(root / "alternate.jpg")
            episode = {"episode_id": "fixture", "category": "Fiction", "script": {
                "scenes": scenes, "opening_mode": next(iter(m2.OPENING_MODES)), "story_first": True,
            }}

            def resolve(plans):
                self.assertGreater(len(plans[0]), 1)
                self.assertTrue(any(shot.intent for shot in plans[0]))
                return {1: "alternate.jpg"}

            video, captions, chapters, _ = m2.render_long_video(
                episode, paths, directory, str(intro), outro_path=str(outro), trial=True, resolve_visuals=resolve,
                sound_cache={"clock_tick": (effect, .35)},
            )
            timeline = json.loads((root / STORYBOARD_FILE).read_text())
            encoded = json.loads(subprocess.check_output([
                "ffprobe", "-v", "error", "-select_streams", "v:0", "-show_frames",
                "-show_entries", "frame=pts_time,pkt_pts_time", "-of", "json", video,
            ], text=True))
            # FFprobe before 5.0 names the field pkt_pts_time.
            picture_times = [float(frame.get("pts_time", frame.get("pkt_pts_time"))) for frame in encoded["frames"]]
            self.assertTrue(all(start < end for start, end in zip(picture_times, picture_times[1:])))
            shots = timeline["shots"]
            self.assertEqual([event["type"] for event in timeline["brand"]],
                             ["opening_watermark", "opening_sting", "outro"])
            watermark, sting, _ = timeline["brand"]
            self.assertEqual(sting["status"], "used")
            self.assertLess(sting["start_seconds"], 6)
            self.assertGreater(sting["start_seconds"], 4)
            self.assertAlmostEqual(sting["end_seconds"] - sting["start_seconds"], .9)
            self.assertEqual(watermark["start_seconds"], sting["start_seconds"])
            alternate = next(shot for shot in shots if shot["asset"] == "alternate.jpg")
            self.assertAlmostEqual(alternate["start_seconds"], sting["start_seconds"], delta=.35)
            self.assertEqual(alternate["timing"], "measured_pause")
            self.assertTrue(timeline["chapters"][1]["page_turn"])
            self.assertIn("THE TURN", chapters[1])
            self.assertAlmostEqual(timeline["brand"][-1]["end_seconds"], m2.media_duration(video), delta=.10)
            srt = Path(captions).read_text()
            self.assertIn("One letter on the table", srt.replace("\n", " "))
            boundary = next(row["start_seconds"] for row in timeline["sentences"]
                            if row["scene_id"] == 1 and row["sentence"] == 3)
            self.assertAlmostEqual(timeline["sound_effects"][0]["start_seconds"], boundary, delta=.001)
            self.assertGreater(boundary, sting["end_seconds"])
            chapter_picture = next(shot for shot in shots if shot["scene_id"] == 3)
            self.assertAlmostEqual(timeline["chapters"][1]["start_seconds"], chapter_picture["start_seconds"])
            # Seek the encoded picture on each side of the timed art change.
            def pixel(seconds):
                cmd = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-xerror", "-ss", str(seconds), "-i", video,
                       "-frames:v", "1", "-vf", "crop=2:2:100:200,scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"]
                return subprocess.check_output(cmd)

            after = pixel(alternate["start_seconds"] + .12)
            opening = pixel(1)
            before = pixel(alternate["start_seconds"] - .12)
            self.assertGreater(after[2], after[0] * 2)
            self.assertGreater(opening[0], opening[2] * 2)
            self.assertGreater(before[0], before[1] * 2)


if __name__ == "__main__":
    unittest.main()
