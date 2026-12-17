# Architecture Diagram

FolioCase is a Python pipeline run by GitHub Actions. Its M0-M3 stages share durable state and episode assets through Google Drive, moving selected books from preparation through editorial review, video publishing, and analytics.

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
| M2 Short renderer | M2 editing | FFmpeg vertical-video pipeline | Builds a standalone three-beat story when supplied or reuses the episode hook, then adds vertical framing, captions, CTA, and audio mix. |
| M2 preview and approval | M2 release | QA and release gate | Saves media, metadata, storyboard, and QA results; only releases a preview whose approval matches the saved version. |
| M2 finalization | M2 persistence | Publication state transition | Writes upload details and book progress to state, then moves the completed episode from buffer to archive. |

### M2 Render and Upload Walkthrough

1. **Choose and gate an episode.** The M2 workflow supports production, private trial, voice-only recovery, caption recovery, and preview approval paths. Production selection reads Drive state and buffer, skips duplicates, unresolved M1 claim holds, and unchanged runtime holds, and resumes an upload if its final archive move did not complete.
2. **Prepare narration.** M2 restores cached narration where possible. Depending on workflow inputs and available configuration, ElevenLabs or up to eight parallel Indic Parler workers can prepare tracks; the renderer can also use Indic Parler, Edge TTS, Gemini TTS, or gTTS fallback paths. Saved timing data is reused where valid, and the same episode voice is carried into both video formats.
3. **Plan and render the long video.** M2 measures narration, aligns speech and captions, plans scene shots, and resolves missing art. It renders scene motion, chapter cards, brand clips, narration, music, and sound effects into the long video, and saves captions plus a timed storyboard. If measured runtime needs editorial attention, it stores a fingerprinted runtime hold instead of uploading.
4. **Render the Short.** M2 uses the supplied three-beat Short story when available; otherwise it builds from the episode hook and CTA. It creates a vertical edit with timed captions, scene or Short artwork, and its own audio mix and storyboard.
5. **Review or publish.** When production review is enabled, M2 saves the long video, Short, thumbnail, captions, storyboard, metadata, and QA results to Drive. The saved preview is released only with its matching approval. Without that gate, M2 schedules the long video about 48 hours ahead and schedules the Short at least 12 hours after the long video, or at least 10 minutes from now if that is later.
6. **Finalize and recover.** M2 records YouTube IDs, schedule, narration, mix, and caption status in the episode receipt; it updates `history.json` and `books.json`, then moves the episode folder from buffer to archive. Caption attachment has a separate recovery workflow.

M1 normalizes a provider's bare scene array or an object containing `scenes`, then continues to enforce scene IDs, order, and required fields. This keeps the generation boundary tolerant of equivalent response shapes without weakening script validation.
