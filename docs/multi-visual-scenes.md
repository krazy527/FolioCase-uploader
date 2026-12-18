

## Multi-Visual Scenes & Dialogue Cut System (Visual Pool Architecture)

### Import a finished Hindi story from the website

Open **Import JSON → Hindi mystery**. Start with the [complete episode](episode-example.json) or [copy this AI prompt](story-ai-prompt.txt). The website accepts a Story Bible, character dialogue, reusable frames and manual effects in one authored submission. The `episode.json` schema further down describes the generated package.

1. Include `story_profile` and `story_bible` for an original Hindi mystery. Give each speaker a voice. Use single spaces and keep stage instructions and line breaks out of the narration.
2. Copy each spoken line exactly once from the scene into `dialogue_turns`. M1 derives the speaker beats. Leave out `beats`, `beat_id`, `shots` and image filenames.
3. For multiple frames, define `visual_pool` on that scene. Give each frame a distinct episode-wide ID, a role, framing, visible character IDs and a prompt. For speaker frames, supply the visible character's ID as `speaker`. Place each `shot_plan` anchor inside one speaker turn and reference a frame from that scene. Scenes without a pool still use shot prompts.
4. To direct effects, add an episode-level `directions` array in scene order, including entries for quiet scenes. Each cue selects a spoken word and its occurrence within the scene. Even with manual effects, the cast reads its own lines.

In scene 2, five shots reference four frames. The planned sequence is `s2_shop → s2_dev → s2_ira → s2_dev → s2_drawer`. The second “देव” starts the sentence about opening the drawer. The effect is requested 250 ms after that word starts. The renderer can skip an effect if timing is unavailable or protected speech would overlap. Image budgets and minimum hold times can also change the final cuts.

### Overview
Scenes without a pool keep their existing base image, timed details and reframing. New cinematic drafts can request a pool where dialogue or action calls for one. The example below shows the visual fields of a scene. Keep its normal narration, script cast and visual basis alongside them.

This upgrade introduces a **per-scene `visual_pool`** so a single scene can contain multiple distinct images—such as establishing shots, character dialogue close-ups, object inserts, and new character entries—and dynamically switch or repeat them in sync with narration, speaker turns, and word-level anchors.

### What This Enables
- **Dialogue Ping-Pong (Reuse without extra cost):** When Character A speaks, show Visual A; when Character B replies, cut to Visual B; when Character A speaks again in the same scene, reuse Visual A (`A → B → A`) without generating a duplicate image.
- **Action & Insert Cuts:** Trigger specific moment visuals mid-narration using word/phrase anchors (e.g., rain outside → sliding a cup of chai → waiter entering).
- **Zero Duplicate Generation:** Every unique frame in a scene is defined once in `visual_pool` and referenced multiple times by `visual_id`.
- **100% Backward Compatibility:** Existing episodes without `visual_pool` continue to work using `scene.image_file` and reframe fallback.

---

### 1. Updated `episode.json` Scene Schema

Add a `visual_pool` array inside each scene, and reference those visuals via `visual_id` inside `shots[]`.

