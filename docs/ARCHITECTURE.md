# Architecture

FolioCase is a Python pipeline run by GitHub Actions. Its M0-M3 stages share durable state and episode assets through Google Drive, moving selected books or creator submissions from preparation through editorial review, video publishing, and analytics. A private Next.js portal in `web/` edits the same Drive state and dispatches the workflows.

Rendered diagrams: [application architecture](../application-architecture/01%20-%20Application%20Architecture.png) · [M1 components](../application-architecture/02%20-%20M1%20Components.png) · [M2 render and upload](../application-architecture/03%20-%20M2%20Render%20and%20Upload.png). Code locations are in the [module guide](MODULE_GUIDE.md).

## Application Architecture

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart TD
    subgraph A1Automation["Automation"]
        A1Actions["GitHub Actions"]
    end
    subgraph A1Pipeline["FolioCase pipeline"]
        A1M0["M0 initialize Drive state"]
        A1M1["M1 select write and review"]
        A1M2["M2 voice render and publish"]
        A1M3["M3 sync analytics and refill queue"]
    end
    subgraph A1Drive["Google Drive"]
        A1State[("State JSON and settings")]
        A1Buffer[("Buffered scripts and assets")]
        A1Archive[("Published episode archive")]
        A1Progress[("Generation progress and receipts")]
    end
    subgraph A1Services["External services and tools"]
        A1Text["OpenAI and Gemini"]
        A1Catalog["Open Library"]
        A1Images["Cloudflare and image fallbacks"]
        A1Voices["Voice synthesis providers"]
        A1FFmpeg["FFmpeg media rendering"]
        A1YouTube["YouTube Data and Analytics APIs"]
    end

    A1Actions -->|"starts scheduled or manual jobs"| A1M0
    A1Actions -->|"starts scheduled or manual jobs"| A1M1
    A1Actions -->|"starts scheduled or manual jobs"| A1M2
    A1Actions -->|"starts scheduled or manual jobs"| A1M3
    A1M0 -->|"creates missing defaults"| A1State
    A1M1 -->|"reads queue and selection state"| A1State
    A1M1 -->|"saves reviewed episode package"| A1Buffer
    A1M1 -->|"saves checkpoints and usage"| A1Progress
    A1M1 -->|"generates and reviews scripts"| A1Text
    A1M1 -->|"loads optional catalog context"| A1Catalog
    A1M1 -->|"creates episode artwork"| A1Images
    A1M2 -->|"reads ready episodes"| A1Buffer
    A1M2 -->|"synthesizes narration"| A1Voices
    A1M2 -->|"renders long video and Short"| A1FFmpeg
    A1M2 -->|"uploads and schedules videos"| A1YouTube
    A1M2 -->|"updates history and book progress"| A1State
    A1M2 -->|"moves completed episodes"| A1Archive
    A1M3 -->|"reads publication history"| A1Archive
    A1M3 -->|"syncs views and retention"| A1YouTube
    A1M3 -->|"updates analytics and queue"| A1State
    A1M3 -->|"replenishes low inventory"| A1Text
