"""Render an isolated, playable example of the cinematic dialogue pipeline."""

import argparse
import json
import shutil
from pathlib import Path
from tempfile import TemporaryDirectory

from PIL import Image, ImageDraw, ImageFont, ImageOps

import cinematic
import cost_receipt as cost
from documentary_cards import SHORT_STORYBOARD_FILE
from m2_render_upload import (
    SceneSoundCache, build_vertical_short, measure_mix, render_long_video, select_narrator_avatar, synthesize_episode,
)
from narrator_avatar import ASSETS
from visual_pacing import STORYBOARD_FILE


REPO = Path(__file__).resolve().parents[1]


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
        long, captions, _, _ = render_long_video(
            episode, [audio], directory, str(REPO / "output" / "foliocase-intro.mp4"),
            outro_path=str(REPO / "output" / "foliocase-outro-clean.mp4"), outro_voice=outro_voice,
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
    args = parser.parse_args()
    cost.start("m2", "trial")
    render_audition(args.output, grounded=args.grounded)
