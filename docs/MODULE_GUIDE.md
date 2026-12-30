# FolioCase module guide

Python modules live under `src/foliocase/`. Use the package links to find the code for a stage, then look up the closest tests below.

| Package | What belongs here |
| --- | --- |
| [pipeline](../src/foliocase/pipeline) | M0-M3 commands, buffer and render orchestration, and M2 target selection |
| [channel](../src/foliocase/channel) | Channel profiles, brand copy, book catalog, categories and episode queue |
| [drafting](../src/foliocase/drafting) | Outlines, scripts, narration structure, runtime planning and draft checkpoints |
| [editorial](../src/foliocase/editorial) | Evidence, review, title options, lessons and the bundled source packs |
| [artwork](../src/foliocase/artwork) | Image generation, asset refresh and visual direction |
| [audio](../src/foliocase/audio) | TTS, voice caches, mixing, BGM, sound effects and audio catalogs |
| [video](../src/foliocase/video) | Long and Short rendering, edit timing, captions, cards and avatar overlays |
| [publishing](../src/foliocase/publishing) | Drive preview approval, YouTube release, caption recovery and analytics |
| [trials](../src/foliocase/trials) | Private trials, editorial pilots and local auditions |
| [services](../src/foliocase/services) | Drive access, model endpoints, retries and cost receipts |

## Find the owning module

Python paths below are relative to `src/foliocase/`. Test names are relative to `tests/` unless a web path is shown.

