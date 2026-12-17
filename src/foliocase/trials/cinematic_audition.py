"""Render an isolated, playable example of the cinematic dialogue pipeline."""

import argparse
import asyncio
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from edge_tts.exceptions import EdgeTTSException
from PIL import Image, ImageDraw, ImageFont, ImageOps

from foliocase import REPO_ROOT
from foliocase.drafting import cinematic
from foliocase.services import cost_receipt as cost
from foliocase.video.documentary_cards import SHORT_STORYBOARD_FILE
from foliocase.video.media_tools import ffmpeg, measure_mix, media_duration
from foliocase.video.render_clips import normalize_brand_clip
from foliocase.video.render_long import render_long_video
from foliocase.video.render_shared import select_narrator_avatar
from foliocase.video.render_short import build_vertical_short
from foliocase.audio.scene_sfx import SceneSoundCache
from foliocase.audio.speech_pipeline import synthesize_episode, synthesize_performance, voice_run_details
from foliocase.audio.speech_tracks import episode_voice_config, performance_tracks
from foliocase.channel.brand_copy import ending_invitation
from foliocase.drafting.episode_length import episode_length_plan
from foliocase.video.narrator_avatar import ASSETS
from foliocase.publishing.production_review import story_scorecard
from foliocase.video.visual_pacing import STORYBOARD_FILE


def audition_episode(*, grounded=False):
    beats = [
        {"beat_id": "setup", "speaker": "narrator",
         "text": "एक काल्पनिक मिसाल में, मीरा की दुकान पर फ़ोन बजा। उधर से बस एक बात कही गई। आज ही पैसे देने होंगे।",
         "performance_tags": ["curious"], "pause_after_ms": 315,
         "sfx_triggers": [{"kind": "phone_ring", "anchor": "एक काल्पनिक मिसाल में", "duration_seconds": .85}]},
        {"beat_id": "shock", "speaker": "meera", "text": "दस लाख! और ये सब मुझे आज ही देने हैं?",
         "performance_tags": ["shocked"], "mood": "tension",
         "sfx_triggers": [{"kind": "boom_impact", "anchor": "दस लाख!", "duration_seconds": .55}]},
        {"beat_id": "ledger", "speaker": "meera", "text": "इतना पैसा... अब कैसे मैनेज करूँ इतने पैसे? कहाँ से लाऊँ?!",
         "performance_tags": ["breathless"],
         "inline_cues": [{"tag": "hold", "after": "अब कैसे मैनेज करूँ इतने पैसे?", "duration_ms": 380}]},
        {"beat_id": "fear", "speaker": "meera",
         "text": "मकान मालिक ताला ठोक देगा! दुकान बंद हुई तो घर कैसे चलेगा?",
         "performance_tags": ["scared"]},
        {"beat_id": "payoff", "speaker": "narrator",
         "text": "मीरा ने रजिस्टर खोला। दस लाख पूरे महीने का हिसाब था। आज की आख़िरी तारीख़ सिर्फ़ किराए की थी।",
         "performance_tags": ["reflective"], "mood": "reflective"},
    ]
    if grounded:
        # Use the same spoken lines and cast so the delivery can be compared directly.
        beats[0]["pause_after_ms"] = 430
        beats[1]["performance_tags"] = ["suspense"]
        beats[2]["performance_tags"] = ["suspense"]
    scene = {"scene_id": 1, "chapter": "मीरा की दुकान", "visual_basis": "illustrative",
             "image_file": "shop.jpg", "narration": " ".join(beat["text"] for beat in beats),
             "visual_prompt": "A fictional shop owner receives a tense call beside her ledger.", "beats": beats,
             "micro_hook": {"beat_id": "fear", "payoff_scene_id": 1}, "shots": [
                 {"shot_id": "reaction", "beat_id": "shock", "anchor": "दस लाख!", "framing": "close_up",
                  "visual_prompt": "Meera reacts in disbelief as she hears the quoted amount."},
                 {"shot_id": "passbook", "beat_id": "ledger", "anchor": "इतना पैसा...", "framing": "detail",
                  "visual_prompt": "A red amount in the shop owner's open accounting register."},
                 {"shot_id": "locked_door", "beat_id": "fear", "anchor": "मकान मालिक ताला ठोक देगा!",
                  "framing": "interaction", "visual_prompt": "An imagined lock on the closed shutters of Meera's shop."},
             ]}
    script = {"opening_mode": "idea", "scenes": [scene]}
    cinematic.finalize(script, {"meera": {"name": "मीरा", "role": "shop owner", "voice_role": "female"}})
    return {"episode_id": "ep_meera_audition_p1", "book_title": "Meera's Shop",
            "category": "Entrepreneurship", "script": script}


