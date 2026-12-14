# FolioCase

FolioCase makes Hindi and Hinglish videos about books. The next goal is to help someone who has never heard of the book understand the story, get the answer promised by the hook, and remember one useful takeaway.

## Current pipeline

| Stage | What it does today |
| --- | --- |
| [M0 · Setup](src/m0_init.py) | Creates missing Drive state files and preserves existing channel settings, queue progress, and publication history. |
| [M1 · Write and buffer](src/m1_write_buffer.py) | Ranks eligible books, plans the episode length, writes and reviews the script, and prepares the thumbnail and Short art. The [visual direction](src/visual_direction.py) carries the book setting and cast into the episode. |
| [M2 · Render and upload](src/m2_render_upload.py) | Synthesizes or restores narration, plans and resolves long-video shots, mixes BGM and [scene effects](src/scene_sfx.py), and renders and schedules both videos. |
| [M3 · Learn and refill](src/m3_autonomous_loop.py) | Syncs stats and refills the queue. [Optional analytics](src/youtube_analytics.py) records watch time, thumbnail reach and retention. M1 and M3 use comparable long-video watch data when enough exists. |

Run [M0 from Actions](.github/workflows/m0_init.yml) for first-time setup or to recreate missing files in `FolioCase/state/`. Each missing file starts with defaults. M0 uses the same concurrency group as M1, M2, and M3 so only one of these workflows runs at a time.

## Enhancement roadmap

The checklist records implementation and live verification separately. A checked local fixture or private audition covers the evidence named in that item. Use these phases to decide what to work on next.

