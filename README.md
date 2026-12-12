# FolioCase

FolioCase makes Hindi and Hinglish videos about books. The next goal is to help someone who has never heard of the book understand the story, get the answer promised by the hook, and remember one useful takeaway.

## Current pipeline

| Stage | What it does today |
| --- | --- |
| [M0 · Setup](src/m0_init.py) | Creates missing Drive state files and preserves existing channel settings, queue progress, and publication history. |
| [M1 · Write and buffer](src/m1_write_buffer.py) | Ranks eligible books by episode potential, writes an outline and 24 scenes, runs an editorial review, and generates visuals. The [visual direction](src/visual_direction.py) keeps book settings and character descriptions separate from category lighting and framing. |
| [M2 · Render and upload](src/m2_render_upload.py) | Synthesizes narration, mixes BGM and [scene effects](src/scene_sfx.py), renders a long video and a Short, and schedules them on YouTube. |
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
| `report` (default) | Saves the editor's findings and continues with the draft. Start here to check the editor on real episodes. |
| `revise` | Also attempts one patch covering up to four flagged scenes. Edits that require coordinated visual or audio changes are listed for review. |
| `enforce` | Runs the same patch step, then attempts one focused repair of up to four scenes with blockers and independently checks the revised draft before visuals. |

On rerun, `enforce` can also try the repair on an existing draft with a saved review. It can remove unsupported details or correct a claim from supplied excerpts. It saves verified edits to `episode.json` and continues to visuals when all blockers clear. The `blocker_repair` section records the attempted scenes and follow-up checks.

An unchanged editorial hold leaves the draft in Drive while M1 selects the next eligible book. The selection report records the deferral, and M3 counts eligible books when deciding whether to refill the queue. A script edit, newly supplied evidence, or approval for the exact script makes the held draft eligible again. Temporary provider failures get one automatic retry after at least 24 hours, while other eligible drafts can proceed.

For scheduled M1 runs, set the optional repository variable `FOLIOCASE_EDITORIAL_REVIEW` to one of those modes. Already buffered episodes keep their existing script and assets. For an unresolved hold, update the affected draft or supply the missing evidence. A human can also record a decision with `editorial_decision.json` in the episode folder after checking the draft. Use the current `final_sha256` from the report as `script_sha256`.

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

1. **Write the spoken beat.** [M1](src/m1_write_buffer.py) adds `emotion`, `tension` (1–5), `visual_anchor`, `shot_type`, and optional `music_mood` in the existing script pass. The anchor is a unique phrase copied from the final narration. Language and length repairs preserve it where possible. Editorial revisions flag conflicting visual or music cues for review.
2. **Render the shot and performance.** [M2](src/m2_render_upload.py) uses a slow pan for wide shots, a small push for interactions, and a steady frame for close-ups. Up to four longer scenes can use a central detail crop. The crop requires an unambiguous narration anchor at the start of a sentence and a matching measured pause. Explicit delivery still leads the voice, and emotion fills in sparingly. The same shot presets can frame Short visuals.
3. **Mix around the story.** M2 ranks all 42 catalog tracks by chapter mood and intensity, with the book category breaking ties. Voice ducking, chapter crossfades, and the option to lower the music at a quiet beat or reveal stay active. SFX retain their existing cap and timing checks.
4. **Keep a safe fallback.** Missing or stale anchors leave the shot playable without a timed crop. Episodes without new cues use their previous behavior. Cloudflare Klein takes the saved portrait as an image reference when that character appears in a shot. Text descriptions carry through to the fallback models.

M1 prefers Cloudflare FLUX.2 Klein 4B for scenes, Shorts, and portraits, and Klein 9B for the thumbnail after the Workers Free plan check. A failed 9B thumbnail can use 4B, then Cloudflare Schnell. Pollinations Quest is the fallback when Cloudflare is unavailable. Saved images still get reused on retry.