def audition_art(work_dir):
    with Image.open(ASSETS / "scene.webp") as scene:
        shop = ImageOps.fit(scene.convert("RGB"), (1280, 720))
    shop.save(work_dir / "shop.jpg")
    with Image.open(ASSETS / "female.webp") as portrait:
        person = ImageOps.fit(portrait.convert("RGBA"), (560, 720), centering=(.50, .35))
        reaction = shop.copy()
        reaction.paste(person, (190, 0), person)
        reaction.save(work_dir / "reaction.jpg")
    ledger = Image.new("RGB", (1280, 720), "#251c23")
    pen = ImageDraw.Draw(ledger)
    pen.rounded_rectangle((260, 140, 1020, 595), radius=18, fill="#efe1c4")
    for y in (255, 375, 485):
        pen.line((315, y, 965, y), fill="#a18a72", width=2)
    pen.text((640, 327), "₹10,00,000", anchor="mm", fill="#a22e38",
             font=ImageFont.truetype("DejaVuSans-Bold.ttf", 49))
    ledger.save(work_dir / "passbook.jpg")
    door = Image.new("RGB", (1280, 720), "#292331")
    pen = ImageDraw.Draw(door)
    for y in range(110, 660, 33):
        pen.rectangle((250, y, 1030, y + 27), fill="#4d4650", outline="#655766", width=2)
    pen.arc((573, 275, 707, 435), 180, 360, fill="#c5a774", width=16)
    pen.rounded_rectangle((553, 357, 727, 474), radius=18, fill="#a78349", outline="#dac495", width=4)
    pen.ellipse((628, 396, 652, 420), fill="#38303a")
    door.save(work_dir / "locked_door.jpg")
    return {f"1_{name}": f"{name}.jpg" for name in ("reaction", "passbook", "locked_door")}


