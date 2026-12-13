import asyncio
import json
import os
import shutil
import unittest
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import AsyncMock, patch

from PIL import Image

import cinematic
import m2_render_upload as m2
import trial_pipeline as trials
from documentary_cards import SHORT_STORYBOARD_FILE
from test_visual_pacing import create_brand, create_voice
from visual_pacing import STORYBOARD_FILE, measure_speech, plan_visual_shots


def meera_episode():
    setup = "एक काल्पनिक मिसाल में, मीरा की दुकान का फ़ोन बजा। उसने काँपते हाथ से रिसीवर उठाया।"
    meera = "10 लाख! इतना पैसा... अब मैं इतनी जल्दी कहाँ से लाऊँ?"
    customer = "अपना खाता ज़रा खोलिए। शायद हमें कोई रास्ता दिख जाए।"
    landlord = "मकान मालिक ताला ठोक देगा! अगर कल तक पैसे नहीं आए तो?"
    scene = {
        "scene_id": 1, "chapter": "THE PHONE CALL", "visual_basis": "illustrative",
        "visual_prompt": "A shop with a worn counter and telephone, with Meera behind it", "character_ids": [],
        "image_file": "scene_001.jpg", "narration": " ".join((setup, meera, customer, landlord)),
        "micro_hook": {"beat_id": "landlord_line", "payoff_scene_id": 1},
        "beats": [
            {"beat_id": "setup", "speaker": "narrator", "text": setup, "pause_after_ms": 310},
            {"beat_id": "shock", "speaker": "meera", "text": meera, "performance_tags": ["shocked", "[Breathless]"],
             "mood": "tension", "inline_cues": [{"tag": "hold", "after": "10 लाख!", "duration_ms": 380}],
             "sfx_triggers": [{"kind": "boom_impact", "anchor": "10 लाख!", "duration_seconds": .5}]},
            {"beat_id": "customer_line", "speaker": "customer", "text": customer},
            {"beat_id": "landlord_line", "speaker": "landlord", "text": landlord, "performance_tags": ["scared"]},
        ],
        "shots": [
            {"shot_id": "shock_close", "beat_id": "shock", "anchor": "10 लाख!",
             "framing": "close_up", "visual_prompt": "Close shot of Meera holding the receiver in shock"},
            {"shot_id": "ledger", "beat_id": "customer_line", "anchor": "अपना खाता ज़रा",
             "framing": "detail", "visual_prompt": "Detail of an open ledger and a finger following a row"},
            {"shot_id": "door", "beat_id": "landlord_line", "anchor": "मकान मालिक ताला ठोक देगा!",
             "framing": "interaction", "visual_prompt": "A tight view of the locked metal shop door imagined by Meera"},
        ],
    }
    script = {"scenes": [scene], "opening_mode": "idea"}
    cinematic.finalize(script, {
        "meera": {"name": "मीरा", "role": "Shop owner", "voice_role": "female"},
        "customer": {"name": "ग्राहक", "role": "Customer", "voice_role": "male"},
        "landlord": {"name": "मकान मालिक", "role": "Landlord", "voice_role": "male_firm"},
    })
    return {"episode_id": "ep_meera_p1", "category": "Entrepreneurship", "book_title": "Shop Decisions", "script": script}


