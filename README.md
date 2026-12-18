# FolioCase

FolioCase produces Long videos and Shorts from books, final narration or a writing brief. The portal supports original stories, poetry, children’s stories, factual explainers and custom narration. See the [adaptive production guide and verification log](docs/ADAPTIVE_PROGRESS.md) for the current rollout.

In **Channel settings → Creative presets**, choose a base format, writing direction and review question. Use **Content queue** to select it for an episode. Choose **Keep my final narration** for exact text and optional sound direction. Choose **Write from a brief** for a generated outline and script. A private M1 Trial uses free providers. M2 Drive Preview uses the production render path and saves both cuts for review.

Use **Channel settings → Voice & art → Pronunciation dictionary** to set readings for future scripts. For a locked authored episode, **Buffer → Pronunciation** lets you correct one occurrence independently. Before rerunning M2, open **Episodes → In production → Preview → Keep this version before rerendering** to save a private comparison copy. This uses extra Drive storage. Approval always targets the current production preview.

## Current pipeline

| Stage | What it does today |
| --- | --- |
| [M0 · Setup](src/foliocase/pipeline/m0_init.py) | Creates missing Drive state files and preserves existing channel settings, queue progress, and publication history. |
| [M1 · Write and buffer](src/foliocase/pipeline/m1_write_buffer.py) | Ranks eligible books, plans the episode length, writes and reviews the script, and prepares the thumbnail and Short art. The [visual direction](src/foliocase/artwork/visual_direction.py) carries the book setting and cast into the episode. |
| [M2 · Render and upload](src/foliocase/pipeline/m2_render_upload.py) | Synthesizes or restores narration, plans and resolves long-video shots, mixes BGM and [scene effects](src/foliocase/audio/scene_sfx.py), and renders and schedules both videos. |
| [M3 · Learn and refill](src/foliocase/pipeline/m3_autonomous_loop.py) | Syncs stats and refills the queue. [Optional analytics](src/foliocase/publishing/youtube_analytics.py) records watch time, thumbnail reach and retention. M1 and M3 use comparable long-video watch data when enough exists. |

Run [M0 from Actions](.github/workflows/m0_init.yml) for first-time setup or to recreate missing files in `FolioCase/state/`. Each missing file starts with defaults. M0 uses the same concurrency group as M1, M2, and M3 so only one of these workflows runs at a time.

Use the [module guide](docs/MODULE_GUIDE.md) to find Python packages, local commands and regression tests. For the stage flow and Drive data handoffs, see the [architecture diagram](.github/modernize/assessment/engines/facts/architecture-diagram.md).

## Enhancement roadmap

The checklist records implementation and live verification separately. A checked local fixture or private audition covers the evidence named in that item. Use these phases to decide what to work on next.