def story_preview():
    def turn(beat_id, words, tone, *, speaker="narrator", pause=160, mood=None, sound=None):
        beat = {"beat_id": beat_id, "speaker": speaker, "text": words, "performance_tags": [tone],
                "pause_after_ms": pause, "mood": mood}
        if sound:
            kind, anchor, seconds = sound
            beat["sfx_triggers"] = [{"kind": kind, "anchor": anchor, "duration_seconds": seconds}]
        return beat

    opening = [
        turn("closing", "मीरा दुकान बंद करने ही वाली थी।", "calm"),
        turn("phone", "फ़ोन बजा।", "curious", sound=("phone_ring", "फ़ोन बजा", .65)),
        turn("request", "अमित को कल चालीस टिफ़िन चाहिए थे।", "curious"),
        turn("meera_reacts", "चालीस? मैं अकेली हूँ कल।", "shocked", speaker="meera"),
        turn("choice", "इतना बड़ा ऑर्डर उसे पहली बार मिला था। पर हामी भरे या फिर मना कर दे?", "suspense", pause=330),
        turn("bridge", "मीरा की उलझन मुझे The Mom Test की याद दिलाती है। ग्राहक से क्या पूछें, ताकि हमें उसकी असली ज़रूरत पता चले?", "calm"),
        turn("setup", "मीरा रोज़ अपने घर की रसोई से बारह टिफ़िन भेजती थी। कल के लिए वह अकेली थी। चालीस का सोचकर उसने एक पल के लिए फ़ोन कान से हटा लिया।", "reflective"),
    ]
    decision = [
        turn("ledger", "मीरा ने अपनी डायरी का पन्ना पलटा। फिर उसने अमित से पूछा कि पिछली बार खाने के लिए उन्होंने क्या किया था।", "curious",
             sound=("paper_flip", "मीरा ने अपनी डायरी का पन्ना पलटा", .42)),
        turn("detail", "अमित ने बताया कि पिछली बार पंद्रह डिब्बे बचे थे। इस बार भी बैठक दो हिस्सों में थी।", "calm"),
        turn("quiet", "एक पल के लिए दोनों चुप रहे। मीरा ने डायरी में दो खाने बनाए, एक सुबह के लिए और एक दोपहर के लिए।", "reflective", pause=340, mood="quiet"),
        turn("offer", "मैं सुबह बारह भेज सकती हूँ। दोपहर का खाना कैंटीन से मँगवा लो।", "tender", speaker="meera"),
    ]
    payoff = [
        turn("reply", "अमित मान गया। सुबह की बैठक में बारह लोग ही थे।", "tender"),
        turn("delivery", "अगली सुबह मीरा ने बारह टिफ़िन दरवाज़े तक पहुँचाए। एक भी डिब्बा वापस नहीं आया।", "tender", mood="reflective"),
        turn("relief", "चलो, अब आराम से चाय पीते हैं।", "tender", speaker="meera", pause=340,
             sound=("cup_set_down", "चलो, अब आराम से चाय पीते हैं", .19)),
        turn("answer", "उसने चालीस के लिए हामी नहीं भरी। एक सवाल पूछकर उसने उतना काम लिया, जितना उसे पूरा करना था और ग्राहक को चाहिए था।", "reflective"),
    ]
    chapters = ["THE PHONE CALL", "ONE BETTER QUESTION", "TWELVE TIFFINS"]
    summaries = [
        "दुकान समेटते वक्त मीरा को चालीस टिफ़िन का ऑर्डर मिलता है। वह रोज़ बारह बनाती है।",
        "मीरा पिछले ऑर्डर के बारे में पूछती है। पता चलता है कि बैठक दो हिस्सों में है और पिछली बार खाना बचा था।",
        "मीरा सिर्फ़ सुबह के बारह टिफ़िन लेती है। ग्राहक की ज़रूरत पूरी होती है और काम उसके बस में रहता है।",
    ]
    art = [
        ("shop.jpg", "A small neighbourhood shop with warm late-afternoon light and a ringing phone."),
        ("passbook.jpg", "A close-up of an open ledger on the counter with two blank columns."),
        ("delivery.jpg", "Stacked steel tiffins at the shop doorway in soft morning light."),
    ]
    scenes = []
    for index, (beats, chapter, (filename, prompt)) in enumerate(zip((opening, decision, payoff), chapters, art), 1):
        scenes.append({"scene_id": index, "chapter": chapter, "beats": beats, "image_file": filename,
                       "narration": " ".join(beat["text"] for beat in beats), "visual_prompt": prompt,
                       "visual_basis": "illustrative", "story_disclosure": "original_example",
                       "micro_hook": {"beat_id": beats[-1]["beat_id"], "payoff_scene_id": min(index + 1, 3)}})
    scenes[0]["hook_sentence_count"] = 7
    scenes[0]["shots"] = [{"shot_id": "reaction", "beat_id": "choice",
                           "anchor": "इतना बड़ा ऑर्डर उसे पहली बार मिला था", "framing": "close_up",
                           "visual_prompt": "Meera pauses with the phone beside the counter."}]
    scenes[1]["shots"] = [{"shot_id": "ledger", "beat_id": "quiet", "anchor": "एक पल के लिए दोनों चुप रहे",
                           "framing": "detail", "visual_prompt": "Two blank columns in the open diary."}]
    scenes[2]["shots"] = [{"shot_id": "tea", "beat_id": "relief", "anchor": "चलो, अब आराम से चाय पीते हैं",
                           "framing": "detail", "visual_prompt": "A cup of tea beside the twelve-tiffin delivery."}]
    spine = {"question": "इतना बड़ा ऑर्डर मिले तो मीरा हामी भरे या मना कर दे?",
             "handoff": "डायरी खुलने पर मीरा पहली बार पिछले ऑर्डर के बारे में पूछती है।",
             "answer": "वह पूरी हामी देने से पहले ग्राहक की ज़रूरत समझती है और बारह का काम लेती है।"}
    plan = episode_length_plan(1.5, len(scenes), "एक फ़ोन, एक सवाल और उसके सीधे नतीजे की कहानी।", story_first=True)
    outline = {
        "hook_strategy": "impossible_choice", "book_bridge": "theme_bridge", "story_spine": spine,
        "opening_hook": " ".join(beat["text"] for beat in opening[:5]),
        "viewer_question": spine["question"], "thumbnail_angle": "A stack of tiffins beside a ringing phone.",
        "target_minutes": plan["target_minutes"], "length_reason": plan["reason"],
        "scenes": [{"scene_id": idx, "chapter": chapter, "beat": summary}
                   for idx, (chapter, summary) in enumerate(zip(chapters, summaries), 1)],
    }
    script = {"story_first": True, "opening_mode": "idea", "scenes": scenes, "ending_invitation": "takeaway",
              "story_spine": spine, "hook_strategy": "impossible_choice", "book_bridge": "theme_bridge",
              "episode_length": plan,
              "short_story": [{"scene_id": scene_id, "narration": line} for scene_id, line in
                              ((1, opening[2]["text"] + " चालीस?"),
                               (2, decision[1]["text"]), (3, payoff[3]["text"]))]}
    cinematic.finalize(script, {
        "meera": {"name": "मीरा", "role": "टिफ़िन बनाती है", "voice_role": "female", "style": "warm"},
    })
    return {"episode_id": "ep_twelve_tiffins_preview", "book_title": "The Mom Test",
            "category": "Entrepreneurship", "script": script}, outline


