

## Multi-Visual Scenes & Dialogue Cut System (Visual Pool Architecture)

### Overview
Currently, each scene generates a single base image (`scene.image_file`), and intra-scene `shots[]` rely on zoom/pan reframing of that same artwork.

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
    { "beat_id": "s1_b1", "speaker": "narrator", "text": "..." },
    { "beat_id": "s1_b2", "speaker": "kabir", "text": "..." },
    { "beat_id": "s1_b3", "speaker": "narrator", "text": "..." },
    { "beat_id": "s1_b4", "speaker": "aanya", "text": "..." },
    { "beat_id": "s1_b5", "speaker": "kabir", "text": "..." }
  ],
  "shots": [
    {
      "shot_id": "s1_sh1",
      "beat_id": "s1_b1",
      "anchor": "किताबघर कैफ़े में आई",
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
      "anchor": "...",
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
- Enforce a per-scene soft limit (recommended: **2–4 unique visuals per scene**) and an episode-level budget cap (configurable `max_long_images`, e.g., `36` or `48`).
- Ensure every `shots[].anchor` matches text inside its referenced `beat_id`.

#### Stage B: Image Generation (`build-buffer`)
- For each scene:
  - If `scene.visual_pool` exists and is non-empty:
    - Iterate over each unique item in `visual_pool`.
    - Pass only `item.character_ids` references + `scene.setting_id` description + `item.visual_prompt` to the image generator.
    - Save generated filename (e.g., `refresh_{hash}_scene_001_v01.jpg`) into `item.image_file`.
    - Set `scene.image_file` to the first (`establishing`) pool item's `image_file` for backward compatibility and preview thumbnails.
  - Else: keep existing single-image-per-scene generation.
- Update the media limit cap (`new long images vs cap`) from `24` to a configurable setting (recommended default: `40`).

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
| Unique visuals per scene | `2–4` (average `2.5–3`) | Keeps visual pacing cinematic without inflating generation time. |
| Episode long-image cap | `36–44` images (12 scenes) | Prevents runaway API costs on dialogue-heavy episodes. |
| Minimum shot hold | `1.8s–2.0s` | Prevents jarring visual flicker on very short 1–2 word beats. |
| Reference conditioning | Per-visual `character_ids` | Stops unrelated characters from leaking into solo close-ups. |
| Failure fallback | `scene.image_file` + reframe | Ensures a single failed image never breaks the render pipeline. |

---

### 4. Implementation Checklist
- [ ] Add optional `visual_pool[]` and `shots[].visual_id` to `episode.json` schema & validator.
- [ ] Update `build-buffer` to iterate `scene.visual_pool` and populate each item's `image_file`.
- [ ] Raise configurable `max_long_images` budget cap in `render-and-upload` / `build-buffer`.
- [ ] Update storyboard builder to resolve `visual_id` and speaker-matched visuals into `timed_storyboard.json -> shots[].asset`.
- [ ] Add minimum shot-duration guard (`>= 1.8s`) and graceful fallback to `scene.image_file`.
- [ ] Test with 1 dialogue-heavy scene (e.g., `EK MULAKAT` Scene 1: wide → chai insert → Kabir → Aanya → Kabir reuse) before rolling out across all 12 scenes.
``