| Task | Start here | Related tests |
| --- | --- | --- |
| Change M1 CLI flags or the production buffer flow | `pipeline/m1_write_buffer.py` `cli`, `pipeline/buffer_workflow.py` `main` | `test_p0_production.py`, `test_trial_mode.py` |
| Pick the next book or normalize a category | `channel/episode_queue.py` `choose_next_episode`, `channel/episode_selection.py`, `channel/categories.py` | `test_p3_workflows.py`, `test_example_name_reuse.py` |
| Change the outline or the Hindi story structure | `drafting/draft_outline.py` `generate_outline`, `drafting/draft_generation.py` `generate_hinglish_script`, `drafting/draft_guidance.py` | `test_episode_length.py`, `test_short_bridge.py` |
| Fix a writing retry, length problem or invalid draft | `drafting/draft_progress.py` `ScriptProgress.run`, `drafting/draft_models.py` for provider calls, `drafting/draft_validation.py` and `drafting/draft_revision.py` | `test_provider_reliability.py`, `test_episode_length.py`, `test_cost_receipt.py` |
| Review a claim, retry a held draft or prepare title options | `editorial/buffer_editorial.py` `apply_editorial_review` and `review_saved_episode`, `editorial/editorial_review.py`, `editorial/claim_trace.py` | `test_claim_trace.py`, `test_p0_production.py`, `test_editorial_suggestions.py` |
| Generate, refresh or reuse episode artwork | `artwork/artwork_assets.py` `upload_visuals`, `artwork/artwork_providers.py`, `video/render_assets.py` `resolve_long_art`, `artwork/visual_direction.py` | `test_visual_pacing.py`, `test_trial_mode.py` |
| Prepare narration, choose a cast or debug a voice fallback | `audio/speech_pipeline.py` `prepare_episode_voice`, `audio/speech_tracks.py`, `audio/speech_providers.py`, `audio/voice_catalog.py` | `test_cinematic.py`, `test_episode_length.py`, `test_cost_receipt.py` |
| Fix paid audio, Indic/HF workers or cached timing | `audio/elevenlabs_prefetch.py` `build_elevenlabs_voice`, `audio/elevenlabs_voice.py` for requests, `audio/voice_prefetch.py` `build_hf_voice_shard`, `audio/speech_cache.py` | `test_visual_pacing.py`, `test_episode_length.py`, `test_cinematic.py` |
| Change the video style (image or 2.5D), depth parallax, atmosphere or the 2.5D render shards | `video/video_style.py`, `video/motion/` (`depth`, `parallax`, `atmosphere`, `renderer`), `video/render_clips.py` `picture_moves`, `pipeline/motion_jobs.py`, `pipeline/render_workflow.py` `settle_video_style` | `test_video_style.py` |
| Change Long or Short cuts, captions, cards or narrator overlays | `video/render_long.py` `render_long_video`, `video/render_short.py` `build_vertical_short`, `video/render_opening.py` for Long bookends, `video/render_clips.py` and `video/render_shared.py` | `test_visual_pacing.py`, `test_documentary_cards.py`, `test_context_labels.py`, `test_narrator_avatar.py` |
| Change audio mix, music selection or sound effects | `audio/media_mix.py`, `video/render_assets.py` `prepare_background_music`, `audio/soundtrack.py`, `audio/scene_sfx.py` | `test_p0_production.py`, `test_cinematic.py`, `test_episode_packaging.py` |
| Change M2 CLI, buffered episode selection or preview construction | `pipeline/m2_render_upload.py` `cli`, `pipeline/render_queue.py` `m2_input`, `pipeline/render_workflow.py` `main`, `publishing/production_review.py` | `test_episode_length.py`, `test_trial_mode.py`, `test_episode_packaging.py` |
| Change approval, upload, captions, publishing metadata or archival | `publishing/episode_release.py` `pending_review`, `release_preview` and `finalize_episode`, `publishing/publish_metadata.py`, `publishing/publishing_schedule.py`, `publishing/youtube_captions.py` | `test_episode_packaging.py`, `test_p0_production.py`, `test_p3_workflows.py` |
| Update analytics, approved lessons or the queue replenishment loop | `pipeline/m3_autonomous_loop.py`, `publishing/youtube_analytics.py`, `editorial/editorial_lessons.py`, `publishing/publishing_schedule.py` | `test_p3_workflows.py`, `test_story_analytics.py`, `test_episode_packaging.py` |
| Run a private trial, pilot or local audition | `trials/trial_pipeline.py`, `trials/editorial_pilots.py`, `trials/cinematic_audition.py`, `trials/narrator_preview.py` | `test_trial_mode.py`, `test_cinematic.py` |
| Export one private scene to TakeLab and verify its offline picture candidate | `trials/takelab.py`, `trials/takelab_drive.py`, M2 Trial output and the Long renderer's scene callback | `test_takelab_trial.py`, `test_trial_mode.py`, web workflow regressions, [TakeLab pilot](takelab/README.md#run-the-private-scene-adapter) |
| Plan shot framing and visible cast, then render and review TakeLab keyframes | `trials/takelab_storyboard.py`, `trials/takelab_keyframes.py`, `artwork/comfyui.py`, `artwork/keyframe_qa.py` | `test_takelab_storyboard.py`, `test_takelab_keyframes.py`, [shot planning](takelab/README.md#plan-shots-that-are-easier-to-animate) |
| Dispatch and verify private TakeLab motion, lip-sync and Foley | `trials/takelab_motion.py`, `video/motion/takelab_media.py`, `artwork/comfyui.py` | `test_takelab_motion.py`, [Phase 3 motion](takelab/README.md#run-phase-3-motion-lip-sync-and-foley-locally) |
| Mix private TakeLab narration, approved Foley and authored audio | `trials/takelab_audio.py`, `audio/takelab_mix.py`, `audio/mastering.py` | `test_takelab_audio.py`, `test_takelab_motion.py`, `test_loudness_master.py`, [Phase 4 audio](takelab/README.md#run-phase-4-audio-mixing-and-mastering-locally) |
| Assemble and verify private TakeLab playback with picture, titles, outro and AAC | `trials/takelab_assemble.py`, `video/motion/takelab_assembly.py` | `test_takelab_assembly.py`, `test_takelab_motion.py`, [Phase 5 assembly](takelab/README.md#run-phase-5-assembly-and-delivery-checks-locally) |
| Promote a verified TakeLab scene into a complete FolioCase preview and approve release | `publishing/takelab_preview.py`, `pipeline/render_workflow.py`, `publishing/episode_release.py` | `test_takelab_preview.py`, `test_episode_packaging.py`, [Phase 6 preview and release](takelab/README.md#run-phase-6-with-a-saved-buffered-episode) |
| Dispatch a private TakeLab scene on Actions and Modal with R2 handoffs | `trials/takelab_cloud.py`, `trials/takelab_modal.py`, `.github/workflows/takelab_cloud.yml` | `test_takelab_cloud.py`, [hosted pilot setup](takelab/README.md#run-the-hosted-actions-modal-and-r2-pilot) |
| Route the portal Video style to a hosted TakeLab scene and private M2 preview | `publishing/episode_release.py`, `trials/takelab_daily.py`, `trials/takelab_modal.py`, `.github/workflows/m2_render_upload.yml` | `test_takelab_daily.py`, `test_takelab_preview.py`, [daily schedule and motion setup](takelab/README.md#use-takelab-on-the-daily-m2-schedule) |
| Direct authored scenes and compare private mixes | `drafting/production_plan.py`, `audio/authored_cues.py`, `web/lib/production-plan.ts`, `web/components/cue-editor.tsx` | `test_production_plan.py`, `test_adaptive_preview.py`, [replay instructions](TESTING.md#commands) |
| Add or change a fiction genre, its writer instructions or review questions | `channel/story_catalog.json`, `channel/story_profile.py`, `web/lib/story-profile.ts`, `web/components/story-profile-fields.tsx` | `test_story_fiction.py`, `web/tests/regressions.test.cjs` |
| Change the Story Bible, dialogue turns, shot plans or the fiction Short | `drafting/story_bible.py` for validation, `drafting/story_writer.py` for prompts, `drafting/story_package.py` for the art, voice and render handoff, `drafting/short_story.py` | `test_story_fiction.py` |
| Change the story review, plot similarity or the story approval gate | `editorial/story_review.py`, `editorial/variation.py` `compare_story`, `web/lib/story-approval.ts`, `web/components/story-review-panel.tsx` | `test_story_fiction.py`, `web/tests/regressions.test.cjs` |
| Change preview loudness, caption coverage, asset licences or frame similarity | `publishing/production_review.py`, `artwork/image_similarity.py`, `pipeline/render_workflow.py` | `test_production_qa.py`, `test_story_fiction.py` |
| Change series continuity, canonical portraits or series playlists | `channel/series.py` for the record, cast lock and portrait promotion, `publishing/series_playlist.py`, `artwork/artwork_assets.py` portrait loop, `drafting/story_writer.py` `with_series` | `test_series.py`, `web/tests/regressions.test.cjs` |
| Change the JSON import examples or their AI prompts | `web/lib/episode-examples.ts` (source of `docs/story-ai-prompt.txt` and `docs/story-sound-ai-prompt.txt`), `docs/episode-example.json`, `docs/episode-sound-example.json` | `web/tests/regressions.test.cjs`, `test_story_fiction.py` |
| Change non-book treatments, briefs or source requirements | `channel/content_formats.py`, `drafting/format_draft.py`, `drafting/authored_draft.py`, `web/lib/authored-queue.ts` | `test_format_draft.py`, `test_channel_portal.py` |
| Define a channel preset and save its version in the queue | `web/components/preset-editor.tsx`, `web/lib/creative-presets.ts`, `web/app/api/creative-presets`, `web/app/api/authored`, `channel/content_formats.py` | `test_adaptive_isolation.py`, `web/tests/regressions.test.cjs` |
| Inspect repeated passages, approved lessons or the selected opening | `editorial/variation.py`, `editorial/editorial_lessons.py`, `web/components/lesson-editor.tsx`, `web/lib/lesson-approval.ts` | `test_variation.py`, `test_p3_workflows.py`, `test_adaptive_isolation.py` |
| Manage channel pronunciations and occurrence corrections | `audio/pronunciation.py`, `audio/speech_tracks.py`, `drafting/format_draft.py`, `drafting/draft_generation.py`, `web/components/channel-dictionary.tsx`, `web/components/pronunciation-editor.tsx`, `web/lib/channel-profile.ts` | `test_format_draft.py`, `test_cinematic.py`, `test_production_plan.py`, `web/tests/regressions.test.cjs` |
| Compare saved previews, inspect timed cues and usage | `web/components/render-review.tsx`, `web/lib/preview-versions.ts`, `web/app/api/preview-versions/route.ts`, `web/lib/episode-library.ts` | `test_adaptive_preview.py`, `web/tests/regressions.test.cjs` |
| Change Drive-backed channel profiles or authored formats | `channel/channel_profile.py`, `drafting/authored_draft.py`, `web/lib/channel-profile.ts` and `/api/channel` | `test_channel_portal.py`, `web/tests/regressions.test.cjs` |
| Debug episode history, preview approval or Actions administration | `web/lib/episode-library.ts`, `/api/episodes`, `/api/actions`, `publishing/episode_release.py` | `test_episode_packaging.py`, `web/tests/regressions.test.cjs` |
| Change portal run options or the dependent Drive selectors | `web/components/pipeline-run-form.tsx`, `/api/workflow-options`, `web/lib/workflows.ts` | `web/tests/regressions.test.cjs` |
| Debug Drive, dashboard or Actions | `services/drive_utils.py`, `web/lib/drive.ts`, `web/lib/workflows.ts`, the matching `web/app/api` route and `.github/workflows` | `test_p0_production.py`, dashboard typecheck and route tests |

## Follow a production episode

1. M1 selects an entry from `state/books.json` using queue, history and cadence records. Books use `drafting/draft_generation.py`. Non-book entries go through `drafting/format_draft.py`. Final narration bypasses the writer. Briefs use the `format_outline` and `format_script` passes. `drafting/draft_progress.py` stores checkpoints in `script_progress.json`. The draft, review status and artwork references are saved under the episode's buffer folder.
2. M2 reads the eligible buffered episode. `audio/speech_pipeline.py` restores or generates voice tracks. The Long and Short renderers use measured audio to build the cuts, captions and timed storyboards. `pipeline/render_workflow.py` prepares the review assets and records any runtime hold.
3. `publishing/episode_release.py` checks the preview approval and resumes from saved upload IDs when present. The Long establishes the release record before the Short. Archival completes the episode and updates `state/history.json`.

For a fiction brief or an authored episode with a supplied Story Bible, M1 validates the Bible and saves `story_review` before production artwork. The portal saves a decision against that review's `review_sha256` in `story_decision.json`. M1 resumes when the approved draft is selected. M2 uses the packaged cast, shot intents and valid adapted Short. See [original fiction operations](OPERATIONS.md#original-fiction).

Trial mode reads an eligible source or drafts privately. Its episode, render signatures and voice caches live under `FolioCase/trials`.


## Artwork handoff

For [multi-visual scenes](ARCHITECTURE.md#visual-pools), start with `artwork/visual_pool.py` for validation and allocation, `artwork/artwork_assets.py` for M1 generation and refresh, `drafting/cinematic.py` for speaker and anchor timing, and `video/render_shared.py` for playable frame selection. Run `tests/test_visual_pool.py` for the encoded café scene, Trial, preview identity and the 12-scene budget.

M1 production buffers the thumbnail and Short artwork and can defer Long scene art until narration is timed. M1 refresh writes the selected scene, thumbnail, Short image or full artwork set under new names and saves those references in the buffered episode. M2 reuses saved Long scene images. It can generate missing base frames and distinct detail shots selected from the measured audio. Repeated detail requests matching a saved base use the base image.

M1 refresh targets an explicit episode. M2 Production and Drive Preview accept a buffered episode ID. Leaving it blank lets the queue select the next eligible episode, with an unfinished release taking priority in Production. Both modes use the full Long and Short renderer. Drive Preview saves the review package in Drive. Approval uses the saved package and its exact code. The portal offers scene selection for M1 artwork refresh and private M2 Trial, which writes to the existing trial folder and uses free-resource providers. HF voice-only prepares audio without a render. Caption retry attaches the existing SRT to the saved Long video ID.

## Make a change

- Import the owning module, for example `from foliocase.video import render_assets`. In tests, patch dependencies on the module that calls them. For `resolve_long_art`, patch `foliocase.video.render_assets.upload_visuals`.
- Keep each edit at the stage that owns the decision. Use `services/drive_utils.py` for Drive primitives. Episode reads and writes stay with the stage responsible for the associated state transition.
- For prompt edits, check `drafting/draft_progress.py` and test an existing checkpoint as well as a fresh story-first draft. Prompt text and stage names determine checkpoint reuse.
- For speech or render edits, check track names, word timing and saved storyboards. Shared speech files own PCM format and cache identities. Shared rendering files own encoding and reusable overlays.
- For release edits, check exact preview digest, partial upload handling and archival order. A claim, rights, approval or media hold needs a specific recovery reason. Optional artwork, effects and model advice use their existing fallback paths.

## Run locally

Run these from the repository root. The two scripts directly under `src/` are compatibility launchers for existing M1 and M2 commands and flags. Other tools run as package modules.

| Task | Command |
| --- | --- |
| M0 Drive setup | `PYTHONPATH=src python -m foliocase.pipeline.m0_init` |
| M1 flags | `python src/m1_write_buffer.py --help` |
| M2 flags | `python src/m2_render_upload.py --help` |
| M3 analytics and queue | `PYTHONPATH=src python -m foliocase.pipeline.m3_autonomous_loop` |
| Caption recovery | `PYTHONPATH=src python -m foliocase.publishing.youtube_captions EPISODE_ID` |
| Cinematic audition | `PYTHONPATH=src python -m foliocase.trials.cinematic_audition --help` |
| Narrator preview | `PYTHONPATH=src python -m foliocase.trials.narrator_preview --help` |
| Editorial pilots | `PYTHONPATH=src python -m foliocase.trials.editorial_pilots --help` |

Run `PYTHONPATH=src python -m pytest -q` after installing `requirements.txt` and pytest. FFmpeg and FFprobe should be on `PATH` for encoded media tests. Set `FOLIOCASE_TEST_HINDI_FONTS` to the directory containing a Devanagari test font if it is installed outside the standard paths. The Indic model worker has additional dependencies in `requirements-indic.txt`.

How to run each workflow is in [operations](OPERATIONS.md), data contracts in [architecture](ARCHITECTURE.md), test commands in [testing](TESTING.md), current state in [status](STATUS.md) and future plans, including multiple channels, in the [roadmap](ROADMAP.md).
