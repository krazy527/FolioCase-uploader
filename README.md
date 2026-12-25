# FolioCase

FolioCase produces Hindi YouTube Long videos and standalone Shorts. It writes or packages the script, reviews it, casts and records narration and dialogue, generates artwork, mixes music and effects, renders both cuts, holds them for human approval when required, publishes them and learns from analytics. GitHub Actions runs the pipeline, Google Drive stores all state and media, and a private Next.js portal manages the channel.

## Content paths

| Path | Input | What FolioCase does |
| --- | --- | --- |
| Book narration | A book in the queue, optional notes and source excerpts | Ranks the queue, writes a Hindi/Hinglish story-led episode with a hook, book bridge and payoff, traces every material claim to supplied evidence, and holds unsupported claims. |
| Authored episode | Final narration in a format (original story, poetry, children’s story, explainer, custom) | Keeps the words exactly, optionally locks them and adds directed sound cues, then produces both cuts. |
| Writing brief | A brief in Hindi or English, optional creator preset | Writes an outline and script with an alternate opening, variation checks and optional standalone Short. Explainers need exact source excerpts. |
| Original fiction | A brief or authored story with a genre profile (Mystery / Thriller / Suspense first) | Writes a Story Bible and dialogue from a brief or uses supplied story metadata with authored text. Reviews clues and plot similarity before the editor approves artwork. |
| Series | Fiction episodes sharing a `series_id` and `episode_number` | Locks recurring characters' identity and voice, reuses their portraits from the first released episode, and adds each Long to a series playlist in episode order. |

All paths share the same renderer, review package, approval and release rules.

## Pipeline

| Stage | Responsibility |
| --- | --- |
| [M0 · Setup](src/foliocase/pipeline/m0_init.py) | Creates missing Drive state and preserves settings, queue progress and history. |
| [M1 · Write and buffer](src/foliocase/pipeline/m1_write_buffer.py) | Selects the next eligible entry, plans length, writes, reviews (editorial or story review), prepares thumbnail and Short art and buffers the episode. Held drafts stay in Drive while M1 moves on. |
| [M2 · Render and upload](src/foliocase/pipeline/m2_render_upload.py) | Restores or synthesizes narration and cast voices, plans shots from measured audio, resolves artwork, mixes BGM and effects, renders Long and Short with captions and storyboards, then saves a Drive Preview or schedules the release (Long before Short, saved IDs reused on retry). |
| [M3 · Learn and refill](src/foliocase/pipeline/m3_autonomous_loop.py) | Syncs stats and optional analytics for Longs and Shorts, records editorial observations, proposes lessons for editor approval and refills the queue. |

M1 and M2 run daily and M3 weekly; only one runs at a time. A private **Trial** mode uses free providers and its own Drive folder. Details: [operations](docs/OPERATIONS.md) and [architecture](docs/ARCHITECTURE.md).

## Quick start

