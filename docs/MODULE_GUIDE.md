# FolioCase module guide and refactor plan

## Start here

Use the first row that matches the issue. Read the named entry point, the relevant function and its tests. Open the larger runner only when the problem crosses stages.

| Change area | First files and entry points today | Regression coverage |
| --- | --- | --- |
| Queue and title selection | `episode_selection.py` ranking, `m1_write_buffer.py` `choose_next_episode`, `categories.py` aliases | `test_episode_packaging.py`, `test_p3_workflows.py` |
| Outline, Hindi script, long/short structure | `m1_write_buffer.py` `generate_hinglish_script`, `episode_opening.py`, `episode_length.py`, `short_story.py` | `test_episode_length.py`, `test_short_bridge.py` |
| Evidence and editorial holds | `editorial_review.py`, `claim_trace.py`, `editorial_sources.json`; orchestration in M1 `apply_editorial_review` | `test_claim_trace.py`, `test_p0_production.py` |
| Artwork and fallback | `visual_direction.py`, M1 `upload_visuals`, M2 `resolve_long_art`, `trial_pipeline.py` | `test_visual_pacing.py`, `test_trial_mode.py` |
| Cast, speech, timing and provider fallback | `cinematic.py`, `narration_delivery.py`, `voice_catalog.py`, M2 `prepare_episode_voice` and `synthesize_episode` | `test_cinematic.py`, `test_provider_reliability.py` |
| Long/Short cuts, captions, cards and overlays | `visual_pacing.py`, `caption_timing.py`, `documentary_cards.py`, `context_labels.py`; M2 `render_long_video` and `build_vertical_short` | `test_visual_pacing.py`, `test_documentary_cards.py`, `test_context_labels.py`, `test_narrator_avatar.py` |
| Music, effects and mix | `background_music.py`, `scene_sfx.py`, `scene_sfx_synth.py`; M2 `music_mix_graph` and `assemble_long_video` | `test_p0_production.py`, `test_cinematic.py`, `test_visual_pacing.py` |
| Preview approval, upload, captions and retry | `production_review.py`, `episode_packaging.py`, `publishing_schedule.py`, `youtube_captions.py`; M2 `pending_review`, `release_preview`, `finalize_episode` | `test_episode_packaging.py`, `test_p0_production.py` |
| Analytics, lessons and cadence | `m3_autonomous_loop.py`, `youtube_analytics.py`, `editorial_lessons.py`, `publishing_schedule.py` | `test_p3_workflows.py`, `test_episode_packaging.py` |
| Private trial and local auditions | `trial_pipeline.py`, `cinematic_audition.py`, `narrator_preview.py` | `test_trial_mode.py`, `test_cinematic.py` |
| Drive, dashboard and Actions | `drive_utils.py`, `web/lib/drive.ts`, `web/lib/workflows.ts`, relevant route under `web/app/api`, `.github/workflows` | Drive/provider tests, dashboard typecheck and route tests |

For persisted formats, follow this order: `state/books.json` → buffer `script_progress.json` and `episode.json` → review assets and timed storyboards → upload receipt → archive and `state/history.json`. Credentials are resolved in Drive and YouTube adapters. A trial has its own state and caches.

## Proposed module boundaries

M1 is about 2,900 lines and M2 is about 4,400. Keep both command-line names as thin orchestration entry points. Extract by responsibility and testable entry point. Retain existing small modules when they already own the behavior.

| Extraction | Owns | Keep compatible |
| --- | --- | --- |
| `draft_generation.py` | Outline, two writing passes, language repair and script assembly | Checkpoint identifiers, prompt fingerprints, trial and production fallback. |
| `artwork_pipeline.py` | Cloudflare/Pollinations asset generation, references, reuse, refresh and budgets | Existing image filenames, review fingerprints and Drive references. |
| `speech_pipeline.py` and provider adapters | Voice selection, track plans, worker protocol, synthesis, cache and word timing | Voice cache identities, paid request reuse, cast fallback and PCM format. |
| `render_long.py`, `render_short.py`, `media_mix.py` | Timelines and encode, separate edits, audio graph | Measured timing, SRT/ASS, chapters, aspect ratios and storyboard schemas. |
| `episode_release.py` | Preview release, scheduling, caption attachment, retries and archival | Approval codes, saved YouTube IDs, Long-before-Short order and resumed receipts. |
| `episode_store.py` | Stage-aware reads and writes of episode records and assets | Drive file IDs, atomic writes/retries and the current archive layout. Extract only after caller behavior is mapped. |

Dependency direction is runner → stage use case → existing planning and domain helpers. Storage, provider and publisher adapters sit at the edge. Keep workers callable without importing a full runner. Introduce a shared type only at a real boundary, such as an episode draft, resolved voice tracks or a publish receipt. Avoid a general-purpose utilities module.

## Blocker and fallback rules

Audit existing validators before moving them. Preserve the reason, owner and recovery path for each check.

| Condition | Expected pipeline behavior |
| --- | --- |
| Unsupported consequential claim, rights conflict, unclear publication identity or changed approval digest | Preserve the draft and hold release with the exact reason and evidence. |
| Unplayable or mismatched media, invalid captions, or an upload with an unknown outcome | Hold the affected release. Reuse verified work and resolve the existing receipt before another upload. |
| Missing alternate art, optional effect, avatar, advisory model, analytics or metadata embellishment | Keep the core episode usable with the current fallback and record what happened. |
| Narrator provider unavailable | Try the configured fallback, preserve speaker identity where possible and record the actual voice for review. |
| Runtime outside a planning band | Report the measured runtime. Preserve coherent narration. The production delivery window remains an explicit release constraint. |
| Style preferences such as word count, number of cuts or hook punctuation | Guide the model and flag meaningful review issues. Keep validation focused on fields the pipeline actually needs. |

Reuse existing verdicts wherever they already describe the outcome. Keep editorial holds scoped to the affected episode so the next eligible one can proceed. Keep trial, review and published state distinct. A read-only credential failure should surface as unavailable evidence.

## Migration order and acceptance

1. Freeze the current inputs and outputs with the existing tests and two saved episode fixtures: an older buffered episode and a new story-led episode. Capture draft JSON, cache keys, voice/storyboard timing, preview fingerprint and upload call order.
2. Extract pure draft and media calculations first, then artwork, speech and release orchestration. Make one extraction per reviewable change. Preserve CLI flags and re-export existing public functions temporarily for callers such as trial, pilot and test runners.
3. Move Drive and provider calls behind narrow interfaces after the extracted code has stable inputs. Verify partial failure and retry before removing compatibility imports. Keep existing workflow and filesystem contracts during the move.
4. Audit validators and simplify duplicated checks after parity. Prove fallback branches, prior approvals and stored data behavior before changing any editorial policy.
5. Once stable, add a short root `AGENTS.md` that points to this guide and lists the baseline test command and the release safeguards. Maintain those two routing files. Update this table when responsibility moves.

Acceptance is a thinner M1/M2, an agent finding the edit and tests from this guide, unchanged results on saved data, no duplicate upload on resume, and explicit fallback reasons in preview output.

Run the suite with `PYTHONPATH=src python -m pytest` after installing the repository dependencies. Encoded media tests also use FFmpeg, FFprobe and a Devanagari font. This document is the plan. Module extraction and the proposed root routing file are future changes.