def preview_art(work_dir, story_art=None, delivery_art=None):
    if story_art:
        with Image.open(story_art) as source:
            shop = ImageOps.fit(source.convert("RGB"), (1280, 720))
        shop.save(work_dir / "shop.jpg", quality=93)
        # Preserve the same face and set when the opening moves closer.
        ImageOps.fit(shop.crop((288, 28, 992, 656)), (1280, 720), centering=(.50, .34)).save(
            work_dir / "reaction.jpg", quality=90,
        )
    else:
        audition_art(work_dir)
    # Use a blank ledger for this story. Printed amounts belong only to the old audition.
    ledger = Image.new("RGB", (1280, 720), "#b7a186")
    pen = ImageDraw.Draw(ledger)
    pen.rounded_rectangle((240, 120, 1040, 614), radius=14, fill="#f3e4c5")
    pen.line((640, 132, 640, 598), fill="#977f6a", width=4)
    for row in range(185, 580, 48):
        pen.line((265, row, 1015, row), fill="#cfbaa1", width=2)
    ledger.save(work_dir / "passbook.jpg")
    food = Image.new("RGB", (1280, 720), "#e3c299")
    pen = ImageDraw.Draw(food)
    pen.rectangle((0, 460, 1280, 720), fill="#8f654a")
    for x, y in ((480, 365), (665, 315), (800, 395)):
        pen.rounded_rectangle((x - 86, y - 20, x + 86, y + 152), radius=18, fill="#a3b2b3", outline="#60787d", width=5)
        for edge in (31, 81, 133):
            pen.rounded_rectangle((x - 86, y + edge, x + 86, y + edge + 12), radius=4, fill="#d2dbd8")
        pen.arc((x - 34, y - 65, x + 34, y + 4), 180, 360, fill="#53686c", width=7)
    if delivery_art:
        with Image.open(delivery_art) as source:
            food = ImageOps.fit(source.convert("RGB"), (1280, 720))
    food.save(work_dir / "delivery.jpg", quality=92)
    tea = Image.new("RGB", (1280, 720), "#a47f60")
    pen = ImageDraw.Draw(tea)
    pen.ellipse((403, 420, 865, 610), fill="#d8d7b8")
    pen.ellipse((700, 302, 826, 448), outline="#efe4be", width=24)
    pen.rounded_rectangle((471, 258, 771, 527), radius=55, fill="#fff0bf")
    pen.ellipse((473, 232, 767, 322), fill="#66402d", outline="#fff0bf", width=12)
    tea.save(work_dir / "tea.jpg")
    return {"1_reaction": "reaction.jpg", "2_ledger": "passbook.jpg", "3_tea": "tea.jpg"}


