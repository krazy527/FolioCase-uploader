# Status

What is implemented, how it was verified and what still needs live acceptance. Updated 25 December 2026. Implementation and live verification are tracked separately: a local fixture or private audition covers only the evidence it names. Future work is in the [roadmap](ROADMAP.md) and test procedures in [testing](TESTING.md).

## Summary

| Area | Implemented | Verified locally | Live acceptance |
| --- | --- | --- | --- |
| Book pipeline M0-M3, selection, source packs, editorial review and holds | Yes | Yes | Production runs since December 2026; first credentialed M3 observation pending |
| Audio-first pacing, visual pools, cards, badges, length profiles | Yes | Encoded fixtures | Live Hindi preview pending |
| Cinematic dialogue, cast and performance | Yes | Meera audition and regressions | Production cast audition pending |
| Music, effects, expressive narration, mix measurement, loudness mastering (−13.5 LUFS, ≤ −1 dBTP) | Yes | Fixtures and encoded mastering tests | Phone and headphone listening pending |
| Adaptive foundation (formats, briefs, authored direction, presets, lessons, comparison) | 14 of 14 steps | Yes | Live Drive, Actions, providers and analytics pending |
| Original fiction (genre profile, Story Bible, story review, fiction Short, fiction QA, M3 cohorts) | First implementation of phases B-H | Fixtures and an encoded local Short | Phase A private pilot and Phase I public pilot pending |
| Portal (settings, library, Actions console, formats, presets, story review, series, cast) | Yes | 101 web tests, typecheck, lint, build | Deployed OAuth and permissions checklist per installation |
| CI and media guard | `tests.yml` on push and pull request; FFmpeg 6+ guard in M2 and the media tests | Workflow file checked locally | First CI run on GitHub |
| TakeLab private scene adapter | Opt-in M2 Trial export to local disk or a private Drive ZIP from Actions and the portal, plus local verified picture import | Local fixtures cover frame/sample mapping and cached preview isolation. The Drive test double reused the same ZIP, and real offline TakeLab verified a 72-frame candidate from the extracted bundle with zero GPU tasks. | First deployed saved-scene Trial, cloud motion and matched playback review pending |
| TakeLab keyframes | Private shot plan, local ComfyUI queue adapter, optional PaddleOCR/OpenCLIP/Gemini audit and exact-image review gate | Local HTTP fixture covers PNG transfer, take resume, rejection, correction and motion manifest. Model doubles cover ordered audit and early rejection. | Real ComfyUI FLUX and PuLID graph, live audit models and saved episode playback pending |
| TakeLab motion and Foley | Local ComfyUI tier profiles, approved-keyframe intake, silent clip conformance, optional dialogue/lip-sync and Foley stages, and reviewed assembly handoff | Loopback worker fixture and actual FFmpeg checks cover resume, exact frames and samples, frozen/short clip rejection and stale-media rejection. | Real Wan/LTX, LatentSync, MMAudio and Modal measurements pending |
| TakeLab audio mix | Private CPU mix of dry narration, approved Foley and optional authored bed and room stems, with exact 48 kHz premaster and a measured scene listening master | Actual FFmpeg tests cover the reviewed Phase 3 handoff, sample placement and loudness, dry voice integrity and checked reuse. DSP tests cover the 2.5 kHz melody duck and room reflection timing. | Saved-scene creative A/B checks and automatic score separation pending |
| TakeLab scene assembly | Private MP4 with preserved cards, optional authored titles, outro and SRT, exact frame and sample alignment and encoded loudness gate | FFmpeg fixtures cover picture packet copy, normalized joins, black-frame ranges, encoded AAC endpoints and loudness, and stale-media rejection. | Saved episode playback and Remotion/LUT validation pending |
| TakeLab Drive Preview and release handoff | M2 captures an eligible buffered scene and accepts its verified delivery for the native Long, saves both cuts with provenance, and routes approval through the standard release receipt | Encoded native scene fixture covers picture, cards and Foley; Drive and YouTube doubles cover exact approval, stale selections, reuse of a saved Long ID and Long-before-Short order. | Live Drive walkthrough and creator review of both full cuts pending |
| TakeLab hosted scene pilot | Manual GitHub Actions stages for buffered scene capture, Modal L40S shot work, R2 state transfer, evidence review and private Drive Preview | Cloud fixtures verify content-addressed state archives, scoped worker handoffs and preview-only M2 invocation. | Live acceptance with the configured ComfyUI image, model volume and project credentials pending |
| Custom sound cues (Freesound CC0, ElevenLabs) | Yes | Mocked providers, encoded normalisation | Live provider keys and a listening check |
| Story sounds, climax, memory echo, ending card; story narrator tones; fiction without presenter or waveform | Yes | Unit tests, an encoded music-dip check, an encoded ending card and a fiction Long render | Re-render of *Teesri Thaap* from re-imported JSON and a listening check |
| Visual continuity (head count, expression, style lock, Gemini prompt review, Gemini image check with one regeneration) | Yes, for Story Bible episodes buffered from 23 December 2026 | Mocked Gemini and image provider | First live episode with `GEMINI_API_KEY`; compare the flagged frames by eye |

