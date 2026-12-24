# Testing and acceptance

How to test FolioCase locally, which tests cover what, and how a release is accepted. Current results are in [status](STATUS.md).

## Environment

| Requirement | Notes |
| --- | --- |
| Python 3.11 | Workflows use 3.11; the code uses `hashlib.file_digest` and `unittest` features that 3.10 lacks. Install `requirements.txt` and `pytest`; it includes `numpy`, `onnxruntime` and `opencv-python-headless` for 2.5D. `requirements-indic.txt` is only for the local Indic Parler worker. |
| FFmpeg and FFprobe 6.x | Matches the `ubuntu-latest` runners; 4.4 is too old. Needed for encoded media tests and rendering. See [FFmpeg](#ffmpeg). |
| Fonts | Noto Sans Devanagari (and DejaVu). Set `FOLIOCASE_TEST_HINDI_FONTS` to the font directory if it is not in a standard path. libass is needed for captions and disclosure cards. |
| eSpeak NG with Hindi data | Synthetic speech for the opt-in adaptive preview replay. |
| Node 22 | For the portal: `npm --prefix web ci`. |

## Commands

```sh
PYTHONPATH=src python -m pytest -q                       # full default Python suite
PYTHONPATH=src python -m pytest -q tests/test_story_fiction.py tests/test_story_analytics.py tests/test_production_qa.py
PYTHONPATH=src python -m pytest -q tests/test_episode_packaging.py tests/test_p0_production.py   # release safety
PYTHONPATH=src python -m pytest -q tests/test_production_plan.py tests/test_channel_portal.py
PYTHONPATH=src FOLIOCASE_ADAPTIVE_PREVIEW=1 python -m pytest -q tests/test_adaptive_preview.py  # opt-in media replay
python src/m1_write_buffer.py --help && python src/m2_render_upload.py --help                    # launchers
npm --prefix web test && npm --prefix web run typecheck && npm --prefix web run lint && npm --prefix web run build
```

The adaptive replay writes `output/trials/adaptive/<sample>/{original,replay}/` with both cuts, timing boards and a `receipt.json` (script, asset hashes, checks, scorecard). The book sample uses the generated-format packaging fixture and the two authored inputs live in `tests/fixtures/adaptive.json`. No model or publishing request is made; samples use local card art and synthetic speech, so listening review stays separate.

Web tests compile the real TypeScript with mocked service boundaries and never dispatch workflows, edit Drive files or rotate secrets. Python and portal parity tests pin shared values (story catalog, lesson fingerprints).

The **Tests** workflow (`.github/workflows/tests.yml`) runs on every push and pull request: the Python suite with FFmpeg, fonts and eSpeak NG from apt on `ubuntu-latest` (so the encoded media tests run), both launchers, and the portal's tests, typecheck, lint and build. Locally, run the same suites before merging.

## FFmpeg

The renderer needs FFmpeg 6.0 or newer. `media_tools.unsupported_media_tools()` checks the installed version: M2 production, Drive Preview and Trial renders stop before any work with a readable `[Error]`, and the nine encoded media tests are skipped with the same reason (`pytest -rs` lists them). FFmpeg 4.4 (Ubuntu 22.04's default) lacks:

| Feature | Used for | On FFmpeg 4.4 |
| --- | --- | --- |
| `alimiter` `latency=true` | Voice tracks and final mixes | Option missing |
| `-fps_mode` | Pooled Long encode | Option missing (4.4 has `-vsync`) |
| `showfreqs` `rate` | Audio bars on clips | Option missing |
| `sidechaincompress` in the ducking graphs | Music ducking | Formats cannot be negotiated |
| FFprobe frame `pts_time` | Timeline test | Reported as `pkt_pts_time`; the test reads either field |

The production workflows install FFmpeg on `ubuntu-latest`. The 18 December documentation recheck passed 284 tests with a bundled FFmpeg 7.0.2 build and adaptive media checks enabled. Install FFmpeg 6.x or newer, including `ffprobe`. See [local verification](STATUS.md#local-verification).

- a static build placed in `~/.local/bin` ahead of `/usr/bin` on `PATH` (no root, system FFmpeg untouched);
- a PPA such as `ppa:ubuntuhandbook1/ffmpeg7` (replaces the system FFmpeg);
- Ubuntu 24.04, or tests inside an `ubuntu:24.04` container.

## Test map

| Capability | Code | Tests |
| --- | --- | --- |
| Format and genre profile | `channel/content_formats.py`, `channel/story_profile.py`, presets | `test_story_fiction.py`, `test_channel_portal.py`, web regressions |
| Brief writing and checkpoints | `drafting/format_draft.py`, `drafting/story_writer.py`, `drafting/draft_progress.py` | `test_format_draft.py`, `test_story_fiction.py`, `test_provider_reliability.py` |
| Authored packaging and Story Bible | `drafting/authored_draft.py`, `drafting/story_bible.py`, `drafting/story_package.py` | `test_channel_portal.py`, `test_story_fiction.py` |
| Book outline, script and length | `drafting/draft_generation.py`, `drafting/episode_length.py` | `test_episode_length.py`, `test_short_bridge.py`, `test_example_name_reuse.py` |
| Editorial review and claims | `editorial/editorial_review.py`, `editorial/claim_trace.py` | `test_claim_trace.py`, `test_editorial_suggestions.py`, `test_p0_production.py` |
| Story review, similarity and gate | `editorial/story_review.py`, `editorial/variation.py`, `editorial/plot_similarity.py` | `test_story_fiction.py`, `test_variation.py`, `test_plot_similarity.py`, `test_story_claims.py` |
| Portal Story Bible editor and checks | `web/components/story-bible-editor.tsx`, `web/lib/story-bible-check.ts` | web regressions, `test_story_bible_portal.py` |
| Cast approval and look checks | `artwork/cast_gate.py`, `artwork/image_similarity.py` | `test_cast_gate.py`, `test_look_consistency.py`, web regressions |
| Custom sound cues | `audio/custom_sfx.py`, `audio/scene_sfx.py` | `test_custom_sfx.py`, web regressions |
| Series world, links and Shorts playlist | `channel/series.py`, `publishing/series_playlist.py`, `web/lib/series.ts` | `test_series.py`, `test_series_world.py`, web regressions |
| Adapted Short voices | `audio/speech_tracks.py` | `test_short_voices.py` |
| Shot locks, audio repeats and auto-repair | `video/shot_locks.py`, `publishing/audio_similarity.py`, `web/components/auto-repair-panel.tsx` | `test_shot_locks.py`, `test_audio_similarity.py`, web regressions |
| Queue content files and migration | `channel/queue_submissions.py`, `web/lib/queue-submissions.ts` | `test_queue_submissions.py`, web regressions |
| Auto-split parts | `drafting/story_writer.py`, `web/lib/part-plan.ts` | `test_part_plan.py`, web regressions |
| Story-sound holds in every narrator and the Short | `audio/story_sounds.py`, `audio/speech_providers.py`, `audio/speech_pipeline.py`, `audio/elevenlabs_voice.py`, `audio/authored_cues.py` | `test_story_sound_voices.py` |
| Story sounds, climax, echo and ending card | `audio/story_sounds.py`, `audio/authored_cues.py`, `audio/media_mix.py`, `video/render_clips.py`, `editorial/story_review.py` | `test_story_sounds.py`, `test_visual_continuity.py`, `test_visual_pool.py`, web regressions |
| Narrator acting tones and breathing | `audio/narration_delivery.py`, `audio/speech_providers.py`, `audio/speech_tracks.py` | `test_narrator_acting.py` |
| Visual continuity, prompt review and image check | `artwork/visual_direction.py`, `artwork/visual_review.py`, `artwork/image_qa.py`, `artwork/artwork_assets.py` | `test_visual_continuity.py`, `test_story_fiction.py`, web regressions |
| Typewriter corner labels and the layered 2.5D prototype | `video/context_labels.py`, `trials/layered_prototype.py` | `test_context_labels.py`, `test_layered_prototype.py` |
| Story re-check after Buffer edits, clue-line detail and promised sounds | `editorial/story_review.py`, `channel/episode_queue.py`, `pipeline/buffer_workflow.py`, `web/lib/story-approval.ts`, `web/lib/story-bible-check.ts` | `test_story_recheck.py`, web regressions |
| Video style, depth parallax and 2.5D render shards | `video/video_style.py`, `video/motion/`, `video/render_clips.py` `picture_moves`, `pipeline/motion_jobs.py`, `pipeline/render_workflow.py`, `web/lib/video-style.ts` | `test_video_style.py` (depth mocked, so no model download), web regressions |
| Loudness mastering and preview audio warnings | `audio/mastering.py`, `video/render_long.py`, `video/render_short.py`, `publishing/production_review.py`, `web/lib/audio-level.ts` | `test_loudness_master.py`, `test_visual_pool.py`, `test_production_qa.py`, web regressions |
| Thumbnails, effect levels and hook delivery | `publishing/thumbnail_styles.py`, `audio/media_mix.py`, `audio/narration_delivery.py` | `test_thumbnail_styles.py`, `test_production_plan.py`, `test_hook_delivery.py` |
| Media toolchain guard and avatar placement | `video/media_tools.py`, `video/render_shared.py` | `test_media_tools_guard.py`, `test_avatar_placement.py` |
| Lessons and analytics | `editorial/editorial_lessons.py`, `publishing/youtube_analytics.py`, `pipeline/m3_autonomous_loop.py` | `test_p3_workflows.py`, `test_story_analytics.py` |
| Artwork and continuity | `artwork/visual_direction.py`, `artwork/visual_pool.py`, `artwork/image_similarity.py` | `test_visual_pool.py`, `test_visual_pacing.py`, `test_story_fiction.py` |
| Voice, cast and pronunciation | `audio/speech_tracks.py`, `audio/voice_catalog.py`, `audio/pronunciation.py` | `test_cinematic.py`, `test_format_draft.py`, `test_production_plan.py` |
| Long, Short, cards and labels | `video/render_long.py`, `video/render_short.py` | `test_visual_pacing.py`, `test_documentary_cards.py`, `test_context_labels.py`, `test_editorial_badges.py`, `test_narrator_avatar.py` |
| Preview, approval and release | `publishing/production_review.py`, `publishing/episode_release.py` | `test_episode_packaging.py`, `test_p0_production.py`, `test_production_qa.py`, `test_adaptive_preview.py` |
| Series continuity and playlists | `channel/series.py`, `publishing/series_playlist.py`, `artwork/artwork_assets.py` | `test_series.py`, web regressions |
| Trial and isolation | `trials/`, channel roots | `test_trial_mode.py`, `test_adaptive_isolation.py` |
| Costs | `services/cost_receipt.py` | `test_cost_receipt.py` |
| Portal | `web/` | `web/tests/regressions.test.cjs` |

Release changes need coverage for exact preview approval, reuse of a saved YouTube ID and Long-before-Short order.

## Release gates

1. **Local engineering.** Schema and migrations pass; legacy and new tests pass; cache invalidation is precise; replays make no unnecessary paid requests; trial roots never mutate production state.
2. **Private production preview.** A real story or episode was generated with the configured narrator and artwork provider; structured data survived packaging; Long and Short are rendered; storyboards, captions, receipts and the scorecard exist; nothing is uploaded.
3. **Human creative acceptance**, in this order: audio only (clarity, delivery, voice continuity, dialogue, sound); muted picture and captions (comprehension, continuity, reveal timing, readability); full playback (emotion, pacing, sound-picture alignment); phone speakers and headphones (intelligibility and mix); Long and Short separately (first-time comprehension and payoff). For every defect save the timestamp, severity, scene or beat, before and after, and owner.
4. **Release safety.** Correct channel, account and audience; accurate title, thumbnail, description, credits and disclosures; the exact approved preview fingerprint; rights and content checks clear; correct Long and Short IDs and caption attachment; partial retry and saved-ID recovery behave.
5. **Audience learning.** The reporting window has elapsed; episodes are compared like for like; coverage and sample size are recorded; a human approves every lesson; autonomous M3-to-M1 production stays off until evidence gates are met.

Do not enable automatic public publishing because local tests pass; live provider, media, listening and YouTube acceptance are separate gates.

### What stops a run

- **Keep** — an approved or intentional choice, such as deliberate silence, is preserved.
- **Adjust** — a flat line, repeated composition, missing optional effect or weak title. The preview stays available with a targeted repair; optional creative issues never cause endless retries.
- **Block** — rights, evidence, duration, audience, invalid media, stale approval or the wrong account. Show the exact reason, the affected stage and the recovery action. A missing explicit creator lock asks for a valid replacement or an unlock.

| Run | Expected behavior |
| --- | --- |
| Trial | Private free-resource path with the same creative intent and visible provider differences; one scene or the full episode; production state and publication untouched. |
| Drive Preview | A targeted episode or the next eligible one; the full production render path and a Drive review package; zero uploads. |
| Production | The same rendering decisions under the channel's release policy, private mode, required review, authorship and audience rules. |
| Approve saved preview | Verifies the episode, title code, source fingerprint and media, then releases the saved package with no fresh generation or creative override. |
| Partial retry | Reuses the existing Long ID, uploads the Short after it, recovers captions on the original video and never duplicates archive or history. |

## Engineering regression checklist

- Existing CLI flags, legacy queue entries, saved writing checkpoints, voice caches and old preview approvals still work.
- Channel default changes, episode overrides, locked fields, resets and simultaneous editor saves behave predictably.
- The same brief as story, poem and explainer gives meaningfully different structure, review and timing, with no accidental book bridge or brand-specific CTA outside books.
- A locked poem keeps its text, order, line breaks and refrain; Hindi names and English terms render in captions.
- A repeated angle and the same opening with renamed characters are flagged; a retry and an intentional series callback are not.
- After an M1 image refresh, M2 reuses the unchanged base; an extra shot records its purpose and asset ID.
- The shared image budget handles 48, 65 and 73 requests for 12 scenes; retries do not double-count reserve and the paid ceiling holds.
- Regular and cinematic SFX paths: caps at 8, 12 and 13 minutes, missing anchors, overlaps, silent scenes and the all-skipped warning.
- Custom MP3, horror preset, reset, locked music, missing track and ducking in both cuts; a Trial choice never changes production.
- Files decode, frame times are ordered, captions stay in bounds, opening and ending seeks and durations pass.
- Previews upload nothing; wrong accounts, stale title codes and changed media are rejected; exact approval regenerates nothing; Short and captions retry against the existing Long ID.
- Trial, buffer, archive and two-channel fixtures keep data, history, caches and credentials isolated.
- Provider failure, interrupted saves and missing analytics show a clear next action; unchanged retries create no duplicate spend or upload.

## Creative acceptance checklist

- **First listen** — a new listener understands the central idea, feeling or steps without background.
- **Performance** — names, pauses, intent and speaker changes feel natural; locked text and voice match.
- **Sound** — important words stay audible on phone and headphones; every foreground sound has a reason; quiet moments get room.
- **Picture** — action and reaction land on time; no distracting repetition of pose, cut pattern or motion.
- **Package** — the mobile thumbnail is readable, the title's promise is delivered and the Short stands alone.
- **Comparison** — the strongest difference between baseline and revision is recorded with a timestamp, and a better older take can be restored.

### Visual, audio and Short checks for fiction

- The same character stays recognizable across at least five distinct shots; wardrobe, hair, features and props change only for a story reason; location geometry and time of day stay coherent.
- An action described in narration is visible or explicitly reported as unavailable; thumbnail and Short crops keep the essential clue, face, caption or disclaimer; image failures produce a recorded fallback, never a stale unrelated image.
- **Eyes closed:** with the screen off, every sound the narration names is heard, the story sounds get their own moment (the narrator pauses, music drops), the climax lands in near silence and the ending card leaves a breath before the outro.
- Narration and picture agree on place, action, props, people, ages, expression and period; Buffer → Scenes shows any prompt the review corrected and any frame the image check flagged or regenerated.
- Names and clue words stay audible; no music or transient masks the reveal; narrator and character levels are consistent without flattening emotion; no clipping, harsh peaks, unexplained silence or TTS seams; captions match the final words and timing; every licensed asset has documented rights.
- A viewer unfamiliar with the Long understands the Short; its opening does not depend on an unexplained name or earlier scene; it has a payoff; the vertical frame keeps important information and readable Devanagari; Long and Short use consistent voices; separate title, frame and review evidence are stored.

## Preview scorecard

Review a representative scene, then the full episode. Mark each area **keep**, **adjust** or **block** with at least one timestamp; compare the next preview against the same scorecard and baseline. Code presence is never evidence of quality.

| Area | Question |
| --- | --- |
| Hook | Did the first lines create a specific reason to continue, and was the promise answered? |
| Story clarity | Could a listener unfamiliar with the book explain the problem, choices and outcome? |
| Narrator | Did emotion, emphasis, weight, pace and pauses fit without sounding flat or overacted? |
| Character voices | Were speakers distinct, intelligible, credible and consistent? |
| Voice joins | Any abrupt change in loudness, distance, room tone, pace or cut timing? |
| Visual relevance | Did each image show the current beat, and were holds or repeats intentional? |
| Sound | Did ambience and effects make actions tangible without masking words? |
| Language | Was the Hindi easy to follow aloud? |
| Tone and color | Did brightness and mood fit the story rather than defaulting to darkness? |
| Length | Did the episode keep necessary context without padding or compression? |
| Ending | Did the payoff land before a concise, varied CTA? |
| Integrity | Were fictional examples disclosed, claims supported and dialogue and artwork within scope? |

The automated preview adds format, creator-preset and genre questions, story continuity with unplaced and missing actions, similar-looking frames, caption coverage, loudness, true peak and missing licences. Example note: “00:18.4 · Short · बर्तन की आवाज़ में ‘रानी’ दब गया। Cue को 250 ms पहले shift करके same volume पर दोबारा सुनो।” Decide the actual offset from playback.

| Check | Automated evidence | Human playback |
| --- | --- | --- |
| Story or task | Promise, scene purpose, payoff and source links. | Can a first-time listener state the outcome, feeling or steps? |
| Voice and mix | Intended and delivered speaker, joins, LUFS (−15 to −12, mastered to −13.5), true peak (≤ −1 dBTP), loudness range, limiter loss, silence, skipped cues. | Quiet words clear on a phone; no harsh peaks, pumping or repetitive music on headphones. |
| Picture | Decode, ordered timestamps, black intervals, duplicates, holds, provenance. | Did the action happen on screen; do first, middle and last feel like one world? |
| Captions | Bounds, order, transcript alignment, protected words, overflow. | Readable Devanagari and names; no reveal shown before it is spoken. |
| Publication | Title option, 160 px thumbnail, description, chapters, credits, audience, channel and both IDs. | Does the first scene deliver what the thumbnail promised; does the Short stand alone? |

## Private fiction pilot

1. Choose and record the narrator and character casting (`ELEVENLABS_CAST_VOICE_IDS` or the Edge or Indic catalog) and the channel visual style.
2. Add one original mystery brief with a story profile and enable the standalone Short option. For a free-resource rehearsal, choose the queued episode in **M1 → Prepare private trial** and render in **M2 → Private Trial**. These snapshots and their caches live under `trials/`.
3. Run **M1 → Draft next episode** in production to save a production draft in Buffer. Confirm M1 selected the pilot episode. Review the production draft in **Buffer → Story review**, resolve similarity findings and choose **Approve story for artwork**. When M1 selects the episode again, it resumes the saved draft and prepares the artwork. Confirm the episode reached `buffered` before selecting it in **M2 → Drive Preview**.
4. Record the provider and any fallback for writing, artwork and voice, along with the episode ID, both cuts, storyboards, captions, cost receipt and `preview_sha256`. Check continuity, missing actions, similar frames, caption coverage, loudness, true peak and licences. Confirm the Short used the intended adapted plan.
5. Follow [Gate 3](#release-gates) and save the creator's decision in the pilot review record below. Phase A ends with that decision and the private Drive Preview.

Deliverables: originality-reviewed concept and outline, final Hindi script, Story Bible and scene metadata, approved voice plan, character and setting references, Long and Short storyboards, narration, dialogue, caption, ambience, foley, BGM and SFX receipts, title and thumbnail options, the full private preview with a timestamped scorecard and a creator decision, cost, runtime and cache receipt, and a written post-pilot review naming the next single improvement to test.

## Pilot review record

| Field | Fill after playback |
| --- | --- |
| Episode, format and plan revision | |
| Baseline and revised preview, selected title | |
| Intended viewer experience | |
| Long and Short timestamps and observed issues | |
| The one change tested; creator locks preserved | |
| Phone, headphone and muted findings | |
| New requests, reused assets and actual spend | |
| Keep, adjust or block, reviewer and reason | |
| Lesson for this episode, series or format | |

Portal deployment acceptance (OAuth, permissions, stale approval rejection) is in the [portal guide](../web/README.md#deployment-acceptance-checklist).
