# Video style: Image, 2.5D and Video (TakeLab)

Design for choosing how an episode's picture is made. Status on 24 December 2026: phases 1–3 are **implemented**
(the setting, depth parallax for the Long and the Short, and parallel render shards). Layered characters (phases 4–7)
are planned; only the one-scene [layered prototype](OPERATIONS.md#layered-25d-prototype) exists. This document is
the reference for every phase; [STATUS](STATUS.md) records what has shipped.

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
| `image` | Each shot is one still image with a slow push or pan, as today (`scene_picture_filter` in `video/render_clips.py`). | Scene images | In production; default for Story Bible fiction and for every episode previewed before this feature |
| `2.5d`: depth parallax | The same still, split into near, middle and far layers that move at different speeds as the camera moves, with rain, dust, lamp flicker or fog where the scene calls for it. Characters do not move on their own. | Scene images and a depth model | Implemented; **default for new book episodes** |
| `2.5d`: layered | Characters are separate cutouts on an empty location plate. They breathe, blink, change expression with the story, lip-sync their own dialogue, gesture, and react to story sounds. The camera frames the speaker. | A Story Bible, approved character sheets and location plates | Planned (prototype only) |
| `video` | Hosted AI image-to-video clips in the selected Long scene. | Modal motion model and Gemini review | Opt-in pilot, with [hosted setup and Drive Preview approval](takelab/README.md#use-takelab-on-the-daily-m2-schedule) |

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
elif style == "video":                                 hosted TakeLab preview for one Long scene
elif Story Bible and approved layered assets cover the scene:
                                                       layered   (phase 5; not built yet)
elif the depth engine is available:                    depth
else:                                                  image   (reason recorded)
```

Each shot records the mode actually used (`picture_mode` in the storyboards) and, on a fallback, why.

## 2. Choosing the style

### Channel defaults

Two channel defaults in `brand.json` → `content`, one per kind of episode:

| Setting | Applies to | Default | Why |
| --- | --- | --- | --- |
| `video_style_books` | Episodes without a Story Bible: book episodes, explainers, poetry, sound-format JSON | `"2.5d"` (depth parallax) | Depth parallax needs no new art and no approval, so every book episode gets it automatically |
| `video_style_fiction` | Episodes with a Story Bible | `"image"` | Layered needs sheets, plates and Cast approval, so the creator turns it on when ready |

- Each takes `"image"` or `"2.5d"`.
- Set in **Channel settings → Images → Video style**, with one select per kind. Each select shows *Image*, *2.5D*
  and *Video (TakeLab)*. Video uses the configured cloud motion profile.
- The portal rejects any other value, as it does for the other content fields.
- Files: `web/lib/channel-profile.ts` (defaults and validation) and `web/app/channel/page.tsx`.
- When the depth engine is unavailable on a runner (dependencies or model missing), "2.5d" renders as image and the
  preview says why, so the books default never blocks a release.

**Pinned at the first preview.** M2 writes the channel default into `episode.json` (`video_style`) before the
first preview's fingerprint: in `pending_review` (the production-review job and review runs), or in
`settle_video_style` (`pipeline/render_workflow.py`) for a direct release without review. So changing a
channel default later never invalidates an approved preview. Nothing is pinned once a preview exists or a release has
started (a saved YouTube ID, an approval or a Short status). An unpinned episode resolves to `image`, so episodes
previewed before this feature keep their fingerprint and their still images. To move a pinned episode to another
style, use the Buffer override; it then needs a new preview.

### Episode override

`episode.json` → `video_style`: `"image"`, `"2.5d"` or `"video"`. When it is absent, the channel default is pinned at the
first preview.
- Set in **Buffer** with a *Video style* select next to the shot-lock controls. An unpinned episode shows *Channel
  default · set at first preview*. Choosing a style pins it. The `setVideoStyle` action in
  `web/app/api/drive/route.ts` saves it (`web/lib/video-style.ts`) and refuses once a release has started.
- Use it to try 2.5D on one episode before switching the channel.
- Changing it changes the preview fingerprint, so the episode needs a new Drive Preview before release.

### Resolver

`src/foliocase/video/video_style.py`:

- `video_style(episode)` returns the pinned value, or `"image"` for an unpinned episode.
- `channel_default(episode, brand)` returns the channel's value for the episode's kind (Story Bible or not).
- `pin_video_style(episode, brand, has_preview=...)` pins the default before the first preview;
  `planned_style(...)` answers the same question without writing (for the read-only plan job).
- `MOTION_ENGINE_VERSION` enters the preview fingerprint of 2.5D episodes, so an engine change rebuilds their
  previews and never touches image ones.
- Per shot, `video/motion/renderer.MotionRenderer` returns a checked clip (`depth`) or `None`, and the still-image
  filter is used (`image`, with the reason). Card shots and local fallback cards always stay still.
- Phase 5 adds `picture_mode(script, scene, layered_assets, engines)` for `"layered"`. Layered needs the scene's
  `location_id` plate and an approved sheet for every character in `character_ids`; any missing piece sends the
  scene to depth.
- Trial renders use image only for now. Trial art is drawn separately, so it has no approved layered assets.

## 3. Depth parallax: any image

Works for every episode, including book episodes, older flat scene images and sound-format JSON imports. No new
image is generated.

### Depth and layers

1. **Depth map** (`video/motion/depth.py`).
   - Model: Depth Anything V2 **Small**, int8 ONNX, run with `onnxruntime` on the CPU at 518 px on the long side.
     It takes about 0.3 seconds per image.
   - Each map is cached for the job as a 16-bit PNG, `motion_cache/depth_<image md5>.png`, so every shot of one
     image runs the model once. A process pool maps all depths first, then renders the clips.
2. **Split.** Depth quantiles divide the image into near, middle and far layers with feathered masks: a Gaussian blur
   on the mask edge, so hair and shoulders blend.
3. **Fill behind.** The area a near layer covers is filled in the layer behind it with OpenCV inpainting (Telea) on
   the slightly dilated mask. When the camera moves, the revealed edge shows plausible background, not a hole.
4. **Reuse.** The prepared layers stay in memory for the image's shots in the same process.

### Motion

- **Camera:** each shot keeps today's editing feel. Push or pull and pan direction follow `scene_motion` and the
  alternation in `render_scene_clip` (`zoom_in` per scene, close-up and detail framing).
- **Parallax:** each layer moves by its depth factor (far about 0.35, middle 0.7, near 1.0 of the camera move).
- **Halo guard:** relative layer displacement is capped at about 2.5% of the frame width. Halos (smeared edges around
  people) grow with displacement, so moves stay gentle. A frame check can lower the cap for a scene that shows
  tearing.
- **Cards:** documentary card shots stay fixed, as today.

### Atmosphere

Rules in `video/motion/atmosphere.py`, chosen from the scene's visual prompt, narration and visual anchor:

| Overlay | Triggered by (Hindi or English words) |
| --- | --- |
| Rain in the air, drawn on the far layer so it stays behind people indoors | बारिश, बरसात, बूँद, मूसलाधार, rain, monsoon, storm, drizzle, downpour |
| Dust motes in light | धूल, गोदाम, पुरानी दुकान, dust, attic, library, archive, storeroom, sunbeam, shaft of light |
| Lamp, diya or candle flicker | दीया, मोमबत्ती, लालटेन, अंगीठी, चूल्हा, मशाल, diya, candle, lantern, lamp, torch, fireplace, hearth, bonfire |
| Fog, haze or smoke | कोहरा, धुंध, धुआँ, fog, mist, haze, smoke |
| Vignette | always; stronger when the scene's mood, music mood or emotion is eerie, tense or suspenseful |

The prototype keeps its own copy of these effects. Every random pattern is seeded by the episode and scene, so a
re-render produces the same frames.

### Limits

- No lip sync, blinking or expressions: faces in a painted still are not animated, because warping painted faces
  looks wrong.
- Very busy images (crowds, foliage) can show edge artefacts. There is no automatic artefact check yet: review the
  preview, and switch the episode to Image in Buffer if a scene tears.
- Rain is drawn on the far layer. Depth cannot tell a window from the far end of a room, so in an indoor scene that
  mentions rain, a few drops can fall over the back of the room as well as outside.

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
motion-plan job ── runs the render's own picture plan; motion_clips/motion_plan.json in the episode folder
        │
        ├── 2.5D clips 1 ─┐
        ├── 2.5D clips 2 ─┤  silent picture-only clips in motion_clips/, each named by its spec digest
        ├── …             │
        └── 2.5D clips N ─┘
        ▼
render job (existing) ── fetches and checks each clip by name, makes any missing one, renders the rest as today
```

1. **Plan (`--motion-plan`, one job).** `render_workflow.main(motion_plan=True)` runs the render job's own code up to
   the Long: the same episode, brand clips, voices, word timing and artwork, then `render_long_video` with a
   plan-only `MotionRenderer`. That pass stops after each scene's pictures are chosen, so every shot's frame count,
   framing and camera move are exactly what the render job will ask for. There is no second planning code to drift.
   - It is read-only except for the plan: it skips the music override write, never pins the style, and stops when
     the release has started, the style resolves to image, the engine is missing, the saved preview is current, or
     the voices were not made earlier in this run (it never synthesizes, `allow_synthesis=False`).
   - It resolves artwork exactly as the render does (`resolve_long_art`), so an image the render would draw is drawn
     here instead and reused by the render. Its cost is in this job's receipt.
   - Only clips whose source image is the same file on Drive (MD5) are sharded; the rest are left to the render job.
   - Shard count: `FOLIOCASE_MOTION_SHARDS` (0–16, default 8), but no more than the clips and no more than one per
     1,500 frames; a smaller plan is quicker in the render job and is skipped.
2. **Shards (`--motion-shard N`, matrix job).**
   - **Balance:** clips are spread by frame count with the greedy method of `hf_voice_batches`: the largest clip goes
     to the least loaded shard.
   - **Work:** each shard downloads its source images, checks their MD5 against the plan, and renders its clips at
     1280×720, 25 fps, yuv420p with a process pool over its cores. Workers are spawned, not forked, and depth maps are
     made before the pool starts.
   - **Names:** a clip's name is the digest of its full spec: image MD5, frames, size, frame rate, camera move,
     effects, mood, seed and engine version. A rerun skips clips already saved.
   - **Failure:** shards run with `continue-on-error`; a failed shard never blocks the release.
3. **Merge (the existing render job).** It runs the same plan-only pass, fetches each clip from `motion_clips/` by
   name, checks it, renders any missing clip with its own process pool, and then renders for real.
   - Each clip is passed to `render_scene_clip` as one of the `motion_clips`. The clip replaces the zoom filter for
     that shot; labels, chapter card, avatar, fades and audio are applied on top exactly as now.
   - Artwork is resolved once for both passes (`resolve_once`).
   - The Short is rendered here (about 1,400 frames at 24 fps); its clips replace the zoom in
     `render_vertical_silent_clip` and are encoded like the still shots, so they concatenate.
   - The job deletes `motion_clips/` once the preview is saved or the Long is uploaded, so a re-run of a failed
     render job still finds the clips; a later render plans and renders again.
   - Music, effects, the mix and loudness mastering stay in this single job.

### Why sound and picture stay in sync

- **Audio is never split.** Shards produce silent picture only. All audio work stays in one job, as today.
- **Timing comes from the render's own pass.** Shards never measure audio or choose cuts. Every frame count comes
  from `render_long_video` itself, in plan-only mode.
- **Checks before use.** Every clip, from a shard or made locally, is checked with ffprobe before use:
  exact frame count, size, frame rate and yuv420p. A clip that fails is discarded.
- **Deterministic frames.** Rain, dust, fog and flicker are seeded per episode and scene; nothing depends on the wall
  clock.
- **Stale clips are never used.** If a voice, shot lock, framing or image changed after planning, the spec digest
  changes, so the render job finds no clip under the new name and renders it locally.
- **Never a stalled release.** A clip that still fails keeps the still-image move for that shot, with the reason in
  the storyboard and the preview.

### When shards are skipped

- The style is `image`, or `FOLIOCASE_MOTION_SHARDS` is 0.
- Voices are synthesized inside the render job (local Edge or local Indic fallback), so there is nothing to plan
  earlier.
- The plan is under 1,500 frames per shard (about a minute of 2.5D picture).

In these cases the render job renders motion clips itself, with a process pool over its cores
(`FOLIOCASE_MOTION_WORKERS`, default up to 8).

### Cost and limits

| Item | Estimate |
| --- | --- |
| Frames in a 12-minute episode | about 18,000 |
| One core at about 40 ms a frame (measured locally: 21 ms in the five layer warps, 11 ms blending, 6 ms vignette and effects) | about 12 minutes |
| The render job alone, 4 cores | about 3–4 minutes |
| 8 shards (about 2,250 frames each, 4 cores per public-repo runner) | well under a minute of rendering per shard, plus 1–2 minutes of setup |

**This repository is public.**
- Standard GitHub-hosted runners are free with unlimited minutes for public repositories, so the number of shards
  costs nothing. The motion-plan job adds about a minute before every render (it starts even for image episodes,
  then stops); set `FOLIOCASE_MOTION_SHARDS` to 0 to turn shards off.
- The real limits:
  - **Concurrent jobs:** about 20 on the free plan. Shards start after the HF voice shards finish, so 16 fits.
  - **Drive storage:** an episode's clips take about 100–300 MB in `motion_clips/` until the preview is saved or
    the Long is uploaded.
  - **Public logs and artifacts:** anyone can read the job logs and download the artifacts of a public repository.
    - The plan and shard logs print clip counts, frame counts and timings only, never narration text or titles.
    - Motion clips go to Drive, not to artifacts.
    - Secrets stay masked as usual.
- The model download is cached with `actions/cache`, so setup stays short after the first run.

## 6. Workflows

**M2 (`.github/workflows/m2_render_upload.yml`)**
- `motion-plan`: after the voice jobs, with the render job's conditions and `continue-on-error`; outputs the shard
  list and the clips folder.
- `motion-shards` (*2.5D clips N*): a matrix over that list, `max-parallel: 16`, `continue-on-error`; installs
  FFmpeg, fonts, the Python dependencies and the cached model.
- `render-and-upload` needs both and runs whatever their result. It also installs the cached model.
- Repository variable `FOLIOCASE_MOTION_SHARDS` (default 8, 0 turns shards off, up to 16).

**M1 (`.github/workflows/m1_write_buffer.yml`)**, phase 4
- `refresh_asset` gains the option `layers`.
- The art step installs the background-removal and face models when the style is 2.5D.

**Shared**
- `scripts/install_motion_models.sh` downloads the depth model from a pinned Hugging Face revision with a pinned
  SHA-256, as `scripts/install_rhubarb.sh` does, and writes `FOLIOCASE_MOTION_MODELS` for later steps.
- `actions/cache` keeps the model between runs.
- If the dependencies or the model are missing, the episode renders still images and the preview says why.

## 7. Fingerprints, receipts and the storyboard

- **Preview fingerprint** (`publishing/production_review.preview_source`):
  - the pinned `video_style` is part of `episode.json`, which the fingerprint already covers; an unpinned episode
    has no such key, so its fingerprint is unchanged
  - `motion_engine` (the engine version) is added only for 2.5D episodes
  - phase 4: for layered scenes, the `layers/` files join `episode_images`, so a retaken sheet invalidates the preview
  - voice cache keys and the runtime fingerprint are unchanged
- **Storyboards** (Long and Short), for 2.5D episodes only:
  - every artwork shot records `picture_mode` (`depth` or `image`)
  - `video_style` reports the counts per mode, the clips that came from shards and each fallback with its reason
- **Preview metadata and upload receipt:** `video_style` with the style, the Long and Short reports, and the reason
  when the engine was unavailable.
- **Cost receipt:** counts layered art separately from scene art; shard minutes appear in the Actions usage.

## 8. Portal

| Place | Change |
| --- | --- |
| Channel settings → Images | *Video style* for book episodes (default 2.5D) and for Story Bible fiction (default Image). Video (TakeLab) selects the hosted preview pilot. |
| Buffer | Done: *Video style* override per episode. Phase 4: *Prepare 2.5D assets* for Story Bible episodes |
| Buffer → Cast | Phase 4: *2.5D sheets and plates*: the staging per character (poses and counts, expressions), preview, retake, approve |
| Preview panel | Done: *Video style* with the shots per mode, the clips made by parallel jobs and each still-image fallback with its reason |

## 9. Infrastructure and licences

**Python dependencies** (`requirements.txt`): `numpy>=1.26,<3`, `onnxruntime>=1.20,<2`,
`opencv-python-headless>=4.10,<6`.

**Models:** each licence must be checked for commercial YouTube use before adoption.

| Use | Model | Licence to verify |
| --- | --- | --- |
| Depth | Depth Anything V2 **Small**, int8 ONNX from `onnx-community/depth-anything-v2-small` | Apache-2.0 for Small and for the ONNX export (checked); the Base and Large models are non-commercial, so they are excluded |
| Background removal | ISNet general, or u²-net-p as a lighter fallback | Apache-2.0 |
| Face points | OpenCV YuNet | Apache-2.0 / MIT (OpenCV Zoo) |
| Lip sync | Rhubarb Lip Sync (already used) | MIT |
| Hole filling | OpenCV inpainting (Telea) | Apache-2.0 |

If a licence does not fit, choose an alternative before that phase ships (for example MiDaS small for depth).

**CPU only:** no GPU is assumed anywhere.

## 10. Rollout

Each phase can be released on its own. Phases 1–3 were implemented together on 24 December 2026.

| Phase | Delivers |
| --- | --- |
| 1. Setting and hook (done) | The two channel defaults (books 2.5D, fiction image), the episode override and pinning, resolver, portal fields, fingerprint and receipts, the `motion_clips` hook in `render_scene_clip` and the Short. |
| 2. Depth parallax (done) | Depth engine, atmosphere, model script and cache, Long and Short motion clips. Works on every new episode; a previewed episode needs the Buffer override. |
| 3. Parallel shards (done) | The plan-only pass of `render_long_video`, `motion_plan.json`, the shard matrix and the merge checks. |
| 4. Layered assets | The staging fields in the JSON and AI prompt, the one-time staging pass, sheets from the staging, plates, face points, image checks, Cast approval, `refresh_asset=layers`, the narrator avatar landmark refactor. |
| 5. Layered compositor | Slots, framing, poses, expressions, lip sync, reactions, grading; pilot on one imported Story Bible episode. |
| 6. Layered Short | Characters re-laid out in the vertical frame instead of a crop. |
| 7. Wardrobe variants | Extra sheets for the clothes a scene's staging flags; those scenes stop falling back to depth. |
| Later | Props, series reuse of sheets and full-episode TakeLab motion. |

Following the [quality plan](QUALITY_PLAN.md), compare one book episode in image and in depth parallax on the
scorecard soon after phase 2, to confirm the books default; pilot one Story Bible episode in layered before turning on
the fiction default.

## 11. Testing and acceptance

**Phases 1–3, covered now** in `tests/test_video_style.py` (depth is mocked, so CI downloads no model) and the web
regressions:
- the defaults, pinning only before a preview and never once a release starts, the read-only planned style, and the
  engine version entering only 2.5D fingerprints
- `picture_moves` reproducing the still-image edit (a check against the previous commit also found the image-mode
  FFmpeg commands byte-identical in 48 cases)
- the camera path against the zoom filter, the halo cap in both orientations, atmosphere words and seeding
- clip specs and names, exact frame counts for Long (25 fps) and Short (24 fps) clips, the depth cache, plan-only
  collection with one clip per repeated shot, store clips checked before use, and the still-image fallback
- encoded: a two-scene Long in 2.5D with the same frame count, duration, shots and sentence times as image mode, and a
  Short whose 2.5D shots concatenate with the same shot times
- shard balancing and limits, the plan keeping only clips whose source is on Drive, the gate reasons, a shard
  rendering and uploading its clip, the artwork resolved once, no voice synthesis in the plan job, the CLI flags and
  the installer matching the engine's pinned model
- web: the setting validated against `video_style.py`, the Buffer override and its release lock, the preview summary

**Unit tests**
- Resolver precedence (episode or pinned value, then the channel default for the episode's kind), the defaults
  (books 2.5D, fiction image), pinning at the first preview and validation. The hosted Video route has separate coverage in `tests/test_takelab_daily.py`.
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
| FFmpeg 7.1 and newer keep JPEG full range in still Short shots while 2.5D shots are limited range, and the Short joins shots without re-encoding | Production runners use Ubuntu's FFmpeg 6.1, where both are limited range (checked with 4.4 locally); on newer FFmpeg a mixed Short can look slightly lifted. Make the range explicit before moving runners to FFmpeg 7.1+ |
| The motion-plan job resolves artwork before the render job | It runs the render's own `resolve_long_art`, so it draws only what the render would and the render reuses it; its cost appears in the plan job's receipt |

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
