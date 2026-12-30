import asyncio
import json
import os
import shutil
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

from PIL import Image

from foliocase.audio import speech_pipeline
from foliocase.pipeline import m2_render_upload as m2
from foliocase.channel.brand_copy import DEFAULT_SHORT_CTA
from foliocase.drafting.short_story import short_call_to_action, validated_short_bridge, validated_short_story
from test_visual_pacing import create_voice
from media_support import requires_media


def bridge_script():
    scenes = [
        "एक काल्पनिक मिसाल में मीरा दुकान का किराया भरने के लिए आख़िरी दिन तक रुकी।",
        "उधार की रकम समय पर नहीं आई और मीरा को अपनी बचत से भुगतान करना पड़ा।",
        "दुकान बच गई मगर मीरा ने तय किया कि अगली बार वह पहले से तैयारी करेगी।",
        "अगले महीने मीरा ने किराये के पैसे पहले ही अलग खाते में रख दिए।",
    ]
    rows = [{"scene_id": scene_id, "narration": narration} for scene_id, narration in enumerate(scenes, 1)]
    return {"opening_mode": "idea", "scenes": rows, "short_story": rows[:3],
            "short_bridge": {"question": "मीरा ने अगले महीने अपना किराया कैसे सँभाला?",
                             "answer_scene_id": 4, "answer_excerpt": scenes[-1]}}


class ShortBridgeTests(unittest.TestCase):
    def test_requires_distinct_answer_outside_short_and_framing(self):
        script = bridge_script()
        story = validated_short_story(script)
        self.assertEqual(len(story), 3)
        self.assertEqual(validated_short_bridge(script, story), script["short_bridge"])
        self.assertIsNone(validated_short_bridge(script, []))
        for changes in (
            {"answer_excerpt": "मीरा ने कहानी बदल दी।"},
            {"answer_scene_id": 2, "answer_excerpt": story[1]["narration"]},
            {"question": "अगले महीने क्या हुआ जानने के लिए लिंक देखें?"},
        ):
            with self.subTest(changes=changes):
                edited = deepcopy(script)
                edited["short_bridge"].update(changes)
                self.assertIsNone(validated_short_bridge(edited, story))
        story[0]["narration"] = story[0]["narration"].removeprefix("एक काल्पनिक मिसाल में ")
        self.assertEqual(short_call_to_action(validated_short_bridge(script, story)), DEFAULT_SHORT_CTA)

    def test_only_the_cta_slot_changes_for_elevenlabs_and_hf(self):
        script = bridge_script()
        old_script = {key: value for key, value in script.items() if key != "short_bridge"}
        expected = short_call_to_action(script["short_bridge"])
        for include_outro in (True, False):
            for tracks in (
                lambda draft: m2.elevenlabs_audio_tracks({"script": draft}, "test", include_outro=include_outro),
                lambda draft: m2.hf_audio_tracks(draft, {}, include_outro=include_outro),
            ):
                old, new = tracks(old_script), tracks(script)
                changed = set(new) - set(old)
                self.assertEqual(len(changed), 1)
                key, = changed
                self.assertIn("_005_", key)
                self.assertIn(expected, str(new[key]))
                self.assertEqual({key: new[key] for key in old.keys() & new.keys()},
                                 {key: old[key] for key in old.keys() & new.keys()})

    def test_release_summary_pairs_exact_ids_and_waits_for_eligible_long(self):
        receipt = {"youtube_video_id": "long-id", "short_video_id": "short-id",
                   "publish_at": "2026-12-20T10:00:00Z", "short_publish_at": "2026-12-20T22:00:00Z"}
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder, "summary")
            with patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": str(path)}):
                m2.announce_short_release(receipt)
            summary = path.read_text()
        self.assertIn("watch?v=long-id", summary)
        self.assertIn("/video/short-id/edit", summary)
        self.assertIn("after verifying", summary.lower())

    @requires_media
    def test_render_keeps_payoff_before_the_spoken_and_captioned_question(self):
        script = bridge_script()
        spoken = []

        async def synthesize(text, path, *_args, **_kwargs):
            spoken.append(text)
            create_voice(path, 1, voiced=2)

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            for scene in script["scenes"]:
                Image.new("RGB", (1280, 720), "#703026").save(root / f"scene_{scene['scene_id']:03d}.jpg")
            with patch.object(speech_pipeline, "synthesize_text", side_effect=synthesize):
                tracks = asyncio.run(m2.synthesize_cinematic_batch(script, {}, directory, "edge"))
            scene_count = len(script["scenes"])
            short = m2.build_vertical_short(
                {"episode_id": "test", "book_title": "Test book", "category": "Fiction", "script": script},
                {}, None, tracks[:scene_count], tracks[scene_count], directory,
                story_audio_paths=tracks[scene_count + 2:],
            )
            storyboard = json.loads((root / m2.SHORT_STORYBOARD_FILE).read_text())
            captions = (root / "short_captions.ass").read_text().replace(r"\N", " ")
            self.assertGreater(m2.media_duration(short), 5)
            animated = {}

            class Capture:
                def capture_short(self, voice, shots, frames, fps):
                    animated.update(voice=Path(voice).read_bytes(), shots=shots, frames=frames, fps=fps)

            class Delivery:
                def storyboard_version(self):
                    return animated["shots"][0]["animation"]["storyboard"]["version"]

                def short_picture(self, work_dir, voice, shots, frames, fps):
                    assert animated == {"voice": Path(voice).read_bytes(), "shots": shots, "frames": frames, "fps": fps}
                    fixture = work_dir / "animation-fixture.mp4"
                    m2.ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=1920x1080:rate={fps}",
                              "-frames:v", str(frames), "-c:v", "libx264", "-threads", "2", str(fixture))
                    return fixture

            episode = {"episode_id": "test", "book_title": "Test book", "category": "Fiction", "script": script}
            args = (episode, {}, None, tracks[:scene_count], tracks[scene_count], directory)
            options = {"story_audio_paths": tracks[scene_count + 2:]}
            from foliocase.video import render_short

            with patch.object(render_short, "scene_artwork", side_effect=AssertionError("unexpected artwork")), \
                 patch.object(render_short, "render_vertical_silent_clip", side_effect=AssertionError("unexpected clip")):
                m2.build_vertical_short(*args, **options, animation_export=Capture())
            self.assertGreaterEqual(len(animated["shots"]), 4)
            self.assertTrue(any("दुकान" in shot["animation"]["narration_anchor"] for shot in animated["shots"]))
            short = m2.build_vertical_short(*args, **options, animation_delivery=Delivery())
            preview = json.loads((root / m2.SHORT_STORYBOARD_FILE).read_text())
            self.assertTrue(all(shot["picture_mode"] == "takelab" for shot in preview["shots"]))
            self.assertGreater(m2.media_duration(short), 5)
        self.assertEqual(spoken[scene_count], short_call_to_action(script["short_bridge"]))
        self.assertEqual(storyboard["short_bridge"], script["short_bridge"])
        self.assertEqual(storyboard["shots"][-1]["scene_id"], None)
        self.assertLess(captions.index("दुकान बच गई"), captions.index("मीरा ने अगले"))
