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

from foliocase.drafting import cinematic
from foliocase.editorial import editorial_review
from foliocase.pipeline import render_workflow
from foliocase.audio.media_mix import long_cinematic_effect_limit
from foliocase.audio import speech_pipeline
from foliocase.audio import speech_tracks
from foliocase.pipeline import m2_render_upload as m2
from foliocase.trials import trial_pipeline as trials
from foliocase.trials.cinematic_audition import audition_episode
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.video.narrator_avatar import NarratorAvatar, avatar_frames
from test_visual_pacing import create_brand, create_voice
from foliocase.video.visual_pacing import STORYBOARD_FILE, SpeechTiming, measure_speech, plan_visual_shots, shot_target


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
    def test_dictionary_preserves_original_cinematic_pause_and_effect_anchors(self):
        episode = meera_episode()
        script = episode["script"]
        original = speech_tracks.performance_tracks(script)[0]
        script["scenes"][0]["voice_dictionary"] = {"10": "दस"}
        beats = speech_tracks.performance_tracks(script)[0]
        parts = list(speech_tracks.performance_units(beats))
        self.assertEqual([part for part, _ in parts], cinematic.units(original))
        unit, spoken = next((part, spoken) for part, spoken in parts if part["text"] == "10 लाख!")
        self.assertEqual((spoken, unit["pause_ms"]), ("दस लाख!", 380))
        self.assertEqual(beats[1]["sfx_triggers"][0]["anchor"], "10 लाख!")
        tracks = speech_pipeline.elevenlabs_audio_tracks(episode, "actor")
        request = next(row for row, _ in next(iter(tracks.values())) if row["_performance"]["text"] == "10 लाख!")
        self.assertIn("दस लाख!", request["text"])

    def test_cold_open_projects_only_the_opening_narrator_turn(self):
        episode = audition_episode()
        script = episode["script"]
        scene = script["scenes"][0]
        beats = m2.performance_tracks(script)[0]
        units = cinematic.units(beats)
        original = cinematic.units(cinematic.scene_beats(script, scene))
        self.assertEqual(units[0]["tone"], m2.COLD_OPEN_TONE)
        self.assertEqual([unit for unit in units if unit["speaker"] == "meera"],
                         [unit for unit in original if unit["speaker"] == "meera"])
        _, lines = m2.sentence_delivery(scene["narration"], scene, opening=True)
        self.assertEqual(lines[0][1], m2.COLD_OPEN_TONE)
        self.assertNotIn(m2.COLD_OPEN_TONE, [tone for _, tone in lines[2:]])
        v3 = m2.elevenlabs_performance(scene["narration"], scene, m2.ELEVEN_V3, opening=True)
        self.assertTrue(v3[0][0]["text"].startswith("[excited]"))

    def test_emotional_delivery_is_stronger_than_calm_without_lifting_every_line(self):
        narration = "वह दुकान के बाहर कुछ देर तक चुपचाप खड़ी रही। अब उसे सच जानना था और उसे आज ही फैसला करना था।"
        scene = {
            "narration": narration,
            "chapter_delivery": "calm",
            "line_delivery": [{"start": "अब उसे सच जानना था", "tone": "urgent", "sentences": 1}],
        }
        calm, urgent = m2.elevenlabs_performance(narration, scene, m2.ELEVEN_MULTILINGUAL)
        calm_settings = calm[0]["voice_settings"]
        urgent_settings = urgent[0]["voice_settings"]
        self.assertEqual(calm_settings, m2.multilingual_settings("calm", "calm"))
        self.assertGreaterEqual(m2.DELIVERY["urgent"].style, .50)
        self.assertGreater(urgent_settings["style"], calm_settings["style"])
        self.assertLess(urgent_settings["stability"], calm_settings["stability"])
        flash, = m2.elevenlabs_performance(narration, scene, m2.ELEVEN_FLASH)[1:]
        self.assertLess(flash[0]["voice_settings"]["stability"], calm_settings["stability"])
        v3, = m2.elevenlabs_performance(narration, scene, m2.ELEVEN_V3)
        self.assertLess(v3[0]["voice_settings"]["stability"], calm_settings["stability"])
        self.assertEqual(m2.edge_delivery_voice_settings("+0%", "+0Hz", "urgent"), ("+10%", "+3Hz"))
        self.assertEqual(
            m2.edge_delivery_voice_settings("+0%", "+0Hz", "calm"),
            ("+0%", "+0Hz"),
        )
        self.assertEqual(m2.EDGE_HINT_TONES[m2.INDIC_LINE_STYLES["reveal"]], "reveal")

    def test_captions_remain_in_order_with_turn_and_pause_boundaries(self):
        sentences = ["दुकान पर फ़ोन बजा।", "दस लाख देने हैं।", "अब क्या होगा?"]
        speech = SpeechTiming(sentences, {2: 4, 0: 0, 1: 2}, [], 6, [], frozenset())
        cues = list(speech.captions(0, 3, 0, 6))
        self.assertEqual([cue.text for cue in cues], sentences)
        self.assertTrue(all(before.end <= after.start for before, after in zip(cues, cues[1:])))

    def test_dialogue_inset_only_shows_narrator_and_leaves_cards_clear(self):
        script = audition_episode()["script"]
        narrator = NarratorAvatar("male", m2.NARRATOR_AVATARS_BY_VOICE)
        rows = [
            {"speaker": "narrator", "voice_id": "hi-IN-MadhurNeural", "tone": "curious",
             "start_seconds": 0, "end_seconds": 2},
            {"speaker": "meera", "voice_id": "hi-IN-SwaraNeural", "tone": "urgent",
             "start_seconds": 2.3, "end_seconds": 5},
            {"speaker": "meera", "voice_id": "unknown", "tone": "tense",
             "start_seconds": 5.3, "end_seconds": 6.1},
            {"speaker": "narrator", "intended_speaker": "meera", "voice_id": "hi-IN-MadhurNeural", "tone": "calm",
             "start_seconds": 6.2, "end_seconds": 8},
            {"speaker": "narrator", "voice_id": "hi-IN-MadhurNeural", "tone": "calm",
             "start_seconds": 8.3, "end_seconds": 9.5},
            {"speaker": "narrator", "voice_id": "hi-IN-MadhurNeural", "tone": "calm",
             "start_seconds": 9.8, "end_seconds": 11},
        ]
        shots, labels = m2.dialogue_edit(rows, script, narrator, 11, blocked=[(.75, 1.25)])
        self.assertEqual([(shot.end, shot.avatar) for shot in shots], [
            (.75, "male"), (1.25, None), (2, "male"), (2.3, None), (5, None),
            (5.3, None), (6.1, None), (6.2, None), (8, None), (8.3, None),
            (9.5, "male"), (9.8, "male"), (11, "male"),
        ])
        self.assertEqual([(row["text"], row["start_seconds"], row["end_seconds"]) for row in labels],
                         [("सूत्रधार", 0, .75), ("सूत्रधार", 8.3, 9.5)])
        self.assertTrue(all(row["corner"] == "speaker_right" for row in labels))
        sample = list(avatar_frames(shots, [0], ["A"], size=(90, 90), fps=2))
        self.assertTrue(any(sample[1][3::4]))
        self.assertFalse(any(sample[2][3::4]))
        self.assertTrue(all(not any(frame[3::4]) for frame in sample[4:17]))
        self.assertTrue(any(sample[17][3::4]))
        held, = [shot for shot in shots if not shot.speaking and shot.avatar == "male"]
        self.assertEqual(held.end, 9.8)
        self.assertEqual(m2.dialogue_edit([rows[3]], script, narrator, 8), ([], []))

    def test_meera_audition_uses_the_exact_performed_line_and_image_anchors(self):
        script = audition_episode()["script"]
        scene = script["scenes"][0]
        units = cinematic.units(cinematic.scene_beats(script, scene))
        opening = next(unit for unit in units if "अब कैसे मैनेज करूँ इतने पैसे?" in unit["text"])
        following = units[units.index(opening) + 1]
        self.assertEqual((opening["speaker"], opening["tone"], opening["pause_ms"]), ("meera", "urgent", 380))
        self.assertEqual(following["text"], "कहाँ से लाऊँ?!")
        self.assertEqual([shot["shot_id"] for shot in scene["shots"]], ["reaction", "passbook", "locked_door"])
        beats = cinematic.scene_beats(script, scene)
        timings = measure_speech(scene["narration"], 33.35, [])
        intents = cinematic.shot_intents(scene, beats)
        # Match the pacing of the live voice with three comfortably separated authored cuts.
        cues = [(at, "measured_turn", shot) for at, shot in zip([9.26, 13.43, 18.62], intents, strict=True)]
        shots = plan_visual_shots(scene, timings, 838, 25, opening=True, cinematic_cuts=cues)
        self.assertEqual([shot.intent["shot_id"] for shot in shots if shot.intent],
                         ["reaction", "passbook", "locked_door"])

    def test_six_authored_visual_beats_are_retained_per_scene(self):
        beats = [
            {"beat_id": f"beat_{index}", "text": f"वह हर रोज़ नया कदम {index} उठाती है।"}
            for index in range(1, 8)
        ]
        scene = {
            "scene_id": 1,
            "shots": [
                {"shot_id": f"shot_{index}", "beat_id": f"beat_{index}", "anchor": f"नया कदम {index}",
                 "framing": "detail", "visual_prompt": f"A distinct close detail of story action {index}"}
                for index in range(1, 8)
            ],
        }
        self.assertEqual(len(cinematic.shot_intents(scene, beats)), 6)

    def test_grounded_audition_preserves_the_cast_and_spoken_lines(self):
        original = audition_episode()["script"]
        grounded = audition_episode(grounded=True)["script"]
        self.assertEqual(original["cast"], grounded["cast"])
        before, after = original["scenes"][0], grounded["scenes"][0]
        self.assertEqual(before["narration"], after["narration"])
        self.assertEqual(before["shots"], after["shots"])
        units = cinematic.units(cinematic.scene_beats(grounded, after))
        self.assertEqual((units[0]["speaker"], units[0]["tone"], units[0]["pause_ms"]), ("narrator", "curious", 430))
        reaction = next(unit for unit in units if "अब कैसे मैनेज" in unit["text"])
        self.assertEqual((reaction["speaker"], reaction["tone"], reaction["pause_ms"]), ("meera", "tense", 380))

    def test_delivery_findings_stay_advisory_even_with_a_tone_only_scene(self):
        finding = {"scene_id": 1, "kind": "delivery", "severity": "blocker", "issue": "The cue is too sharp.",
                   "suggested_fix": "Audition measured emphasis on the deadline.", "evidence": {"status": "not_applicable"}}
        issues = editorial_review.normalize_issues({"issues": [finding]}, [])
        self.assertEqual(issues[0]["severity"], "minor")
        self.assertEqual(editorial_review.select_revision_scenes(issues), [])
        self.assertFalse(editorial_review.review_needs_decision({"status": "reviewed", "issues": issues}))

    def test_chapter_relief_slows_the_cut_and_supplies_a_resting_mood(self):
        script = audition_episode()["script"]
        scene = script["scenes"][0]
        scene["emotion_phase"] = "relief"
        for beat in scene["beats"]:
            beat["mood"] = None
        cinematic.reconcile_scene(script, scene, {1})
        self.assertEqual(scene["beats"][0]["mood"], "reflective")
        self.assertGreater(shot_target(scene, False), shot_target({**scene, "emotion_phase": "peak"}, False))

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
        from foliocase.drafting.short_story import validated_short_story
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
        firm_voice = "R" * 20
        catalog = [{"voice_ref": firm_voice, "casting_enabled": True, "language": "hi-IN", "roles": ["male_firm"]}]
        with (
            patch.dict(m2.CATALOG["elevenlabs"], {"voices": catalog}),
            patch.dict(os.environ, {"ELEVENLABS_CAST_VOICE_IDS": json.dumps({"female": "F" * 20, "customer": "C" * 20})}),
        ):
            for model in (m2.ELEVEN_FLASH, m2.ELEVEN_MULTILINGUAL, m2.ELEVEN_V3):
                with self.subTest(model=model):
                    tracks = m2.elevenlabs_audio_tracks(episode, narrator_id, model=model)
                    scene = next(iter(tracks.values()))
                    voices = [m2.elevenlabs_voice_request(payload, narrator_id)[1] for payload, _ in scene]
                    self.assertEqual(voices, [narrator_id, "F" * 20, "F" * 20, "C" * 20, firm_voice])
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

    def test_catalog_matches_age_and_style_after_an_explicit_cast_override(self):
        episode = meera_episode()
        cast = episode["script"]["cast"]
        cast["meera"].update(perceived_age="older_adult", style="firm")
        self.assertEqual(cinematic.safe_cast(cast)["meera"]["perceived_age"], "older_adult")
        base = {"casting_enabled": True, "language": "hi-IN", "roles": ["female"]}
        voices = [
            {**base, "voice_ref": "Y" * 20, "perceived_age": "young_adult"},
            {**base, "voice_ref": "O" * 20, "perceived_age": "older_adult", "style": "firm"},
        ]
        with patch.dict(m2.CATALOG["elevenlabs"], {"voices": voices}):
            with patch.dict(os.environ, {"ELEVENLABS_CAST_VOICE_IDS": "{}"}):
                resolved = m2.cinematic_cast_voices(episode, "N" * 20)
                self.assertEqual(resolved["meera"], "O" * 20)
                self.assertEqual(resolved["customer"], "N" * 20)
            with patch.dict(os.environ, {"ELEVENLABS_CAST_VOICE_IDS": json.dumps({"meera": "X" * 20})}):
                self.assertEqual(m2.cinematic_cast_voices(episode, "N" * 20)["meera"], "X" * 20)

    def test_edge_retry_keeps_the_saved_cast_and_narrator_settings(self):
        episode = meera_episode()
        initial = m2.episode_voice_config(episode, {})
        saved = initial["episode_edge_cast"]
        self.assertEqual(saved["meera"]["voice_id"], "hi-IN-SwaraNeural")
        self.assertNotEqual(saved["customer"]["pitch"], saved["landlord"]["pitch"])
        episode["youtube_upload"] = {"youtube_video_id": "long", "narration": {"long": {"edge_cast": saved}}}
        character_voice = m2.character_voice

        def guard_edge(provider, actor, **kwargs):
            self.assertNotEqual(provider, "edge", "recatalogued a saved Edge cast")
            return character_voice(provider, actor, **kwargs)

        with patch.object(speech_tracks, "character_voice", side_effect=guard_edge):
            resumed = m2.episode_voice_config(episode, {"voice_id": "different", "rate": "+0%"})
        self.assertEqual(resumed["episode_edge_cast"], saved)
        self.assertEqual(resumed["voice_id"], saved["narrator"]["voice_id"])

    def test_indic_hf_tracks_change_only_for_cast_audio_and_keep_the_saved_cast(self):
        episode = meera_episode()
        script = episode["script"]
        initial = m2.episode_voice_config(episode, {})
        resolved = initial["episode_indic_cast"]
        self.assertEqual({key: voice["voice_ref"] for key, voice in resolved.items()},
                         {"narrator": "Rohit", "meera": "Divya", "customer": "Aman", "landlord": "Aman"})
        with_aman = m2.episode_voice_config(episode, {"indic_description": "Aman speaks Hindi."})
        self.assertEqual(with_aman["episode_indic_cast"]["landlord"]["voice_ref"], "Rohit")
        new = list(m2.hf_audio_tracks(script, initial))
        episode["youtube_upload"] = {"youtube_video_id": "long", "voice_provider": "indic"}
        legacy = m2.episode_voice_config(episode, {})
        self.assertEqual({voice["voice_ref"] for voice in legacy["episode_indic_cast"].values()}, {"Rohit"})
        old = list(m2.hf_audio_tracks(script, legacy))
        self.assertNotEqual(new[0], old[0])
        self.assertEqual(new[1:], old[1:])

        episode["youtube_upload"]["narration"] = {"long": {"indic_cast": resolved,
            "narrator_settings": {"indic_description": resolved["narrator"]["description"]}}}
        resumed = m2.episode_voice_config(episode, {"indic_description": "Aman speaks Hindi."})
        self.assertEqual(resumed["episode_indic_cast"], resolved)
        self.assertEqual(resumed["indic_description"], resolved["narrator"]["description"])
        short_resume = list(m2.hf_audio_tracks(script, resumed, include_outro=False))
        self.assertEqual(short_resume, new[:2])

    def test_indic_local_worker_passes_named_voices_and_preserves_dialogue_pauses(self):
        episode = meera_episode()
        script = episode["script"]
        config = m2.episode_voice_config(episode, {"indic_description": "Rohit speaks slowly in Hindi."})
        track = next(iter(m2.hf_audio_tracks(script, config).values()))[:4]
        beats = m2.performance_tracks(script, True)[0]

        async def fake_tts(_words, path, voice, provider, *_args, **_kwargs):
            self.assertEqual(provider, "indic")
            create_voice(path, 1, voiced=1)

        payload = {"texts": [track], "voice": config, "performances": [beats], "cast": script["cast"]}
        with TemporaryDirectory() as directory, patch.object(speech_pipeline, "synthesize_text", side_effect=fake_tts) as synth:
            asyncio.run(m2.run_indic_worker(payload, directory))
            turns = m2.read_performance(Path(directory, "voice_001.wav"))
        self.assertEqual([row["voice_id"] for row in turns], ["Rohit", "Divya", "Divya", "Aman", "Aman"])
        self.assertEqual([call.args[2]["indic_description"].split()[0] for call in synth.call_args_list],
                         ["Rohit", "Divya", "Divya", "Aman", "Aman"])
        self.assertAlmostEqual(turns[2]["start_seconds"] - turns[1]["end_seconds"], .380, places=2)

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

    def test_long_effect_budget_scales_and_keeps_all_32_eligible_cues_at_nine_minutes(self):
        for minutes, cap in ((1, 12), (8, 35), (9, 40), (12, 55), (12.5, 68), (13, 80), (20, 80)):
            with self.subTest(minutes=minutes):
                self.assertEqual(long_cinematic_effect_limit(minutes * 60), cap)

        class Cache:
            def get(self, kind):
                return f"{kind}.wav", 1

        rows = [
            {"kind": "door_close", "status": "planned", "start_seconds": index * 15,
             "duration_seconds": 1, "priority": "action"}
            for index in range(32)
        ]
        effects = m2.select_cinematic_effects(rows, Cache(), limit=long_cinematic_effect_limit(9 * 60))
        self.assertEqual(len(effects), 32)
        self.assertTrue(all(row["status"] == "used" for row in rows))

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
            patch.object(render_workflow, "get_youtube_service") as youtube,
            patch.object(trials, "synthesize_episode", return_value=(["voice.wav", "cta.wav", "outro.wav"], "edge")) as tts,
            patch.object(trials, "prepare_render_assets", return_value=(None, None, ())),
            patch.object(trials, "render_long_video", side_effect=render),
            patch.object(trials, "build_vertical_short", side_effect=short),
            patch.object(trials, "build_noir_thumbnail", side_effect=lambda _, path, *args: Path(path).write_bytes(b"art")),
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
                    from foliocase.audio.scene_sfx_synth import synthesize_effect
                    path = Path(root, f"{kind}.wav")
                    cache[kind] = str(path), synthesize_effect(kind, path)
                return cache[kind]

        async def fake_tts(words, path, *_args, **_kwargs):
            create_voice(path, 1, voiced=1.0 if words == "10 लाख!" else 3.25)

        with (
            TemporaryDirectory() as root,
            patch.object(speech_pipeline, "synthesize_text", AsyncMock(side_effect=fake_tts)) as synth,
            patch("foliocase.video.narrator_avatar.mouth_cues", return_value=([0], ["D"])),
        ):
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
            narrator = NarratorAvatar("male", m2.NARRATOR_AVATARS_BY_VOICE)
            movie, captions, _, _ = m2.render_long_video(
                episode, [audio], root, str(intro), outro_path=str(outro), trial=True, sound_cache=Foley(), narrator=narrator,
                resolve_visuals=lambda _: {"1_door": "door.jpg"},
            )
            report = json.loads(Path(root, STORYBOARD_FILE).read_text())
            short = m2.build_vertical_short(episode, {}, None, [audio], cta, root, sound_cache=Foley(), narrator=narrator)
            vertical = json.loads(Path(root, SHORT_STORYBOARD_FILE).read_text())
            self.assertGreater(m2.media_duration(movie), m2.media_duration(audio))
            self.assertGreater(m2.media_duration(short), 5)
            self.assertIn("10 लाख", Path(captions).read_text())
            self.assertEqual(report["avatar_scene_ids"], [1])
            self.assertTrue(vertical["avatar_composited"])
            for board in (report, vertical):
                with self.subTest(board=board["duration_seconds"]):
                    self.assertTrue(any(shot.get("beat_id") == "landlord_line" for shot in board["shots"]))
                    self.assertTrue(any(row["kind"] == "boom_impact" and row["status"] == "used"
                                        for row in board["sound_effects"]))
                    self.assertTrue(any(row["status"] in {"crossfade", "bed_dip"} for row in board["cinematic_music"]))
                    meera = board["performance"][0]["measured_turns"][1]
                    self.assertEqual((meera["speaker"], meera["voice_id"]), ("meera", "hi-IN-SwaraNeural"))
                    self.assertEqual([row["text"] for row in board["speaker_labels"]], ["सूत्रधार"])
                    self.assertLessEqual(board["speaker_labels"][0]["end_seconds"], meera["start_seconds"])