def audition_readings(script, voice_cfg, directory, output):
    turns = performance_tracks(script)[0][:6]
    readings, unavailable = {}, {}
    for name, tones in {
        "restrained": ("calm", "calm", "calm", "curious", "reflective", "calm"),
        "expressive": ("calm", "curious", "curious", "shocked", "suspense", "calm"),
        "high-energy": ("curious", "breathless", "shocked", "scared", "scared", "curious"),
    }.items():
        beats = [{**beat, "performance_tags": [tone]} for beat, tone in zip(turns, tones, strict=True)]
        path = directory / f"{name}.wav"
        async def take():
            for seconds in (2, 5, None):
                try:
                    await synthesize_performance(beats, cinematic.safe_cast(script["cast"]),
                                                 voice_cfg, directory, path, "edge")
                    return
                except (EdgeTTSException, OSError, TimeoutError):
                    if seconds is None:
                        raise
                    await asyncio.sleep(seconds)

        try:
            asyncio.run(take())
        except (EdgeTTSException, OSError, TimeoutError) as error:
            unavailable[name] = {"status": "unavailable", "reason": type(error).__name__}
            continue
        measurements = measure_mix(path)
        level, peak = measurements.get("integrated_lufs"), measurements.get("true_peak_dbtp")
        if level is None or peak is None:
            unavailable[name] = {"status": "unavailable", "reason": "Loudness measurement failed"}
            continue
        readings[name] = (path, level, peak)
    target = min([-19.0, *(level - peak - 1.5 for _, level, peak in readings.values())])
    return {
        **unavailable,
        **{name: match_reading(path, output / f"reading-{name}.wav", target - level)
           for name, (path, level, _) in readings.items()},
    }


def match_reading(source, destination, gain):
    ffmpeg("-i", str(source), "-af", f"volume={gain:.3f}dB", str(destination))
    return {"duration_seconds": media_duration(destination), **measure_mix(destination)}


def render_story_preview(output, *, story_art=None, delivery_art=None):
    episode, outline = story_preview()
    script = episode["script"]
    scenes = script["scenes"]
    output.mkdir(parents=True, exist_ok=True)
    cost.bind(episode["episode_id"])
    with TemporaryDirectory(prefix="foliocase_story_preview_") as directory:
        work = Path(directory)
        voice_cfg = episode_voice_config(episode, {})
        paths, provider = synthesize_episode(scenes, voice_cfg, directory, 0, 0, "edge-tts",
                                             cinematic_script=script)
        episode["resolved_narration"] = voice_run_details(provider, voice_cfg, None)
        cta, outro, *short_voice = paths[len(scenes):]
        art = preview_art(work, story_art, delivery_art)
        foley = SceneSoundCache(None, None, work)
        runtime = {}
        long, captions, _, _ = render_long_video(
            episode, paths[:len(scenes)], directory,
            outro_path=str(REPO_ROOT / "output" / "foliocase-outro-clean.mp4"), outro_voice=outro,
            trial=True, duration_report=runtime, sound_cache=foley, resolve_visuals=lambda _: art,
        )
        short = build_vertical_short(episode, {}, None, paths[:len(scenes)], cta, directory,
                                     story_audio_paths=short_voice, sound_cache=foley)
        ffmpeg("-i", long, "-vn", "-c:a", "aac", "-b:a", "192k", str(output / "audio.m4a"))
        for name, source in {"episode.mp4": long, "short.mp4": short, "captions.srt": captions,
                             "short-captions.ass": work / "short_captions.ass", STORYBOARD_FILE: work / STORYBOARD_FILE,
                             SHORT_STORYBOARD_FILE: work / SHORT_STORYBOARD_FILE}.items():
            shutil.copyfile(source, output / name)
        long_board = json.loads((work / STORYBOARD_FILE).read_text())
        short_board = json.loads((work / SHORT_STORYBOARD_FILE).read_text())
        levels = {"long": measure_mix(long), "short": measure_mix(short)}
        readings = audition_readings(script, voice_cfg, work, output)
        metadata = {"voice": episode["resolved_narration"], "runtime": runtime, "audio_mix": levels,
                    "voice_audition": readings, "scorecard": story_scorecard(script, long_board, short_board),
                    "artwork": {"opening": Path(story_art).name if story_art else "bundled audition illustration",
                                "reaction": "crop of the same opening image" if story_art else "bundled portrait",
                                "delivery": Path(delivery_art).name if delivery_art else "local tiffin illustration",
                                "details": "original local illustrations for ledger and tea"}}
        for name, value in (("outline.json", outline), ("script.json", script), ("review.json", metadata)):
            (output / name).write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        plain = [f"## {scene['chapter']}\n\n" + "\n\n".join(
            f"**{script['cast'][beat['speaker']]['name']}** · {beat['text']}" for beat in scene["beats"])
                 for scene in scenes]
        plain.append("## आख़िरी आमंत्रण\n\n" + ending_invitation(script)[0])
        (output / "script.md").write_text("# बारह टिफ़िन\n\n" + "\n\n".join(plain) + "\n", encoding="utf-8")
    print(f"Story preview saved in {output}.")