1. **Drive and credentials.** Create the Google and YouTube OAuth credentials and the provider keys you use, and store them as GitHub Actions secrets. Optionally set `FOLIOCASE_DRIVE_ROOT_ID` to use an existing Drive folder instead of `FolioCase/`.
2. **Initialize state.** Run **Actions → M0** once to create `state/` files with defaults.
3. **Deploy the portal.** Follow the [portal guide](web/README.md) (Vercel root `web`, server-only credentials, GitHub OAuth allow-list).
4. **Configure the channel.** In **Channel settings** set identity, narrator, release mode, language, audience, fiction defaults and the pronunciation dictionary.
5. **Queue work.** Add books, authored episodes or briefs in **Content queue**. Try **M1 Trial** first, then production. For a fiction brief, review the generated story in Buffer and approve it for artwork before resuming M1. See [original fiction operations](docs/OPERATIONS.md#original-fiction).
6. **Review and approve.** Run **M2 → Drive Preview**, review the package and scorecard, and approve the exact preview to release it.

Local development uses Python 3.11 and a current FFmpeg (6.x):

```sh
python3.11 -m venv .venv && . .venv/bin/activate
pip install -r requirements.txt pytest
PYTHONPATH=src python -m pytest -q
npm --prefix web ci && npm --prefix web test
```

See [testing](docs/TESTING.md) for fonts, FFmpeg requirements and the full command list.

## Main configuration

| Where | Setting | Purpose |
| --- | --- | --- |
| Actions secrets | `OPENAI_API_KEY`, `GEMINI_API_KEY` | Production writing and review fallbacks. |
| Actions secrets | ElevenLabs key, `ELEVENLABS_CAST_VOICE_IDS` | Narration and character casting. |
| Actions secrets | Optional `FREESOUND_API_KEY` | Free CC0 recordings for custom sound cues (paid ElevenLabs sound generation uses the ElevenLabs key). |
| Actions secrets | `CLOUDFLARE_ACCOUNT_ID`, `CLOUDFLARE_API_TOKEN`, `POLLINATIONS_API_KEY` | Artwork and fallback. |
| Actions secrets | `GOOGLE_YT_REFRESH_TOKEN` (with `youtube.force-ssl`), optional `GOOGLE_YT_ANALYTICS_REFRESH_TOKEN` | Upload, captions and analytics. |
| Actions secrets | `NVIDIA_API_KEY`, `GEMINI_TRIAL_API_KEY`, optional `NVIDIA_REVIEW_API_KEY` | Trial writing and the optional second review. |
| Actions variables | `FOLIOCASE_REVIEW_REQUIRED`, `FOLIOCASE_REVIEW_ON_VOICE_FALLBACK`, `FOLIOCASE_EDITORIAL_REVIEW` | Approval and review policy. |
| Actions variables | Optional `FOLIOCASE_PLOT_EMBEDDINGS=gemini` | Adds Gemini embeddings to story similarity in M1 (uses `GEMINI_API_KEY`). |
| Actions variables | `FOLIOCASE_ELEVENLABS_MODEL`, `FOLIOCASE_PRESENTATION_PROFILE`, `FOLIOCASE_NARRATOR_AVATAR`, `NVIDIA_TRIAL_TEXT_MODEL`, `NVIDIA_REVIEW_ENDPOINT`, `NVIDIA_REVIEW_MODEL`, `FOLIOCASE_DRIVE_ROOT_ID` | Voice mode, cinematic default, avatar, Trial and review models, Drive root. |
| Portal environment | `GEMINI_IDEATION_API_KEY` and the variables in the [portal guide](web/README.md#environment-variables) | Ideas, story concepts, scene repair and portal access. |
| Drive `state/brand.json` | Channel settings saved by the portal | Identity, voice, content, release mode, cadence, image budget, dictionary, fiction defaults. |

## Documentation

| Document | Contents |
| --- | --- |
| [Operations](docs/OPERATIONS.md) | Running every workflow, the content queue, presets, fiction, review and release, voice, picture, sound, Trial, pilots and analytics. |
| [Architecture](docs/ARCHITECTURE.md) | Diagrams, components, Drive data layout, episode contracts and rebuild scope. |
| [Module guide](docs/MODULE_GUIDE.md) | Where the code for each task lives and its closest tests. |
| [Creative guide](docs/CREATIVE_GUIDE.md) | Editorial standards: hooks, narration, dialogue, picture, sound, fiction genres, packaging and originality. |
| [Testing](docs/TESTING.md) | Environment, commands, FFmpeg, test map, release gates and acceptance checklists. |
| [Status](docs/STATUS.md) | What is implemented, the evidence, pending live acceptance and incident history. |
| [Quality plan](docs/QUALITY_PLAN.md) | Honest review of quality versus features, the pilot and benchmarking plan, and detailed levers for script, voice, picture and sound. |
| [Roadmap](docs/ROADMAP.md) | Future plans: the fiction pilot, audience learning, creator controls, multiple channels, portal and infrastructure. |
| [Portal guide](web/README.md) | Deploying and configuring the portal and its provider reports. |
| [JSON import examples](docs/episode-example.json) | A complete authored fiction episode, a [sound-only variant](docs/episode-sound-example.json) and their AI prompts ([fiction](docs/story-ai-prompt.txt), [sound](docs/story-sound-ai-prompt.txt)). |
| [Dynamic SFX spec](docs/dynamic-sfx-spec.md) | On-demand custom sound effects (implemented). |
| [Video style](docs/VIDEO_STYLE.md) | Choosing image or 2.5D video: depth parallax and parallel render shards (implemented), layered characters (planned). |
| [TakeLab integration](docs/takelab/README.md) | Reviewed TakeLab behavior, selected cloud video pipeline, FolioCase implementation map and private pilot gates. |

Current state: the book pipeline runs in production; the adaptive formats and the original fiction workflow are implemented and locally tested, with live provider, listening and pilot acceptance still open. See [status](docs/STATUS.md).