```json
{
  "scene_id": 1,
  "chapter": "BAARISH AUR EK ANJAAN MULAKAT",
  "setting_id": "kitabghar_cafe_interior",
  "image_file": "scene_001_wide.jpg",
  "visual_pool": [
    {
      "visual_id": "s1_v_wide",
      "role": "establishing",
      "framing": "wide",
      "character_ids": ["char_1", "char_2"],
      "visual_prompt": "Wide shot inside warm amber Marine Drive bookstore cafe during heavy rain, Aanya and Kabir seated across a window table.",
      "image_file": ""
    },
    {
      "visual_id": "s1_v_chai",
      "role": "action_insert",
      "framing": "detail",
      "character_ids": ["char_2"],
      "visual_prompt": "Close-up of Kabir's hand sliding a steaming glass of ginger cutting chai across a wooden cafe table.",
      "image_file": ""
    },
    {
      "visual_id": "s1_v_kabir",
      "role": "speaker",
      "speaker": "kabir",
      "framing": "close_up",
      "character_ids": ["char_2"],
      "visual_prompt": "Warm close-up of Kabir speaking softly across the cafe table, rain streaking the window behind him.",
      "image_file": ""
    },
    {
      "visual_id": "s1_v_aanya",
      "role": "speaker",
      "speaker": "aanya",
      "framing": "close_up",
      "character_ids": ["char_1"],
      "visual_prompt": "Warm close-up of Aanya nodding and smiling gently while replying across the cafe table.",
      "image_file": ""
    }
  ],
  "beats": [
    { "beat_id": "s1_b1", "speaker": "narrator", "text": "आन्या बारिश से बचने किताबघर कैफ़े में आई। कबीर ने उसकी तरफ़ अदरक वाली चाय आगे सरकाई।" },
    { "beat_id": "s1_b2", "speaker": "kabir", "text": "गरम चाय पहले से मँगवा रखी थी।" },
    { "beat_id": "s1_b3", "speaker": "narrator", "text": "आन्या मुस्कुराई।" },
    { "beat_id": "s1_b4", "speaker": "aanya", "text": "शुक्रिया। तुम्हें कैसे पता था कि मैं आऊँगी?" },
    { "beat_id": "s1_b5", "speaker": "kabir", "text": "तुम्हारी किताब यहाँ रह गई थी।" }
  ],
  "shots": [
    {
      "shot_id": "s1_sh1",
      "beat_id": "s1_b1",
      "anchor": "आन्या बारिश से बचने",
      "visual_id": "s1_v_wide",
      "transition": "cut"
    },
    {
      "shot_id": "s1_sh2",
      "beat_id": "s1_b1",
      "anchor": "अदरक वाली चाय आगे सरकाई",
      "visual_id": "s1_v_chai",
      "transition": "cut"
    },
    {
      "shot_id": "s1_sh3",
      "beat_id": "s1_b2",
      "anchor": "गरम चाय पहले से",
      "visual_id": "s1_v_kabir",
      "transition": "cut"
    },
    {
      "shot_id": "s1_sh4",
      "beat_id": "s1_b4",
      "anchor": "शुक्रिया",
      "visual_id": "s1_v_aanya",
      "transition": "cut"
    },
    {
      "shot_id": "s1_sh5",
      "beat_id": "s1_b5",
      "anchor": "तुम्हारी किताब",
      "visual_id": "s1_v_kabir",
      "transition": "cut"
    }
  ]
}
```