class CinematicContractTests(unittest.TestCase):
    def test_creative_categories_and_unknown_categories_have_guidance(self):
        profiles = ["Philosophical Fiction", "Entrepreneurship", "Productivity", "Critical Thinking",
                    "Personal Finance", "Biography", "Medical", "Science", "Folklore", "Relationships", "Other"]
        for category in profiles:
            with self.subTest(category=category):
                self.assertIn("90%", cinematic.guidance(category, outline=True))
        self.assertIn("qualifications", cinematic.category_style("Personal Finance"))
        self.assertIn("sourced", cinematic.category_style("Business History"))
        self.assertEqual(cinematic.category_style("Art & Other"), cinematic.category_style(None))

    def test_example_voice_requires_audible_setup_and_documentary_stays_narrated(self):
        script = meera_episode()["script"]
        scene = script["scenes"][0]
        actors = ["narrator", "meera", "customer", "landlord"]
        self.assertEqual([beat["speaker"] for beat in cinematic.scene_beats(script, scene)], actors)
        actor_line = scene["beats"][1]["text"]
        self.assertEqual(cinematic.scene_beats(script, scene, actor_line)[0]["speaker"], "narrator")
        without_setup = deepcopy(scene)
        without_setup["beats"].pop(0)
        without_setup["narration"] = " ".join(beat["text"] for beat in without_setup["beats"])
        self.assertEqual({beat["speaker"] for beat in cinematic.scene_beats(script, without_setup)}, {"narrator"})
        for category_mode, visual_basis in (("documented", "book_case"), ("idea", "metaphor")):
            with self.subTest(category_mode=category_mode, visual_basis=visual_basis):
                neutral = cinematic.scene_beats({**script, "opening_mode": category_mode},
                                                 {**scene, "visual_basis": visual_basis})
                self.assertEqual({beat["speaker"] for beat in neutral}, {"narrator"})
        fiction = cinematic.scene_beats({**script, "opening_mode": "fiction"},
                                         {**scene, "visual_basis": "fictional_scene"})
        self.assertEqual([beat["speaker"] for beat in fiction], actors)

    def test_editorial_edit_keeps_unchanged_turns_and_discards_a_stale_anchor(self):
        script = meera_episode()["script"]
        scene = script["scenes"][0]
        scene["narration"] = scene["narration"].replace("खाता", "पुराना हिसाब")
        self.assertFalse(cinematic.scene_beats(script, scene))
        cinematic.reconcile_scene(script, scene, {1})
        beats = cinematic.scene_beats(script, scene)
        self.assertEqual(" ".join(beat["text"] for beat in beats), scene["narration"])
        self.assertEqual([beat["speaker"] for beat in beats], ["narrator", "meera", "narrator", "landlord"])
        self.assertNotIn("ledger", {shot["shot_id"] for shot in scene["shots"]})

    def test_unframed_standalone_short_falls_back_to_the_episode_hook(self):
        script = meera_episode()["script"]
        excerpt = "अब मैं अपने किराए के इतने पैसे इतनी जल्दी कहाँ से लाऊँ?"
        framing = "एक काल्पनिक मिसाल में, मीरा ने खाली खाता देखा।"
        scenes = [{"scene_id": index, "narration": f"{framing} {excerpt}", "visual_basis": "illustrative"}
                  for index in range(1, 4)]
        script["scenes"] = scenes
        script["short_story"] = [{"scene_id": index, "narration": excerpt} for index in range(1, 4)]
        from short_story import validated_short_story
        self.assertEqual(len(validated_short_story(script)), 3)
        self.assertEqual(cinematic.short_story(script), [])
        script["short_story"] = [{"scene_id": scene["scene_id"], "narration": scene["narration"]} for scene in scenes]
        self.assertEqual(len(cinematic.short_story(script)), 3)

    def test_qualification_disables_acting_and_invalid_cues(self):
        script = meera_episode()["script"]
        scene = script["scenes"][0]
        scene["beats"][1]["purpose"] = "qualification"
        scene["micro_hook"]["beat_id"] = []
        cinematic.reconcile_scene(script, scene, {1})
        beat = cinematic.scene_beats(script, scene)[1]
        self.assertEqual((beat["speaker"], beat["mood"], beat["sfx_triggers"]), ("narrator", "quiet", []))
        self.assertEqual(scene["micro_hook"]["status"], "needs_editorial_review")
        self.assertEqual(cinematic.clean_narration("अभी नहीं! [dramatic pause] क्या करें?"), "अभी नहीं! क्या करें?")

    def test_long_and_short_voice_requests_are_stable_and_use_speaker_ids(self):
        episode = meera_episode()
        narrator_id = "A" * 20
        with patch.dict(os.environ, {"ELEVENLABS_CAST_VOICE_IDS": json.dumps({"female": "F" * 20, "customer": "C" * 20})}):
            for model in (m2.ELEVEN_FLASH, m2.ELEVEN_MULTILINGUAL, m2.ELEVEN_V3):
                with self.subTest(model=model):
                    tracks = m2.elevenlabs_audio_tracks(episode, narrator_id, model=model)
                    scene = next(iter(tracks.values()))
                    voices = [m2.elevenlabs_voice_request(payload, narrator_id)[1] for payload, _ in scene]
                    self.assertEqual(voices, ["A" * 20, "F" * 20, "F" * 20, "C" * 20, "A" * 20])
                    self.assertTrue(all(not key.startswith("_") for payload, _ in scene
                                        for key in m2.elevenlabs_voice_request(payload, narrator_id)[0]))
                    without_outro = m2.elevenlabs_audio_tracks(episode, narrator_id, model=model, include_outro=False)
                    self.assertEqual(list(tracks)[:2], list(without_outro))
                    parts = m2.elevenlabs_track_parts(scene, narrator_id, True)
                    edited = deepcopy(scene)
                    edited[2][0]["text"] += " अभी।"
                    newer = m2.elevenlabs_track_parts(edited, narrator_id, True)
                    self.assertEqual(len(parts.keys() & newer.keys()), len(parts) - 1)
            episode["youtube_upload"] = {"youtube_video_id": "existing", "cinematic_cast_voices": {"meera": "M" * 20}}
            self.assertEqual(m2.cinematic_cast_voices(episode, narrator_id)["meera"], "M" * 20)

    def test_unmeasured_and_protected_boundaries_do_not_cue_foley(self):
        scene = meera_episode()["script"]["scenes"][0]
        speech = measure_speech(scene["narration"], 23, [])
        beats = cinematic.scene_beats(meera_episode()["script"], scene)
        effects, _ = cinematic.timed_cues(beats, speech, [], lambda at, **_: at, scene_id=1)
        self.assertTrue(all(row["status"] == "skipped" for row in effects))
        cuts = cinematic.shot_cues(scene, speech, beats, [])
        shots = plan_visual_shots(scene, speech, 575, 25, cinematic_cuts=cuts)
        self.assertFalse(any(shot.intent and "asset_key" in shot.intent for shot in shots))

    def test_effect_layers_can_share_a_beat_and_protect_brand_audio(self):
        rows = [
            {"kind": kind, "status": "planned", "start_seconds": at, "duration_seconds": 1, "priority": priority}
            for kind, at, priority in (("boom_impact", 5, "reveal"), ("reverse_cymbal", 5, "reveal"),
                                       ("keys_drop", 5, "action"), ("rain", 5, "ambience"), ("paper_flip", 15, "action"))
        ]

        class Cache:
            def get(self, kind):
                return f"{kind}.wav", .8

        result = m2.select_cinematic_effects(rows, Cache(), occupied=[(14, 16)])
        self.assertEqual(len(result), 3)
        self.assertIn("chapter-transition", rows[-1]["reason"])
        self.assertEqual([row["status"] for row in rows], ["used", "skipped", "used", "used", "skipped"])

    def test_trial_scene_is_isolated_from_production_and_saves_both_edits(self):
        episode = {**meera_episode(), "episode_id": "ep_meera_p1", "generation_mode": "trial"}
        original = episode["script"]["scenes"][0]
        episode["script"]["scenes"].append({**original, "scene_id": 2})
        episode["script"]["thumbnail_image_file"] = "cover.jpg"

        def render(sample, audio, work_dir, *args, **kwargs):
            self.assertEqual([scene["scene_id"] for scene in sample["script"]["scenes"]], [2])
            self.assertEqual(audio, ["voice.wav"])
            self.assertTrue(kwargs["trial"])
            paths = [Path(work_dir, name) for name in ("episode.mp4", "captions.srt", STORYBOARD_FILE)]
            for path in paths:
                path.write_text("{}")
            return str(paths[0]), str(paths[1]), [], ""

        def short(sample, _, __, audio, cta, work_dir, *args, **kwargs):
            self.assertEqual(sample["script"]["scenes"][0]["scene_id"], 2)
            path = Path(work_dir, "short.mp4")
            path.write_bytes(b"video")
            Path(work_dir, SHORT_STORYBOARD_FILE).write_text("{}")
            return str(path)

        def upload(_, name, path, *__):
            return {"id": name, "md5Checksum": trials.review.file_digest(path)}

        with (
            patch.object(trials, "get_drive_service"),
            patch.object(trials, "trial_state", return_value=("root", "state", {})),
            patch.object(trials, "find_folder", side_effect=["trials", "trial-episode"]),
            patch.object(trials, "read_json", return_value=deepcopy(episode)),
            patch.object(trials, "get_or_create_folder", side_effect=["renders", "variant"]),
            patch.object(trials.review, "preview_source", return_value="source"),
            patch.object(trials, "list_file_metadata", return_value={}),
            patch.object(trials, "list_files_in_folder", return_value={}),
            patch.object(m2, "get_youtube_service") as youtube,
            patch.object(m2, "synthesize_episode", return_value=(["voice.wav", "cta.wav", "outro.wav"], "edge")) as tts,
            patch.object(m2, "prepare_render_assets", return_value=(None, None, ())),
            patch.object(m2, "render_long_video", side_effect=render),
            patch.object(m2, "build_vertical_short", side_effect=short),
            patch.object(m2, "build_noir_thumbnail", side_effect=lambda _, path, *args: Path(path).write_bytes(b"art")),
            patch.object(trials, "upload_review_asset", side_effect=upload) as upload_media,
            patch.object(trials, "upsert_json") as save,
        ):
            trials.render_trial(episode["episode_id"], "cards", 2)
        youtube.assert_not_called()
        self.assertEqual(tts.call_args.args[-1], "edge-tts")
        self.assertEqual({call.args[1] for call in upload_media.call_args_list}, {
            "episode.mp4", "short.mp4", "captions.srt", "thumbnail.jpg", STORYBOARD_FILE, SHORT_STORYBOARD_FILE,
        })
        self.assertEqual(save.call_args.args[1], "preview.json")
        self.assertEqual(save.call_args.args[2]["scene_id"], 2)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg and FFprobe required")
