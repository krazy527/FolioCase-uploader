# FolioCase narrator avatars

The scheduled M2 render uses **auto** to match the avatar to the recorded voice. Long and Short overlays hold the head and body in place and use local mouth, eye and brow changes for expression. Rhubarb provides the mouth cues at playback speed. Short transitions connect neighboring mouth shapes, and the clean speech level keeps the lips at rest in quiet gaps. In cinematic episodes, measured speaker turns determine when the portrait changes.

A brief open palm can emphasize a question or reveal. A light temple touch can accompany a longer reflective line. Gestures have a cooldown across the overlay. The renderer leaves short turns and silence free of gestures and keeps the mouth visible. If the optional lip-sync tool or overlay fails, M2 can still render the video.

For a manual M2 run, choose **auto**, **male**, **female**, or **off** under **Narrator avatar**. The matched avatar takes priority if the manual choice differs from the voice. M2 skips the avatar when the voice has no confirmed mapping. Set the Actions variable `FOLIOCASE_NARRATOR_AVATAR=off` to disable it on scheduled runs.

For custom voices, add `narrator_avatars` under `voice` in Drive's `FolioCase/state/brand.json`. Use the exact voice ID or the full custom Indic Parler description. For example, `"narrator_avatars": {"your-voice-id": "female"}`. The `gtts` key is available for the Hindi gTTS voice, which reports no speaker ID. Set it after listening to the fallback voice.

## Preview workflow

Run **M2 - Narrator Avatar Preview** manually in GitHub Actions. The demo alternates the male and female avatars over a short Hindi café story. To preview an existing ElevenLabs, Hugging Face, or other TTS track, supply its Google Drive file ID and select the matching avatar. The MP4 appears under **Artifacts**. A saved track uses the repository's existing Google Drive credentials.

The desktop preview can also render a local voice file with Pillow, FFmpeg, and [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync). The built-in Hindi demo uses eSpeak NG.

```bash
PYTHONPATH=src python -m foliocase.trials.narrator_preview --audio scene.wav --avatar male --side right
```

The preview samples up to 30 seconds. Rhubarb's phonetic recognizer supplies approximate mouth timing for Hindi or Hinglish. The four demo phrases show calm, curious, reveal, and reflective expressions.

## Original artwork

The original artwork and the gesture cutouts were generated with built-in ImageGen and exported as WebP. The avatar and gesture files preserve the generated alpha channel.

- [Male avatar](male.webp). One original adult Indian man in his mid-30s, medium brown skin, neatly brushed black hair, clean-shaven, with warm eye contact. Frontal, waist-up, eyes open and symmetrical, lips relaxed and closed for separate animation. Charcoal collared jacket, black shirt, muted crimson pocket detail. Premium literary-noir graphic novel, crisp ink contour, soft facial lighting, subtle red rim light. Transparent cutout with no props or text.
- [Female avatar](female.webp). One original adult Indian woman in her mid-30s, medium brown skin, black hair tied back, with warm eye contact. Frontal, waist-up, eyes open and symmetrical, lips relaxed and closed for separate animation. Charcoal collared jacket, ochre-brown top, wine-red fabric accent. Premium literary-noir graphic novel, crisp ink contour, soft facial lighting, subtle red rim light. Transparent cutout with no props or text.
- [Café backdrop](scene.webp). Widescreen graphic-novel still of a business idea conversation in a dark Indian café at blue hour. The table, notebook, two figures and warm lamp are on the left. Muted teal, charcoal and amber with hints of red. The bottom-right area stays dim and clear for the narrator. Full bleed with no text or watermark.
- Hand poses for the [male open palm](male-palm.webp), [male temple touch](male-think.webp), [female open palm](female-palm.webp), and [female temple touch](female-think.webp). The prompt asked for transparent forearm cutouts matching each reference portrait's skin tone, charcoal blazer, subtle red rim light, and ink illustration. The hand positions were a relaxed open palm near the chest and a two-finger touch at the temple.