## Original fiction

| Phase | Work | State |
| --- | --- | --- |
| A | Real private pilot with the production narrator and artwork | Not run. Needs live Drive, paid providers and human listening ([runbook](TESTING.md#private-fiction-pilot)). |
| B | Genre profile, Mystery / Thriller / Suspense preset and template, channel defaults, preset genre pinning | Implemented and tested in Python and the portal. |
| C | Story Bible, structured scenes, dialogue turns with stable line IDs, shot plans, character states; guided portal editor and pre-queue checks | Implemented and tested with the five-scene *Aakhri Chitthi* fixture (`tests/fixtures/story_pilot.json`, illustrative only); the guided editor's output passes the M1 validator. |
| D | Mystery evaluator, paraphrase-aware plot similarity (optional embeddings), real-world statement gate, per-question answers, editor story gate, M1 skips waiting stories | Implemented and tested. Similarity thresholds not yet tuned on real history. |
| E | Character and visual handoff, shot purpose, unplaced and missing actions, frame similarity, optional portrait approval with retakes, colour-palette look check | Wired into the existing portrait, setting and shot pipeline. Not rendered with a production image provider. Faces are not compared. |
| F | Independent fiction Short with hook, context, conflict, turn and payoff; character voices for exact quoted dialogue; optional full-episode link | Draft and voice-track fixtures plus a 34.88-second local encode. Production voice and artwork pending. |
| G | Loudness and true peak (separate non-fatal pass), caption coverage, asset licences | Recorded in previews. Phone and headphone listening pending. |
| H | Long and Short cohorts, genre scope, scene-mapped drops, first-30-second retention, optional subscriber change, genre-scoped lessons | Implemented and tested with simulated analytics. |
| Series | `series_id`, `episode_number`, `series_title`; locked recurring cast; canonical portraits reused from the first released episode; series playlist in episode order with M3 backfill; portal Series page (approve, replace, retire portraits; world and rules); recap, recurring locations and rules for the writer; optional Shorts playlist and portrait-approval hold; Short-to-Long and previous-episode links | Implemented and tested with simulated Drive and YouTube. Live series release pending. |
| I | Public pilot and controlled scaling | Not started. Requires A and G. |

Known limits: plot similarity catches copied and reworded or reordered wording, but synonym-level paraphrase in English needs the optional embeddings; concept history compares premises only; frame similarity uses a 64-bit difference hash and the look check compares colour palettes, so neither recognises faces; portrait approval is optional; character voices are cast from the Hindi catalog by role, age and style, and adapted Short lines use the narrator unless they quote a dialogue line exactly; the real-world statement list is a pattern match and can miss claims without dates, figures or attributions; returning viewers are not available from the Analytics queries used. The first-week sync now makes up to two extra calls per public Short, after all Longs.

**Resume at Phase A**, the private pilot with the real writing, voice and image providers. Follow the [private fiction pilot runbook](TESTING.md#private-fiction-pilot) and save the production episode ID, preview fingerprint, actual providers, fallbacks and receipts in the [pilot review record](TESTING.md#pilot-review-record). The exit is one creator-reviewed private Long and Short with the intended voice, artwork and intelligible sound. The local adapted Short already shows a true-peak warning (see [local verification](#local-verification)); recheck it with real voices and music.

Creator decisions in the current workflow: channel defaults and versioned presets fill the fiction profile; picking a concept and requesting an adapted Short are optional; M1 writes the outline, Story Bible, narration and directions from a brief; the signed-in editor approves the story in Buffer before artwork, decides every similarity flag and resubmits a blocked story; M1 and M2 then handle artwork, performance, mixing and both cuts; the creator reviews the exact preview for release. Separate Auto, Guided and Manual switches are still proposed ([roadmap](ROADMAP.md#creator-controls)).

Rollback: new fiction episodes opt in through `content_submission.story_profile`. To pause the rollout, stop adding profiled entries and leave pending fiction drafts held before artwork; keep their Drive files and preset snapshots so they can resume later. Disabling a genre changes validation for saved entries that still reference it. A code rollback must account for pending profiled entries before scheduled M1 runs resume. Series records under `series/` are additive; removing a series folder only stops portrait reuse and playlist registration for later episodes.

## Local verification

The documentation refresh checked the implementation at `c3fff08` on 18 December 2026.

- **Full Python suite.** 284 tests and 68 subtests passed with Python 3.11, FFmpeg 7.0.2, Noto Sans Devanagari and `FOLIOCASE_ADAPTIVE_PREVIEW=1`.
- **Fiction and release.** The fiction, analytics, production QA, packaging and P0 production suites passed 68 tests and 3 subtests. Both M1 and M2 compatibility launchers printed help successfully.
- **Portal.** 68 tests passed on Node 20.20.2. TypeScript, ESLint and the production build passed.
- **Offline samples.** The local *Aakhri Chitthi* fixture rendered both cuts with eSpeak NG Hindi and placeholder artwork. The Long ran 128.60 s with 12 shots and 46 in-bounds captions at −19.5 LUFS and −1.1 dBTP with no audio warning; it used synthesized ambience and placed zero SFX. The adapted four-beat Short ran 34.88 s with 10 shots at −18.0 LUFS and −0.8 dBTP, above the −1.0 dBTP target, and recorded `true_peak_above_ceiling`. Both decoded with ordered shot times and no prolonged black frames or silence. Samples: `output/trials/adaptive/story-fiction-doc-check/` (both cuts, `captions.srt`, storyboards, `receipt.json`). Recheck the mix with real voices and music in the pilot. Provider requests and spend were zero.
- **Story re-check after Buffer edits (24 December 2026).** A story edited in Buffer while it waits at review is flagged out of date; **Re-check story** runs M1 for that episode to review it again before the gate, and M1 also selects an edited draft for its re-check. Promised-sound words now count only at the start of a word (no more “सैंतालीस” as a clap or “सीसीटीवी” as a whistle). A *clue not audible* blocker shows the expected line and the closest spoken words. The portal's import and manual Story Bible checks now match clue lines like M1 (whole words, spaces collapsed) and require a line per clue; before, a story the portal accepted could still be blocked by M1. A story whose narration is locked by its sound direction can fix a clue instead with **Use this line** in Story review. Every portal font was enlarged (the smallest from 9–10 px to 12–12.5 px, notes under fields and findings to at least 12–13 px, narration editing to 15 px). The approval key is unchanged, so stories approved earlier stay approved. The full Python suite passed 514 tests and 70 subtests (5 skipped); the portal passed 108 tests, TypeScript, ESLint and the production build. New coverage: `test_story_recheck.py` (16 tests) and web regressions.
- **Video style: image or 2.5D, depth parallax and render shards (24 December 2026).** Phases 1–3 of [video style](VIDEO_STYLE.md): channel defaults (books 2.5D, fiction image) pinned into each episode before its first preview, a Buffer override, depth parallax for Long and Short shots (Depth Anything V2 Small, int8 ONNX, CPU) with rain, dust, flicker, fog and vignette, a plan job and up to 16 parallel *2.5D clips* jobs whose clips the render job checks frame by frame, and a preview summary. Episodes previewed before this change keep still images and their fingerprints; image-mode FFmpeg commands were byte-identical to the previous commit in 48 cases. With the real model, three 5-second clips rendered with exact frame counts at about 40 ms a frame on one local core. The full Python suite passed 498 tests and 70 subtests with FFmpeg 9.1 (5 skipped); the portal passed 104 tests, TypeScript, ESLint and the production build. New coverage: `test_video_style.py` (24 tests, depth mocked) and web regressions for the setting, the override and the preview summary. ☐ Run one book episode preview on Actions with shards and compare it with image mode on the scorecard.
- **Typewriter labels, no narrator tag, layered prototype (23 December 2026).** Time and place labels now type in key by key with a cursor and a typewriter tap per key; the on-screen “सूत्रधार” tag is removed; a one-scene layered 2.5D prototype (`trials/layered_prototype.py`, Actions workflow *Trial - Layered 2.5D Prototype*) rendered a 24-second scene at about 36 ms a frame on one local CPU core.
- **Story sounds in every voice, Short holds, wider image check, limiter warning (23 December 2026).** Edge, Indic Parler, Gemini, gTTS and ElevenLabs Flash now stop for story sounds like v2 and v3 (a final-word hold stays as trailing silence); standalone Shorts keep the story sounds their beats speak with a 2-second hold and the Long's cached sound; the image check also covers the thumbnail and the Short frames (Buffer lists them above the scenes); the preview flags `heavy_limiting` above 3 LU and a failed master, and the portal and run summary show each cut's level and warnings. A comparison with the previous commit showed identical voice requests, cache names, Short performances and runtime fingerprints for episodes without story sounds. After the code review, Short overlays without a pause are capped to the Short hold, Indic Parler skips a hold that would leave a one-word request, thumbnail and Short checks have their own budget and unchecked frames are recorded. The full Python suite passed 468 tests and 70 subtests (5 skipped); the portal passed 101 tests, TypeScript, ESLint and the production build. New coverage: `test_story_sound_voices.py` (including an encoded Edge track with measured holds) and additions to `test_visual_continuity.py`, `test_loudness_master.py` and the web regressions.
- **Loudness mastering (23 December 2026).** Every Long and Short is mastered after assembly to −13.5 LUFS (window −15 to −12) with true peak at or below −1 dBTP; the preview's loudness warning uses the same window. Local checks: an eSpeak NG Hindi mix went from −20.5 to −13.8 LUFS (−2.1 dBTP) and a 12-minute file from −16.0 to −13.8 LUFS (−1.7 dBTP), each with one encode in about a minute; `test_loudness_master.py` covers quiet and loud cuts, the fixed-gain relation, re-runs, silence, the off switch, failures and the encoder-overshoot retry. The full Python suite passed 446 tests and 70 subtests (5 skipped).
- **Review of *Teesri Thaap* (23 December 2026).** Two listening and viewing reviews of the 12:11 episode led to story sounds with their own moment (`room`), a climax template, character sounds and memory echoes, a *promised but not heard* story-review finding, a silent title card before the outro, five story narrator tones chosen from the scene mood with breathing room, explicit head count, expression and style lock lines in image prompts, a Gemini prompt review before art and a Gemini image check with one regeneration, no narrator portrait in fiction by default and no voice waveform. The Teesri Thaap patch module was removed. The full Python suite passed 441 tests and 70 subtests with FFmpeg 7 (5 skipped); the portal passed 99 tests, TypeScript, ESLint and the production build. A comparison with the previous commit showed identical ElevenLabs, Edge and narration-track requests for book scenes. New coverage: `test_story_sounds.py`, `test_narrator_acting.py`, `test_visual_continuity.py`, a fiction ending-card render in `test_visual_pool.py` and web regressions for story-sound validation and holds, the cue editor, `ending_card`, the fiction portrait setting and Buffer visual checks. Provider requests and spend were zero.
- **Creator follow-ups (22 December 2026).** Shot locks (per scene, whole episode, or automatically after the first preview), an auto-repair pass for scene findings and an audio-repeat check in previews. The creator ran the queue migration (`check`, then `move`) and added `FREESOUND_API_KEY`.
- **Section A roadmap delivery (22 December 2026).** The full Python suite passed 351 tests and 70 subtests with FFmpeg 7 (5 skipped); with Ubuntu's FFmpeg 4.4 the nine encoded media tests skip with the version reason. The portal passed 88 tests, TypeScript, ESLint and the production build. New coverage: `test_media_tools_guard.py`, `test_custom_sfx.py`, `test_series_world.py`, `test_story_bible_portal.py`, `test_plot_similarity.py`, `test_story_claims.py`, `test_cast_gate.py`, `test_look_consistency.py`, `test_short_voices.py`, `test_avatar_placement.py`, and web regressions for tabs, dates, series, Story Bible checks, cast, claims, history, estimates, creative modes and concept history. Provider requests and spend were zero.
- **Series continuity (22 December 2026).** The full Python suite passed 308 tests and 70 subtests with a bundled FFmpeg 9.0 build (FFprobe 4.4 with a field-name shim); the portal passed 76 tests, TypeScript and ESLint. `tests/test_series.py` (19 tests) covers episode numbers, the locked cast, the pinned writing checkpoint, portrait reuse, promotion and its M3 retry, episode ordering, playlist order, idempotency, failure recording, the verified-channel guard and the M3 backfill. After the review fixes the full suite passed 308 tests.

## Adaptive foundation

| Step | Work | State |
| --- | --- | --- |
| 1 | Three baseline fixtures, private Long and Short, replay and release checks | Passed locally |
| 2 | Versioned plan, profile selection, locks and anchors | Passed locally for opt-in authored scripts |
| 3 | Authored cue editor and two Hindi mixes | Local render passed, listening pending |
| 4 | Format routing and writing | Passed with simulated providers |
| 5 | Format review and M3 refill | Passed |
| 6 | History and near duplicates | Opening, ending, first frame prompt, title and repeated scene checks |
| 7 | Alternate selection and pinned retries | Tested with brief writer fixtures |
| 8 | Voice retakes | Channel dictionary, per-occurrence corrections, caption timing and selective voice cache tested |
| 9 | Visual continuity | Recurring setting and same-action references |
| 10 | Sound edits and timeline repair | Gain, mute, optional tail trim and opt-in Short composition tested |
| 11 | Portal comparison and usage | Trial comparison, saved production copies, timed playback, scorecard and job receipts |
| 12 | Actions parity and release recovery | Local dispatch checks, stale preview rejection and saved-ID recovery |
| 13 | Scoped lessons | M3 suggestions, signed-in approval, fingerprint parity, scope and revocation |
| 14 | Preset wizard and isolation | Preset creation, selection, versions, removal and two simulated roots |

Evidence from 18 December 2026: the adaptive preview suite passed with the opt-in media tests; packaging, P0 production, Trial and portal suites covered exact preview selection, release retries, saved video IDs and release order; the comparison tests used a simulated Drive including a mid-copy checksum change, partial retry, foreign folder, changed video and playback switching. A manual eSpeak NG check put `AI` in the original line and `एआई` in the spoken version (5.706 s and 5.690 s, different decoded hashes, other tracks unchanged).

| Replay sample | Long seconds | Short seconds | Replay hits | Fresh on replay |
| --- | ---: | ---: | ---: | ---: |
| book | 14.39 | 15.95 | 5 | 0 |
| cassette | 26.72 | 27.78 | 5 | 0 |
| poem | 12.08 | 13.17 | 5 | 0 |

All three matched on script, source hashes, media checks and scorecard, with no prolonged black or silence and zero paid spend. The cassette A/B places a glass clink at 15.90 s (Long) and 15.73 s (Short), 0.325 s long, used in both cuts with matching text, voice and artwork hashes and zero fresh requests. An early attempt skipped it because a comma pause competed with a sentence boundary; the protection check now accepts an extra measured boundary only when longer pauses resolve every sentence and agree with prior matches.

## Book pipeline work

Completed items keep their evidence; unchecked items are live acceptance.

### Stability (P0)

- **Background music.** Inventory against the 42-track catalog, cross-category ranking (a local preview verified three chapter cues, credits and crossfades), actual sources in metadata, receipts kept on Short resume. Three Actions renders selected library tracks by filename. ☐ Verify the live Drive inventory and listen to one production preview including the music credit.
- **Captions.** SRT saved before upload and recoverable with `retry_captions_episode`; local tests cover attachment and recovery on the same ID. ✅ Reauthorized with `youtube.force-ssl` and replaced `GOOGLE_YT_REFRESH_TOKEN` (creator confirmed 22 December 2026). ✅ The Hindi `Hinglish` track verified in Studio.
- **Drive queries and dependencies.** Apostrophes and backslashes escaped with pagination and exact matches (tests cover *The Emperor's Army*, *In The Bushes Creepin'* and a backslash); lightweight jobs install without Torch or Parler with a pinned Parler revision; a live lightweight M1 job passed. ☐ A credentialed Drive edge-case fixture. ☐ A credentialed local Indic Parler synthesis.
- **Evidence and real-person artwork.** Serious unverified claims are blockers in every mode with bounded repair and holds; documentary artwork stays anonymous across scenes, Shorts, thumbnails and refreshes. ☐ Check a documented preview for a resolved claim, a supported claim that remains, matching artwork and the next draft proceeding when one stays held.
- **Cloudflare.** Diagnostics separated, Klein 4B and 9B routes with fallbacks, blank props and simple hands, single-asset refresh. The `samples` run on 14 December ([49363612416](https://github.com/krazy527/FolioCase-uploader/actions/runs/49363612416)) cleared the gate in about a second and produced all five images on the first attempt (reference counts 0, 1, 1, 1, 1); the [artifact](https://github.com/krazy527/FolioCase-uploader/actions/runs/49363612416/artifacts/16793884390) preserved face, coat and archive layout with blank surfaces. ☐ The second linked scene repeats the first pose and does not clearly show the folder slide; confirm action changes on the next buffered episode (`ep_book_006_p1` is already archived).
- **Opening transition.** New drafts use a 0.9-second sting and corner watermark at the measured hook boundary; encoded regression covers captions, picture continuity and chapter start. ☐ Render a private production preview with the production voice and check joins, BGM balance and attribution, SFX timing and caption sync on a phone, against `timed_storyboard.json`.

### Story and packaging (P1)

- **Cold open and spoken Hindi.** Crisis or choice openings with one stake and question, Scene 1 repair, conversational Hindi identical in captions. ☐ Listen to the first 30 seconds of a documented and an idea-led preview (cold open aiming for 15 seconds); verify any *Bad Blood* figures before use.
- **Expressive narration and mix.** Shared delivery cues, Multilingual v2 beat settings with context, v3 tags, Flash baseline; gentler compression, measured mixes, voice metadata and optional approval after fallback. ☐ Audition the same passage on Flash, Multilingual v2 and v3 at matched loudness (question, reveal, confrontation, return to calm).
- **Effects.** 18 then 55 catalog entries (53 reproducible local effects), anchored sparse placement with use or skip reasons, stale cue removal. ☐ Listen to a documentary preview with a mid-scene reveal, a silent scene and a chapter change, and check effects, music and cuts agree with the beat times.
- **Claim tracing.** Scene-by-scene sources and anchors, gap detection, original-example checks, rechecks of edited scenes. ☐ Inspect the first live documented and concept-led reports.
- **Titles and thumbnails.** Three alternatives with hook and payoff excerpts, mobile thumbnail in the preview, chosen pair recorded, first-week CTR saved by M3. Since 22 December 2026 the thumbnail uses one of twelve layouts (rotating away from the last three uploads, or pinned in Channel settings) with one short line in the video's language instead of the title, channel tagline and category. ☐ Review the alternatives and the 160 px thumbnail on a phone and verify the chosen pair reaches the upload.
- **Shorts bridge.** Follow-up question answered in the Long, long-first schedule with both IDs and Studio links. ✅ **Related Video** set on a live release (creator confirmed 22 December 2026). Series and, optionally, all Shorts now also carry a full-episode link.

### Production tooling (P2)

- **Trial and production modes.** Separate folders, free providers, 720p previews and checksum caching; a local 8:40, 12-scene fixture rendered in about 70 seconds and repeats skipped synthesis and rendering. ☐ Measure the first live NVIDIA run and a cached trial (target about two minutes).
- **Flexible length.** Compact, Standard and Deep Dive with dynamic budgets; fixtures rendered at 8:02 (12 scenes) and 13:35 (22 scenes) with chapters and captions. ☐ Verify live Compact and Deep Dive previews and that the repeated explanation in *Bad Blood* scenes 4, 11, 16 and 19 is cut or advanced.
- **Audio-first pacing.** Long art deferred until narration is measured; ElevenLabs timing mapped across joins; a 12-scene fixture rendered 8:16 with 48 shots and 5.87 visual changes per story minute. ☐ Watch a live Hindi preview for 5-8 changes per minute, hook contrast, continuity and runner time.
- **Documentary cards.** Stat, quote, timeline and comparison cards bound to excerpts in both orientations; *Bad Blood* fixtures accept sourced chronology and reject an unsupported valuation. ☐ Watch a live book preview with cards, including the vertical edit with captions and avatar.
- **Provider reliability.** Shared bounded Gemini retries honoring `Retry-After`, Drive retries and pre-generated IDs for creates. ☐ Verify on a live run that a saved pass resumes, a throttle recovers and a file exists once.
- **Cost and runtime receipt.** Text tokens (reported or estimated), media characters and inference attempts, cache counters and runner minutes per job, with budget flags. ☐ Compare a fresh preview with a cache-only rerun.
- **Visual pools.** Validation, pooled generation, refresh, shared budget and measured cuts; regression covers the encoded café dialogue and a 12-scene allocation. ☐ Inspect a private preview with real references: the chai gesture, face continuity, each dialogue handoff and the returning Kabir shot.

### Growth (P3)

- **Cinematic storytelling.** 90/10 treatment, सूत्रधार narrator, grounded delivery, viewer hooks, micro-hooks, performance cues, multi-voice cast, foley and accents, mood changes, multi-shot beats and the episode contract; the live Meera audition plays `"[breathless] अब कैसे मैनेज करूँ इतने पैसे? [hold] कहाँ से लाऊँ?!"` with a measured 380 ms hold and a verified three-shot sequence. ☐ Listen to the grounded reading. ☐ Audition the production cast. ☐ Measure production cost and failure recovery (missing actor, unsupported tag, ambiguous timing, missing effect, partial retry). ☐ Ask a fresh listener to retell the problem and outcome and identify speaker changes.
- **Editorial feedback loop.** Seeded rules, observations per launch window, promotion review at 15 public Longs. ☐ Confirm the first credentialed M3 observation and M1's use of approved rules.
- **Categories and cadence.** Seven canonical categories with legacy aliases; daily polling with elapsed spacing and optional local slots; month-boundary tests. ☐ Check the next credentialed month-boundary schedule and playlist.
- **Editorial pilots.** Workflow ready. ✅ `original_mystery` checked by the creator (22 December 2026). ☐ Run `book_idea` with its comparison report and a repeat, revise or retire decision. Folklore, “what if?”, documentary and viewer-choice episodes stay deferred until then.

## Live evidence

### Actions audit, 16 December 2026

The 48-hour audit covered 36 runs on `main` from 14 December 11:43 IST, before the story-quality changes. 32 succeeded; three failures were asset refreshes on an ineligible episode and one older M1 run failed sorting a whole-episode blocker with scene IDs (now handled). [Run history](https://github.com/krazy527/FolioCase-uploader/actions)

- Three M2 runs assembled ElevenLabs tracks and scheduled a Long and a Short each: 8.3, 8.4 and 8.9 minutes, Compact and Standard profiles, 1.000× tempo. [Bad Blood](https://github.com/krazy527/FolioCase-uploader/actions/runs/49294981072) · [Monte Cristo](https://github.com/krazy527/FolioCase-uploader/actions/runs/49491419394) · [Ep. 010](https://github.com/krazy527/FolioCase-uploader/actions/runs/49679601322)
- All three selected library BGM by filename. Episodes 006 and 009 measured bumper cuts at 8.04 s and 11.64 s; episode 010 fell back to placing the bumper after Scene 1. The encoded mix and credit receipt still need inspection.
- The grounded Meera Trial returned both cuts, 17 Long caption cues and two storyboards at −16.54 and −16.67 LUFS, phone at 0.04 s and impact near 9.37 s. The older Long had 13 out-of-order frame pairs near the 34 s bumper; the local story-quality Long has 2,772 ordered timestamps and passed a seek. [Artifact](https://github.com/krazy527/FolioCase-uploader/actions/runs/49261280621)
- Scheduled M1 recovered from provider and validation errors; *Shoe Dog* stayed held with nine blockers. [Run](https://github.com/krazy527/FolioCase-uploader/actions/runs/49656915389)
- ☐ Production acceptance for the current checkout: repeat encoded Long and Short and seek checks on a private M2 preview, listen on phone and headphones, confirm the `Hinglish` track in Studio, a Deep Dive render and fresh versus cached receipts.

The regenerated `बारह टिफ़िन` Long measured 1:47.72 with the sting at 15.36-16.26 s and 2,692 strictly increasing frame timestamps; the Short measured 24.07 s. Both passed decode and caption checks.

### Story-quality delivery

| Area | Delivered |
| --- | --- |
| Hook | 15 approaches, a variable spoken hook, an outline-to-payoff link and on-screen disclosure. |
| Bridge | Five book bridge approaches with distinct source, idea and fiction guidance. |
| Narrator | Beat-level direction, controlled joins and pauses, synchronized captions and voice metadata. |
| Characters | Stable cast roles, speaker turns tied to the transcript and visible fallback notes. |
| Picture | Audio-timed artwork, continuity references, scene-based light, recorded reframe or local card. |
| Sound | 55 cues with provenance, measured anchors, sparse placement and ducking. |
| Language | Conversational Devanagari Hindi, local stakes, evidence tracked separately from illustrations. |
| Length | Story-led estimates, natural pace and an explicit runtime review state. |
| Ending | Seven closing invitations after the payoff with matching captions. |
| Audition | Baseline narration audition, matched-loudness variants and a representative Long and Short. |
| Review | Timestamped scorecards in local and production previews. |

Listening feedback on the sixth episode estimated the result at about 10-15% of the intended experience (20-30% for some elements). ☐ Evaluate a credentialed production preview on phone speakers and headphones against the scorecard.

## Incident history

- **M1 script failure, `ep_book_009_p1` (*Never Split the Difference*), run 49269085729.** The run generated a new 20-scene script in `report` mode and failed validating the second half: a provider returned a bare JSON array where `{"scenes": [...]}` was expected (`TypeError: list indices must be integers or slices, not str`). Earlier 503s and an outline validation failure had recovered; the OpenAI outline output hit its 2,400-token cap. Fix: the validator accepts either shape with unchanged scene checks, logs bounded exception detail and the provider's incomplete reason, with regression tests. A later live run (49331097002) succeeded. Rerunning M1 production reuses the saved outline and first half.
- **Encoded media tests on FFmpeg 4.4 (18 December 2026).** Eight render tests fail on FFmpeg 4.4 because the renderer uses options that 4.4 lacks. The full suite passed (279 tests) with FFmpeg 9.0; see [testing](TESTING.md#ffmpeg).
