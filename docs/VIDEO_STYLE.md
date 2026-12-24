# Video style: image, 2.5D and (later) video

Design for choosing how an episode's picture is made. Status on 24 December 2026: **planned**. Only the one-scene
[layered prototype](OPERATIONS.md#layered-25d-prototype) exists; every production render still uses the image style.
This document is the reference for building it in phases; [STATUS](STATUS.md) records what has shipped.

## Contents

1. [Summary](#1-summary)
2. [Choosing the style](#2-choosing-the-style)
3. [Depth parallax: any image](#3-depth-parallax-any-image)
4. [Layered: Story Bible episodes](#4-layered-story-bible-episodes)
5. [Parallel rendering and sync](#5-parallel-rendering-and-sync)
6. [Workflows](#6-workflows)
7. [Fingerprints, receipts and the storyboard](#7-fingerprints-receipts-and-the-storyboard)
8. [Portal](#8-portal)
9. [Infrastructure and licences](#9-infrastructure-and-licences)
10. [Rollout](#10-rollout)
11. [Testing and acceptance](#11-testing-and-acceptance)
12. [Risks and open questions](#12-risks-and-open-questions)

## 1. Summary

| Style | What the viewer sees | Needs | Status |
| --- | --- | --- | --- |
| `image` | Each shot is one still image with a slow push or pan, as today (`scene_picture_filter` in `video/render_clips.py`). | Scene images | In production; default for Story Bible fiction |
| `2.5d`: depth parallax | The same still, split into near, middle and far layers that move at different speeds as the camera moves, with rain, dust, lamp flicker or fog where the scene calls for it. Characters do not move on their own. | Scene images and a depth model | Planned; **default for book episodes** |
| `2.5d`: layered | Characters are separate cutouts on an empty location plate. They breathe, blink, change expression with the story, lip-sync their own dialogue, gesture, and react to story sounds. The camera frames the speaker. | A Story Bible, approved character sheets and location plates | Planned (prototype only) |
| `video` | AI image-to-video clips. | A provider evaluation and cost model | Later; shown in the portal as *Coming later* |

**Unchanged in every style:**
- corner labels, including the typewriter labels, the chapter card and the ending card
- captions, the narrator avatar (books) and character voices
- story sounds, music, the mix and loudness mastering
- Shorts packaging and thumbnails
- the release rules: exact preview approval, reuse of a saved YouTube ID, and Long before Short

Only the picture under these layers changes. Sound is never split or re-timed by the picture work.

**Which 2.5D mode a scene gets:**

```text
style = episode.video_style
        or (channel video_style_fiction if the episode has a Story Bible else channel video_style_books)
        (defaults: books "2.5d", fiction "image")
if style == "image":                                   image
elif Story Bible and approved layered assets cover the scene:
                                                       layered
elif the depth engine is available:                    depth
else:                                                  image   (reason recorded)
```

Each scene, and each shot within it, records the mode actually used and, on a fallback, why.

## 2. Choosing the style

### Channel defaults

Two channel defaults in `brand.json` → `content`, one per kind of episode:

| Setting | Applies to | Default | Why |
| --- | --- | --- | --- |
| `video_style_books` | Episodes without a Story Bible: book episodes, explainers, poetry, sound-format JSON | `"2.5d"` (depth parallax) | Depth parallax needs no new art and no approval, so every book episode gets it automatically |
| `video_style_fiction` | Episodes with a Story Bible | `"image"` | Layered needs sheets, plates and Cast approval, so the creator turns it on when ready |

- Each takes `"image"` or `"2.5d"`.
- Set in **Channel settings → Images → Video style**, with one select per kind. Each select shows *Image*, *2.5D*
  and *Video (coming later, disabled)*.
- The portal rejects any other value, as it does for the other content fields.
- Files: `web/lib/channel-profile.ts` (defaults and validation) and `web/app/channel/page.tsx`.
- **Before the depth engine ships, "2.5d" renders as image** (the resolver falls back), so the books default is
  safe to set from the first phase.

**Pinned at the first preview.** The resolved style is written to `episode.json` (`video_style`) when the episode's
first Drive Preview is made. So changing a channel default later never invalidates an approved preview. To move a
pinned episode to another style, use the Buffer override; it then needs a new preview. Episodes whose preview was
approved before this feature keep their image preview.

### Episode override

`episode.json` → `video_style`: `"image"` or `"2.5d"`; when it is absent, the channel default applies.
- Set in **Buffer** with a *Video style* select (*Channel default*, *Image*, *2.5D*) next to the shot-lock controls,
  saved by a new `setVideoStyle` action in `web/app/api/drive/route.ts` (same pattern as `setShotLocks`).
- Use it to try 2.5D on one episode before switching the channel.
- Changing it changes the preview fingerprint, so the episode needs a new Drive Preview before release.

### Resolver

New module `src/foliocase/video/video_style.py`:

- `video_style(episode, brand)` returns `"image"` or `"2.5d"`: the episode's own (or pinned) value first, then the
  channel default for its kind.
- `picture_mode(script, scene, layered_assets, engines)` returns `"layered"`, `"depth"` or `"image"` with a reason,
  following the rule in the [summary](#1-summary).
  - Layered needs the scene's `location_id` plate and an approved sheet for every character in `character_ids`.
  - Any missing piece sends the scene to depth.
- Trial renders use image or depth only. Trial art is drawn separately, so it has no approved layered assets.

## 3. Depth parallax: any image

Works for every episode, including book episodes, older flat scene images and sound-format JSON imports. No new
image is generated.

### Depth and layers

1. **Depth map.**
   - Model: Depth Anything V2 **Small**, run with `onnxruntime` on the CPU at about 518 px. This takes roughly one to
     two seconds per image on a runner.
   - Each map is cached in the episode's Drive folder as `layers/depth_<image md5>.png`. A re-render, a retry or a
     shard reuses it.
2. **Split.** Depth quantiles divide the image into near, middle and far layers with feathered masks: a Gaussian blur
   on the mask edge, so hair and shoulders blend.
3. **Fill behind.** The area a near layer covers is filled in the layer behind it with OpenCV inpainting (Telea) on
   the slightly dilated mask. When the camera moves, the revealed edge shows plausible background, not a hole.
4. **Cache.** The prepared layers sit next to the depth map, keyed by the image hash and the engine version.

### Motion

- **Camera:** each shot keeps today's editing feel. Push or pull and pan direction follow `scene_motion` and the
  alternation in `render_scene_clip` (`zoom_in` per scene, close-up and detail framing).
- **Parallax:** each layer moves by its depth factor (far about 0.35, middle 0.7, near 1.0 of the camera move).
- **Halo guard:** relative layer displacement is capped at about 2.5% of the frame width. Halos (smeared edges around
  people) grow with displacement, so moves stay gentle. A frame check can lower the cap for a scene that shows
  tearing.
- **Cards:** documentary card shots stay fixed, as today.

### Atmosphere

Rules in `video/motion/atmosphere.py`, chosen from scene data:

| Overlay | Triggered by (Hindi or English keywords, location `visual_anchor` and `rules`, timeline label, scene mood) |
| --- | --- |
| Rain on glass or in the air | बारिश, rain, monsoon, storm |
| Dust motes in light | old house, shop, library, attic, धूप, dust |
| Lamp, diya or candle flicker | दीया, मोमबत्ती, lamp, candle, lantern, night interiors |
| Fog or haze | कोहरा, fog, mist, ghat at dawn, eerie mood |
| Vignette | always, strength by mood (eerie and tense stronger) |

The rain, dust and vignette code moves from `trials/layered_prototype.py` into this module. Every random pattern is
seeded by the episode and scene, so a re-render produces the same frames.

### Limits

- No lip sync, blinking or expressions: faces in a painted still are not animated, because warping painted faces
  looks wrong.
- Very busy images (crowds, foliage) can show edge artefacts; the scene can fall back to image.

## 4. Layered: Story Bible episodes

For fiction imported from JSON or written from a brief with a Story Bible. The data needed is already in
`episode.json`:

| Layered needs | Where it comes from |
| --- | --- |
| Who the character is | `story_bible.characters`: `appearance_lock`, age band, wardrobe; the approved cast portrait |
| Where the scene is | `story_bible.world.locations` (`visual_anchor`, `rules`), the scene's `location_id`, the world period |
| Who is in the scene | the scene's `character_ids` |
| Face and condition | `character_states` (`emotion`, `wardrobe`, `condition`) |
| Who speaks when | `dialogue_turns` and the measured speaker turns of the voice |
| Framing and action | `shot_plan` (`framing`, `action`, anchors) |
| Moments | story sounds (`room`, `climax`) in `directions` |

Re-importing the JSON is not needed. New JSON can also carry the staging fields below, so no guessing is needed.

### Staging: which poses and expressions each story needs

Instead of a fixed set, each episode gets exactly the poses and expressions its scenes use. AI decides this
up front.

**Vocabulary** (fixed, so the code can draw and check it):

| Kind | Values |
| --- | --- |
| Pose | `standing`, `seated`, `gesturing` (pointing or explaining), `walking`, `kneeling`, `lying`, `holding` (an object in hand), `hands_raised` (clap, surrender, celebration), `arms_crossed`, `looking_back` |
| Expression | `calm`, `curious`, `surprised`, `thoughtful`, `tense` (worried or scared), `warm` (tender or happy), `sad`, `angry` |
| Facing | `left`, `right`, `camera` |

Expressions are drawn procedurally on the face, so any number costs no extra image. They reuse the narrator
avatar's expressions under plainer names: `surprised` is `reveal`, `thoughtful` is `reflective`, `warm` is `tender`.
The avatar tables gain `sad` and `angry`. Each pose costs one sheet image.

**New episodes: in the JSON.** Two optional fields, validated against the vocabulary and the scene's cast:
- `character_states[].expression`: one expression next to the free-text `emotion`.
- `shot_plan[].staging`: `[{"character_id", "pose", "facing"}]` for the characters visible in that shot.

Files to update:
- `drafting/story_bible.py` (validation)
- `web/lib/story-bible-check.ts` and `web/lib/episode-import.ts` (checks)
- `web/lib/episode-examples.ts` and the generated `docs/story-ai-prompt.txt` (the AI prompt asks for them)
- `drafting/story_writer.py` (briefs written by M1 fill them too)

**Existing episodes: one staging pass.** New module `drafting/staging.py`:
1. One Gemini text request per episode reads every scene: narration, `character_ids`, `character_states`, and the
   `action` and `framing` of each `shot_plan` entry. It returns the same `staging` and `expression` fields.
2. A validator checks the IDs and vocabulary, as the visual prompt review does; one retry on an invalid answer.
3. The result is pinned in `script.staging` with its source (`authored`, `ai` or `rules`), so a retry never
   re-asks.
4. Without a Gemini key, or on failure, keyword rules fill it: बैठ/sit → seated, इशारा/point → gesturing, ताली/clap
   → hands_raised, रो/cry → sad, and so on. Unknown cases become `standing` and `calm`.

It runs once, in M1, when layered assets are first prepared, either for a new episode after the cast gate or from
*Prepare 2.5D assets*.

**What the staging decides:**
- **Sheets to draw:** for each character, the union of the poses it uses, at most 6, ordered by how often each is
  used. A pose used once that would exceed the cap falls back to depth parallax for that shot.
- **Compositor choices:** the pose, facing and expression for each character in each shot.
- **Wardrobe changes:** a `character_states.wardrobe` that differs from the character's usual clothes is flagged per
  scene (see [not in the first version](#not-in-the-first-version)).

The Cast tab shows the staging per character (poses with their counts, expressions) next to the sheets, so the editor
sees why each sheet exists.

### Assets (M1)

New module `src/foliocase/artwork/layered_assets.py`, called from `pipeline/buffer_workflow.py` after the cast gate
when the resolved style is 2.5D and the script has a Story Bible.

**Character sheets**
- **Poses:** the poses the [staging](#staging-which-poses-and-expressions-each-story-needs) needs, at most six per
  character, all three-quarter view facing right.
- **Generation:** the existing provider path (`generate_picture` and `save_picture` in `artwork/artwork_assets.py`),
  with the approved portrait as the identity reference (`references_for`). The prompt combines `appearance_lock`, the
  usual wardrobe, a plain flat background and the episode's style lock.
- **Cutout:** the background is removed with ISNet (or u²-net-p) through `onnxruntime`. The mirror image gives the
  facing-left view.
- **Face points:** OpenCV YuNet gives the eyes and mouth corners; the brows are estimated from the eye spacing. They
  are saved as a JSON sidecar per sheet.
- **Expressions and mouths:** procedural, reusing the narrator avatar posing (`pose_eyes`, `pose_mouth`,
  `posed_sprite` in `video/narrator_avatar.py`). These functions take a landmark object instead of the fixed avatar
  tables. The two existing avatars keep byte-identical frames (`AVATAR_EDIT_VERSION` unchanged).

**Location plates**
- One empty 16:9 plate per location, from `visual_anchor`, the world period and the style lock, with "no people" in
  the prompt.
- Time of day (day, dusk, night from `time_id`) is a colour grade, not another image.
- Each plate gets a depth map, so it has parallax behind the characters.

**Checks and storage**
- The image check (`artwork/image_qa.py`) runs with asset kinds `sheet` and `plate`, using the asset budget:
  - sheet: one person, the requested pose, face visible, plain background, no lettering
  - plate: no people, matches the location and period
  - a failed asset is regenerated once
- Files go to a Drive `layers/` folder: sheets (PNG with alpha), landmark JSON, plates and plate depth maps.
  `script.layered_assets` lists them with a fingerprint.

**Size:** a Teesri Thaap-size cast (about four characters with 3–5 poses each, six locations) needs about 18–26
images, fewer than drawing a new image for every shot.

### Approval (Buffer → Cast)

- The Cast tab gains a **2.5D sheets and plates** section next to the portraits. Each asset has *Retake* (a new
  seed, at most 9 per asset), and the section has *Approve 2.5D assets*.
- The decision is saved as `layers_decision.json`: approved, fingerprint, retakes. Files: `artwork/cast_gate.py`,
  `web/lib/cast-approval.ts`, `web/components/cast-review-panel.tsx`, and new `approveLayers` and `retakeLayer`
  actions in the drive route.
- **New episodes:** M1 waits for this approval before finishing the scene art, the same way it waits for portrait
  approval.
- **Episodes already in Buffer:** **Prepare 2.5D assets** in Buffer dispatches M1 with `refresh_episode=<id>` and
  `refresh_asset=layers`. Until the assets are approved, M2 renders those scenes with depth parallax, and the preview
  warns `layered_assets_not_approved`.

### Compositor (M2)

New module `src/foliocase/video/motion/layered.py`, built from the prototype. For each shot:

- **Slots:**
  - one character: about a third from the left, facing the middle
  - two characters: facing each other; the left one uses the right-facing sheet, the right one the mirrored sheet
  - three characters: two depths, the back row smaller
- **Plate:** the scene's `location_id`, graded by `time_id`.
- **Framing** from the shot intent:
  - `wide`: the full plate, characters about 55% of the frame height
  - `interaction`: framed between the two speakers
  - `close_up`: on the speaker's face, using the landmarks
  - `detail`: depth parallax of the scene's own image, since props are not layered yet
- **Pose and facing:** from `script.staging` for that shot; a pose without an approved sheet sends the shot to
  depth parallax.
- **Expression:** from `script.staging` (`character_states[].expression`), drawn procedurally; a story sound can
  briefly override it with `surprised`.
- **Speech:**
  - The speaker comes from the measured performance turns.
  - Mouth shapes come from Rhubarb cues on the scene's audio (M2 already installs Rhubarb), or follow the speech
    level when Rhubarb is unavailable, as in the prototype.
  - During narrator lines the characters stay idle and listening.
- **Moments:**
  - A story sound triggers a short reaction expression and a small camera jolt; a climax triggers a stronger one.
  - Blinks are staggered, and breathing is subtle.
- **Integration:** characters are tinted to the plate's mean colour and get a soft contact shadow, so they sit in the
  room rather than on it (the prototype's `scene_grade`).
- **Camera and atmosphere:** shared with depth parallax.

### Not in the first version

- **Wardrobe:**
  - Until wardrobe variants exist, a scene where staging flags a different wardrobe for a visible character renders
    that scene with depth parallax. The scene's own image was drawn with the right clothes, so the viewer never sees
    wrong clothes.
  - The storyboard records the reason.
- **Props:** detail shots of props use depth parallax of the scene image.
- **Series:** sheets are reused across episodes later, like series portraits are today.
- **Short:** a layered vertical Short (re-laid-out characters, not a crop). Shorts use depth parallax until then.

**Order after the first version: the layered Short first, then wardrobe variants.**
- Every episode has a Short, and it is the first thing most new viewers see, so it reaches the most viewers.
- Wardrobe changes affect only some scenes of some stories, and the depth-parallax rule above already keeps them
  correct in the meantime.

## 5. Parallel rendering and sync

A 12-minute 2.5D episode is about 18,000 frames. At the 27 ms a frame the prototype measured on a runner, one
process needs about 8 minutes. Layered scenes cost more, and the M2 render job already does voice, mix, captions
and upload within 90 minutes. The picture work is therefore split across parallel jobs, like the HF voice shards,
without splitting the sound.

### Plan once, render many, merge once

```text
voice jobs (ElevenLabs / HF shards)
        │  voice tracks and word timing in Drive
        ▼
motion-plan job ── motion_plan.json (exact frames per shot, modes, camera, turns, mouth cues, sound times)
        │
        ├── motion shard 1 ─┐
        ├── motion shard 2 ─┤  silent picture-only scene clips in Drive, named by plan digest
        ├── …               │
        └── motion shard N ─┘
        ▼
render job (existing) ── downloads clips, checks them, renders everything else exactly as today
```

1. **Plan (one job).** After the voice tracks exist, the plan job runs the same planning code the render job uses.
   - Inputs:
     - speech measurement (`measure_speech`, pauses, provider word timing)
     - narration pace
     - `plan_visual_shots`
     - saved shot locks (`locked_plan`)
     - pool art
     - the hook bumper cut
     - story-sound rows
   - It writes `motion_plan.json` to the episode folder. Per scene:
     - every shot's start and end frame at 25 fps
     - framing, intent and the picture mode
     - camera parameters
     - speaker turns and mouth cues
     - story-sound times
     - input asset hashes
   - The plan fingerprint covers the script, the voice track digests, asset hashes, shot locks, pace and the engine
     version.
   - Refactor so planning has one source: the part of `render_long_video` that builds `visual_shots` and `pictures`
     becomes a function shared by the plan job and the render job.
2. **Shards (N jobs).** A matrix of `FOLIOCASE_MOTION_SHARDS` jobs (allowed 4, 8, 12 or 16; default 8).
   - **Balance:** scenes are spread by frame count with the greedy method of `hf_voice_batches`
     (`audio/voice_prefetch.py`). The largest scene goes to the least loaded shard.
   - **Work:** each shard renders its scenes as silent, picture-only clips at 1280×720, 25 fps, yuv420p, using all of
     its CPU cores (a process pool over shots).
   - **Names:** each clip is named by the digest of its plan entry, the asset hashes and the engine version, and
     uploaded under `motion/<plan fingerprint>/` in the episode folder. A rerun skips clips that already exist.
   - **Failure:** shards run with `continue-on-error`; a failed shard never blocks the release.
3. **Merge (the existing render job).** It reads `motion_plan.json`, recomputes the plan fingerprint from its own
   inputs, and downloads matching clips.
   - Each clip is passed to `render_scene_clip` as one of the `motion_clips`. The clip replaces the zoom filter for
     that shot; labels, chapter card, avatar, fades and audio are applied on top exactly as now.
   - The Short is rendered here as well (about 1,400 frames); its motion clips replace `render_vertical_silent_clip`
     for its still shots.
   - Music, effects, the mix and loudness mastering stay in this single job.

### Why sound and picture stay in sync

- **Audio is never split.** Shards produce silent picture only. All audio work stays in one job, as today.
- **Timing comes from one plan.** Shards never measure audio or choose cuts themselves. Every frame count is fixed
  in the plan.
- **Checks before use.** The merge job checks each clip with ffprobe:
  - frame count equal to the plan
  - 1280×720, 25 fps and yuv420p
  - a matching plan fingerprint

  Mismatched or missing clips are not used.
- **Deterministic frames.** Rain, dust and blink patterns are seeded per episode and scene; nothing depends on the
  wall clock. A re-rendered clip is identical to the one it replaces.
- **Stale plans are ignored.** If the voice, script, shot locks or assets changed after planning, the fingerprints
  differ. The render job then plans and renders locally, the same as when no shard ran.
- **Never a stalled release.**
  - A missing or failed clip is rendered in the merge job when time allows.
  - Otherwise that scene falls back to depth or image, with the reason in the storyboard and preview.

### When shards are skipped

- The style is `image`, since nothing is rendered ahead.
- Voices are synthesized inside the render job (local Edge or local Indic fallback), so there is nothing to plan
  earlier.
- The episode is short (under about 3 minutes of 2.5D frames).

In these cases the render job renders motion clips itself, with a process pool over all of its cores.

### Cost and limits

| Item | Estimate |
| --- | --- |
| Frames in a 12-minute episode | about 18,000 |
| One process at 27–40 ms a frame | about 8–12 minutes |
| 8 shards (about 2,250 frames each, about 4 cores per public-repo runner) | about 1 minute of rendering per shard, plus 1–2 minutes of setup |
| 16 shards | under a minute of rendering per shard; setup dominates |

**This repository is public.**
- Standard GitHub-hosted runners are free with unlimited minutes for public repositories, so the number of shards
  costs nothing. Use 8 by default and up to 16 for long episodes.
- The real limits:
  - **Concurrent jobs:** about 20 on the free plan. Shards start after the HF voice shards finish, so 16 fits.
  - **Drive storage:** each episode's clips take about 100–300 MB. The render job deletes `motion/<plan
    fingerprint>/` after a successful upload and keeps only the current plan's clips while an episode is in Buffer.
  - **Public logs and artifacts:** anyone can read the job logs and download the artifacts of a public repository.
    - Shard logs print only scene numbers, frame counts and timings, never narration text or titles.
    - Motion clips go to Drive, not to artifacts.
    - Secrets stay masked as usual.
- The model download is cached with `actions/cache`, so setup stays short after the first run.

## 6. Workflows

**M2 (`.github/workflows/m2_render_upload.yml`)**
- New `motion-plan` job:
  - runs after the voice jobs, only when the resolved style is 2.5D
  - outputs the shard count
- New `motion-shards` job:
  - matrix over the shard numbers, `max-parallel` equal to the shard count, `continue-on-error`
  - installs FFmpeg, fonts, the motion models (cached) and the Python dependencies
- The render job needs both and tolerates their failure.
- New repository variable `FOLIOCASE_MOTION_SHARDS` (default 8, up to 16; free on a public repository).

**M1 (`.github/workflows/m1_write_buffer.yml`)**
- `refresh_asset` gains the option `layers`.
- The art step installs the background-removal and face models when the style is 2.5D.

**Shared**
- `scripts/install_motion_models.sh` downloads each model from its public source with a pinned SHA-256, as
  `scripts/install_rhubarb.sh` does.
- `actions/cache` keyed on the script's hash keeps the models between runs.
- The code finds them through `FOLIOCASE_MOTION_MODELS`. If they are missing, scenes fall back with a reason.

## 7. Fingerprints, receipts and the storyboard

- **Preview fingerprint** (`publishing/production_review.preview_source`):
  - it adds `video_style` only when the style is not `image`, so every existing image preview keeps its fingerprint
  - for layered scenes, the `layers/` files join `episode_images`, so a retaken sheet invalidates the preview
  - voice cache keys and the runtime fingerprint are unchanged
- **Storyboard:**
  - every shot records `picture_mode` (`layered`, `depth`, `image`) and, on a fallback, `picture_fallback_reason`
  - the storyboard also records the plan fingerprint and which clips came from shards
- **Preview metadata and upload receipt:** they record `video_style` and the count of shots per mode.
- **Cost receipt:** counts layered art separately from scene art; shard minutes appear in the Actions usage.

## 8. Portal

| Place | Change |
| --- | --- |
| Channel settings → Images | *Video style* for book episodes (default 2.5D) and for Story Bible fiction (default Image): Image, 2.5D, Video (coming later, disabled), with a short explanation of each |
| Buffer | *Video style* override per episode; *Prepare 2.5D assets* for Story Bible episodes |
| Buffer → Cast | *2.5D sheets and plates*: the staging per character (poses and counts, expressions), preview, retake, approve |
| Preview panel | The style used and a per-mode summary with fallback reasons (for example "Scene 4: depth, layered assets not approved") |

## 9. Infrastructure and licences

**Python dependencies** (`requirements.txt`): `onnxruntime`, `numpy`, `opencv-python-headless`.

**Models:** each licence must be checked for commercial YouTube use before adoption.

| Use | Model | Licence to verify |
| --- | --- | --- |
| Depth | Depth Anything V2 **Small** (ONNX) | Apache-2.0 for Small; the Base and Large models are non-commercial, so they are excluded |
| Background removal | ISNet general, or u²-net-p as a lighter fallback | Apache-2.0 |
| Face points | OpenCV YuNet | Apache-2.0 / MIT (OpenCV Zoo) |
| Lip sync | Rhubarb Lip Sync (already used) | MIT |
| Hole filling | OpenCV inpainting (Telea) | Apache-2.0 |

If a licence does not fit, choose an alternative before that phase ships (for example MiDaS small for depth).

**CPU only:** no GPU is assumed anywhere.

## 10. Rollout

Each phase can be released on its own; 2.5D falls back to image until the next phase lands.

| Phase | Delivers |
| --- | --- |
| 1. Setting and hook | The two channel defaults (books 2.5D, fiction image), the episode override and pinning, resolver, portal fields, fingerprint and receipts, the `motion_clips` hook in `render_scene_clip` and the Short. 2.5D still renders as image. |
| 2. Depth parallax | Depth engine, atmosphere, model script and cache, Long and Short motion clips. Works on every existing episode. |
| 3. Parallel shards | Shared planning function, `motion_plan.json`, the shard matrix and the merge checks. Can land together with phase 2. |
| 4. Layered assets | The staging fields in the JSON and AI prompt, the one-time staging pass, sheets from the staging, plates, face points, image checks, Cast approval, `refresh_asset=layers`, the narrator avatar landmark refactor. |
| 5. Layered compositor | Slots, framing, poses, expressions, lip sync, reactions, grading; pilot on one imported Story Bible episode. |
| 6. Layered Short | Characters re-laid out in the vertical frame instead of a crop. |
| 7. Wardrobe variants | Extra sheets for the clothes a scene's staging flags; those scenes stop falling back to depth. |
| Later | Props, series reuse of sheets, and the `video` style. |

Following the [quality plan](QUALITY_PLAN.md), compare one book episode in image and in depth parallax on the
scorecard soon after phase 2, to confirm the books default; pilot one Story Bible episode in layered before turning on
the fiction default.

## 11. Testing and acceptance

**Unit tests**
- Resolver precedence (episode or pinned value, then the channel default for the episode's kind), the defaults
  (books 2.5D, fiction image), pinning at the first preview, and validation; `video` rejected.
- Staging: JSON fields validated against the vocabulary and the shot's cast; the AI pass validated, retried once and
  pinned; the keyword fallback; pose union and the six-pose cap; a flagged wardrobe sends the scene to depth.
- Preview fingerprint unchanged for `image`, changed for `2.5d` and by a retaken layered asset.
- Depth split and inpainting on a synthetic depth map, with the model mocked (CI downloads no model); the parallax
  cap; atmosphere rule selection.
- Sheet and plate review rows, fingerprint and retakes; expression and pose keyword maps; slot layout for one, two
  and three characters.
- Narrator avatar frames byte-identical after the landmark refactor.
- Shard balancing by frame count; plan fingerprint changes with the voice, shot locks, assets and engine version.

**Encoded tests (FFmpeg 7+)**
- A two-scene Long in 2.5D (mocked depth) has the same duration, audio offset, labels and chapter card as image
  mode.
- A layered scene built from the `assets/narrator_preview` avatars (known landmarks) moves the mouth only during the
  speaker's turn.
- A Short shot renders its exact frame count.
- Sync checks:
  - clip frame counts equal the plan
  - a merge with one shard's clips missing renders those scenes locally
  - a clip with a wrong frame count is rejected
  - a stale plan is ignored
- Each fallback (models missing, assets unapproved) renders and records its reason.

**Workflow and portal**
- An M1 flow test: a Story Bible episode waits for layered approval, continues after it, and a retake changes only
  that asset.
- Web tests for the settings select, the Buffer override action, the Cast section and the preview summary; then
  typecheck, lint and build.
- Both launchers still start: `python src/m1_write_buffer.py` and `python src/m2_render_upload.py`.

**Live pilot checklist**
- Depth: halos and tearing on faces and hair, gentle enough camera, atmosphere that fits the scene.
- Layered: identity matches the portrait in every pose, lip sync on character lines, expressions follow the story,
  characters sit in the plate.
- Sync: the narration and story sounds land on the right picture moments from the first scene to the last.
- Runner: wall time with 8 shards, Actions minutes used, layered art count in the cost receipt.

## 12. Risks and open questions

| Risk | Mitigation |
| --- | --- |
| A model licence does not allow commercial use | Verify before each phase; alternatives listed in [section 9](#9-infrastructure-and-licences) |
| A character looks different across poses | The approved portrait as reference, the image check, and Cast approval with retakes |
| Halos around people in depth parallax | Displacement cap, feathered masks, inpainting, and image fallback per scene |
| Actions minutes on a private repository | 8 shards by default; shards only for 2.5D; cached models |
| Cloudflare free-tier image limits | About 18 layered images per episode; reuse across series later |
| Clothes or props that change within the story | Recorded in the storyboard; wardrobe variants and prop layers are later phases |
| Painted-face animation in depth mode | Deliberately not done; faces animate only in layered mode |

**Decided** (24 December 2026):
- **Books default:** book episodes default to 2.5D (depth parallax); Story Bible fiction defaults to image until
  layered is turned on.
- **Poses and expressions:** each story's poses and expressions come from staging, written in new JSON and filled
  once by AI for existing episodes. There is no fixed set.
- **Order:** the layered Short comes before wardrobe variants; scenes with changed clothes use depth parallax until
  then.

Still to learn from the pilot:
- How strong the depth parallax should be by default before halos show on typical book art.
- Whether six poses per character is the right cap.