```

### Technology Stack Summary

| Layer | Technology | Version | Purpose |
| --- | --- | --- | --- |
| Workflow orchestration | GitHub Actions | Workflow-defined | Runs M0-M3 on schedules or manual inputs; serializes the production workflows. |
| Application | Python | 3.11 in workflows | Implements setup, selection, writing, review, rendering, publishing, and analytics jobs. |
| Drive integration | Google API Python client and Google Auth | 2.154.0 and 2.36.0 | Reads and writes Drive folders, JSON state, scripts, artwork, audio, and receipts. |
| Script and review generation | OpenAI Responses API and Gemini API | API models configured by the project | Generates staged scripts and structured editorial assessments with provider fallback. |
| Catalog context | Open Library Search API | HTTP API | Optionally finds title and author context for a selected book. |
| Image generation | Cloudflare Workers AI and configured fallbacks | API models configured by the project | Creates scene artwork, thumbnails, and supporting images. |
| Narration and media | Voice provider APIs, FFmpeg | Provider APIs; FFmpeg installed in workflow | Produces narration, mixes audio, and renders long videos and Shorts. |
| Publishing and analytics | YouTube Data API and YouTube Analytics API | Google APIs | Uploads and schedules videos, then syncs performance data. |

### Data Storage & External Services

There is no relational database. Google Drive is the durable store: `FolioCase/state/` holds settings, the book queue, and history; `FolioCase/buffer/` holds scripts, reviews, artwork, and render inputs; and `FolioCase/archive/` holds completed episodes and publication records. M1 also saves resumable generation progress and cost receipts. External APIs provide text generation, optional book-catalog context, artwork, narration, video publishing, and analytics; FFmpeg performs local media assembly in the workflow runner.

### Key Architectural Decisions

- M0-M3 are separate, serialized workflow stages connected by Drive files rather than an always-running application server.
- M1 checkpoints validated script passes and review fingerprints so retries can reuse matching work; unresolved evidence, rights, or provider failures remain held rather than being treated as success.
- M2 handles production and publishing separately from M1 script preparation, and can save a QA preview that requires approval for the exact reviewed version before upload. M3 uses publication analytics to inform the queue and refill it when inventory is low.

## Component Relationships

The component view follows M1 from selection through review, then expands M2 from buffered-episode selection through rendering, preview approval, upload, and archive.

<!-- mermaid-checked: no \n, no em-dash/en-dash, no {} in labels, subgraphs are id["label"], arrows are -->|"label"|, all subgraphs closed by end, ids unique -->
```mermaid
flowchart LR
    subgraph CEntry["Workflow and selection"]
        CAction["M1 workflow inputs"]
        CCore["M1 orchestration"]
        CSelection["Episode eligibility and ranking"]
        CContext["Book and source context"]
    end
    subgraph CDrafting["Draft and checkpoints"]
        CWriter["Script generation"]
        CProgress["Script progress checkpoints"]
        CNormalize["Scene response normalization"]
    end
    subgraph CEditorial["Editorial gate and recovery"]
        CReview["Editorial review"]
        CTrace["Claim and evidence trace"]
        CRepair["Targeted blocker repair"]
        CReframe["One-time safe reframe"]
        CHold["Held episode state"]
        CRetry["Specific review retry"]
    end
    subgraph CRelease["Packaging and persistence"]
        CTitle["Title packaging"]
        CVisual["Visual direction"]
        CDrive["Drive adapter"]
        CReceipt["Cost receipt"]
    end
    subgraph CM2Pipeline["M2 render and upload"]
        CM2Action["M2 workflow inputs"]
        CM2Selection["Eligible buffered episode"]
        CM2Preflight["Review and approval preflight"]
        CM2VoiceJobs["Voice jobs and track restoration"]
        CM2Narration["Narration tracks and audio cache"]
        CM2Timing["Speech timing and shot planning"]
        CM2Visuals["Long scene art resolution"]
        CM2Long["Long video and captions"]
        CM2Short["Vertical Short render"]
        CM2Preview["Optional QA preview and approval"]
        CM2Upload["YouTube upload and schedule"]
        CM2Final["History and archive finalizer"]
    end

    CAction -->|"starts or targets a run"| CCore
    CCore -->|"finds eligible book"| CSelection
    CSelection -->|"prepares selected context"| CContext
    CContext -->|"grounds the draft"| CWriter
    CWriter -->|"saves resumable passes"| CProgress
    CProgress -->|"restores matching passes"| CWriter
    CWriter -->|"validates outline and scene batches"| CNormalize
    CNormalize -->|"passes checked script"| CReview
    CReview -->|"checks material claims"| CTrace
    CReview -->|"repairs bounded blockers"| CRepair
    CRepair -->|"independently rechecks changes"| CReview
    CReview -->|"rights blocker before artwork"| CReframe
    CReframe -->|"generates original analysis draft"| CWriter
    CReview -->|"unavailable or unresolved"| CHold
    CHold -->|"retry selected episode"| CRetry
    CRetry -->|"rechecks saved draft"| CReview
    CReview -->|"passed review gate"| CTitle
    CTitle -->|"prepares release text"| CVisual
    CVisual -->|"saves script and artwork"| CDrive
    CProgress -->|"persists progress"| CDrive
    CReview -->|"persists report and hold state"| CDrive
    CCore -->|"records provider usage"| CReceipt
    CDrive -->|"buffered episode and saved assets"| CM2Selection
    CM2Action -->|"starts production or recovery path"| CM2Selection
    CM2Selection -->|"checks review and runtime state"| CM2Preflight
    CM2Preflight -->|"fresh render required"| CM2VoiceJobs
    CM2Preflight -->|"exact saved preview approved"| CM2Upload
    CM2VoiceJobs -->|"writes generated tracks"| CDrive
    CM2VoiceJobs -->|"prepares selected provider tracks"| CM2Narration
    CDrive -->|"restores cached tracks and timing"| CM2Narration
    CM2Narration -->|"measured scene audio"| CM2Timing
    CM2Timing -->|"timed shot plan"| CM2Visuals
    CM2Visuals -->|"saves resolved art"| CDrive
    CM2Narration -->|"long narration and brand audio"| CM2Long
    CM2Timing -->|"captions and edit timing"| CM2Long
    CM2Visuals -->|"shot assets"| CM2Long
    CM2Narration -->|"hook, story, and CTA audio"| CM2Short
    CM2Visuals -->|"vertical and scene art"| CM2Short
    CM2Long -->|"video, captions, thumbnail, metadata"| CM2Preview
    CM2Short -->|"Short video and storyboard"| CM2Preview
    CM2Long -->|"production video and metadata"| CM2Upload
    CM2Short -->|"production Short"| CM2Upload
    CM2Preview -->|"saves QA package"| CDrive
    CM2Preview -->|"exact approval matches saved files"| CM2Upload
    CM2Upload -->|"video IDs and schedule receipt"| CM2Final
    CM2Final -->|"updates history and archives episode"| CDrive
    CM2Action -->|"records media usage and runtime"| CReceipt
    CReceipt -->|"persists run receipt"| CDrive