def render_audition(output, *, grounded=False):
    episode = audition_episode(grounded=grounded)
    cost.bind(episode["episode_id"])
    script = episode["script"]
    with TemporaryDirectory(prefix="foliocase_meera_") as directory:
        work_dir = Path(directory)
        paths, provider = synthesize_episode(script["scenes"], {}, directory, 0, 0, "edge-tts", cinematic_script=script)
        audio, cta, outro_voice = paths
        episode["resolved_narration"] = {"provider": provider}
        avatar = select_narrator_avatar(provider, None, {}, cast_enabled=True)
        art = audition_art(work_dir)
        foley = SceneSoundCache(None, None, work_dir)
        intro = work_dir / "preview_intro.mp4"
        normalize_brand_clip(str(REPO_ROOT / "output" / "foliocase-intro.mp4"), str(intro))
        long, captions, _, _ = render_long_video(
            episode, [audio], directory, str(intro),
            outro_path=str(REPO_ROOT / "output" / "foliocase-outro-clean.mp4"), outro_voice=outro_voice,
            trial=True, narrator=avatar, sound_cache=foley, resolve_visuals=lambda _: art,
        )
        short = build_vertical_short(episode, {}, None, [audio], cta, directory, narrator=avatar, sound_cache=foley)
        output.mkdir(parents=True, exist_ok=True)
        for name, source in {"episode.mp4": long, "short.mp4": short, "captions.srt": captions, "dialogue.wav": audio,
                             STORYBOARD_FILE: work_dir / STORYBOARD_FILE,
                             SHORT_STORYBOARD_FILE: work_dir / SHORT_STORYBOARD_FILE}.items():
            shutil.copyfile(source, output / name)
        (output / "audition.json").write_text(json.dumps({
            "voice_provider": provider, "avatar_available": bool(avatar and avatar.enabled),
            "long_audio": measure_mix(long), "short_audio": measure_mix(short),
            **({"delivery": "grounded"} if grounded else {}),
        }, indent=2) + "\n", encoding="utf-8")
    print(f"Meera audition saved in {output}.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--grounded", action="store_true", help="Use restrained delivery on the same audition dialogue.")
    parser.add_argument("--story", action="store_true", help="Render the complete three-scene enhancement preview.")
    parser.add_argument("--story-art", type=Path, help="Use original opening artwork in the story preview.")
    parser.add_argument("--delivery-art", type=Path, help="Use original artwork for the delivery scene.")
    args = parser.parse_args()
    cost.start("m2", "trial")
    if args.story:
        render_story_preview(args.output, story_art=args.story_art, delivery_art=args.delivery_art)
    else:
        render_audition(args.output, grounded=args.grounded)