When a long-video scene has `reuse_previous_frame: true` and continues the same named setting and chapter, Klein can also use the preceding shot as a layout reference. Character portraits control identity, and the current prompt controls the new action and framing. M1 sends at most three portraits and one resized preceding frame. It reads the images from Drive without creating public links.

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

## Production review before scheduling

Under **GitHub → Settings → Secrets and variables → Actions → Variables**, set the repository variable `FOLIOCASE_REVIEW_REQUIRED`.

| Value | M1 and M2 behavior |
| --- | --- |
| `false` or unset | The scheduled M2 flow automatically renders and schedules as before. M1 uses its configured editorial review mode. |
| `true` | M1 enforces script review. M2 automatically renders the long video and Short to `FolioCase/buffer/<episode_id>/production_review/` and waits for approval. Scheduled runs reuse a current preview. |

Set `FOLIOCASE_REVIEW_ON_VOICE_FALLBACK=true` to require M2 approval only when the requested voice route falls back. It can also be used alongside production review. A switch to Indic Parler, Gemini, Edge or gTTS is recorded in preview metadata before scheduling.

1. Run M2 with `approve_preview` blank, or let its schedule build the preview. Open the linked Drive folder from the run summary. It contains the rendered videos, voice sample, storyboard, thumbnail, captions, script with production cues, metadata and any saved outline or editorial findings.
2. Check the videos and title. The summary reports extended silence and black frames outside the intro and outro, with timestamps for inspection. If you want a different image, run M1 with `refresh_episode` and `refresh_scene` (1–24), then run M2 again with the approval field blank. To edit narration, update the scene in the episode's `episode.json`; the new preview uses the edited script. Unchanged cached tracks and untouched images can be reused.
3. Copy the latest approval code from the M2 summary and dispatch M2 with it in `approve_preview`. The code covers the exact rendered package. Changes to the source script or referenced media before release require a new preview. Once approved, M2 schedules those files using the regular publish offsets and saves each upload receipt before moving on.

## Open enhancement backlog

Remove a task when its completion checks pass. Move durable settings and operating instructions into the relevant section above. The audit refers to a supplied *Bad Blood* draft, editorial report, logs, images and FLAC audio. Reproduce the reported media symptoms on a representative render as each task is implemented.

### P0 Background music library

- [x] Inventory Drive filenames against the [42-track catalog](src/youtube_audio_library.json) during M2. Log missing folders, ambiguous or missing matches, unusable audio and missing credits. Resolve normalized artist-first and uniquely matching title-only names.
- [x] Rank by `tension`, `investigative`, `momentum`, `reflective` and `triumph` across categories. A local FFmpeg preview verified three cross-category chapter cues, their credits and the existing crossfades.
- [x] Record actual sources in preview and receipt metadata. An unpublished draft with a saved null can look up music again. An uploaded long video keeps its saved music receipt when the Short resumes.
- [ ] Verify the live Drive inventory and listen to one M2 production preview. Check that the logged files and sources agree with what plays, including the music credit in the preview metadata.

**Done when** a preview with playable music outside its category uses and credits the selected tracks, and the global MP3 and synth fallbacks are distinguishable in logs and metadata.

### P0 YouTube caption permission