class CinematicRenderTests(unittest.TestCase):
    def test_encoded_long_and_vertical_share_performance_and_cues(self):
        episode = meera_episode()
        script = episode["script"]
        scene = script["scenes"][0]
        cache = {}

        class Foley:
            def get(self, kind):
                if kind not in cache:
                    from scene_sfx_synth import synthesize_effect
                    path = Path(root, f"{kind}.wav")
                    cache[kind] = str(path), synthesize_effect(kind, path)
                return cache[kind]

        async def fake_tts(words, path, *_args, **_kwargs):
            create_voice(path, 1, voiced=1.0 if words == "10 लाख!" else 3.25)

        with TemporaryDirectory() as root, patch.object(m2, "synthesize_text", AsyncMock(side_effect=fake_tts)) as synth:
            audio, cta, outro_audio = asyncio.run(m2.synthesize_cinematic_batch(script, {}, root, "edge"))
            rows = m2.read_performance(audio)
            self.assertEqual([row["speaker"] for row in rows], ["narrator", "meera", "meera", "customer", "landlord"])
            self.assertAlmostEqual(rows[2]["start_seconds"] - rows[1]["end_seconds"], .380, places=2)
            asyncio.run(m2.synthesize_cinematic_batch(script, {}, root, "edge"))
            self.assertEqual(synth.await_count, 9)  # Five cached turns, two uncached branding lines per run.
            self.assertGreater(m2.media_duration(outro_audio), 0)
            intro, outro = Path(root, "intro.mp4"), Path(root, "outro.mp4")
            create_brand(intro, "green", 3.2)
            create_brand(outro, "black", 2)
            img = Image.new("RGB", (1280, 720), "#a71828")
            img.save(Path(root, scene["image_file"]))
            Image.new("RGB", (1280, 720), "#1c78b0").save(Path(root, "door.jpg"))
            movie, captions, _, _ = m2.render_long_video(
                episode, [audio], root, str(intro), outro_path=str(outro), trial=True, sound_cache=Foley(),
                resolve_visuals=lambda _: {"1_door": "door.jpg"},
            )
            report = json.loads(Path(root, STORYBOARD_FILE).read_text())
            short = m2.build_vertical_short(episode, {}, None, [audio], cta, root, sound_cache=Foley())
            vertical = json.loads(Path(root, SHORT_STORYBOARD_FILE).read_text())
            self.assertGreater(m2.media_duration(movie), m2.media_duration(audio))
            self.assertGreater(m2.media_duration(short), 5)
            self.assertIn("10 लाख", Path(captions).read_text())
            for board in (report, vertical):
                with self.subTest(board=board["duration_seconds"]):
                    self.assertTrue(any(shot.get("beat_id") == "landlord_line" for shot in board["shots"]))
                    self.assertTrue(any(row["kind"] == "boom_impact" and row["status"] == "used"
                                        for row in board["sound_effects"]))
                    self.assertTrue(any(row["status"] in {"crossfade", "bed_dip"} for row in board["cinematic_music"]))
                    self.assertEqual(board["performance"][0]["measured_turns"][1]["voice_id"], "hi-IN-SwaraNeural")