```

### Component Inventory

Python paths in this table are relative to `src/foliocase/`.

| Component | Layer | Type | Responsibility |
| --- | --- | --- | --- |
| `pipeline/buffer_workflow.py` | Workflow and selection | Python orchestrator | Coordinates book selection, staged script generation, review, packaging, artwork, and buffer updates. |
| `channel/episode_selection.py` and `channel/episode_queue.py` | Workflow and selection | Selection modules | Score eligible books, apply duplicate and rights filters, and record the selection rationale. |
| Book and source context | Workflow and selection | Catalog and evidence preparation | Uses available queue sources and optional Open Library context to ground a new draft. |
| `ScriptProgress` in `drafting/draft_progress.py` | Draft and checkpoints | Resumable generation component | Runs validated generation passes, provider fallback, and Drive-backed progress reuse. |
| Scene response normalization in `drafting/draft_validation.py` | Draft and checkpoints | Validation boundary | Accepts supported scene response shapes while enforcing required fields, IDs, and order. |
| `editorial/editorial_review.py` and `editorial/buffer_editorial.py` | Editorial gate and recovery | Review and repair | Validate structured editorial output, track claims and evidence, attempt bounded repairs, and preserve holds. |
| Saved review in `editorial/buffer_editorial.py` | Editorial gate and recovery | Workflow recovery | Rechecks a saved episode after a temporary provider failure or editorial hold. |
| `artwork/visual_direction.py` | Packaging and persistence | Art direction module | Turns the reviewed script, setting, and cast into scene and thumbnail direction. |
| `services/drive_utils.py` | Packaging and persistence | Storage adapter | Provides shared Google Drive access, file operations, retries, and JSON persistence. |
| `services/cost_receipt.py` | Packaging and persistence | Usage reporting | Records model and media usage and emits run summaries. |
| `pipeline/render_queue.py` and `pipeline/render_workflow.py` | M2 selection and orchestration | Python production runner | Select a buffered episode, restore or prepare assets, and coordinate rendering and release. |
| M2 workflow in `.github/workflows/m2_render_upload.yml` | M2 selection and orchestration | GitHub Actions workflow | Runs review preflight, optional ElevenLabs and parallel Indic voice jobs, rendering, preview release, and caption recovery paths. |
| M2 voice preparation | M2 audio | Synthesis and cache layer | Reuses saved tracks or selects configured ElevenLabs, Indic Parler, Edge TTS, Gemini TTS, or gTTS paths; keeps scene and Short narration aligned. |
| M2 speech timing and shot planning | M2 editing | Timing and storyboard layer | Measures narration, aligns captions and scene beats, and plans long-video shots and the vertical edit. |
| M2 long renderer | M2 editing | FFmpeg media pipeline | Resolves missing scene art, adds motion, intro and outro, captions, chapter cards, voice, music, and sound effects; records runtime and storyboard data. |
| M2 Short renderer | M2 editing | FFmpeg vertical-video pipeline | Builds a standalone Short when one is validated or reuses the episode hook, then adds vertical framing, captions, CTA, and audio mix. |
| M2 preview and approval | M2 release | QA and release gate | Saves media, metadata, storyboard, and QA results; only releases a preview whose approval matches the saved version. |
| M2 finalization | M2 persistence | Publication state transition | Writes upload details and book progress to state, then moves the completed episode from buffer to archive. |

### M2 Render and Upload Walkthrough

1. **Choose and gate an episode.** The M2 workflow supports production, private trial, voice-only recovery, caption recovery, and preview approval paths. Production selection reads Drive state and buffer, skips drafts still awaiting visuals (including stories waiting for approval), duplicates, unresolved M1 claim holds, and unchanged runtime holds, and resumes an upload if its final archive move did not complete.
2. **Prepare narration.** M2 restores cached narration where possible. Depending on workflow inputs and available configuration, ElevenLabs or up to eight parallel Indic Parler workers can prepare tracks; the renderer can also use Indic Parler, Edge TTS, Gemini TTS, or gTTS fallback paths. Saved timing data is reused where valid, and the same episode voice is carried into both video formats.
3. **Plan and render the long video.** M2 measures narration, aligns speech and captions, plans scene shots, and resolves missing art. It renders scene motion, chapter cards, brand clips, narration, music, and sound effects into the long video, and saves captions plus a timed storyboard. If measured runtime needs editorial attention, it stores a fingerprinted runtime hold instead of uploading.
4. **Render the Short.** M2 uses a validated standalone Short when available (three book excerpts, two or three exact brief excerpts, or an adapted fiction Short plan); otherwise it builds from the episode hook and CTA. It creates a vertical edit with timed captions, scene or Short artwork, and its own audio mix and storyboard.
5. **Review or publish.** When production review is enabled, M2 saves the long video, Short, thumbnail, captions, storyboard, metadata, and QA results to Drive. The saved preview is released only with its matching approval. Without that gate, M2 schedules the long video about 48 hours ahead and schedules the Short at least 12 hours after the long video, or at least 10 minutes from now if that is later.
6. **Finalize and recover.** M2 records YouTube IDs, schedule, narration, mix, and caption status in the episode receipt; it updates `history.json` and `books.json`, then moves the episode folder from buffer to archive. Caption attachment has a separate recovery workflow.

M1 normalizes a provider's bare scene array or an object containing `scenes`, then continues to enforce scene IDs, order, and required fields. This keeps the generation boundary tolerant of equivalent response shapes without weakening script validation.

## Drive data layout

There is one Drive root per installation (`FolioCase/` by default, or `FOLIOCASE_DRIVE_ROOT_ID`). Secrets stay in the deployment, never in Drive.

| Location | Contents |
| --- | --- |
| `state/brand.json` | Identity, palette, portal theme, voice, artwork guidance, publishing cadence and `content` settings: format preset, release mode, YouTube language, category, tags, audience, expected channel ID, Long image budget, pronunciation dictionary (up to 100 entries) and fiction defaults (`story_genre`, `story_tone`, `story_audience`). Unknown fields survive portal saves. |
| `state/books.json` | The content queue. Book entries keep their IDs, `editorial_notes`, optional `editorial_sources`, `rights_status` and catalog cache. Authored and brief entries carry `content_submission`: format preset, input kind, rights reference, scenes or brief, optional `directions`, `refrain`, `opening_choice`, `standalone_short`, pinned `creative_preset` snapshot, `story_profile`, `selected_concept` and `story_bible`. |
| `state/history.json` | Upload receipts copied at archive time, including `content_profile` (format, language, genre), Long and Short IDs, stats, publish dates and analytics caches. |
| `state/creative_presets.json` | Versioned creator presets (`schema_version: 1`). Queue entries keep the version they used. |
| `state/editorial_lessons.json`, `state/editorial_observations.json` | Approved writing rules with signed fingerprints, and M3 observations per Long or Short launch window. |
| `state/selection_report.json`, `selection_preview.json` | M1 ranking, winner, runners-up and deferrals. |
| `state/bgm_library/`, `state/sfx_library/`, `bgm.mp3`, `intro.mp4`, `outro.mp4` | Music library with `.txt` credits, cached effects with JSON provenance sidecars, brand media. |
| `buffer/<episode>/` | `episode.json`, `script_progress.json` checkpoints, `selection_report.json`, artwork, voice tracks, `timed_storyboard.json`, `short_timed_storyboard.json`, `captions.srt`, `editorial_review.json`, `editorial_suggestions.json`, `title_packaging.json`, `production_plan.json` copy, `story_decision.json`, `editorial_decision.json`, cost receipts, `character_references/`. |
| `buffer/<episode>/production_review/` | The exact preview package: both cuts, thumbnails, captions, storyboards, script, outline, metadata, media checks, approval options and `approved_preview.json`. |
| `buffer/<episode>/preview_versions/<hash>/` | Optional playback-only comparison copies with `comparison.json`. |
| `archive/` | Finished episodes. The archive cleanup prunes episode JPGs but keeps subfolders such as `character_references/`. |
| `series/<series_id>/` | `series.json` (title, locked cast, portrait registry with appearance hashes, episodes with video IDs and playlist status, `playlist_id`) and `characters/<character_id>.jpg` canonical portraits. Written only after a release; read by M1 and Trial. |
| `trials/<episode>/`, `pilots/<pilot>/` | Private Trial drafts, renders and caches, and editorial pilot files. Neither feeds the production queue. |

GitHub owns workflow schedules, secrets, logs and artifact retention. Drive owns release cadence and content policy.

## Episode contracts

Every episode keeps stable `scene_id` values and `narration` as the clean spoken transcript. Optional, versioned structures add direction without changing that text.

### Cinematic performance (`presentation_profile: "cinematic"`, `performance_schema_version: 1`)

Ordered `beats` split the narration exactly; joined with spaces they must equal it. Each beat has `beat_id`, `speaker`, `text`, `purpose` (story, teaching or qualification), optional `performance_tags`, `pause_after_ms`, `inline_cues`, `mood` and `sfx_triggers`. A `cast` map defines up to five speaking roles with `name`, `role`, `voice_role` (`female`, `male`, `male_firm`), optional `perceived_age` and `style`. Up to six `shots` per scene carry `shot_id`, `beat_id`, an exact unique `anchor`, `framing` and `visual_prompt`. A `micro_hook` names a later beat and its `payoff_scene_id`. Qualification beats always go to the narrator with clean speech.

```json
{
  "performance_schema_version": 1,
  "presentation_profile": "cinematic",
  "opening_mode": "idea",
  "cast": {
    "narrator": {"role": "सूत्रधार"},
    "meera": {"name": "मीरा", "role": "shop owner", "voice_role": "female", "character_id": "char_1"},
    "landlord": {"name": "मकान मालिक", "role": "landlord", "voice_role": "male_firm"}
  },
  "scenes": [{
    "scene_id": 7, "visual_basis": "illustrative",
    "narration": "एक काल्पनिक मिसाल में मीरा की दुकान पर फ़ोन बजा। अब आप ही बताइए, मीरा क्या करेगी? 10 लाख! इतना पैसा... कहाँ से लाऊँ? मकान मालिक ताला ठोक देगा!",
    "micro_hook": {"beat_id": "s07_b03", "payoff_scene_id": 8},
    "beats": [
      {"beat_id": "s07_b01", "speaker": "narrator", "text": "एक काल्पनिक मिसाल में मीरा की दुकान पर फ़ोन बजा। अब आप ही बताइए, मीरा क्या करेगी?", "performance_tags": ["suspense"]},
      {"beat_id": "s07_b02", "speaker": "meera", "text": "10 लाख! इतना पैसा... कहाँ से लाऊँ?", "performance_tags": ["shocked", "breathless"],
       "inline_cues": [{"tag": "hold", "after": "10 लाख!", "duration_ms": 380}],
       "sfx_triggers": [{"kind": "boom_impact", "anchor": "10 लाख!", "priority": "reveal"}]},
      {"beat_id": "s07_b03", "speaker": "meera", "text": "मकान मालिक ताला ठोक देगा!", "performance_tags": ["scared"]}
    ],
    "shots": [
      {"shot_id": "s07_sh01", "beat_id": "s07_b02", "anchor": "10 लाख!", "framing": "close_up", "visual_prompt": "Meera's shocked reaction in her shop"},
      {"shot_id": "s07_sh03", "beat_id": "s07_b03", "anchor": "मकान मालिक ताला ठोक देगा!", "framing": "interaction", "visual_prompt": "Meera imagines the shop's locked door"}
    ]
  }]
}
```

M1 validates cast links, stable scene, beat and shot IDs, hook and payoff references, the exact transcript, supported cue types and unique anchors. M2 synthesizes and measures each speaker turn before selecting art, then records scene, beat and shot IDs, intended and actual speaker and voice, cues, holds, SFX and BGM times, selected assets and alignment confidence in the storyboards. Cache keys follow the inputs of each asset, so a line edit regenerates only the changed turn and its dependent timing. A buffered episode without beats renders from the plain transcript.

### Visual pools

A scene can define a `visual_pool` of distinct frames (establishing, speaker, action insert, reaction) and reference them from `shots[].visual_id`. A returning speaker reuses the same frame (`A → B → A`) without a new image request. Scenes without a pool keep their base image, timed details and reframing.

```json
{
  "scene_id": 1, "setting_id": "kitabghar_cafe_interior", "image_file": "scene_001_wide.jpg",
  "visual_pool": [
    {"visual_id": "s1_v_wide", "role": "establishing", "framing": "wide", "character_ids": ["char_1", "char_2"],
     "visual_prompt": "Wide shot inside a warm amber bookstore cafe during heavy rain, Aanya and Kabir at a window table."},
    {"visual_id": "s1_v_chai", "role": "action_insert", "framing": "detail", "character_ids": ["char_2"],
     "visual_prompt": "Close-up of Kabir's hand sliding a glass of ginger chai across the table."},
    {"visual_id": "s1_v_kabir", "role": "speaker", "speaker": "kabir", "framing": "close_up", "character_ids": ["char_2"],
     "visual_prompt": "Warm close-up of Kabir speaking softly, rain on the window behind him."}
  ],
  "shots": [
    {"shot_id": "s1_sh1", "beat_id": "s1_b1", "anchor": "आन्या बारिश से बचने", "visual_id": "s1_v_wide", "transition": "cut"},
    {"shot_id": "s1_sh2", "beat_id": "s1_b1", "anchor": "अदरक वाली चाय आगे सरकाई", "visual_id": "s1_v_chai", "transition": "cut"},
    {"shot_id": "s1_sh3", "beat_id": "s1_b2", "anchor": "गरम चाय पहले से", "visual_id": "s1_v_kabir", "transition": "cut"}
  ]
}
```

- `visual_id` is unique across the episode (`s{scene_id}_v_{slug}`). `character_ids` lists only the characters visible in that frame so reference conditioning stays clean. A pool item's `speaker` lets a dialogue beat without an explicit shot fall back to that speaker's frame.
- M1 generates each pool item with only its own characters, the scene setting and its prompt, even when ordinary Long art is deferred, and sets `scene.image_file` to the establishing frame. A scene refresh replaces its pool under fresh filenames.
- The storyboard resolves a shot's asset from the pool item, then a speaker-matched pool item, then `scene.image_file` with a reframe. Speaker cuts follow measured turn starts; inserts follow word timing, then measured sentences or turn estimates. Cuts closer than 1.8 seconds merge.
- The Long image budget is shared across the episode: `scene count × 5` in Auto or a custom base of 1-120, plus 0, 10, 15 or 20% headroom (`floor(base × percent / 100)`). Each scene first gets a base frame; further slots are distributed in rounds, then spare slots go to timed details. Portraits, thumbnail and vertical art are counted separately; Trial keeps its free-provider limit.

| Scenes | Automatic base | +10% | +15% | +20% (default) |
| ---: | ---: | ---: | ---: | ---: |
| 10 | 50 | 55 | 57 | 60 |
| 12 | 60 | 66 | 69 | 72 |
| 14 | 70 | 77 | 80 | 84 |

For 12 scenes, a request for 48 frames uses 48 slots, 65 uses five reserve slots, and anything beyond 72 reuses available speaker or base artwork.

### Authored production plan

An authored entry that locks its spoken text saves a versioned `production_plan` inside `episode.json`, with a readable `production_plan.json` copy (the copy alone does not change the edit). It records `schema_version`, `revision`, `format`, `language`, `locks: ["spoken_text"]`, per-scene anchors (`spoken_sha256` and `line_ids` hashed from each line, so repeated lines keep distinct IDs) and `directions`: up to 12 cues per scene (`kind`, `anchor`, `occurrence`, `offset_ms`, `duration_ms`, optional `gain_percent` and `allow_trim`), protected words and a `silent` flag. M2 verifies the hashes, profile and anchors before rendering. Changes invalidate the previous preview.

### Original fiction: Story Bible and story review

A queue entry with `content_submission.story_profile` follows the fiction path. Entries without it keep their previous prompts, checkpoints, drafts and preview fingerprints.

The story review flow below applies when the draft carries a Story Bible. Fiction briefs generate one. An authored entry can supply one alongside the final narration or keep its genre metadata and use the ordinary authored path.

```mermaid
flowchart LR
    Intake["Portal intake: story profile, concept or Story Bible JSON"] --> Writer["M1 outline and script passes"]
    Writer -->|"invalid IDs, missing clue evidence or unearned reveal"| Writer
    Writer --> Package["story_package: cast, settings, speaker beats, shot intents"]
    Package --> Review["story_review: findings, plot similarity, genre questions"]
    Review --> Gate{"story_decision.json matches review_sha256?"}
    Gate -->|"no"| Hold["Draft kept; M1 moves to the next entry"]
    Gate -->|"yes"| Art["M1 artwork, then M2 Drive Preview"]
