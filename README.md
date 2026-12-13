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

Work through these priorities one task at a time. The checklist below records current behavior, symptoms from the supplied audit, and completion checks for each task.

| Priority | Work in order | Expected result |
| --- | --- | --- |
| **P0 · Production fixes** | [Music library](#p0-background-music-library) → [YouTube captions](#p0-youtube-caption-permission) → [Cloudflare artwork](#p0-cloudflare-access-and-image-quality) | Audible music with credits, a working Hindi caption track, and the intended image models and references. |
| **P1 · Story and sound** | [Hook and spoken Hindi](#p1-cold-open-and-spoken-hindi) → [Expressive narration](#p1-expressive-narration-and-final-mix) → [Timed effects](#p1-narrative-sound-effects) → [Evidence per scene](#p1-traceable-script-claims) | A clear opening, natural voice, well-timed effects and traceable claims. |
| **P2 · Rendering and reliability** | [Trial mode](#p2-trial-and-production-modes) → [Flexible length](#p2-flexible-episode-length) → [Audio-first shots](#p2-audio-first-visual-pacing) → [Hybrid artwork and cards](#p2-ai-art-and-documentary-cards) → [Provider reliability](#p2-dependencies-and-provider-reliability) | Low-cost previews, fewer long holds, readable facts on screen, and resumable jobs. |
| **P3 · Learning and publishing** | [Editorial pilots](#p3-compare-two-editorial-pilots) → [Director and feedback loop](#p3-director-and-editorial-feedback-loop) → [Categories and scheduling](#p3-category-normalization-and-publishing-cadence) | Editorial decisions informed by viewer data and predictable publishing. |

## Production defaults

- Keep one story spine per episode. Start with a concrete hook, use the short bumper and context bridge to orient the listener, and answer the hook clearly at the end. Each scene should advance the same question.
- Use conversational Hindi in Devanagari with occasional English names and terms in Roman script. Apply the same policy to the script, TTS input, and captions.
- Keep Raju and Viraj as the default ElevenLabs pair, with an explicit book or category override when needed. Use the same selected voice for the long video, Short, and outro. Use existing provider fallbacks when a voice is unavailable.
- Keep the Visual Bible, saved character references, thumbnail text space, and vertical Shorts framing. The book supplies subjects, setting and action. Category styling controls camera, lighting and palette.
- Let narration lead the mix. Keep cues sparse and check timing and clarity on a rendered sample as the effects library grows.
- Reuse saved script passes, voices, and images where the input is unchanged. Add no required paid service. Keep analytics and optional sources useful when data is missing.

## Running the editorial review

[M1 editorial review](src/editorial_review.py) runs after script and length checks and before image generation. Look for `editorial_review.json` beside `episode.json` in `FolioCase/buffer/<episode_id>/`. The report lists scene IDs, suggested fixes, evidence status and the final script fingerprint. Identical drafts reuse saved results. M1 uses the existing script credentials.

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

M1 uses the same source excerpts for the outline, both writing passes, and review. It matches [bundled sources](src/editorial_sources.json) by title and author, and also accepts optional `editorial_sources` from the book's queue entry. Each source has an `id`, a `reference` such as a page or URL, an `excerpt`, and an optional `scope` note. A book without excerpts starts from one idea or interpretation with a clearly labeled original example. If one unsupported claim crosses multiple scenes, the reviewer can group those scenes for a single bounded repair.

For a new selected book without excerpts, M1 automatically checks Open Library for a title-and-author match. It caches the catalog context or an empty match in the existing queue entry. The synopsis helps orient the writer to the book's theme. Documented events and material factual claims still need evidence excerpts. If the lookup is unavailable or the match is ambiguous, the original-example approach can proceed. [Open Library Search API](https://openlibrary.org/dev/docs/api/search)

The bundled *Bad Blood* excerpts cover the device comparison, Walgreens timeline, commercial analyzers, thyroid retest, and voided Edison results. The bundle also contains source-backed narration and art direction edits for the supplied held draft. M1 matches those edits to the exact episode and script fingerprint, saves the revised script, and runs editorial review before generating its visuals. A held draft also becomes eligible for review when its applicable source excerpts change.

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

New scripts use a short cold open before the FolioCase bumper. Scene 1 marks the opening sentences, which introduce a dilemma and a concrete stake and end with one question. A brief context bridge picks up the story after the bumper. M2 looks for a measured pause at the marked sentence boundary and logs the actual cut. Narration and captions use the same spoken Hindi wording.

M2 splits long-video SRT into readable phrases and aligns nearby cue boundaries to measured narration pauses. It accounts for playback speed, the inserted intro and the spoken outro. M2 attempts to attach the SRT as a caption track when it uploads the long video. Moving shots use their full duration, and planned close-ups can hold still. An anchored detail can cut in at a matching phrase without adding artwork or changing the chapter fades.

For newly drafted episodes, M1 can pick three passages from the long script for a standalone Short with a hook, turn and payoff. M2 verifies those passages against the latest narration before voicing them with the episode's narrator. Older drafts, episodes with a required spoken disclaimer, and drafts whose selected passages changed use the existing opener. Shorts use Noto Sans Devanagari captions and cut or reframe at spoken beats, with a wider composition and detail crops from the existing artwork. The spoken CTA sends viewers to the FolioCase channel.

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
2. Check the videos and title. The summary reports extended silence and black frames outside the intro and outro, with timestamps for inspection. To replace an image, run M1 with `refresh_episode` and the scene ID shown in the saved script, then run M2 with approval blank. To change narration, edit the episode draft. The new preview reuses unchanged audio tracks and images.
3. Copy the latest approval code from the M2 summary and dispatch M2 with it in `approve_preview`. The code covers the exact rendered package. Changes to the source script or referenced media before release require a new preview. Once approved, M2 schedules those files using the regular publish offsets and saves each upload receipt before moving on.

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
- [ ] Reproduce the reported `403 insufficientPermissions` from `captions().insert()`. M2 logs a warning and can finish scheduling. Reauthorize the channel and replace `GOOGLE_YT_REFRESH_TOKEN` with a refresh token granted `https://www.googleapis.com/auth/youtube.force-ssl`, retaining permissions used by the existing upload flow. A token granted only `youtube.upload` cannot insert captions. [YouTube Data API caption scopes](https://developers.google.com/youtube/data/reference/rest/v3/captions/insert)
- [ ] Verify the Hindi `Hinglish` SRT track on a controlled private or scheduled video and check the timing around the intro and chapter changes. Keep the SRT available on failure and retry against the same video ID.

**Done when** Studio shows the playable caption track and a retry can restore missing captions without creating a second video.

### P0 Serious evidence and real-person artwork

- [x] Promote serious unverified claims to blockers in every M1 mode. Try a bounded repair, recheck it with supplied excerpts, and hold unresolved drafts. Preserve complete issue and repair text.
- [x] Keep documentary artwork anonymous across scenes, Shorts and thumbnails, including refreshes of older buffered scripts. Use controlled artwork prompts and keep identifiable portraits available for fictional casts.
- [ ] Check a documented preview for a resolved unsupported claim, a source-backed claim that remains, and artwork that matches the spoken beats. Check that the next eligible draft proceeds when a claim stays held.

### P0 Cloudflare access and image quality

- [x] Separate subscription diagnostics from inference diagnostics. Keep the Workers Free gate, Klein 4B for scenes, Shorts and portraits, and Klein 9B for the thumbnail. Log the model and reference count for successful assets. Preserve the fallbacks to Klein 4B, Cloudflare Schnell and the Quest-only Pollinations route. [Klein 4B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/) · [Klein 9B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-9b/)
- [x] Direct image prompts toward blank unprinted props and simple hand framing. Keep the thumbnail's left headline area empty and tell Klein to preserve setting geometry from the previous frame while cleaning any visible lettering. Support separate refreshes for one scene, thumbnail or Short image.
- [ ] Complete the live `cloudflare_check=samples` run and inspect the downloaded images. If the affected episode is still buffered, refresh and review the relevant `scene_001.jpg`, `scene_002.jpg` and `short_003.jpg` replacements. Check actual output for the reported garbled text and distorted hands.

**Done when** a sampled scene pair and thumbnail use the expected routes, continuity is visible where requested, and sampled long and Short images have believable hands and clean surfaces.

### P1 Cold open and spoken Hindi

- [x] Use a crisis or choice, a concrete stake and one open question. Documented stories start from supplied evidence, idea-led episodes label the original example inside the hook, and fiction follows its approved story scope. M1 checks the marked sentences and can repair Scene 1 alone. The editorial review checks attribution, the context bridge and whether the ending answers the question.
- [x] Guide writing and editorial edits toward conversational Hindi in Devanagari, with familiar English terms such as “US financial regulator SEC”. Use the same wording for narration and captions. M2 targets the marked pause for the bumper and keeps the scene continuous if the pause is unclear.
- [ ] Listen to the first 30 seconds of one documented and one idea-led live preview. Check the actual hook duration, the context after the bumper, and whether the final scene answers the opening question. Verify and attribute any specific figures from the *Bad Blood* sample before using them.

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
- [ ] Once the [audio-first shot timeline](#p2-audio-first-visual-pacing) is available, use the same resolved beat times for effects, music changes and visual cuts. Time a reveal impact from the spoken reveal, and check it in the final mix alongside the [mood-based BGM](#p0-background-music-library).

**Done when** a documentary preview uses sparse, audible effects, including a correctly timed mid-scene reveal. Editing the narration realigns the cue or leaves a clear skip reason.

### P1 Traceable script claims

- [ ] Extend [editorial review](src/editorial_review.py) to save a source reference for each consequential scene claim about real people, events, health or finance. Include the page, timestamp or excerpt, and flag evidence gaps and attributed motives. Test a story-led outline and a concept-led outline.

**Done when** a reviewer can trace material claims in a real-case episode to supplied evidence, find unresolved claims by scene, and verify that original examples are labeled in the narration.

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

### P2 Dependencies and provider reliability

- [ ] Split shared Drive, image and API dependencies from the local Indic Parler stack. Install PyTorch and Parler in jobs that synthesize locally, pin the tested Parler revision, and verify both the HF and lightweight paths in CI.
- [ ] Keep M1's invalid-output retry and handle Gemini HTTP 429 in M1 and M3 with bounded retries that fit the quota and job deadline. In M3, send the Gemini key in the request header and keep the existing queue when replenishment fails. Check configured model availability before changing IDs.
- [ ] Escape apostrophes and backslashes in Drive query literals. Keep file-list pagination. Add bounded transient retries where safe and check whether a create landed before retrying it. [Drive query syntax](https://developers.google.com/workspace/drive/api/guides/search-files)

**Done when** non-TTS jobs install without the local model stack, saved passes resume, short throttles recover, and tests cover an apostrophe in a filename and a failed create followed by a retry.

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

The comparison uses the first seven complete Pacific-time calendar days after each video went public, with two extra processing days before reporting. It records retention around 5% of runtime, average percentage viewed, average view duration, total watch minutes, impressions and impression-weighted CTR. Watch deltas require 100 views on each video. CTR deltas require seven days of reach reports and 100 impressions with CTR on each video. Missing or small samples still support a human editorial observation. Two similarly aged videos can guide another experiment, while differences in the topic, thumbnail and audience can affect the result.

**Done when** both pilots have a short comparison report and a decision to repeat, revise, or retire the format. Keep folklore, “what if?” stories, documentaries and viewer-choice episodes deferred until these two pilots have results.

### P3 Director and editorial feedback loop

- [ ] Save observations from each `editorial_review.json` and subsequent M3 analytics under the episode ID in `FolioCase/state/editorial_lessons.json`. Promote recurring findings into a maximum of 10–15 active rules with evidence and supporting episode IDs. Examples include tightening thin chapters, avoiding bookish translations and aiming for a concrete hook under 15 seconds. Deduplicate observations across reruns and let M3 add analytics when they become available.
- [ ] Add a lightweight M1 director call before outlining. Read the selected book, editorial lessons and relevant past performance from `history.json`. Cache a validated episode-level `production_plan.json` with `target_minutes` (8–15), `chapter_count`, `shot_pacing_profile` (`fast_4_6s` or `steady_10_14s`), `bgm_mood_arc` per chapter and `sfx_budget`. Feed the plan into writing and rendering so the choices affect the final preview. Use editorial defaults when history or the director response is missing.
- [ ] Use [M3](src/m3_autonomous_loop.py) and [optional analytics](src/youtube_analytics.py) to revisit each upload after 7–14 days of public availability. Feed average view duration and early and chapter drop-offs into the lessons. Align retention with actual chapter and beat timestamps, use comparable long-video windows and the existing sample gates, and read CTR alongside impressions for title and thumbnail evaluation. Keep editorial findings useful when analytics are missing or late. [YouTube Analytics metrics](https://developers.google.com/youtube/analytics/metrics) · [YouTube Reporting metrics](https://developers.google.com/youtube/reporting/v1/reports/metrics)

**Done when** M3 records a qualifying observation once, the next M1 applies a supported lesson, the preview shows the planned pacing, music or sound cues, and an episode without analytics still gets a usable plan.

### P3 Category normalization and publishing cadence

- [ ] Map new queue suggestions and legacy category aliases to a small shared set for playlists, music preferences and analytics. Encourage variety across episodes and keep useful follow-ups eligible.
- [ ] Make the publish slot configurable. The current day-of-month `*/2` trigger can run on consecutive dates at month boundaries. Enforce the intended spacing using the last successful schedule. [GitHub Actions schedule syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule)

**Done when** equivalent categories share a playlist and analytics group and scheduled uploads keep the configured spacing across a month boundary.

## Implementation references

- Audio-first storyboards that use word timestamps. Review the beat and asset planning for automated SFX cues. [prajwal-y/video_explainer](https://github.com/prajwal-y/video_explainer)
- Low-resolution previews, narration cached per changed beat and scene-level rerenders. Use its storyboard and transition workflow as a reference for match cuts and continuity. [joaopauloschuler/schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator)
- Timestamped ElevenLabs narration, free local Piper alongside FolioCase's Edge path, ElevenLabs SFX and FFmpeg assembly and transitions. Apply the provider patterns with FolioCase's Hindi voices and Visual Bible. [sharmiladevi888/full-automation](https://github.com/sharmiladevi888/full-automation)