| Phase | Work in order | Exit criteria |
| --- | --- | --- |
| **1 · Stabilize production** | [Caption permissions](#p0-youtube-caption-permission) → [Drive and install fixes](#p0-drive-query-escaping-and-dependency-split) → [Live Cloudflare samples](#p0-cloudflare-access-and-image-quality) → [Production listening and opening transition](#p0-live-production-preview-and-opening-transition) | Pass the five live stability checks below before starting new P3 feature work. |
| **2 · Prepare source-backed episodes and test packaging** | [M0.5 excerpt packs](#m05-book-prep-and-source-excerpt-packs) → [Title and thumbnail review](#p1-title-and-thumbnail-packaging) → [Shorts bridge](#p1-shorts-to-long-video-bridge) → [Sequential public pilots](#p3-compare-two-editorial-pilots) | Prepare the initial excerpt packs, review one release package and compare each pilot in its own seven-day public window. Use the [cost and runtime receipt](#p2-per-episode-cost-and-runtime-receipt) to track what each run used. |
| **3 · Scale selectively** | [Freeze the minimal cast](#backlog--minimal-voice-catalog) → [Normalize categories and cadence](#p3-category-normalization-and-publishing-cadence) → [Review automation readiness](#p3-director-and-editorial-feedback-loop) | Review scaling around 10–15 public long videos. Automated M3 → M1 promotion is eligible for review from 15 public long videos onward, subject to the analytics gates and recurring evidence below. |

Phase 1 requires live evidence for all five checks.

1. The refreshed YouTube grant can attach and recover the Hindi caption track on the same controlled video.
2. Drive lookups handle apostrophes and backslashes, and BGM inventory still finds the original filenames.
3. A lightweight Actions job runs without the Parler stack, and the local Indic Parler synthesis path still works.
4. M1 `cloudflare_check=samples` returns a usable linked scene pair, portrait, vertical image and thumbnail.
5. One private M2 production preview passes a phone-speaker review and the opening transition check, with captions, voice joins, BGM and effects verified against the encoded cut.

Allow 3–4 working days for the initial stability pass and about a week for excerpt packs and packaging. Pilot comparisons follow their full public reporting windows, one at a time.

## Production defaults

- Keep one story spine per episode. Start with a concrete hook, use the context bridge to orient the listener, and answer the hook clearly at the end. Each scene should advance the same question.
- Use conversational Hindi in Devanagari with occasional English names and terms in Roman script. Apply the same policy to the script, TTS input, and captions.
- The current standard ElevenLabs route uses Raju and Viraj as narrator options, with book or category overrides. Keep each selected voice consistent across the long video, Short and outro. The proposed cinematic casting limits are in the [minimal voice catalog](#backlog--minimal-voice-catalog).
- Keep the Visual Bible, saved character references, thumbnail text space, and vertical Shorts framing. The book supplies subjects, setting and action. Category styling controls camera, lighting and palette.
- Let narration lead the mix. Keep cues sparse and check timing and clarity on a rendered sample as the effects library grows.
- Reuse saved script passes, voices, and images where the input is unchanged. Add no required paid service. Keep analytics and optional sources useful when data is missing.

## Running the editorial review

[M1 editorial review](src/editorial_review.py) runs after script and length checks and before image generation. Look for `editorial_review.json` beside `episode.json` in `FolioCase/buffer/<episode_id>/`. The report lists scene IDs, suggested fixes, evidence status and the final script fingerprint. Identical drafts reuse saved results. M1 uses the existing script credentials.

The report's `claim_trace` section lists the reviewed scenes in order, including scenes with no material claims. For each material factual claim, it records the spoken sentence and exact words, its support or attribution status, and the supplied source reference, excerpt and any locator. It also records the spoken framing for original examples and links a continuing example to its introduction. The production preview carries the same report.

The normal review collects this ledger in its existing model call. If an editorial rewrite changes the narration, M1 checks the affected scenes again before keeping the rewrite. For a buffered draft with a ledger, M2 checks that the reviewed narration, release text and source snapshot still match before starting new voice or render work. If those inputs were edited, M1's `review_episode` rechecks the saved draft without rewriting it or refreshing its artwork.

The report's `chapter_transitions` section checks each chapter change as spoken audio. An unclear handoff names the outgoing and incoming scenes and suggests a short Hindi bridge. In `revise` mode the incoming scene can get that bridge within the same four-scene limit.

| M1 workflow input `editorial_review` | Behavior |
| --- | --- |
| `report` (default) | Saves the editor's findings. Serious unverified claims can trigger a targeted repair and a hold. |
| `revise` | Also attempts one patch covering up to four flagged scenes. Edits that require coordinated visual or audio changes are listed for review. |
| `enforce` | Runs the same patch step, then attempts one focused repair of up to four scenes with blockers and independently checks the revised draft before visuals. |

In every mode, M1 promotes major unverified evidence findings to blockers. This covers consequential allegations or attributed motives about real people and material claims about health, finance or real events. M1 attempts one repair of up to four affected scenes and independently checks whether the disputed claim was removed or corrected with a supplied excerpt. The report preserves the full finding and fix, and `blocker_repair` records the attempted scenes and follow-up checks. Unresolved evidence requires an edit or a new excerpt. A documented episode also waits if the review provider is temporarily unavailable.

An unchanged editorial hold leaves the draft in Drive while M1 selects the next eligible book. The selection report records the deferral, and M3 counts eligible books when deciding whether to refill the queue. A script edit or newly supplied evidence makes the held draft eligible again. Temporary provider failures get one automatic retry after at least 24 hours, while other eligible drafts can proceed. Exact-script approvals are available for other editorial holds.

For scheduled M1 runs, set the optional repository variable `FOLIOCASE_EDITORIAL_REVIEW` to one of those modes. For an approvable hold, record a decision with `editorial_decision.json` in the episode folder after checking the draft. Use the current `final_sha256` from the report as `script_sha256`.

```json
{"approved": true, "script_sha256": "<final_sha256 from editorial_review.json>"}
```

M1 uses the same source excerpts for the outline, both writing passes, and review. It matches [bundled sources](src/editorial_sources.json) by title and author, and also accepts optional `editorial_sources` from the book's queue entry. Each source has an `id`, a `reference`, and an `excerpt`. Optional `locator` and `scope` fields can record the page, timestamp, or limits of the source. A book without excerpts starts from one idea or interpretation with a clearly labeled original example. If one unsupported claim crosses multiple scenes, the reviewer can group those scenes for a single bounded repair.

For a new selected book without excerpts, M1 automatically checks Open Library for a title-and-author match. It caches the catalog context or an empty match in the existing queue entry. The synopsis helps orient the writer to the book's theme. Documented events and material factual claims still need evidence excerpts. If the lookup is unavailable or the match is ambiguous, the original-example approach can proceed. [Open Library Search API](https://openlibrary.org/dev/docs/api/search)

The bundled *Bad Blood* excerpts cover the device comparison, Walgreens timeline, commercial analyzers, thyroid retest, and voided Edison results. The bundle also contains source-backed narration and art direction edits for the supplied held draft. M1 matches those edits to the exact episode and script fingerprint, saves the revised script, and runs editorial review before generating its visuals. A held draft also becomes eligible for review when its applicable source excerpts change.

## M0.5 Book prep and source excerpt packs

M0.5 is a planned editorial step when adding a book to the queue, between setup and M1 selection. Start manually with the existing queue-entry `editorial_sources` field. Keep reusable, reviewed packs in [`src/editorial_sources.json`](src/editorial_sources.json) using the existing title-and-author match.

- [ ] Prepare or validate packs for *Bad Blood*, *The Psychology of Money*, *Shoe Dog*, *The Count of Monte Cristo*, and *The Tell-Tale Heart*. Reuse the existing *Bad Blood* pack and fill gaps for the approved angle. Aim for 5–8 verified facts or short passages per title, each with an `id`, `reference`, exact `excerpt`, and chapter, page, section or timestamp in `locator`. Record the edition and any limits on the claim or adaptation in `scope`.
- [ ] Use the book, primary records, or credible reporting. Use Wikipedia to find references and verify consequential details against the underlying source. Check the approved adaptation scope and the selected edition before using public-domain text or a translation. Open Library synopsis text stays catalog context.
- [ ] In the existing M1 outline pass, save the supported hook, decisions or events, material numbers with qualifiers, and any unresolved gaps. Link material anchors to their source IDs and exact excerpts. Reuse the outline only for matching book, edition, scope and source fingerprint. Let those anchors guide story structure and documentary cards, then retain the existing post-draft `claim_trace` for spoken narration, the Short and release copy. If the evidence supports a theme without a documented case, use a clearly labeled original example.

**Done when** each initial title has a reviewed pack, a proposed episode angle tied to those excerpts, and any evidence gaps or rights limits recorded before drafting.

## Choosing the next episode

[M1 selection](src/episode_selection.py) starts with the creative case for each book. The editor sees the title, author, category, and any notes or source references, without channel metrics. It proposes a concrete hook, one episode angle, a reason it fits the audience, and what still needs research. Add `editorial_notes` to a book's queue entry to bring your own angle. M1 caches profiles and uses neutral scores if no assessment is available.

| Initial scoring factor | Weight |
| --- | ---: |
| Clear story, conflict, scene potential, and a strong angle | 35% |
| Relevance and accessibility for this audience | 20% |
| Research confidence and source availability | 20% |
| Comparable past audience performance | 15% |
| Variety compared with recent topics | 10% |

The audience factor first requires five qualifying long videos in a recent shared reporting window, with at least seven days after publication and at least 100 watch views per video. A category also needs at least two qualifying long videos and 300 combined watch views. Until then, 100% of that candidate's score comes from editorial factors. Qualified data uses average view duration, average percentage viewed and early retention when present. CTR is reported alongside impressions for title and thumbnail evaluation. Shorts and raw lifetime views do not drive book ranking.

Use M1's **`selection_only`** input to rank the current queue without writing a script or generating images. Review the winner, runners-up, reasons and uncertainties in `FolioCase/state/selection_preview.json`. A regular run saves `selection_report.json`, carries the selected angle into the script, and resumes the same selection on retry.

Duplicates and explicit rights holds are screened before scoring. Books default to analysis and clearly labeled original examples. For a retelling, record an approved `rights_status` (`verified_public_domain` or `licensed`) and the relevant `rights_reference`. A guessed public-domain flag or date does not clear a retelling.

For an editorial experiment, record one main change per episode (for example, hook length or thumbnail layout) and compare that change with the chosen baseline.

## Scene direction and beat alignment

1. **Write the spoken beat.** M1 saves `emotion`, `tension`, `visual_anchor`, `shot_type` and optional `music_mood` in the reviewed script. An optional `shot_intent` describes one distinct camera angle or action in the same setting and cast. Its anchor must match the start of a later spoken sentence.
2. **Measure before choosing the edit.** M2 uses timestamps from new ElevenLabs narration or measured silence for cached and other voices. It puts cuts at reliable sentence starts and typically chooses 2–4 shots where the audio supports them. Hooks and high-tension beats aim for 4–6 seconds per shot. Steady explanation aims for 10–14 seconds. When speech gives no good cut point, M2 holds the image with its scene motion.
3. **Use the image budget where it adds detail.** M2 can pan a wide shot, push in on an interaction, or crop the scene on a suitable beat. Up to four new detail images can use spare slots within the 24-image long-video budget. Saved episode artwork and character references carry through. If a detail image is unavailable, M2 reframes the scene's base image.
4. **Inspect the final timing.** `timed_storyboard.json` lists shot and scene IDs, assets, start and end times, aligned speech, chapter starts, brand clips, and music and SFX cues. Find it in the Drive episode folder, in the production review package, or in the selected trial render folder. The logged visual changes per story minute exclude brand clips. Captions and SFX share the narration anchors, including the offset after the cold-open bumper.

### Corner labels and evidence badges

M1 can mark a useful shift of date, era, relative time, or location with an exact narration cue. M2 also recognizes clear references in existing scripts, so the labels can appear on a rerender of an older episode. Wording follows the spoken language, keeping Hindi in Devanagari and English names in their original spelling. Relative phrases stay relative. A single line can combine the place and time when both are spoken together.

The lower-left time/place strip animates in on the spoken beat and leaves the artwork visible. M2 uses word alignment when available and measured speech or caption timing otherwise. A short local typewriter or pen cue may play under the voice when there is room in the mix.

M1 can also mark a character's first introduction with their spoken name and role, or an attribution with the spoken source name and a matching supplied excerpt. A compact, verified figure can use a top-right pill when the script selects that presentation. Longer claims still use full documentary cards. M2 adds an illustration or metaphor flag from the artwork that actually appears in the edit.

A shared placement rule gives each cue reading time and reserves the subtitle and narrator areas. One corner is the default. Two may share a frame only in opposite corners and for different information. The chapter lower-third finds an open window beside the badges. All typography is composited locally over artwork. Both storyboards record each badge's corner, timing, and any linked evidence or sound.

### Documentary cards

M1 can add a `documentary_card` cue to the script when the book has supporting `editorial_sources` or a bundled excerpt. Each cue includes a type, an exact spoken anchor, and source-backed rows. People, places, and actions continue to use the scene's artwork and Visual Bible.

| Card | When it appears |
| --- | --- |
| Stat | A spoken figure matches the supplied excerpt, including its unit and any qualifier such as “about.” |
| Quote | The short wording appears verbatim in the source and is spoken in the scene. The quote displays its source attribution. |
| Timeline | One to three dates and their events can be matched to the source and the narrated sequence. |
| Comparison | Each side has a distinct label and its own supporting passage. Both sides have to be spoken within the same beat. |

M2 holds cards as fixed shots with enough reading time. Short excerpts qualify only if they contain the complete beat. Missing evidence, ambiguous timings, and text that cannot fit the safe area fall back to the scene's artwork. The local Pillow renderer uses charcoal, cream, and crimson with Hindi or English labels. It saves separate 16:9 and 9:16 PNGs in the episode folder, keyed by the card content and template version. Trial uses the same templates. The evidence references and exact display times appear in `timed_storyboard.json` and `short_timed_storyboard.json`.

M1 and M2 prefer Cloudflare FLUX.2 Klein 4B for scenes, Shorts, and portraits, and Klein 9B for the thumbnail after the Workers Free plan check. A failed 9B thumbnail can use 4B, then Cloudflare Schnell. Pollinations Quest is the fallback when Cloudflare is unavailable. The existing Actions secrets cover both stages, and saved images are reused on retry.

When a long-video scene has `reuse_previous_frame: true` and continues the same named setting and chapter, Klein can also use the previous scene's base image as a layout reference. An alternate shot can use its own scene's base image. Character portraits guide identity, and the current prompt controls the action and framing. Each request can send at most three portraits and one layout reference read privately from Drive.

### Check Cloudflare and refresh one image

In the M1 workflow, choose `cloudflare_check=access` to check the Workers Free subscription with the configured account and token. Choose `samples` to also generate a portrait, two linked scenes, a vertical Short image and a thumbnail. Download the `cloudflare-art-check` artifact and inspect the faces, hands, blank surfaces and continuity. The check uses a fictional subject and runs separately from episode generation. For a subscription HTTP 403, verify account-scoped **Billing Read** and that the token matches `CLOUDFLARE_ACCOUNT_ID`. An inference HTTP 403 points to the Workers AI request or model access. [Cloudflare subscription permissions](https://developers.cloudflare.com/api/accounts/subscriptions/methods/get/) · [Workers AI API setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

The artwork generator uses anonymous images for documented episodes and real-case shots. It chooses a scene-related object or empty setting from a controlled description for the long video, Short, and thumbnail. It omits cast descriptions and image references from those requests. Fictional casts can still use their continuity references. To replace all existing artwork for an unpublished buffered episode, run M1 with its `refresh_episode` and `refresh_asset=all`.

For a buffered episode awaiting upload, set `refresh_episode` and either `refresh_scene` or `refresh_asset`. The latter can select `thumbnail` or `short_1`–`short_3`. A single long-video scene refresh can read the saved preceding image when its continuity cues match. Leave the scene blank and choose `all` to replace the full visual set. M1 saves replacement files before switching the episode's image references.

## Narration, captions, and Short cuts

New scripts currently use a short cold open before the FolioCase bumper. The [planned opening transition](#p0-live-production-preview-and-opening-transition) keeps the hook and context bridge continuous. Scene 1 marks the opening sentences, which introduce a dilemma and a concrete stake and end with one question. A brief context bridge picks up the story after the bumper. M2 looks for a measured pause at the marked sentence boundary and logs the actual cut. Narration and captions use the same spoken Hindi wording.

M2 splits long-video SRT into readable phrases and aligns nearby cue boundaries to measured narration pauses. It accounts for playback speed, the inserted intro and the spoken outro. M2 attempts to attach the SRT as a caption track when it uploads the long video. Moving shots use their full duration, and planned close-ups can hold still. An anchored detail can cut in at a matching phrase without adding artwork or changing the chapter fades.

For newly drafted episodes, M1 can pick three passages from the long script for a standalone Short with a hook, turn and payoff. M2 verifies those passages against the latest narration before voicing them with the episode's narrator. Older drafts, episodes with a required spoken disclaimer, and drafts whose selected passages changed use the existing opener. Shorts use Noto Sans Devanagari captions and cut or reframe at spoken beats, with a wider composition and detail crops from the existing artwork. The current spoken CTA sends viewers to the FolioCase channel. The [planned Shorts bridge](#p1-shorts-to-long-video-bridge) gives viewers a specific question to follow into the full episode.

### Expressive voice settings

Set the optional Actions variable `FOLIOCASE_ELEVENLABS_MODEL` to choose the ElevenLabs rendering mode. The existing voice IDs and provider choice select the narrator for the episode.

| Value | Delivery |
| --- | --- |
| `auto` or unset | Uses Multilingual v2 on eligible paid accounts, Flash v2.5 on the enabled Free route, or a complete matching Flash recording already saved for the episode. |
| `eleven_multilingual_v2` | Gives each marked beat a restrained change in stability, style and speed. Neighboring text keeps the same voice flowing across joins. |
| `eleven_v3` | Uses sparse audio tags within a single scene request. Tags stay in synthesis and captions use the original script. |
| `eleven_flash_v2_5` | Selects the original low-latency rendering profile for a baseline or to reuse matching saved tracks. |

The delivery plan considers chapter tone, scene emotion and tension, then applies up to two explicit `line_delivery` cues anchored to narration sentences. Quiet reflection, discovery and urgency get different treatment with the same narrator identity. Indic Parler and Gemini receive delivery descriptions. Edge and gTTS use the words and punctuation of the final script. The voice job checks reported credits for missing ElevenLabs requests and reuses completed tracks and segments on rerun.

The credit check uses the included quota reported by the ElevenLabs subscription API. A separate Pay As You Go wallet needs a verified balance before it can be included in that check. A restricted key needs access to list models, read the subscription and create speech. [Subscription fields](https://elevenlabs.io/docs/api-reference/user/subscription/get) · [API key permissions](https://elevenlabs.io/docs/api-reference/authentication)

The preview and upload receipt record `narration` and `audio_mix` separately for the long video and Short. `audio_mix` reports integrated LUFS, true peak and loudness range on the encoded audio with music and effects. History copies the receipt when the episode is archived.

## Background music in Drive

Put Audio Library MP3s in `FolioCase/state/bgm_library/`. Use `Track - Artist.mp3` as the preferred name. M2 also accepts normalized artist-first names and a unique title-only match. Put attribution text in a `.txt` file with the same stem as the actual MP3. M2 logs duplicate matches, credit problems and unreadable audio, then tries the next candidate.

`<book_id>.mp3` in the library overrides the catalog for that episode. If the library has no playable match, M2 tries `FolioCase/state/bgm.mp3` and then the FFmpeg ambient synth. The `background_music_mix` field in preview metadata and upload receipts records the actual sources for the long video and Short, with timestamps for long-video changes. Completed upload receipts remain the reference on a retry.

## Narrative sound effects

M1 can mark an action, hook, reveal, moment of tension or chapter change with an optional `sfx` cue. Use the first 4–8 words of the target sentence as the anchor. M2 can infer a subtle accent from a marked reveal or high-tension line. Set `"sfx": false` on a scene to keep it quiet.

```json
{"sfx": {"kind": "boom_impact", "beat": "reveal", "anchor": "लेकिन आख़िरी रसीद पर किसी और"}}
```

M2 uses measured pauses at the final playback speed, maps the cue around the bumper, and leaves space for the existing chapter page turn. It uses at most four effects per long video, with at least 26 seconds between cues and one use per effect. Narration ducks the effect bus. Check `sound_effects` in preview metadata or the upload receipt for actual timings and skip reasons.

The cache in `FolioCase/state/sfx_library/` fills on demand. It holds the trimmed WAV and a JSON sidecar with the source, creator, license, credit and trim timing. Four source recordings are available for literal ambience and actions. The other fourteen effects are synthesized locally. [Doorbell](https://commons.wikimedia.org/wiki/File:Sound_Effect_-_Door_Bell.ogg) · [Rain](https://commons.wikimedia.org/wiki/File:Rain_clip.theora.ogv) · [Wind](https://commons.wikimedia.org/wiki/File:Joseph_SARDIN_-_Vent.ogg) · [Steam whistle](https://commons.wikimedia.org/wiki/File:Parovoz_sound.ogg)

## Production review before scheduling

Under **GitHub → Settings → Secrets and variables → Actions → Variables**, set the repository variable `FOLIOCASE_REVIEW_REQUIRED`.

| Value | M1 and M2 behavior |
| --- | --- |
| `false` or unset | The scheduled M2 flow automatically renders and schedules as before. M1 uses its configured editorial review mode. |
| `true` | M1 enforces script review. M2 automatically renders the long video and Short to `FolioCase/buffer/<episode_id>/production_review/` and waits for approval. Scheduled runs reuse a current preview. |

Set `FOLIOCASE_REVIEW_ON_VOICE_FALLBACK=true` to require M2 approval only when the requested voice route falls back. It can also be used alongside production review. A switch to Indic Parler, Gemini, Edge or gTTS is recorded in preview metadata before scheduling.

1. Run M2 with `approve_preview` blank, or let its schedule build the preview. Open the linked Drive folder from the run summary. It contains the rendered videos, voice sample, storyboard, thumbnail, captions, script with production cues, metadata and any saved outline or editorial findings.
2. Check the videos and open the 160 px thumbnail linked in the summary. Compare the current title and any alternatives for legibility and fit with the image, opening and payoff. The summary also reports extended silence and black frames outside the intro and outro. To replace an image, run M1 with `refresh_episode` and the scene ID or `refresh_asset=thumbnail`, then run M2 with approval blank. To change narration, edit the episode draft. The new preview reuses unchanged audio tracks and images.
3. Copy the code next to the chosen title in the latest M2 summary into `approve_preview`. Each code binds one title to the reviewed videos and full-size thumbnail. Switching titles before approval reuses the same media. Changes to the source script or referenced media before release require a fresh preview. Once approved, M2 schedules the selected package using the regular publish offsets and saves each upload receipt before moving on.

### Episode length

M1 saves the outline's target, scope rationale and word budget in `script.episode_length`. Compact covers 8–10 minutes with 12–16 narration scenes. Standard covers over 10 and under 13 minutes with 16–20 scenes. Deep Dive covers 13–15 minutes with 20–24 scenes. M1 prefers a nearby chapter boundary for the two writing passes and adjusts the second pass's word budget based on the first. It keeps coherent scripts within the planning envelope and uses at most two focused repair batches for drafts outside it. Earlier 24-scene drafts and saved writing passes retain their original plan.

M2 measures spoken tracks, scene padding, the bumper and the voiced outro. The plan is a target. Natural pacing is preserved when the episode fits the 8–15 minute delivery window. Near the limits, tempo adjustment stays between 0.94× and 1.08×. M2 checks the encoded result and records the actual duration in the preview or upload receipt. If the episode still falls outside the window, M2 records `duration_review` in `episode.json`. Images and cached narration remain available. Scheduled runs defer an unchanged hold and look for the next eligible episode. A narration, voice configuration or brand clip change makes the draft eligible again.

### Private trial runs

1. Run **M1** with `mode=trial`. Enter an existing `trial_episode` ID to copy its saved story from the buffer or archive. Leave the ID empty to prepare a pending book using the same outline, evidence and Hindi narration checks as production. Drafts and checkpoints go to `FolioCase/trials/<episode_id>`. The production queue and history are read only during a trial.
2. Run **M2** with `mode=trial`. Use the same ID or leave it empty for the latest prepared trial. Choose `trial_art=reuse` for saved art first, `klein`, `schnell` or `dev` to sample a specific NVIDIA model, or `cards` for local graphics. M2 can also copy a saved production episode directly when you supply its ID. Keep the approval, HF audio-only and caption-recovery fields empty.
3. Open the Drive link in the run summary. The trial has a 720p `ultrafast` long-video preview with Edge TTS, captions, BGM, SFX, artwork provenance and a thumbnail. The preview reports measured runtime, including if it falls outside the production window. Trial voice and image caches stay with the trial draft. An unchanged preview reuses its verified Drive files. The usual `prod` mode runs the production encoder, voice routes and upload or review flow.

Put the NVIDIA Build trial token in the GitHub Actions secret `NVIDIA_API_KEY`. New trial scripts default to `nvidia/nemotron-3-ultra-550b-a55b`. Use `NVIDIA_TRIAL_TEXT_MODEL` to choose a different hosted model. An optional `GEMINI_TRIAL_API_KEY` should come from a Gemini Free Tier project. Trial renders attempt at most six new NVIDIA images per run, including the thumbnail. If art is missing or the service is unavailable, the preview can use saved art and local cards whose wording comes from the scene heading or a narration excerpt. Model availability and trial limits depend on your account. [NVIDIA text model](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) · [NVIDIA image API models](https://docs.api.nvidia.com/nim/reference/visual-models-apis)

The hosted NVIDIA trial and its outputs are for internal evaluation. A trial may reuse a saved production story. For publication, generate the story separately from your book brief and source excerpts with the production provider. [NVIDIA API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)

Production uses `gpt-6.2-astra` for the outline and `gpt-6.2-sol` for the narration passes through `OPENAI_API_KEY`. Gemini covers unfinished passes when OpenAI is unavailable. M1 reuses saved, valid passes on rerun.

### Optional second review and book ideation

For an additional production review, set the GitHub Actions secret `NVIDIA_REVIEW_API_KEY` and the repository variable `NVIDIA_REVIEW_ENDPOINT` to your production-authorized provider's HTTPS chat-completions endpoint. `NVIDIA_REVIEW_MODEL` defaults to `nvidia/nemotron-3-ultra-550b-a55b`. Use the model ID shown by your provider if it differs. The trial key `NVIDIA_API_KEY` belongs to the trial workflow. [NVIDIA model catalog](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) · [NVIDIA API terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)

M1 runs this after a completed primary review that cleared the draft. It saves up to six suggestions in `editorial_suggestions.json` beside `episode.json`. The existing editor controls revisions and holds. The second review records the draft fingerprint, reuses results for identical input, and reports provider errors without interrupting M1. Use **Buffer → Request second review** or the M1 `review_episode` field for an existing draft. The workflow also accepts a saved archive episode ID.

For a book title or your own brief, use **Queue → New book → Generate episode ideas**. Set the server-side dashboard variable `GEMINI_IDEATION_API_KEY` to a Gemini Free Tier project key. Gemini 3.8 Flash proposes three hooks, story progressions and research questions. Gemini 3.5 Flash-Lite is the fallback. **Use in notes** copies one angle into the form. It enters `books.json` only when you save the book, and M1 reads those notes while planning. [Gemini API pricing and free tiers](https://aistudio.google.com/docs/pricing#gemini-3.8-flash)

## Open enhancement backlog

Remove a task when its completion checks pass. Move durable settings and operating instructions into the relevant section above. The audit refers to a supplied *Bad Blood* draft, editorial report, logs, images and FLAC audio. Reproduce the reported media symptoms on a representative render as each task is implemented.

### P0 Background music library

- [x] Inventory Drive filenames against the [42-track catalog](src/youtube_audio_library.json) during M2. Log missing folders, ambiguous or missing matches, unusable audio and missing credits. Resolve normalized artist-first and uniquely matching title-only names.
- [x] Rank by `tension`, `investigative`, `momentum`, `reflective` and `triumph` across categories. A local FFmpeg preview verified three cross-category chapter cues, their credits and the existing crossfades.
- [x] Record actual sources in preview and receipt metadata. An unpublished draft with a saved null can look up music again. An uploaded long video keeps its saved music receipt when the Short resumes.
- [ ] Verify the live Drive inventory and listen to one M2 production preview. Check that the logged files and sources agree with what plays, including the music credit in the preview metadata.

**Done when** a preview with playable music outside its category uses and credits the selected tracks, and the global MP3 and synth fallbacks are distinguishable in logs and metadata.

### P0 YouTube caption permission

- [x] Save the long-video SRT beside the Drive episode before upload. M2 can attach it to the saved YouTube video ID with `retry_captions_episode`. It checks for the named track first and skips the voice and render jobs.
- [ ] Reauthorize the channel and replace `GOOGLE_YT_REFRESH_TOKEN` with a refresh token granted `https://www.googleapis.com/auth/youtube.force-ssl`, retaining permissions used by the existing upload flow. Use the reported `403 insufficientPermissions` from `captions().insert()` to identify the recovery case. M2 logs a warning and can finish scheduling after that error. [YouTube Data API caption scopes](https://developers.google.com/youtube/data/reference/rest/v3/captions/insert)
- [ ] Verify the Hindi `Hinglish` SRT track on a controlled private or scheduled video and check the timing around the intro and chapter changes. Keep the SRT available on failure and retry against the same video ID.

**Done when** Studio shows the playable caption track and a retry can restore missing captions without creating a second video.

### P0 Drive query escaping and dependency split

- [ ] Escape apostrophes and backslashes in shared Drive file and folder query literals before interpolation. Preserve pagination and exact filename matching. Cover `The Emperor's Army`, `In The Bushes Creepin'` and a backslash in regression cases. Verify the actual BGM lookup still finds and credits the existing files through normalized matching. [Drive query syntax](https://developers.google.com/workspace/drive/api/guides/search-files)
- [ ] Split lightweight Drive, image and API dependencies from the local Indic Parler stack. Install PyTorch, Parler and their runtime dependencies only in jobs that synthesize locally. Pin the tested Parler revision and verify the lightweight and HF paths in Actions.

**Done when** file and folder lookups work with the original names, lightweight jobs install without Torch or Parler, and the configured local voice fallback still synthesizes Hindi.

### P0 Serious evidence and real-person artwork

- [x] Promote serious unverified claims to blockers in every M1 mode. Try a bounded repair, recheck it with supplied excerpts, and hold unresolved drafts. Preserve complete issue and repair text.
- [x] Keep documentary artwork anonymous across scenes, Shorts and thumbnails, including refreshes of older buffered scripts. Use controlled artwork prompts and keep identifiable portraits available for fictional casts.
- [ ] Check a documented preview for a resolved unsupported claim, a source-backed claim that remains, and artwork that matches the spoken beats. Check that the next eligible draft proceeds when a claim stays held.

### P0 Cloudflare access and image quality

- [x] Separate subscription diagnostics from inference diagnostics. Keep the Workers Free gate, Klein 4B for scenes, Shorts and portraits, and Klein 9B for the thumbnail. Log the model and reference count for successful assets. Preserve the fallbacks to Klein 4B, Cloudflare Schnell and the Quest-only Pollinations route. [Klein 4B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/) · [Klein 9B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-9b/)
- [x] Direct image prompts toward blank unprinted props and simple hand framing. Keep the thumbnail's left headline area empty and tell Klein to preserve setting geometry from the previous frame while cleaning any visible lettering. Support separate refreshes for one scene, thumbnail or Short image.
- [ ] Complete the live `cloudflare_check=samples` run and inspect the downloaded images. If the affected episode is still buffered, refresh and review the relevant `scene_001.jpg`, `scene_002.jpg` and `short_003.jpg` replacements. Check actual output for the reported garbled text and distorted hands.

**Done when** a sampled scene pair and thumbnail use the expected routes, continuity is visible where requested, and sampled long and Short images have believable hands and clean surfaces.

### P0 Live production preview and opening transition

- [ ] Render one private M2 production review preview using the configured production voice and final mix. On a phone speaker, check voice joins, BGM balance and attribution, SFX timing, and Hindi caption sync at the opening and first chapter change. Check artwork and the measured cut points against `timed_storyboard.json`. The free Meera audition remains a quick private regression sample.
- [ ] Replace the full-screen opening bumper with a 0.8–1.0 second audio sting under the measured hook-to-bridge transition and a corner watermark. Keep the story picture and narration timeline continuous. Respect caption, badge and avatar safe areas. Verify the encoded cut, caption and effect timing, and first chapter timestamp after removing the inserted clip. Use the [public pilot comparison](#p3-compare-two-editorial-pilots) to assess early retention.

**Done when** the production preview passes a phone-speaker check and the bridge starts on the intended line with no full-screen interruption or timing drift.

### P1 Cold open and spoken Hindi

- [x] Use a crisis or choice, a concrete stake and one open question. Documented stories start from supplied evidence, idea-led episodes label the original example inside the hook, and fiction follows its approved story scope. M1 checks the marked sentences and can repair Scene 1 alone. The editorial review checks attribution, the context bridge and whether the ending answers the question.
- [x] Guide writing and editorial edits toward conversational Hindi in Devanagari, with familiar English terms such as “US financial regulator SEC”. Use the same wording for narration and captions. M2 targets the marked pause for the bumper and keeps the scene continuous if the pause is unclear.
- [ ] Listen to the first 30 seconds of one documented and one idea-led live preview. Check the actual hook duration, the context at the brand transition, and whether the final scene answers the opening question. Verify and attribute any specific figures from the *Bad Blood* sample before using them.

**Done when** a listener unfamiliar with the book can follow the first 30 seconds of a documented story and an idea-led episode, the cold open aims for 15 seconds, and the opening stake and ending payoff are explicit.

### P1 Expressive narration and final mix

- [x] Use shared delivery cues for quiet explanation, reflective or tender passages, questions, reveals, tension and confrontation. Multilingual v2 changes settings on complete spoken beats, sends nearby narration as context and caches split segments. V3 varies delivery with sparse tags inside a scene. Keep Flash as an audition baseline. [Request context](https://elevenlabs.io/docs/api-reference/text-to-speech/convert) · [ElevenLabs audio tags](https://elevenlabs.io/docs/help-center/product/core-capabilities/text-to-speech/how-do-audio-tags-work-with-eleven-v3-and-v4)
- [x] Use gentler compression on expressive ElevenLabs tracks. Measure encoded long and Short mixes, retain voice ducking and peak protection, and store provider, model, voice and fallback with the preview and final receipt. Allow optional approval after fallback. [FFmpeg loudness measurement](https://ffmpeg.org/ffmpeg-filters.html#loudnorm)
- [ ] Audition the same Hindi voice and passage on Flash, Multilingual v2 and v3 where supported. Listen to a question, a reveal, a confrontation and a return to calm at matched loudness. Check for audible joins, rushed lines and masked words on a phone speaker. Use actual episode measurements before choosing a normalization target or changing delivery profiles.

**Done when** a rendered Hindi sample has audible, continuous delivery changes and clear speech above music and effects, with measured loudness and true peak. A simulated provider failure follows the configured review path and records the actual voice.

### P1 Narrative sound effects

- [x] Expand the on-demand library to 18 effects. Use local synthesis for editorial accents and new action sounds. Keep the four source recordings and record the provenance, credit, trim and duration of cached audio.
- [x] Place sparse effects at anchored sentences, honor the existing page turn, and log actual use or skip reasons. An editorial revision can remove a stale cue without holding the narration edit. Final narration also ducks the effect bus.
- [ ] Listen to a real documentary preview with a mid-scene reveal, a scene with silence, and a chapter change. Check that the effect supports the spoken beat and stays below the narrator on a phone speaker.
- [ ] In the live preview, verify that effects, music changes and visual cuts agree with the resolved beat times in the existing [audio-first shot timeline](#p2-audio-first-visual-pacing). Check a reveal impact alongside the [mood-based BGM](#p0-background-music-library).

**Done when** a documentary preview uses sparse, audible effects, including a correctly timed mid-scene reveal. Editing the narration realigns the cue or leaves a clear skip reason.

### P1 Traceable script claims

- [x] Save scene-by-scene sources and spoken anchors for material claims, detect evidence and attribution gaps, and check the way original examples are introduced.
- [x] Validate story-led and concept-led fixtures, recheck edited scenes, and skip stale buffered claims before synthesis.
- [ ] Inspect the first live documented and concept-led reports in Drive.

**Done when** a reviewer can trace material claims in a real-case episode to supplied evidence, find unresolved claims by scene, and verify that original examples are labeled in the narration.

### P1 Title and thumbnail packaging

- [x] M1 proposes book-led, viewer-question and concrete-dilemma alternatives after editorial review. Each records its exact hook and payoff excerpts in `title_packaging.json`. For an existing reviewed buffered draft, use M1 `review_episode` to prepare alternatives. If valid alternatives are unavailable, the existing title remains available.
- [x] M2 includes the available alternatives and `thumbnail_160px.jpg` in the existing production review flow. The regular `thumbnail.jpg` is the upload asset. The [review steps](#production-review-before-scheduling) cover choosing an approval code.
- [x] M2 records the selected title and full-size thumbnail checksum in `approved_preview.json` and the upload receipt. M3 uses the existing reach reports to save impressions, impression-weighted CTR and report coverage for the first seven complete public days. Compare equally aged windows with sufficient impressions, and record the date of any title or thumbnail change made in Studio.
- [ ] Review the three alternatives and the 160 px thumbnail on a phone for one live production preview. Check Devanagari readability and whether the title and thumbnail tell the same story. Verify that the selected pair reaches the scheduled upload.

**Done when** one production preview presents three usable titles and a legible mobile-size thumbnail, and the chosen pair matches the scheduled upload.

### P1 Shorts-to-long video bridge

- [ ] Keep the Short's own hook, turn and payoff. End with one concrete follow-up question the full episode answers. Use an episode-specific spoken CTA that still makes sense if the link is unavailable. Preserve any required disclosure and keep the existing channel CTA for older drafts.
- [ ] Record the paired long and Short video IDs for the release check. Set and verify the Related Video in YouTube Studio once the target is public or unlisted and the channel has advanced feature access. Use the existing long-first publication order to verify the link before the Short goes public. Mention the link in the release copy after verification. [YouTube Shorts Related Video](https://support.google.com/youtube/answer/14075157)

**Done when** the Short delivers its own payoff, leaves a specific question, and the verified link opens the long video that answers it.

### P1 Book 008 review follow-up

The supplied review covers `ep_book_008_p1`, *The Psychology of Money*. The saved script passes contain 14 scenes in four chapters with an 8-minute outline target. Scene 8 is within Chapter 3, `PAYMENT RUNS LATE`. Its turning point is the landlord keeping the rent deadline while the customer needs another week and the shares have fallen. The supplied exports cover script generation and review. Rendered timing, performed delivery, soundtrack changes, effects and audience retention need their own evidence.

Use Meera as a bounded private regression case for fictional disclosure, dialogue, captions and timing. Close the follow-up after one targeted pass and private audition. A new book-specific *Psychology of Money* draft starts from an [excerpt pack](#m05-book-prep-and-source-excerpt-packs).

#### Findings from the saved draft

The audit pairs the two saved script halves with the verified blocker repairs applied to Scenes 1 and 10. Those repairs remove unsupported attribution to Morgan Housel while preserving the theme and the rent dilemma. The main report used `report` mode and saved five remaining minor findings without scene revisions for them. The NVIDIA advisory did not return suggestions and logged an invalid response with `AttributeError`. Keep that second opinion optional and inspect the provider diagnostics if the error recurs.

| Finding | Change to make |
| --- | --- |
| **Descriptions** | Label Meera's story as an original fictional example at the first mention in all three `youtube_description*` fields. Use a Hindi line such as “इस मौलिक काल्पनिक कहानी में दर्ज़ी मीरा को कल दुकान का किराया देना है।” and an English line such as “In an original fictional example, Meera, a tailor, has to pay her shop rent tomorrow.” Keep the book's thematic connection separate. M2 takes the first two lines per language, so put the label in line one. This is a metadata finding and the scene revision pass only selects findings tied to scene IDs. [Upload copy](src/m2_render_upload.py) · [Revision selection](src/editorial_review.py) |
| **Scenes 5–6** | Scene 5 establishes that the rent depends on the unpaid order. Keep Scene 6's new ledger finding that the amount would cover rent, then move to whether it will arrive in time. That gives Scene 7's delay a clear setup. |
| **Scenes 9–10** | Scene 9 already tests what happens if the payment arrives on time. In Scene 10, keep the seam check and the distinction between finishing her work and controlling the transfer. Trim the repeat of her payment history and end on the decision that she can change. |
| **Scene 11** | Keep the rewind and the same late payment. After establishing the alternate choice, replace “मान लीजिए कि” with direct action, such as “वो किराये का पैसा अलग खाते में रखती है, ताकि कल वहीं से दे सके।” |
| **Scene 14** | Keep the callback to the opening receipt and shop key. Put any brief practical takeaway before the existing answer, “किराये का पैसा पहले अलग रखती तो मीरा को आज शेयर नहीं बेचने पड़ते।” End the story there, then use the existing branded outro. |

- **Preserve the structure.** Scene 1 already opens with a sale in progress, labels the example as fictional before the bumper, and asks an answerable question about tomorrow's rent. The saved review marks all three chapter transitions clear (3→4, 6→7, 10→11). Keep the underlying cause and effect during the trims. The scene budget fits the current Compact range. This selection used editorial factors because comparable audience data was sparse, and its source check records `analysis_only` with no source references supplied. Keep Meera's illustration for this draft. A future book-specific comparison needs the actual passages first.
- **Vary pictures around the two decisions.** The saved prompts use different framing, but the phone, ledger and cutting table recur across nearby beats. The receipt and key are purposeful callbacks. For Scene 8, test a cut on the unchanged rent deadline, then a reaction when she sees the price. The comparison in Scenes 9 and 11 could use a small two-column graphic to show which condition changes in each counterfactual. Use only facts from the narrated example and label it as illustrative. Choose the actual cuts after narration timing is available.
- **Use the existing audio cues for the preview.** The script already asks for tension in Scenes 7–8 and a reflective chapter delivery from Scene 11, with mood suggestions at Scenes 7, 11 and 14. Scene 8 anchors the close-up to the price drop and specifies tense delivery on its last question. Check the change from Scenes 7–8 to 10–11 in the rendered voice and music. The saved passes do not establish the voice provider, the named music tracks, a Scene 8 riser, final shot holds or a retention drop.

**Regression scope.** Confirm the first-mention disclosures and use the saved scene notes for a single targeted narration pass where needed. Use one private preview around the late payment and rewind to verify speaker joins, the visual anchors and captions. Verify any retained Short excerpt against the same revision. Close the case once those checks pass.

The ideas below are reusable notes for later episodes. Apply them when a source-backed draft or a rendered preview gives a concrete reason to test them.

#### 1. Make the episode specific to the book

- [ ] **Use evidence anchors already recorded during book prep.** Choose a mechanism the episode can explain and preserve source scope, units, qualifiers and attribution through the draft and release copy. Follow [M0.5 book prep](#m05-book-prep-and-source-excerpt-packs).
- [ ] **Choose a story structure from the evidence.** Keep `opening_mode` for the documented, idea-led, and fiction rules. Use the proposed narrative modes as optional structures within it. Choose from the material available for this part of the book. Category can suggest a structure and the source scope determines whether it fits.

| Proposed structure | When it fits |
| --- | --- |
| `real_case_duel` | Two source-supported cases illuminate the same decision or mechanism. Make the comparison meaningful and keep differences in context visible. |
| `crisis_reconstruction` | One documented incident has a supported sequence of decisions and outcomes. Use the timing the sources establish. Distinguish reported facts, attributed accounts and inference. |
| `paradox_investigation` | A supported observation, contradiction or experiment leads to a useful question. Keep the finding within its population, period and other stated limits. |
| `canon_dramatization` | A fictional character's choice and outcome can be shown within the approved adaptation scope. Label any separate illustrative example as such. |

*The Psychology of Money* case pair is a candidate for a grounded comparison if both passages are available. The review's example amounts, conversions, job descriptions and dates need exact sourcing before they enter a draft or card. When the evidence supports an idea but lacks a documented case, use a clearly framed original illustration and explain the book's specific idea. Keep the existing restriction on simulated real-person dialogue and likenesses. [Opening modes](src/episode_opening.py) · [Visual grounding](src/visual_direction.py)

#### 2. Tighten the hook, repeated beats and payoff

- [ ] **Use different hooks for different source situations.** Prefer a supported decision, contradiction or consequence when the book provides one. The existing checker already rejects textbook hypotheticals at the opening and requires an early spoken fiction label for an original example. If the fixed wording makes idea-led episodes feel templated, allow several short, clear labels through the writer, repair pass, validator and Short checks together. Keep the label audible before invented dialogue and preserve the hook-to-context bridge. Use a deterministic check for high-confidence greetings or lecture openers inside the marked hook. Treat similar phrasing in the rest of the narration as an editorial finding, with context and a suggested edit. [Cold-open validation](src/episode_opening.py)
- [ ] **Detect when a scene repeats the same conclusion.** The outline already requires distinct beats and the length repair catches new exact repeated sentences. The editorial review can flag semantic repetition and revise flagged narration while keeping existing scene IDs. Check the saved review mode and revision status first. A finding in `report` mode is advisory. Give the outline and reviewer a short `new_fact_or_turn` note for each scene. A new decision, consequence, counterpoint, or needed chapter bridge can earn its place. Compare the reported pairs 5–6 and 9–10 against the spoken draft and check whether they advance the same idea. Combine or cut redundant beats at outline time. For a draft with cached media, keep approved scene IDs during a targeted rewrite and check dependent claims, artwork, Short excerpts and timing. Retain the flexible runtime and scene profiles. Current Compact is 12–16 scenes, so a global 8–10 scene cap would change the format. [Episode length](src/episode_length.py) · [Editorial review](src/editorial_review.py)
- [ ] **End on the promised answer.** Explicitly check that the closing narration answers the recorded opening question in one concrete takeaway. Trim a generic personal-finance question or classroom recap when it weakens the payoff. The story already has its own ending ahead of the branded outro. Keep the short subscription ask there. Trial a specific next-episode teaser only when the next title is confirmed and its wording is supported. A pending queue entry can change, so the current generic CTA is the usable fallback. [Shared outro copy](src/brand_copy.py)

#### 3. Improve visual variety where it helps comprehension

- [ ] **Use the existing local evidence cards where the script has a real comparison, statistic or chronology.** M2 already renders stat, quote, timeline and two-column comparison cards with a spoken anchor, source checks and 16:9 and 9:16 layouts. Pilot a simple chart with a reveal animation, or side-by-side artwork, only when it makes a verified relationship clearer. Use comparable units and time periods, and keep attribution and readable holds. Reuse Pillow and FFmpeg. Give the number or callout time to read after its reveal. The mix of artwork and cards should follow the story's evidence and comprehension needs. [Documentary cards](#p2-ai-art-and-documentary-cards)
- [ ] **Check the actual shot timeline for repeated compositions.** M2 already plans multiple shots, local crops and camera motion from the recorded voice. Inspect the longest holds, consecutive shots that show effectively the same object, and where an alternate shot or card was skipped. Focus variety on revealed details, changes in viewpoint and shifting stakes. Treat 5–7 seconds as a pacing experiment for brisk beats. Allow a longer hold for reading, reflection, or continuity. Keep the art budget and make a new render from measured cut points. [Audio-first pacing](#p2-audio-first-visual-pacing)
- [ ] **Flag a repeated prop only when it repeats the visual idea.** The anonymous route already uses controlled objects and empty settings for documented scenes. Review whether the same broad subject or framing is repeatedly selected. Flag unnecessary repeats across nearby shots, then choose a supported alternate setting, framing, or evidence card. Preserve a recurring prop when it matters to the story or connects two scenes. Use the existing local badges for a warranted number or label. Keep real-case anonymity and the Visual Bible across the edit. [Visual direction](src/visual_direction.py) · [Context labels](#corner-labels-and-evidence-badges)

#### 4. Use the actual voice and mix before changing presets

- [ ] **Check the rendered model and one difficult spoken join.** Current ElevenLabs paths already vary delivery by model and tone. The standard Multilingual v2 path sends nearby context. The structured cinematic path sends per-speaker turns and settings, with no neighboring-text context in its payload. A focused upgrade is to audition same-speaker context around those joins when the model supports it. Keep different characters' dialogue separate and reuse unchanged cached turns. Use the existing measured hold and trim logic for dramatic pauses so the clean narration and captions stay aligned. Compare the current voice master at matched loudness before changing compression, high-pass settings, or silence trimming. Keep pause markup out of the caption transcript and protect intentional silence. [Voice delivery code](src/narration_delivery.py) · [Narration and final mix](#p1-expressive-narration-and-final-mix)
- [ ] **Try one bed or two compatible beds where the preview has an audible music jump.** M2 already crossfades and ducks BGM. Its chapter playlist and cinematic inserts can still make several changes. Review the actual track sequence, then pilot either a single bed with quiet dips or a tension-to-resolution change on the measured main turn. Compare fade timing by ear, including 3 seconds if the two tracks fit. Preserve attribution and narration clarity. Use a whoosh or sub-bass lift only when the scene earns it. [Music library](#p0-background-music-library)
- [ ] **Keep effects meaningful and sparse.** The current mixer already anchors cues to speech and ducks effects. Check whether the reported Scene 8 riser supports the actual reveal. Use a hook accent, a significant value or evidence reveal, or the act turn only when the sound helps the listener understand the beat. Make gain decisions from the specific asset and the final mix. Keep quiet beats and report why any cue was skipped. A fixed opening timestamp, a sound on every figure, and universal dB values would add effects without checking what the listener hears. [Narrative effects](#p1-narrative-sound-effects)

**Verification artifacts.** Use `episode.json` and `editorial_review.json` from the same draft. For picture or audio findings, match `timed_storyboard.json`, the affected clip and the preview receipt to that revision. The receipt identifies the delivered provider, model and fallback. Use `script_progress.json` when checking outline, sources or cached writing passes.

### P2 Trial and production modes

- [x] Expose `--mode trial|prod` on M1 and M2. Trial uses its own Drive folders, Edge TTS, saved art or capped NVIDIA samples, local cards and a 720p preview. It has no credentials for paid synthesis or YouTube.
- [x] Cache private previews by input and media checksums. In new production drafts, hash artwork from its prompt, render settings and continuity references. Reuse production narration across retries. Keep existing scheduling and review behavior.
- [x] Render a local 8:40, 12-scene trial fixture at 720p using synthetic narration. Fixture setup and rendering took about 70 seconds on this machine. Mocked tests verified that a repeat with matching checksums skips synthesis and rendering.
- [ ] Measure the first live NVIDIA run and a cached trial on Actions. Verify the preview's hook, captions, visuals, BGM and SFX. Target about two minutes for a cached run. The full audio-first shot plan and evidence-backed production cards are tracked separately below.

**Done when** a trial runs without paid calls or a YouTube upload, and a production edit reuses unrelated assets with logs that identify cache hits and regenerations.

### P2 Flexible episode length

- [x] Use **Compact**, **Standard** and **Deep Dive** in the outline, with scope rationale, dynamic chapter/scene budgets, and handoffs. Keep openings and endings intact during focused trims or expansion and reject new duplicated sentences in those edits.
- [x] Measure narration and final runtime, preserve existing drafts and saved passes, and defer unchanged `needs_review` drafts with reusable assets. Validate targeted refresh and Short scene references against the saved episode.
- [x] Render local FFmpeg fixtures at full timeline length using synthetic narration and test artwork. The 12-scene Compact fixture finished at 8:02 and the 22-scene Deep Dive fixture at 13:35, with chapter timestamps and captions through the final scene.
- [ ] Verify live Compact and Deep Dive previews. Check pacing, rendered chapter changes and Short excerpts, and confirm the reported repeated explanation in *Bad Blood* scenes 4, 11, 16 and 19 would be cut or advanced editorially.

**Done when** compact and deep-dive drafts pass a full render, old drafts resume, and length repair adds no repeated explanation to reach a word count.

### P2 Audio-first visual pacing

- [x] Defer long-video artwork until M2 measures the narration and resolves the shot plan. Preserve the reviewed script, setting and cast, resume from existing assets, and use the same planner in production and trial.
- [x] Capture ElevenLabs timing in the synthesis request and map it across narration joins, tempo, and the bumper. Use measured pauses when timing is missing or incompatible with the script. Save the shot timeline alongside caption, chapter, music and SFX timing. [ElevenLabs speech timing](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)
- [x] Plan 2–4 shots where speech supports the edit, use local crops and pans, and commission extra art for anchored story beats within the existing image budget.
- [x] Render a 12-scene Compact episode locally with synthetic narration. The 8:16 video had 48 shots and 5.87 visual changes per story minute. Checks covered the bumper, chapter starts, encoded picture changes, a timed sound cue, and captions through the voiced outro.
- [ ] Watch a live Hindi-narrated Compact or Deep Dive preview to check the 5–8 visual changes per story minute target, contrast between the hook and steady explanation, character continuity and runner time.

**Done when** a sampled episode with a variable scene count renders from the M1 script and M2 audio-derived shot plan. The cuts follow speech, the opening moves faster than the explanation, and the render stays within its duration, artwork quota and runner budget. A buffered episode with saved art still resumes.

### P2 AI art and documentary cards

- [x] Route shots to scene artwork or a local stat, attributed quote, dated timeline, or two-column comparison card.
- [x] Bind each card to the reviewed narration, exact evidence excerpts, and a readable audio-derived hold. Record evidence and display times for long and vertical edits. The *Bad Blood* fixtures accept sourced chronology and reject a valuation whose excerpt is missing.
- [x] Render each template in 16:9 and 9:16, check Hindi font shaping and safe areas, and verify cached assets and shot playback with local FFmpeg fixtures.
- [ ] Watch a live book preview with sourced cards, including the vertical edit with captions and the narrator avatar.

**Done when** a preview includes a readable stat or comparison card, quote card and timeline card on their spoken beats. Each card can be traced to its source, fits within the long-video and Short safe areas, and renders without an image-provider request.

### P2 Provider reliability

- [ ] Keep M1's invalid-output retry and handle Gemini HTTP 429 in M1 and M3 with bounded retries that fit the quota and job deadline. In M3, send the Gemini key in the request header and keep the existing queue when replenishment fails. Check configured model availability before changing IDs.
- [ ] Add bounded transient retries for Drive operations where safe. Check whether a create landed before retrying it so a lost response does not produce duplicate files.

**Done when** saved passes resume, short throttles recover within the job budget, and a failed create followed by a retry leaves one file.

### P2 Per-episode cost and runtime receipt

- [ ] Add a three-line **Cost & Time Receipt** to each M1 and M2 GitHub Actions job summary. Use the episode ID and mode to tie the stages together.
      1. **Text** · LLM input and output tokens by provider and model. Mark provider-reported counts, estimates and unavailable counts.
      2. **Media** · New ElevenLabs characters and Cloudflare inference attempts. Show cache hits separately from new requests and include retries actually sent.
      3. **Runtime** · Elapsed runner minutes for this job, with the combined episode total when both stage receipts are available.
- [ ] Compare a fresh production preview and a cache-only rerun against the existing provider and runner budgets. Flag overruns for review and keep the current ElevenLabs credit check and artwork cap. Request revised estimates when an edit would change expected usage.

**Done when** both summaries make fresh calls, retries, cache reuse and runner time visible for the same episode.

### P3 Compare two editorial pilots

Use [Actions → FolioCase - Editorial Pilots](.github/workflows/editorial_pilots.yml) to run these one at a time.

1. **`book_idea` · किसने सच में टिफ़िन मँगाया?** An original tiffin-business example illustrates one customer-interview idea from *The Mom Test*.
2. **`original_mystery` · नीली रसीद.** A missing cash envelope tests whether the audience follows the clues through to the reveal.

| Action | What to do |
| --- | --- |
| `draft` | Start with `book_idea`. The workflow saves the script and enforced editorial review in `FolioCase/pilots/<pilot>/`. For a held draft, resolve the issue or use the exact-version approval file described above. Reruns reuse the saved draft and script passes. |
| `preview` | Download the MP4, captions, thumbnail and metadata from the run's artifact. Review the opening, chapter handoffs, disclosure and payoff. Check the full audio and visuals before uploading the approved long video in YouTube Studio. |
| `compare` | Enter the public pilot video ID and a previously published long book video ID from Drive history, within 25% of the pilot's runtime. The workflow saves `pilot_comparison.json`. After reading it, rerun with an editorial observation and `repeat`, `revise` or `retire`. The second pilot opens after that first decision. |

Pilot files live under `FolioCase/pilots/`, outside the scheduled upload queue. Drafts use the configured Gemini API. Previews use the existing free-plan artwork routes and Edge TTS with gTTS fallback. Pilot comparisons use the existing YouTube Analytics credentials and any thumbnail reports already available for those dates.

The comparison uses the first seven complete Pacific-time calendar days after each video went public, with two extra processing days before reporting. It records retention around 5% of runtime, average percentage viewed, average view duration, total watch minutes, impressions and impression-weighted CTR. Watch deltas require 100 views on each video. CTR deltas require seven days of reach reports and 100 impressions with CTR on each video. Missing or small samples still support a human editorial observation. In the human review, also record retention from 0:00–0:30 and at the first chapter switch where the curve provides those points. Use the encoded chapter timestamp and save the observation with the pilot decision. Two similarly aged videos can guide another experiment, while differences in the topic, thumbnail and audience can affect the result.

**Done when** both pilots have a short comparison report and a decision to repeat, revise, or retire the format. Keep folklore, “what if?” stories, documentaries and viewer-choice episodes deferred until these two pilots have results.

### P3 Cinematic storytelling and dialogue

The cinematic profile is available in M1 and M2. It gives Hindi/Hinglish episodes a सूत्रधार, dialogue where the story supports it, and picture edits tied to the recorded performance. Use a private scene before enabling it for scheduled production.

| Where | How to try it |
| --- | --- |
| New private draft | Run **M1 → mode: trial** with a pending book that has no saved trial. New trial drafts default to cinematic. |
| One-scene audition | Run **M2 → mode: trial** and fill in `trial_scene` with the scene number. It saves a Long sample, a vertical Short and their timing reports under `FolioCase/trials`. Leave the field blank for the full trial. |
| Meera audition | Run **M2 → mode: trial → trial_episode: meera**. Download the Long edit, vertical edit, dialogue WAV and timing reports from the `meera-dialogue-audition` Actions artifact. The audition uses an original fictional scene and the free voice path. |
| New production draft | Set the repository variable `FOLIOCASE_PRESENTATION_PROFILE=cinematic` or use `"presentation_profile": "cinematic"` on one pending book. Use `standard` on a book to opt it out. Existing saved drafts keep the profile they were written with. |
| Production cast | Optionally set `ELEVENLABS_CAST_VOICE_IDS` to a JSON object keyed by speaker ID or by `female`, `male` and `male_firm`. Speaker IDs take precedence. Keep the existing ElevenLabs API secret and model configuration. |

Narration stays conversational by default. Fiction and original examples framed in the spoken narration can use character voices. Documented cases use the narrator, and the claim trace remains in the review path. Concept-led books dramatize a choice and consequence, business books establish the decision and stakes, and historically grounded work builds tension through sourced chronology. Health and finance qualifications use calm narration with effects suppressed on those turns. Unlisted categories use the scene’s own register.

Trial audio uses Edge TTS with distinct Hindi voices or settings for the cast. It can fall back to gTTS. Production uses the existing ElevenLabs → Indic Parler → free provider routing. An unconfigured ElevenLabs cast role falls back to the episode narrator. Indic Parler keeps the narrator’s voice while changing delivery and preserving timed pauses. Dialogue previews use the measured turn boundaries to switch the speaker label and a portrait mapped to the delivered voice. A voice without a confirmed portrait can still get a speaker label in a multi-voice scene. The portrait and label sit above the caption area, and full-screen cards keep their existing safe areas.

Music shifts use the loaded catalog when a track matches the authored mood. The renderer can also crossfade to a generated score or lower the existing bed. Foley is budgeted and voice-ducked. A cue without a reliable spoken boundary is recorded as skipped. Extra production artwork stays within the audio-first picture budget.

#### Step 1 · Story treatment and narrator

- [x] **Use the 90/10 creative rule for the cinematic pilot.** Aim for roughly 90% or more of the running time on story, suspense, decisions, consequences and emotional connection. Aim for 10% or less on direct teaching or summary. Let the book's insight emerge through what a character tries, loses, discovers or changes. Make the 90/10 target visible in the outline and check it in the finished cut. Keep the insight, needed context and ending payoff clear in concept-led stories.
- [x] **Cast the narrator as a सूत्रधार.** The narrator sets the mood, brings the listener into the character's predicament, guides the suspense and talks directly to the viewer in natural Devanagari Hindi with spoken English terms where they fit.
- [ ] **Review delivery in a grounded documentary or podcast register.** Use curiosity and precise reactions. Let a decision or consequence carry the tension. Give the strongest moments room through pacing, silence and emphasis.
- [x] **Write direct viewer hooks in the voice of the scene.** Examples include “भुगतान अगले हफ़्ते आएगा। किराया कल देना है। मीरा अब किस पैसे से दुकान बचाएगी?” Ask the viewer to consider a choice, clue or consequence they can actually follow. Vary the wording and frequency according to the book and emotional turn, and review the result for conversational delivery.
- [x] **Give every scene a micro-hook at the midpoint or end.** A fresh question, a contradictory clue, an unexpected cost, a decision or a partial answer must give the viewer a reason to continue. Store its beat and intended payoff in the outline. Vary the hook according to that scene's story and emotional peak. When a scene has no new turn, combine it with the next useful beat or give it a clear consequence. Check that chapter bridges orient the listener and that the final payoff fulfills the episode's opening promise.
- [x] **Review the story before production.** Mark original scenarios before their first invented beat. Use [P1 Traceable script claims](#p1-traceable-script-claims) for consequential real-world facts and attributions. Use sourced dialogue for a real account or clearly mark a reconstruction. Use the intended emotional arc to guide the performance while preserving evidence, rights scope, spoken disclaimers and factual qualifications.

#### Step 2 · Performance cues and a multi-voice cast

- [x] **Put direction next to the spoken beat.** Support editorial cues such as `[hold]`, `[beat]`, `[gasp]`, `[dramatic pause]` and `[Pause]`. Support shocked, whispering or suspenseful, breathless, scared, angry and sarcastic delivery. Store intention and pause length separately from the spoken text. Give long holds and gasp-like cues a specific story purpose and bounded duration.
- [x] **Allow an earned repetition or interruption.** For example, `"दस लाख? [hold] इतने पैसे कहाँ से आएँगे?"` illustrates a shock beat. Author the clean words and intended repetition first, then map punctuation, silence and emphasis to the selected voice. Keep direction labels out of speech, captions and the published transcript.
- [x] **Hand the scene from narrator to character.** Let the narrator establish the situation and give dialogue to the person making the decision. Return to the narrator for the next clue, consequence or handoff. The narrator is a dramatic anchor. Meera can have a distinct female voice capable of panic, breathlessness, vulnerability or resolve. Give the customer and landlord distinct registers, such as everyday impatience and clipped firmness. Resolve voices by speaker ID and keep each identity consistent across scenes.
- [x] **Render a performed dialogue beat in context.** The live Meera audition plays `"[breathless] अब कैसे मैनेज करूँ इतने पैसे? [hold] कहाँ से लाऊँ?!"` with a measured 380 ms hold. The narrator sets up the call, Meera reacts in her own voice, and the narrator returns with what the register reveals. Both formats show speaker changes and use the delivered voice to choose the portrait.
- [x] **Use ElevenLabs when configured and preserve the existing fallbacks.** Resolve each speaker to a configured voice and model, check the budget for missing voice requests, and synthesize by speaker turn. Map editorial cues to the capabilities of the configured model. For providers without that expressive control, use clean speech, supported delivery hints, punctuation and explicit FFmpeg silence where needed. Keep Hindi pronunciation, volume and pace consistent across joins. Choose a predictable fallback per speaker or a complete single-narrator preview when the cast is unavailable, and record which route rendered.

##### Backlog · Minimal voice catalog

- [ ] After the production audition, add a versioned `voice_catalog.json` with stable role IDs and approved voice references for the two casting paths below. Keep provider credentials in existing secrets and retain explicit speaker overrides for existing productions.
- [ ] Resolve and freeze the episode cast in M2. Save the delivered provider, role, voice reference and fallback reason, then reuse that selection across scenes, Long, Short and retries. Distinguish characters who share a preset through delivery, speaker IDs and clear handoffs. Flag a mid-run provider change for review.

| Route | Proposed default |
| --- | --- |
| Production · ElevenLabs | Three approved roles: narrator, female character and male character. Use the existing narrator configuration when selecting the production narrator. Audition the actual IDs with a bounded sample. |
| Trial · Edge TTS | Two Hindi presets: `hi-IN-MadhurNeural` and `hi-IN-SwaraNeural`. Reuse a preset across roles with measured pacing and clear speaker handoffs. |
| Emergency single-narrator delivery | Use the existing Indic Parler or gTTS fallback routes where configured. Keep speaker attribution, pauses and the clean caption track. |

**Done when** a private Hindi/Hinglish production sample has a clear narrator and character turns, the two trial presets remain intelligible across roles, and a fallback is understandable and recorded.

#### Step 3 · Layered foley, impacts and music

- [x] **Cue diegetic foley, the sounds made by the scene.** Cover a ringing phone, dropped keys, clinking coins, a sewing machine and a page turning. Pick effects only for actions that happen or are clearly implied on that beat. Reuse the existing scene SFX library, local synthesis and Drive cache where possible. Keep the asset, source, license or original generation record, trim and cue length in the episode report.
- [x] **Give emotional turns an editorial accent.** At a shock or reversal, choose between a cinematic impact hit, riser, reverse cymbal or heartbeat. Allow a motivated stack, such as room tone, one foreground action and a short impact on the reveal. Size the stack and silence to the scene, leave the reveal word clear, and coordinate with the page turn, opening transition, existing chapter transitions and sound cues on context labels.
- [x] **Change ambience and BGM at the emotional turn.** Let a safe moment become suspenseful as the pressure arrives, or let the bed fall away for a reveal. Plan the mood switch in M1 and trigger it on the resolved beat in M2. Use short fades or crossfades at that point to keep the shift clean. Keep narration on top with ducking and final loudness and peak checks. Check the emotional turn and narration clarity on a phone speaker.
- [x] **Synchronize effects with the words and picture.** Give every effect a beat ID, trigger action or spoken anchor, optional offset, duration and priority. Treat a phone ring, a cut and an emotional hit as separate cues that can intentionally share a resolved time. Clip each effect to its action, leave space around dialogue and record the reason when an effect is suppressed or unavailable.

#### Step 4 · Multi-shot visuals on emotional beats

- [x] **Write multiple shot intents per scene.** Give each intent its own stable shot ID, framing, action, beat anchor and prompt. Change the visual when the narrator's emotion or the story action changes. In active scenes, flag 15–20 seconds of unchanged still image for a reframe or a new story image. Allow a slower hold when the listener needs to read a card, absorb a reveal or sit with the performance. Preserve the Visual Bible, consistent character appearance and 16:9 and 9:16 safe areas.
- [x] **Cut on the performed turn.** Select cuts for the authored reaction, reveal or decision using measured word or turn timing. Verified picture, sound and captions against the live Meera recording. When delivery is uncertain, use a reliable boundary, a reframe or a hold.
- [x] **Verify a three-shot Meera sequence.** The Long and Short use Meera’s reaction at “दस लाख!”, the red ledger amount at “इतना पैसा...” and the imagined locked shop at “मकान मालिक ताला ठोक देगा!”. The setup frames the story as fictional, and the figures are drawn locally.

#### Step 5 · Episode schema and render contract

Keep stable `scene_id` values and the existing `narration` string as the clean spoken transcript. Add optional, versioned `beats` and `shots` to cinematic drafts. Each ordered beat carries `speaker`, `text`, `performance_tags`, optional pause timing, and `sfx_triggers`. Use an exact word or phrase anchor for a hold or expression change inside a beat, and a beat-level pause for a transition between speakers. Define each `speaker` in a cast map with a story role and optional visual character link. Resolve provider voice IDs from configuration. The renderer can build from the plain transcript and existing scene fields when a buffered episode has no structured beats. This excerpt shows the fields M1 and M2 share.

```json
{
  "performance_schema_version": 1,
  "presentation_profile": "cinematic",
  "opening_mode": "idea",
  "cast": {
    "narrator": {"role": "सूत्रधार"},
    "meera": {"name": "मीरा", "role": "shop owner", "voice_role": "female", "character_id": "char_1"},
    "customer": {"name": "ग्राहक", "role": "customer", "voice_role": "male"},
    "landlord": {"name": "मकान मालिक", "role": "landlord", "voice_role": "male_firm"}
  },
  "scenes": [
    {
      "scene_id": 7,
      "visual_basis": "illustrative",
      "narration": "एक काल्पनिक मिसाल में मीरा की दुकान पर फ़ोन बजा। अब आप ही बताइए, मीरा क्या करेगी? 10 लाख! इतना पैसा... कहाँ से लाऊँ? मकान मालिक ताला ठोक देगा!",
      "micro_hook": {"beat_id": "s07_b03", "payoff_scene_id": 8},
      "beats": [
        {"beat_id": "s07_b01", "speaker": "narrator", "text": "एक काल्पनिक मिसाल में मीरा की दुकान पर फ़ोन बजा। अब आप ही बताइए, मीरा क्या करेगी?", "performance_tags": ["suspense"], "sfx_triggers": []},
        {"beat_id": "s07_b02", "speaker": "meera", "text": "10 लाख! इतना पैसा... कहाँ से लाऊँ?", "purpose": "story", "mood": "tension", "performance_tags": ["shocked", "breathless"], "inline_cues": [{"tag": "hold", "after": "10 लाख!", "duration_ms": 380}], "sfx_triggers": [{"kind": "boom_impact", "anchor": "10 लाख!", "priority": "reveal"}]},
        {"beat_id": "s07_b03", "speaker": "meera", "text": "मकान मालिक ताला ठोक देगा!", "performance_tags": ["scared"], "sfx_triggers": []}
      ],
      "shots": [
        {"shot_id": "s07_sh01", "beat_id": "s07_b02", "anchor": "10 लाख!", "framing": "close_up", "visual_prompt": "Meera's shocked reaction in her shop"},
        {"shot_id": "s07_sh02", "beat_id": "s07_b02", "anchor": "इतना पैसा", "framing": "detail", "visual_prompt": "Close view of a passbook beside an unlettered phone screen"},
        {"shot_id": "s07_sh03", "beat_id": "s07_b03", "anchor": "मकान मालिक ताला ठोक देगा!", "framing": "interaction", "visual_prompt": "Meera imagines the shop's locked door"}
      ]
    }
  ]
}
```

- [x] **Validate and save the script in M1.** Verify cast links, stable scene/beat/shot IDs, hook and payoff references, the exact clean transcript, supported editorial cue types and unique spoken anchors. Keep scene-level evidence review and match the Short's excerpt to the approved spoken beats.
- [x] **Synthesize and measure before selecting assets in M2.** Resolve and cache each speaker turn, insert controlled pauses, join clean narration, then build the final playback timeline. Use that timeline to select or reuse art, align foley and BGM, render captions and assemble Long and Shorts. Reuse the existing shot budget, local crops, BGM library and artwork fallbacks. Preserve uploader receipts and use the selected voices and captions consistently on retries.
- [x] **Record the resolved edit.** Extend the timed storyboard and preview metadata with scene, beat and shot IDs, intended and actual speaker/voice, performance cue, hold and measured time, SFX and BGM start and stop times, selected asset and alignment confidence. Leave enough information to compare the planned emotional turn with the encoded cut. Cache by the inputs that affect each asset, so a line edit can regenerate the changed turn and its dependent timing without rebuying the entire episode.

#### Verification, safeguards and follow-up improvements

- [x] **Render one private scene first.** The Meera audition runs the free TTS, lip-sync, Long and vertical render paths. Its timings and fallback behavior can be checked independently of a production episode.
- [ ] **Audition the configured production voice.** Run a bounded sample with the production cast and compare delivery, dialogue clarity and the music/foley balance on headphones and a phone speaker. Keep publishing subject to the existing review workflow.
- [ ] **Measure production cost and failure recovery.** Compare new voice requests, artwork calls and runner time with the one-narrator baseline. Simulate a missing actor, an unsupported tag, ambiguous timing, a missing effect and a retry after partial generation. Check that completed voice and art are reused, all dialogue is still intelligible, the approved captions match the edit and the storyboards give the reasons for fallbacks.
- [x] **Give each chapter an emotion curve.** M1 can carry setup, rising pressure, peak, relief and the next question from its outline to its scenes. M2 uses the phase to guide cut spacing and can give a relief scene a reflective score. The timed storyboard records the chapter’s phase changes. The later analytics feedback work remains in [Director and editorial feedback loop](#p3-director-and-editorial-feedback-loop).
- [ ] **Measure understanding alongside intensity.** Ask a fresh listener to retell the character's problem, explain the outcome and identify the speaker changes. Compare two grounded readings of the same scene with different pacing or emphasis. For a published pilot, link retention changes to the actual micro-hook, handoff, reveal or chapter timestamps and apply the existing sample and comparable-window rules. Compare one deliberate change per pilot where feasible, and record whether to keep, adjust or remove it. See [Compare two editorial pilots](#p3-compare-two-editorial-pilots).

The regression suite checks precise holds, authored cuts, voice-to-avatar mapping and fallback behavior with deterministic waveforms. The private audition also runs with live Hindi voices. A fresh listener should confirm that they can follow the speaker changes and explain what Meera learns.

**Done when** a reviewed preview demonstrates the 90/10 story treatment, a distinct micro-hook in each scene, clear narrator-to-character dialogue, and a measurable emotional beat that aligns picture, sound and captions. The original-example framing, claim trace, voice fallback, cache reuse and existing Long/Short publishing safeguards pass their checks.

### P3 Director and editorial feedback loop

- [ ] Start with 5–8 human-curated rules in `FolioCase/state/editorial_lessons.json`. Record each rule's rationale, scope, and supporting episode IDs. Keep observations from `editorial_review.json` and M3 analytics tied to the episode. Deduplicate reruns and require an editor to approve changes to rules used by M1.
- [ ] Keep the M3 observation path separate from rule approval. Review each upload after its first seven complete public days, allowing reporting time. Compare retention and watch time in the existing comparable windows, and align early and chapter drop-offs to encoded timestamps. Read CTR alongside impressions. Keep incomplete observations available to the editor. [YouTube Analytics metrics](https://developers.google.com/youtube/analytics/metrics) · [YouTube Reporting metrics](https://developers.google.com/youtube/reporting/v1/reports/metrics)
- [ ] Reassess automated rule promotion after at least 15 public long videos. Require the existing qualifying-view and comparable-window gates plus a repeated finding across comparable episodes. If evidence stays sparse, keep manual review and check again around 20 public long videos. The optional pre-outline automated director and its cached `production_plan.json` can follow once this gate passes. Keep the existing episode length profiles and editorial defaults available when analytics or a director response is missing.

**Done when** the editor can trace a manual rule to its evidence, M1 applies the approved rule, and reruns record each observation once. Any later automated promotion must pass the same evidence checks and keep an auditable record.

### P3 Category normalization and publishing cadence

- [ ] Map new queue suggestions and legacy aliases to the seven [BGM catalog categories](src/youtube_audio_library.json) for playlists, music preferences and comparable analytics. Preserve episode IDs and history references so old and new records can share the same grouping.
- [ ] Make the publish slot configurable. The day-of-month `*/2` triggers can bunch runs across a month boundary. Base the elapsed-time spacing on the last successfully scheduled long-video publish time. Keep M1 ahead of M2, and preserve the long-before-Short publish order and retry receipts. [GitHub Actions schedule syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule)

**Done when** equivalent categories share a playlist and analytics group and scheduled uploads keep the configured spacing across a month boundary.

## Implementation references

- Audio-first storyboards that use word timestamps. Review the beat and asset planning for automated SFX cues. [prajwal-y/video_explainer](https://github.com/prajwal-y/video_explainer)
- Low-resolution previews, narration cached per changed beat and scene-level rerenders. Use its storyboard and transition workflow as a reference for match cuts and continuity. [joaopauloschuler/schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator)
- Timestamped ElevenLabs narration, free local Piper alongside FolioCase's Edge path, ElevenLabs SFX and FFmpeg assembly and transitions. Apply the provider patterns with FolioCase's Hindi voices and Visual Bible. [sharmiladevi888/full-automation](https://github.com/sharmiladevi888/full-automation)