- [ ] Reproduce the reported `403 insufficientPermissions` from `captions().insert()`. M2 logs a warning and can finish scheduling. Reauthorize the channel and replace `GOOGLE_YT_REFRESH_TOKEN` with a refresh token granted `https://www.googleapis.com/auth/youtube.force-ssl`, retaining permissions used by the existing upload flow. A token granted only `youtube.upload` cannot insert captions. [YouTube Data API caption scopes](https://developers.google.com/youtube/data/reference/rest/v3/captions/insert)
- [ ] Verify the Hindi `Hinglish` SRT track on a controlled private or scheduled video and check the timing around the intro and chapter changes. Keep the SRT available on failure and retry against the same video ID.

**Done when** Studio shows the playable caption track and a retry can restore missing captions without creating a second video.

### P0 Cloudflare access and image quality

- [ ] Reproduce the reported HTTP 403 on the account subscription check. Confirm `CLOUDFLARE_ACCOUNT_ID` and add account-scoped **Billing Read** to a `CLOUDFLARE_API_TOKEN` that can run Workers AI. Replace the Actions secret and verify the subscription check and image request separately. A failed preflight currently skips Cloudflare and tries Pollinations Quest with `flux.1-schnell`. Keep the Workers Free check and log the route and fallback reason. [Cloudflare subscription permissions](https://developers.cloudflare.com/api/resources/accounts/subresources/subscriptions/methods/get/)
- [ ] Verify Klein 4B for scenes, Shorts and portraits, and Klein 9B for thumbnails, with Klein 4B and then Cloudflare Schnell as thumbnail fallbacks. Test saved character portraits and a same-setting `previous_frame` through `reuse_previous_frame`. Keep references private and retain the Quest-credit fallback. [Klein 4B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/) · [Klein 9B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-9b/)
- [ ] Review the garbled lettering in `scene_001.jpg` (`Fust! NO`, `Preseriation`) and `scene_002.jpg` (`RAPORT`), and the distorted hand in `short_003.jpg`. Prompt for concrete surfaces such as “blank unprinted paper, no text or letters” and simplify hand framing. Review generated art independently of the model change and use the existing refresh flow for affected scenes.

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

- [ ] Grow `FolioCase/state/sfx_library/` from the four starter cues (`doorbell`, `rain`, `wind`, `steam_whistle`) to 15–20 documentary effects. Include `whoosh_transition`, `riser_tension`, `boom_impact`, `paper_flip`, `keyboard_typing`, `clock_tick`, `heartbeat_low`, `camera_shutter`, `phone_vibrate` and `door_close`. Prefer verified CC0 or public-domain sources. Evaluate Pixabay recordings under their applicable terms or optionally cache ElevenLabs Sound Effects once with an approved budget. Record source, license, credit, trim and duration in the cache.
- [ ] Place effects on hook hits, chapter transitions, reveal lines or tension shifts via final sentence or beat timestamps. Keep literal ambience scene-specific and avoid doubling the existing page turn. Today the cue must describe the opening sentence and match its exact first 4–8 words. An editorial rewrite can silently drop it. The renderer's cap is four effects per long video, and the audit found zero in the lab and pharmacy scenes of *Bad Blood*. Use a small episode budget and keep effects sparse.
- [ ] Log each use or skip, including timing, a stale anchor or a missing asset. Verify anchors after edits and listen after playback speed changes, the bumper and chapter transitions. Keep effects short and the narrator clearly above them.
- [ ] Once the [audio-first shot timeline](#p2-audio-first-visual-pacing) is available, use the same resolved beat times for effects, music changes and visual cuts. Time a reveal impact from the spoken reveal, and check it in the final mix alongside the [mood-based BGM](#p0-background-music-library).

**Done when** a documentary preview uses sparse, audible effects, including a correctly timed mid-scene reveal. Editing the narration realigns the cue or leaves a clear skip reason.

### P1 Traceable script claims

- [ ] Extend [editorial review](src/editorial_review.py) to save a source reference for each consequential scene claim about real people, events, health or finance. Include the page, timestamp or excerpt, and flag evidence gaps and attributed motives. Test a story-led outline and a concept-led outline.

**Done when** a reviewer can trace material claims in a real-case episode to supplied evidence, find unresolved claims by scene, and verify that original examples are labeled in the narration.

### P2 Trial and production modes

- [ ] Expose an M2 `--mode trial|prod` switch in the workflow. Trial uses free Edge TTS, one low-resolution artwork base per scene from saved art or the configured free or Quest-credit route, and an `ultrafast` 720p encode. Include local documentary cards so the preview can check the hook, visual flow, BGM and SFX. Target about two minutes for a cached trial on Actions. Trial skips paid synthesis, YouTube uploads and production receipt changes.
- [ ] Production uses the approved script, expressive narration and the full shot plan, with paid narration only when configured. Hash per-beat audio, artwork and generated cards. Keep successful assets across retries and regenerate only affected assets when a beat changes, including explicit continuity dependencies. Keep trial cache entries distinct and resolve timing from the selected audio when producing the final cut. Preserve the configured scheduling and approval path.

**Done when** a trial runs without paid calls or a YouTube upload, and a production edit reuses unrelated assets with logs that identify cache hits and regenerations.

### P2 Flexible episode length

- [ ] Replace the fixed 24 scenes and 1,800–2,200 words across outlines, passes, validators and `fit_episode_word_count()`. Let the outline choose `target_minutes` from story density. Plan within 8–15 minutes and roughly 1,200–2,250 words, then measure rendered runtime. Test refresh selectors, asset numbering, Short sourcing and M2 across variable counts and existing 24-scene drafts.
- [ ] Use **Compact** (8–10 min), **Standard** (10–13 min), and **Deep Dive** (13–15 min) as editorial choices. Add material where it advances a decision, consequence or explanation. Use the reported repetition in *Bad Blood* scenes 4, 11, 16 and 19 as review cases.

**Done when** compact and deep-dive drafts pass a full render, old drafts resume, and length repair adds no repeated explanation to reach a word count.

### P2 Audio-first visual pacing

- [ ] Make the audio-first handoff explicit. M1 saves the reviewed script, scene intent, Visual Bible, references and evidence links. M2 synthesizes narration, resolves a shot timeline, and then loads or generates the visuals for that timeline. Roll this out alongside [variable scene counts](#p2-flexible-episode-length). Each scene remains a narration unit with a stable ID and can contain multiple visual shots. Existing buffered episodes can start with their saved assets.
- [ ] Use ElevenLabs `/with-timestamps` when available, or measured pauses or Whisper alignment. Map the resulting word and sentence boundaries through tempo, intro, chapter and outro offsets. Reuse existing narration anchors and caption timing where reliable. Save the timed storyboard with scene ID, shot ID, start and end times, and the visual asset so cuts, captions and effects can be checked against the same speech. Keep a scene-level hold where alignment is ambiguous. [ElevenLabs speech timing](https://elevenlabs.io/docs/api-reference/text-to-speech/convert-with-timestamps)
- [ ] Replace long single-image holds, about 32.7 seconds per image in the audit's 13.1-minute sample, with an initial 2–4 shots per scene. Aim for 4–6-second cuts on hooks and high tension, and 10–14 seconds in steady explanations, within a flexible 4–15-second range. Test roughly 5–8 visual changes per minute where the story supports that cadence. Use new artwork, pans, reframing and detail crops as appropriate, within the existing art quota and runner budget. Preserve the Visual Bible, character continuity and chapter transitions.

**Done when** a sampled episode with a variable scene count renders from the M1 script and M2 audio-derived shot plan. The cuts follow speech, the opening moves faster than the explanation, and the render stays within its duration, artwork quota and runner budget. A buffered episode with saved art still resumes.

### P2 AI art and documentary cards

- [ ] Give each planned visual shot an artwork or card type. Use AI art for people, places and actions. For a supported number, quote, date or contradiction, render a dark editorial card locally with Pillow or HTML-to-PNG. Support **stat** cards with units and qualifiers, **quote** cards with approved wording and attribution, **timeline** cards with dated events, and two-column comparisons with each claim labeled.
- [ ] Bind a card to the exact narration beat and evidence reference. In a *Bad Blood* sample, use a valuation card only after verifying the figure and context. For a “tests claimed vs. independently verified” comparison, verify both counts and define what each measures. When evidence is insufficient, show a supported visual beat. Keep card typography in the local renderer to prevent artifacts like `RAPORT` and `Fust! NO`.
- [ ] Reuse FolioCase's charcoal, cream and crimson palette. Test legibility in 16:9 and 9:16 with Hindi or English labels as appropriate, keeping text clear of captions and the narrator overlay. Hold cards long enough to read. Use the same templates in trial and production and cache the PNG by its content, template and frame format.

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