```

- `story_profile`: genre (catalog in `src/foliocase/channel/story_catalog.json`; only Mystery / Thriller / Suspense is enabled), subgenre, tone, mood, audience, visual style, intensity, ending, delivery (Long plus Short; story-decided or 2-20 target minutes), series and recurring character IDs, bounded creative text and an originality declaration. Copied into `content_profile` as `genre`, `subgenre`, `tone`, `audience_profile`, `visual_style` and `series_id`.
- `story_bible`: premise; world with up to six locations (`visual_anchor`, rules); 1-8 characters (role, `age_band`, `appearance_lock`, wardrobe rules, personality, goal, flaw, knowledge boundaries, arc and an optional voice for up to five speakers); relationships; props; timeline; setups; continuity rules; and for mysteries the central question, stakes, deadline, known and unknown facts, clues and red herrings with planted, payoff and resolution scenes and exact spoken `evidence`, reveal with clue IDs, payoff and spoiler terms. IDs are unique across the Bible.
- Scene fields: `location_id`, `time_id`, `character_ids`, `prop_ids`, `character_states`, `dialogue_turns` (exact narration phrases with a stable `line_id`), `shot_plan` (purpose, framing, anchor, action, prompt, characters, props), `setup_ids`, `payoff_ids`, `mood`, `continue_frame`, plus derived `continuity_notes`.
- Handoff: characters become the visual cast used for portrait references and image prompts; locations become recurring settings with `visual_basis: fictional_scene`; dialogue turns become cinematic speaker beats for Hindi single-paragraph narration (otherwise the narrator reads every line and the draft records `dialogue_voice_note` or `unvoiced_line_ids`); planned shots become cinematic shot intents; unplaced and unrendered actions are reported.
- `short_plan`: an adapted standalone Short with hook, context, conflict, optional turn and payoff beats (4-40 words each, 30-110 total), its own vertical visuals and title. `validated_short_story` accepts adapted lines only while they match the reviewed plan.
- `story_review`: status `pass`, `revise` or `blocked`, findings by severity (blocker, revision, suggestion), plot-similarity flags that each need an editor decision (`distinct`, or `intentional_series` for the same series), genre questions with evidence, and `review_sha256`.

### Series continuity

A story profile with `series_id` (and optionally `episode_number`, `series_title`, `recurring_character_ids`) links episodes. M1 reads `series/<series_id>/series.json`, rejects an episode number already registered to another episode, pins the locked cast in `script_progress.json` (`series_cast`) and adds it to the writing prompt. After validation `lock_bible` overwrites each recurring character's `name`, `age_band`, `appearance_lock`, `wardrobe_rules` and `voice` from the series and records `series_id` and `episode_number` on the Bible; required recurring characters must be present. `attach_portraits` adds `series_portrait` (file ID and path) to a visual cast entry when the SHA-256 of its appearance matches the registry, and the artwork stage uses that file as the identity reference instead of generating a portrait. `finalize_episode` calls `promote_release`, which copies only new portraits, appends new cast identities and registers the episode; existing entries always win and a failure never blocks archiving. After each Long upload `add_to_series_playlist` inserts it at the position after earlier episodes, records `series_playlist` on the receipt and in `series.json`, and M3's `backfill_series_playlists` retries failed or earlier entries with a verified client; inserts are skipped when the video is already in the playlist. M3's `backfill_series_promotions` promotes archived episodes whose release-time promotion failed (the `released_at` marker in `series.json`). M1 excludes a series episode from selection while an earlier queued episode is unreleased or unpromoted (`series_wait_reason`). The file IDs in `series_portrait` are part of the script and therefore of the preview fingerprint.

### Rebuild scope

| Change | Reused | Recomputed and reviewed |
| --- | --- | --- |
| Portal theme or reviewer comment | All media and the preview | UI only. |
| One spoken line | Unaffected voice units and saved images | The changed speech unit, timing, captions, downstream cue positions, affected cuts and the preview. |
| One picture | Script, narration and unrelated art | Affected shots, thumbnail or Short if referenced, then the preview. |
| Music or SFX | Script, speech, images and the unchanged picture track | Affected mixes, credit lines, encoded output, audio QA and the preview. |
| Reviewed title option | Saved media | The title-specific approval code. New unreviewed copy needs a fresh packaging review. |
| New channel defaults | Locked episode snapshots | New episodes use the new version. Buffered work needs an explicit re-apply. Release rechecks the account and policy. |

Render-affecting changes are bound to the preview fingerprint; legacy episodes with empty defaults keep their old digest. A normal cache hit makes no new paid request. An approved or uploaded release is locked before edits.

### Ownership boundaries

| Owner | Responsibility | Boundary |
| --- | --- | --- |
| `channel/` | Profile resolver, preset snapshots, story profile and format validation. | Old queue entries resolve to their original defaults. Channel copy lives in Drive. |
| `drafting/` | Outline, spoken text, authored import, Story Bible, performance planning and common scene IDs. | A poem never inherits a book bridge; an explainer never gets a fiction opening. |
| `editorial/` | Format and story review, evidence, variation, lessons and editor decisions. | Suggestions, required holds and approved lessons are separate records. |
| `artwork/`, `audio/`, `video/` | Turn the plan into asset requests and return media with provenance and timing. | A provider response never mutates the approved script or channel settings. |
| `pipeline/`, `services/` | Stage orchestration, persistence, caches, retries and receipts. | Launchers, mode flags, filenames and checkpoints stay compatible. |
| `publishing/`, `trials/` | Preview validation, release resume and private comparison. | Trial assets are never eligible for production approval. |
| `web/` and Actions | The same field definitions and validation as Python. | Browser, CLI and scheduled runs reach equivalent decisions from the same saved inputs. |