#### Key Schema Rules
- `visual_pool[].visual_id` must be unique within the episode (recommended format: `s{scene_id}_v_{slug}`).
- `visual_pool[].character_ids` should list **only the characters visible in that specific shot** (e.g., only `["char_2"]` for Kabir's close-up) so character-reference conditioning stays clean and accurate.
- `shots[].visual_id` may reference the same pool item multiple times (reused assets incur zero extra generation calls).
- Optional `visual_pool[].speaker` enables automatic speaker-to-visual fallback if a dialogue beat doesn't declare an explicit shot.

---

### 2. Pipeline Changes Required

#### Stage A: Script Validator (`episode.json` validation)
- Validate that every `shots[].visual_id` exists in `scene.visual_pool`.
- Share the Long image budget across all scenes. A quiet scene can use one image while an extended conversation uses many.
- Ensure every `shots[].anchor` matches text inside its referenced `beat_id`.

#### Stage B: Image Generation (`build-buffer`)
- For each scene:
  - If `scene.visual_pool` exists and is non-empty:
    - Iterate over each unique item in `visual_pool`.
    - Pass only `item.character_ids` references + `scene.setting_id` description + `item.visual_prompt` to the image generator.
    - Save generated filename (e.g., `refresh_{hash}_scene_001_v01.jpg`) into `item.image_file`.
    - Set `scene.image_file` to the first (`establishing`) pool item's `image_file` for backward compatibility and preview thumbnails.
  - Else: keep existing single-image-per-scene generation.
- The cost receipt compares new Long images against the shared ceiling including headroom.

#### Stage C: Timed Storyboard Builder (`timed_storyboard.json`)
- Resolve each shot's `asset` using this priority order:
  1. `visual_pool[shot.visual_id].image_file` (if present and file exists)
  2. Speaker-matched visual in `scene.visual_pool` where `item.speaker == beat.speaker` (for dialogue turns without an explicit shot)
  3. Fallback to `scene.image_file` with framing/reframe crop (existing behavior)
- **Timing alignment:**
  - Dialogue cuts (`role: "speaker"`) align cleanly to `measured_turns` beat start/end timestamps.
  - Mid-narration action inserts (`role: "action_insert"`) align to word-level `anchor` timestamps.
- **Anti-flicker guardrail:** Enforce a minimum shot duration (recommended: `>= 1.8s–2.0s`). If two cuts fall closer than the threshold, delay or merge the secondary cut so visuals don't flash rapidly.

#### Stage D: Video Renderer (`render-and-upload`)
- **Minimal / Zero core changes required:** The renderer already reads `timed_storyboard.json -> shots[].asset` per segment.
- **Optional visual polish:**
  - Use a clean **hard cut** when switching between speakers (`kabir ↔ aanya`) or action inserts within the same scene.
  - Apply subtle Ken Burns motion (`1.00 → 1.04` slow zoom/pan) on longer holds (`> 4s`) so static frames stay alive.
  - When reusing the same `visual_id` a second time in the same scene, slightly vary pan direction or crop offset (`+2%`) so the repeat feels natural rather than frozen.

---

### 3. Cost, Speed & Quality Guardrails

| Setting | Recommended Value | Why |
| :--- | :--- | :--- |
| Unique visuals per scene | As needed | Repeat shots share a frame. |
| Episode Long image budget | Scene count × 5 plus optional headroom | Unused slots remain available to other scenes. |
| Minimum shot hold | `1.8s–2.0s` | Prevents jarring visual flicker on very short 1–2 word beats. |
| Reference conditioning | Per-visual `character_ids` | Stops unrelated characters from leaking into solo close-ups. |
| Failure fallback | `scene.image_file` + reframe | Ensures a single failed image never breaks the render pipeline. |

---

### 4. Configuration and verification

- [x] Validate episode-wide visual IDs, scene-local references and unique anchors within a beat. A returning speaker can omit the shot when a speaker mapping exists.
- [x] M1 creates pooled frames even when ordinary Long artwork is deferred. A scene refresh replaces its pool under fresh filenames. Saved base and pool assets participate in preview validation.
- [x] Set **Channel settings → Long image budget** or `state/brand.json` → `content.max_long_images` (`"auto"` or a custom base from 1 to 120). Choose `content.image_headroom_percent` from 0, 10, 15 or 20 (default 20). Extra slots round down to whole images. Reserve enough for one base per scene. Distribute further slots in rounds, then use spare slots for timed details. Keep priority inserts early in the array. Portraits, thumbnail and vertical artwork are separate. Trial retains its free-provider limit.
- [x] Long and Short use the measured speaker start when available. Inserts prefer word timing, then measured sentences or turn estimates. Inspect `timing`, requested `visual_id`, actual `asset` and any `fallback_reason` in each storyboard. Nearby cuts merge to protect a 1.8-second hold.
- [x] [Local regression tests](../tests/test_visual_pool.py) cover the encoded EK MULAKAT dialogue sequence, reuse after refresh, missing artwork, preview identity, Trial reuse and a simulated 12-scene allocation. The encoded test uses colored images and synthetic audio to verify cut order.
- [ ] For live acceptance, inspect a private Drive Preview with real character references and narration. Check the chai gesture, face continuity, each dialogue handoff and the returning Kabir shot before approving release.

| Scenes | Automatic base | Extra if needed (20%) | Maximum unique Long images |
| --- | --- | --- | --- |
| 10 | 50 | 10 | 60 |
| 12 | 60 | 12 | 72 |
| 14 | 70 | 14 | 84 |

For example, a 12-scene plan requesting 48 unique frames uses 48 slots. A request for 65 uses five extra slots. Beyond 72 the renderer reuses available artwork.