| Phase | Work in order | Exit criteria |
| --- | --- | --- |
| **1 · Stabilize production** | [Caption permissions](docs/ENHANCEMENT_BACKLOG.md#p0-youtube-caption-permission) → [Drive and install fixes](docs/ENHANCEMENT_BACKLOG.md#p0-drive-query-escaping-and-dependency-split) → [Live Cloudflare samples](docs/ENHANCEMENT_BACKLOG.md#p0-cloudflare-access-and-image-quality) → [Production listening and opening transition](docs/ENHANCEMENT_BACKLOG.md#p0-live-production-preview-and-opening-transition) | Pass the five live stability checks below before starting new P3 feature work. |
| **2 · Prepare source-backed episodes and test packaging** | [M0.5 excerpt packs](docs/ENHANCEMENT_BACKLOG.md#m05-book-prep-and-source-excerpt-packs) → [Title and thumbnail review](docs/ENHANCEMENT_BACKLOG.md#p1-title-and-thumbnail-packaging) → [Shorts bridge](docs/ENHANCEMENT_BACKLOG.md#p1-shorts-to-long-video-bridge) → [Sequential public pilots](docs/ENHANCEMENT_BACKLOG.md#p3-compare-two-editorial-pilots) | Prepare the initial excerpt packs, review one release package and compare each pilot in its own seven-day public window. Use the [cost and runtime receipt](docs/ENHANCEMENT_BACKLOG.md#p2-per-episode-cost-and-runtime-receipt) to track what each run used. |
| **3 · Scale selectively** | [Freeze the minimal cast](docs/ENHANCEMENT_BACKLOG.md#voice-catalog) → [Normalize categories and cadence](docs/ENHANCEMENT_BACKLOG.md#p3-category-normalization-and-publishing-cadence) → [Review automation readiness](docs/ENHANCEMENT_BACKLOG.md#p3-director-and-editorial-feedback-loop) | Review scaling around 10-15 public long videos. Automated M3 → M1 promotion is eligible for review from 15 public long videos onward, subject to the analytics gates and recurring evidence below. |

Phase 1 verification is recorded alongside the Actions audit and local media checks.

| Check | Latest evidence |
| --- | --- |
| YouTube caption permissions | Local tests exercise attachment and recovery on the same video ID. M2 logs the confirmed attachment. Live Studio verification of the `Hinglish` track remains open. |
| Drive lookups and BGM | Local tests cover apostrophes, backslashes and retries. Three Actions renders selected library tracks by filename. A credentialed edge-case Drive fixture remains open. |
| Install separation | A live lightweight M1 job and local dependency and retry tests cover the split. A credentialed local Indic Parler synth is still needed for live acceptance. |
| Cloudflare | Inspected five live samples. The linked scenes preserve face, clothing and setting. A revised second prompt calls for a distinctly different pose and framing. The next credentialed sample verifies the action change. |
| Production playback | The local Long uses a continuous hook-to-bridge transition with a 0.9-second sting and corner branding. Encoded timing regression covers captions, picture continuity and chapter start. Private production playback and physical device listening remain open. |

The latest Actions evidence is recorded in [the live audit](latest-enhancement.md#actions-verification--16-december-2026).

Allow 3-4 working days for the initial stability pass and about a week for excerpt packs and packaging. Pilot comparisons follow their full public reporting windows, one at a time.

## Production defaults

- Keep one story spine per episode. Start with a concrete hook, use the context bridge to orient the listener, and answer the hook clearly at the end. Each scene should advance the same question.
- Use conversational Hindi in Devanagari with occasional English names and terms in Roman script. Apply the same policy to the script, TTS input, and captions.
- The current standard ElevenLabs route uses Raju and Viraj as narrator options, with book or category overrides. Keep each selected voice consistent across the long video, Short and outro. The cinematic presets are in the [voice catalog](docs/ENHANCEMENT_BACKLOG.md#voice-catalog).
- Keep the Visual Bible, saved character references, thumbnail text space, and vertical Shorts framing. The book supplies subjects, setting and action. Category styling controls camera, lighting and palette.
- Let narration lead the mix. Keep cues sparse and check timing and clarity on a rendered sample as the effects library grows.
- Reuse saved script passes, voices, and images where the input is unchanged. Add no required paid service. Keep analytics and optional sources useful when data is missing.

## Running the editorial review

[M1 editorial review](src/foliocase/editorial/editorial_review.py) runs after script and length checks and before image generation. Look for `editorial_review.json` beside `episode.json` in `FolioCase/buffer/<episode_id>/`. The report lists scene IDs, suggested fixes, evidence status and the final script fingerprint. Identical drafts reuse saved results. M1 uses the existing script credentials.

For the reported M1 script-generation failure on `ep_book_009_p1`, see the [incident notes](issue.readme.md).

The report's `claim_trace` section lists the reviewed scenes in order, including scenes with no material claims. For each material factual claim, it records the spoken sentence and exact words, its support or attribution status, and the supplied source reference, excerpt and any locator. It also records the spoken framing for original examples and links a continuing example to its introduction. The production preview carries the same report.

The normal review collects this ledger in its existing model call. If an editorial rewrite changes the narration, M1 checks the affected scenes again before keeping the rewrite. For a buffered draft with a ledger, M2 checks that the reviewed narration, release text and source snapshot still match before starting new voice or render work. If those inputs were edited, M1's `review_episode` rechecks the saved draft without rewriting it or refreshing its artwork.

The report's `chapter_transitions` section checks each chapter change as spoken audio. An unclear handoff names the outgoing and incoming scenes and suggests a short Hindi bridge. In `revise` mode the incoming scene can get that bridge within the same four-scene limit.

| M1 workflow input `editorial_review` | Behavior |
| --- | --- |
| `report` (default) | Saves the editor's findings. Serious unverified claims can trigger a targeted repair and a hold. |
| `revise` | Also attempts one patch covering up to four flagged scenes. Edits that require coordinated visual or audio changes are listed for review. |
| `enforce` | Runs the same patch step, then attempts one focused repair of up to four scenes with blockers and independently checks the revised draft before visuals. |

In every mode, M1 promotes major unverified evidence findings to blockers. This covers consequential allegations or attributed motives about real people and material claims about health, finance or real events. M1 attempts one repair of up to four affected scenes and independently checks whether the disputed claim was removed or corrected with a supplied excerpt. Episode-wide blockers can also trigger a metadata-only repair, such as removing an unsupported book attribution from the description, followed by an independent recheck. The report preserves the full finding and fix, and `blocker_repair` records scene and metadata changes with follow-up checks.

When a pre-visuals draft has a detailed-retelling rights blocker and retelling rights are not verified, M1 makes one automatic recovery attempt: it regenerates the episode as original, clearly labeled analysis and an original dramatic illustration, then reviews the replacement before creating visuals. It does not invent book events or rights clearance. If the replacement still has blockers, the episode remains held; the report records `automatic_reframe` and M1 will not repeat the rewrite on every run.

An unchanged editorial hold leaves the draft in Drive while M1 selects the next eligible book. The selection report records the deferral, and M3 counts eligible books when deciding whether to refill the queue. A script edit or newly supplied evidence makes the held draft eligible again. Temporary provider failures get one automatic retry after at least 24 hours, while other eligible drafts can proceed. To retry a specific held draft sooner, enter its ID in M1's `review_episode` field and choose `editorial_review: revise`. A successful recheck clears the hold; the next normal M1 run prepares its visuals. Exact-script approvals are available for other editorial holds.

For scheduled M1 runs, set the optional repository variable `FOLIOCASE_EDITORIAL_REVIEW` to one of those modes. For an approvable hold, record a decision with `editorial_decision.json` in the episode folder after checking the draft. Use the current `final_sha256` from the report as `script_sha256`.

```json
{"approved": true, "script_sha256": "<final_sha256 from editorial_review.json>"}
```

M1 uses the same source excerpts for the outline, both writing passes, and review. It matches [bundled sources](src/foliocase/editorial/editorial_sources.json) by title and author, and also accepts optional `editorial_sources` from the book's queue entry. Each source has an `id`, a `reference`, and an `excerpt`. Optional `locator` and `scope` fields can record the page, timestamp, or limits of the source. A book without excerpts starts from one idea or interpretation with a clearly labeled original example. An example does not need a named character, and new examples avoid names used in recent original examples. If one unsupported claim crosses multiple scenes, the reviewer can group those scenes for a single bounded repair.

For a new selected book without excerpts, M1 automatically checks Open Library for a title-and-author match. It caches the catalog context or an empty match in the existing queue entry. The synopsis helps orient the writer to the book's theme. Documented events and material factual claims still need evidence excerpts. If the lookup is unavailable or the match is ambiguous, the original-example approach can proceed. [Open Library Search API](https://openlibrary.org/dev/docs/api/search)

The bundled *Bad Blood* excerpts cover the device comparison, Walgreens timeline, commercial analyzers, thyroid retest, and voided Edison results. The bundle also contains source-backed narration and art direction edits for the supplied held draft. M1 matches those edits to the exact episode and script fingerprint, saves the revised script, and runs editorial review before generating its visuals. A held draft also becomes eligible for review when its applicable source excerpts change.

## M0.5 Book prep and source excerpt packs

M0.5 prepares sources before M1 selection. The queue entry can add `editorial_sources` with exact excerpts, locators and scope. The [bundled packs](src/foliocase/editorial/editorial_sources.json) cover the first five titles.

| Title | Proposed focus | Evidence |
| --- | --- | --- |
| *Bad Blood* | Follow the gap between the company’s pitch and results that warranted comparison. | Court records, SEC allegations and attributed reporting |
| *The Psychology of Money* | An original household example about having room for a setback. | The 2020 publisher description and Morgan Housel’s separately attributed essays |
| *Shoe Dog* | Trace the transition from distribution to a brand with its own identity. | NIKE archives and the company’s retrospective annual report |
| *The Count of Monte Cristo* | Analyze how captivity and help change Dantès’ choices. | Project Gutenberg’s identified English edition |
| *The Tell-Tale Heart* | Follow how the narrator’s certainty about a sound leads to the confession. | The Poe Museum’s transcription |

Each pack records an edition or reference basis, verified excerpts, a suggested angle and its limits. The existing rights gate controls detailed retellings. New M1 outlines save hook and scene evidence links with exact excerpts and an `evidence_gaps` array. The checkpoint fingerprint includes title, author, edition, excerpts and rights scope. Final narration, Shorts and release copy still go through claim trace.

## Choosing the next episode

[M1 selection](src/foliocase/channel/episode_selection.py) starts with the creative case for each book. The editor sees the title, author, category, and any notes or source references, without channel metrics. It proposes a concrete hook, one episode angle, a reason it fits the audience, and what still needs research. Add `editorial_notes` to a book's queue entry to bring your own angle. M1 caches profiles and uses neutral scores if no assessment is available.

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
2. **Measure before choosing the edit.** M2 uses timestamps from new ElevenLabs narration or measured silence for cached and other voices. Scenes with a visual pool can use as many anchored cuts as the 1.8-second minimum hold allows. Ordinary scenes keep their six-shot edit. When speech gives no good cut point, M2 holds the image with its scene motion.
3. **Share artwork across dialogue turns.** M1 prepares [scene visual pools](docs/multi-visual-scenes.md) with establishing views, close-ups and inserts. M2 reuses the picture when a speaker returns. **Channel settings → Long image budget** defaults to five times the episode scene count, shared across all scenes. For 12 scenes, the base is 60 images and optional 20% headroom allows up to 72. Only requested artwork uses slots. A missing image falls back to the speaker or scene artwork.
4. **Inspect the final timing.** `timed_storyboard.json` lists shot and scene IDs, assets, start and end times, aligned speech, chapter starts, brand clips, and music and SFX cues. Find it in the Drive episode folder, in the production review package, or in the selected trial render folder. The logged visual changes per story minute exclude brand clips. Captions, SFX and branding share the measured narration timeline. Saved drafts with a full-screen bumper also report the inserted time.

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

For a buffered episode awaiting upload, set `refresh_episode` and either `refresh_scene` or `refresh_asset`. The latter can select `thumbnail` or `short_1`-`short_3`. A single long-video scene refresh can read the saved preceding image when its continuity cues match. Leave the scene blank and choose `all` to replace the full visual set. M1 saves replacement files before switching the episode's image references.

## Narration, captions, and Short cuts

New scripts mark the opening sentences and carry the question or stake into a brief context bridge. M2 places a 0.9-second sting and a corner watermark at the measured boundary while the picture and narration continue. The storyboard records the timing or the reason the sting was skipped. Narration and captions use the same spoken Hindi wording. [Production playback check](docs/ENHANCEMENT_BACKLOG.md#p0-live-production-preview-and-opening-transition)

An invented example is identified before its first invented beat, but its opening wording should fit the scene rather than repeat a fixed phrase. Documented hooks do not use a fictional cue. M2 gives the opening narration a more energetic delivery and about a 4 dB voice lift in the Long and Short mixes, easing back to the normal level with peak limiting.

M2 splits long-video SRT into readable phrases and aligns nearby cue boundaries to measured narration pauses. It accounts for playback speed, the inserted intro and the spoken outro. M2 attempts to attach the SRT as a caption track when it uploads the long video. Moving shots use their full duration, and planned close-ups can hold still. An anchored detail can cut in at a matching phrase without adding artwork or changing the chapter fades.

For newly drafted episodes, M1 can pick three passages from the long script for a standalone Short with a hook, turn and payoff. M2 verifies those passages against the latest narration before voicing them with the episode's narrator. Older drafts, episodes with a required spoken disclaimer, and drafts whose selected passages changed use the existing opener. Shorts use Noto Sans Devanagari captions and cut or reframe at spoken beats, with a wider composition and detail crops from the existing artwork. The current spoken CTA sends viewers to the FolioCase channel. The [planned Shorts bridge](docs/ENHANCEMENT_BACKLOG.md#p1-shorts-to-long-video-bridge) gives viewers a specific question to follow into the full episode.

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

For a custom episode, add an MP3 under **Asset library → Background music** or upload it directly to `FolioCase/state/bgm_library/`. In **Workflow runner → M2 → Drive Preview**, select the episode and the track under **Background music**. For a manual GitHub Actions run, set `episode` and enter the exact MP3 filename in `background_music`. Use `horror_piano` for the built-in original score or `auto` to reset the episode to automatic selection. Leaving the field blank uses the saved episode choice. Production and Drive Preview save an explicit choice for future runs. Trial applies the choice to its private render.

Both cuts keep the selected track through cinematic mood changes and lower its volume under dialogue. Review both cuts before approving the saved media. When music is left on automatic, `<book_id>.mp3` in the library overrides the catalog for that book. If the library has no playable match, M2 tries `FolioCase/state/bgm.mp3` and then the FFmpeg ambient synth. Preview metadata and upload receipts record the soundtrack and actual music sections in `background_music_mix`.

## Narrative sound effects

M1 can mark an action, hook, reveal, moment of tension or chapter change with an optional `sfx` cue. Use the first 4-8 words of the target sentence as the anchor. M2 can infer a subtle accent from a marked reveal or high-tension line. Set `"sfx": false` on a scene to keep it quiet.

```json
{"sfx": {"kind": "boom_impact", "beat": "reveal", "anchor": "लेकिन आख़िरी रसीद पर किसी और"}}
```

M2 uses measured narration timing and leaves space for bumper and chapter audio. The scene-level `sfx` path uses up to four effects per Long, with at least 26 seconds between cues and one use per effect. Cinematic `beats[].sfx_triggers` have a separate Long cap that scales with the measured cut. An 8-minute Long can use up to 35 cues, a 12-minute Long up to 55, and cuts of 13 minutes or more up to 80. Cinematic Shorts have up to three cues. M2 uses eligible authored cues and ducks the effects under the narration. Check `sound_effects` in the corresponding timed storyboard for placements and skip reasons.

The **Horror piano** score uses an original dissonant piano motif and a low drone. It turns anchored cinematic impact cues into piano stings. For supernatural fiction, use `ghost_whisper` or `ghost_growl` at spoken anchors where the story calls for an audible presence. These are locally synthesized, nonverbal effects.

The cache in `FolioCase/state/sfx_library/` fills on demand. It holds the trimmed WAV and a JSON sidecar with the source, creator, license, credit and trim timing. Recorded ambience and local synthesis both use the same cue timing and mix. [Doorbell](https://commons.wikimedia.org/wiki/File:Sound_Effect_-_Door_Bell.ogg) · [Rain](https://commons.wikimedia.org/wiki/File:Rain_clip.theora.ogv) · [Wind](https://commons.wikimedia.org/wiki/File:Joseph_SARDIN_-_Vent.ogg) · [Steam whistle](https://commons.wikimedia.org/wiki/File:Parovoz_sound.ogg)

## Production review before scheduling

Under **GitHub → Settings → Secrets and variables → Actions → Variables**, set the repository variable `FOLIOCASE_REVIEW_REQUIRED`.

| Value | M1 and M2 behavior |
| --- | --- |
| `false` or unset | The scheduled M2 flow automatically renders and schedules as before. M1 uses its configured editorial review mode. |
| `true` | M1 enforces script review. M2 automatically renders the long video and Short to `FolioCase/buffer/<episode_id>/production_review/` and waits for approval. Scheduled runs reuse a current preview. |

Set `FOLIOCASE_REVIEW_ON_VOICE_FALLBACK=true` to require M2 approval only when the requested voice route falls back. It can also be used alongside production review. A switch to Indic Parler, Gemini, Edge or gTTS is recorded in preview metadata before scheduling.

1. In the portal, open **Workflow runner → M2 → Drive Preview** and choose the buffered episode. In GitHub Actions, set `mode=preview` and `episode` to the saved episode ID. Leave the episode blank for the next eligible draft. Open the linked Drive folder from the run summary. It contains the rendered videos, voice sample, storyboard, thumbnail, captions, script with production cues, metadata and any saved outline or editorial findings.
2. Check the videos and open the 160 px thumbnail linked in the summary. Compare the current title and any alternatives for legibility and fit with the image, opening and payoff. The summary also reports extended silence and black frames outside the intro and outro. To replace an image, run M1 with `refresh_episode` and the scene ID or `refresh_asset=thumbnail`, then run M2 with approval blank. To change narration, edit the episode draft. The new preview reuses unchanged audio tracks and images.
3. In the portal, use **Approve saved preview** and choose the episode and reviewed title. In GitHub Actions, use `mode=prod`, the same episode ID, and the chosen title's code in `approve_preview`. Each code binds one title to the reviewed videos and full-size thumbnail. Switching titles before approval reuses the same media. Changes to the source script or referenced media before release require a fresh preview. Once approved, M2 schedules the selected package using the regular publish offsets and saves each upload receipt before moving on.

### Episode length

New outlines save a story-based runtime estimate and its rationale in `script.episode_length`. The writer plans 2–24 scenes and can use a nearby chapter boundary to split the two writing passes. Compact, Standard and Deep Dive remain planning profiles. Existing saved drafts and writing checkpoints retain their original planning rules.

M2 measures speech, scene padding, voice and branding. New drafts play their opening sting under the continuous scene at the measured hook boundary. New drafts keep the speaker's natural tempo. Preview metadata flags a runtime outside the planning profile, and an encoded Long outside the 8–15 minute delivery window goes to `duration_review`. Trial mode can render the natural cut for private review. Scheduled production defers an unchanged hold and looks for the next eligible episode. Older adaptive drafts retain their bounded tempo adjustment.

### Story quality previews

New drafts use 15 hook approaches, five book bridges and seven closing invitations. Fiction disclosures appear on screen in Long and Short. The speaker transcript feeds both voice synthesis and captions. Timed storyboards report actual turns, voice and artwork fallbacks, and sound cues with their anchors and provenance. The private preview scorecard marks playback points for editorial listening and visual checks.

Render the local three-scene audition with `PYTHONPATH=src python -m foliocase.trials.cinematic_audition output/story-quality-preview --story`. It writes a Hindi script, outline, Long and Short renders, captions, measured audio, scorecard and three matched-level readings of the same passage. Use FFmpeg with libass and install a Devanagari font for the captions and disclosure card.

### Private trial runs

1. Run **M1** with `mode=trial`. Enter an existing `trial_episode` ID to copy its saved story from the buffer or archive. Leave the ID empty to prepare a pending book using the same outline, evidence and Hindi narration checks as production. Drafts and checkpoints go to `FolioCase/trials/<episode_id>`. The production queue and history are read only during a trial.
2. Run **M2** with `mode=trial`. Use the same ID or leave it empty for the latest prepared trial. Choose `trial_art=reuse` for saved art first, `klein`, `schnell` or `dev` to sample a specific NVIDIA model, or `cards` for local graphics. M2 can also copy a saved production episode directly when you supply its ID. Keep the approval, HF audio-only and caption-recovery fields empty.
3. Open the Drive link in the run summary. A full trial renders Long and Short with captions, BGM, sound effects, artwork provenance and a thumbnail. The portal also offers a single-scene sample. The preview reports measured runtime. Trial voice and image caches stay with the trial draft, and an unchanged run reuses its verified Drive files.

Put the NVIDIA Build trial token in the GitHub Actions secret `NVIDIA_API_KEY`. New trial scripts default to `nvidia/nemotron-3-ultra-550b-a55b`. Use `NVIDIA_TRIAL_TEXT_MODEL` to choose a different hosted model. An optional `GEMINI_TRIAL_API_KEY` should come from a Gemini Free Tier project. Trial renders attempt at most six new NVIDIA images per run, including the thumbnail. If art is missing or the service is unavailable, the preview can use saved art and local cards whose wording comes from the scene heading or a narration excerpt. Model availability and trial limits depend on your account. [NVIDIA text model](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) · [NVIDIA image API models](https://docs.api.nvidia.com/nim/reference/visual-models-apis)

The hosted NVIDIA trial and its outputs are for internal evaluation. A trial may reuse a saved production story. For publication, generate the story separately from your book brief and source excerpts with the production provider. [NVIDIA API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)

Production uses `gpt-6.2-sol` for the outline and `gpt-6.2-sol` for the narration passes through `OPENAI_API_KEY`. Gemini covers unfinished passes when OpenAI is unavailable. M1 reuses saved, valid passes on rerun.

### Optional second review and book ideation

For an additional production review, set the GitHub Actions secret `NVIDIA_REVIEW_API_KEY` and the repository variable `NVIDIA_REVIEW_ENDPOINT` to your production-authorized provider's HTTPS chat-completions endpoint. `NVIDIA_REVIEW_MODEL` defaults to `nvidia/nemotron-3-ultra-550b-a55b`. Use the model ID shown by your provider if it differs. The trial key `NVIDIA_API_KEY` belongs to the trial workflow. [NVIDIA model catalog](https://build.nvidia.com/nvidia/nemotron-3-ultra-550b-a55b) · [NVIDIA API terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf)

The initial NVIDIA advisory request has a 90-second timeout. If NVIDIA cannot complete the review, M1 tries structured Gemini using the existing Actions `GEMINI_API_KEY`, then OpenAI using `OPENAI_API_KEY` if Gemini fails or is not configured. These fallbacks use the same suggestion validator and do not change the primary review or editorial hold. The report shows the model that actually returned the suggestions. No NVIDIA-hosted fallback model or web key is required. A long display summary is shortened without discarding otherwise valid suggestions.

M1 runs this after a completed primary review that cleared the draft. It saves up to six suggestions in `editorial_suggestions.json` beside `episode.json`. The existing editor controls revisions and holds. The second review records the draft fingerprint and reuses results for identical input. A reviewed result with zero suggestions means the model found no additional edits. An unavailable result means the request did not complete; check the workflow's NVIDIA advisory warning for the HTTP status, missing final text, output limit, or validation error. Use **Buffer → Request second review** or the M1 `review_episode` field to retry a saved draft or archive episode.

For a book title or your own brief, use **Queue → New book → Generate episode ideas**. Set the server-side dashboard variable `GEMINI_IDEATION_API_KEY` to a Gemini Free Tier project key. Gemini 3.8 Flash proposes three hooks, story progressions and research questions. Gemini 3.5 Flash-Lite is the fallback. **Use in notes** copies one angle into the form. It enters `books.json` only when you save the book, and M1 reads those notes while planning. [Gemini API pricing and free tiers](https://aistudio.google.com/docs/pricing#gemini-3.8-flash)

## Open enhancement backlog

The enhancement checklist (P0–P3) now lives in [docs/ENHANCEMENT_BACKLOG.md](docs/ENHANCEMENT_BACKLOG.md). The [roadmap above](#enhancement-roadmap) still maps the phases to those sections.

The latest listening feedback and proposed quality direction are captured in [latest-enhancement.md](latest-enhancement.md). It records the implemented changes, test evidence and outstanding live acceptance.

Use the [module guide](docs/MODULE_GUIDE.md) to find the code and tests for each pipeline stage. The [channel workflow plan](docs/CHANNEL_WORKFLOW_PLAN.md) covers configurable formats, isolated state and the rollout sequence.

## Implementation references

- Audio-first storyboards that use word timestamps. Review the beat and asset planning for automated SFX cues. [prajwal-y/video_explainer](https://github.com/prajwal-y/video_explainer)
- Low-resolution previews, narration cached per changed beat and scene-level rerenders. Use its storyboard and transition workflow as a reference for match cuts and continuity. [joaopauloschuler/schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator)
- Timestamped ElevenLabs narration, free local Piper alongside FolioCase's Edge path, ElevenLabs SFX and FFmpeg assembly and transitions. Apply the provider patterns with FolioCase's Hindi voices and Visual Bible. [sharmiladevi888/full-automation](https://github.com/sharmiladevi888/full-automation)

### Channel portal

Open [the web setup guide](web/README.md) for channel settings, the episode library and Actions controls. The [portal roadmap](docs/CHANNEL_PORTAL_ROADMAP.md) records the implementation phases, Drive contracts and live rollout checks.
