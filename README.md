# FolioCase

FolioCase makes Hindi and Hinglish videos about books. The next goal is to help someone who has never heard of the book understand the story, get the answer promised by the hook, and remember one useful takeaway.

## Current pipeline

| Stage | What it does today |
| --- | --- |
| [M0 · Setup](src/m0_init.py) | Initializes channel settings, the book queue, and publication history in Drive. |
| [M1 · Write and buffer](src/m1_write_buffer.py) | Ranks eligible books by episode potential, writes an outline and 24 scenes, runs an editorial review, and generates visuals. The [visual direction](src/visual_direction.py) keeps book settings and character descriptions separate from category lighting and framing. |
| [M2 · Render and upload](src/m2_render_upload.py) | Synthesizes narration, mixes BGM and [scene effects](src/scene_sfx.py), renders a long video and a Short, and schedules them on YouTube. |
| [M3 · Learn and refill](src/m3_autonomous_loop.py) | Syncs stats and refills the queue. [Optional analytics](src/youtube_analytics.py) records watch time, thumbnail reach and retention. M1 and M3 use comparable long-video watch data when enough exists. |

## Decisions for the next iteration

- Keep one story spine per episode. Start with a concrete hook, use the short bumper and context bridge to orient the listener, and answer the hook clearly at the end. Each scene should advance the same question.
- Use conversational Hindi in Devanagari with occasional English names and terms in Roman script. Apply the same policy to the script, TTS input, and captions.
- Keep Raju and Viraj as the default ElevenLabs pair, with an explicit book or category override when needed. Use the same selected voice for the long video, Short, and outro. Use existing provider fallbacks when a voice is unavailable.
- Keep the Visual Bible, saved character references, thumbnail text space, and vertical Shorts framing. The book supplies subjects, setting and action. Category styling controls camera, lighting and palette.
- Keep the current SFX limits and let narration lead the mix. Check actual timing and clarity before expanding the effects library.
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
3. **Mix around the story.** When matching BGM is available, chapter opening cues can select a track from the requested mood group. The existing crossfade works at chapter boundaries. At a quiet beat or an earned reveal, M2 can briefly lower the bed under the narration. Voice ducking stays active, and SFX retain their existing cap and timing checks.
4. **Keep a safe fallback.** Missing or stale anchors leave the shot playable without a timed crop. Episodes without new cues use their previous behavior. Cloudflare Klein takes the saved portrait as an image reference when that character appears in a shot. Text descriptions carry through to the fallback models.

M1 uses Cloudflare FLUX.2 Klein 4B for scenes, Shorts, and portraits, and Klein 9B for the thumbnail. It checks the Workers Free plan as before. A failed 9B thumbnail can use 4B, then Cloudflare Schnell. The existing Pollinations Quest-only fallback is available when Cloudflare fails. Saved images still get reused on retry.

When a long-video scene has `reuse_previous_frame: true` and continues the same named setting and chapter, Klein can also use the preceding shot as a layout reference. Character portraits control identity, and the current prompt controls the new action and framing. M1 sends at most three portraits and one resized preceding frame. It reads the images from Drive without creating public links.

## Production review before scheduling

Under **GitHub → Settings → Secrets and variables → Actions → Variables**, set the repository variable `FOLIOCASE_REVIEW_REQUIRED`.

| Value | M1 and M2 behavior |
| --- | --- |
| `false` or unset | The scheduled M2 flow automatically renders and schedules as before. M1 uses its configured editorial review mode. |
| `true` | M1 enforces script review. M2 automatically renders the long video and Short to `FolioCase/buffer/<episode_id>/production_review/` and waits for approval. Scheduled runs reuse a current preview. |

1. Run M2 with `approve_preview` blank, or let its schedule build the preview. Open the linked Drive folder from the run summary. It contains the rendered videos, voice sample, storyboard, thumbnail, captions, script with production cues, metadata and any saved outline or editorial findings.
2. Check the videos and title. The summary reports extended silence and black frames outside the intro and outro, with timestamps for inspection. If you want a different image, run M1 with `refresh_episode` and `refresh_scene` (1–24), then run M2 again with the approval field blank. To edit narration, update the scene in the episode's `episode.json`; the new preview uses the edited script. Unchanged cached tracks and untouched images can be reused.
3. Copy the latest approval code from the M2 summary and dispatch M2 with it in `approve_preview`. The code covers the exact rendered package. Changes to the source script or referenced media before release require a new preview. Once approved, M2 schedules those files using the regular publish offsets and saves each upload receipt before moving on.

## Open enhancement backlog

Remove an entry after its acceptance criteria are met. Keep the pipeline summary and durable decisions up to date.

### 5. Compare two editorial pilots with existing book episodes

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

**Done when:** Both pilots have a short comparison report and a decision to repeat, revise, or retire the format. Keep folklore, “what if?” stories, documentaries, and viewer-choice episodes deferred until these two pilots teach us something useful.

### 6. Preserve Drive state when M0 is rerun

**Priority: highest.** [M0](src/m0_init.py) currently writes the default `brand.json`, `books.json`, and `history.json` on every run. Initialize each missing file independently and keep existing brand settings, queue progress, and upload receipts. Put M0 in the same workflow concurrency group as M1, M2, and M3.

**Done when:** A second setup run leaves all three existing files unchanged, and a partial setup creates only the missing files.

### 7. Tie captions and shot changes to narration

- **Captions.** The long video usually emits one SRT cue per scene. Use short spoken phrases with measured pauses where available, accounting for pace changes, the intro cut, and the outro. Use an explicit Devanagari-capable font for the burned-in Short captions.
- **Motion.** The fixed-step zoom can reach its cap early on long shots that lack framing cues. Scale moving shots to their actual duration, preserve intentional still shots and chapter fades, and test a cut-in when the narration reaches a new visual detail.
- **Shorts.** Test a dedicated miniature story with its own hook and payoff. Cut on meaningful beats and reuse existing vertical artwork, crops, and details before generating extra images. Keep the spoken CTA pointing to the channel so it works for automatic uploads. [YouTube's Studio instructions for adding a related video](https://support.google.com/youtube/answer/14075157)

**Done when:** A long preview has readable, synchronized captions and intended motion through an extended shot. A Short preview has clear Hindi captions, and its cuts and CTA make sense when watched on a phone.

### 8. Record the actual narrator and measure the final mix

[M2](src/m2_render_upload.py) prints the chosen voice provider. The automatic upload receipt currently persists it for ElevenLabs, while the production-review path records all providers. Record the actual provider and whether it was a fallback in both paths, including in archive history. Make fallback review optional so an episode can wait for approval after switching to gTTS when the channel wants that control.

Measure integrated loudness and true peak on the final long and Short mixes before choosing a normalization target. Compare the natural pauses and pace on a real Hindi sample from the chosen narrator, and keep the existing ducking and final limiter in the comparison.

**Done when:** A simulated provider failure records the fallback in the receipt and follows the chosen review setting. A rendered sample has a measured final loudness and true peak, with narration clearly audible over BGM and effects.

### 9. Make consequential script claims traceable

Extend the [existing editorial review](src/editorial_review.py) by saving a source reference against the scenes that make consequential claims about real people, events, health, or finance. Include the page, timestamp, or excerpt that supports the claim, and flag gaps or attributed motives for review. Test a story-led outline and a concept-led outline separately so a practical explanation can use a concrete example and payoff suited to the book.

**Done when:** A reviewer can trace the material claims in one real-case episode to supplied evidence, locate any unresolved claims by scene, and check that invented examples are labeled in the narration.

### 10. Reduce repeat dependency installs and harden provider calls

- **Dependencies.** Split shared Drive, image, and API dependencies from the local Indic Parler stack. Install PyTorch and Parler in jobs that can synthesize locally, and pin the tested Parler revision. Verify the HF path and the lightweight path in CI.
- **Gemini.** Keep M1's existing invalid-output retry and add bounded handling for HTTP 429 when a retry fits the quota window and job deadline. In M3, send the key in the request header, apply the same retry policy, and keep the existing queue if replenishment fails. Check configured model availability when changing model IDs.
- **Drive.** Escape apostrophes and backslashes in file and folder query literals. Extend bounded transient retries where safe, checking whether a write landed before retrying a create. Keep the existing file-list pagination. [Drive query syntax](https://developers.google.com/workspace/drive/api/guides/search-files)

**Done when:** Non-TTS jobs install without the local model stack, existing saved passes still resume, short provider throttles can recover, and tests cover an apostrophe in a Drive filename and a failed create followed by a retry.

### 11. Normalize categories and make publishing cadence explicit

Map new queue suggestions and legacy category aliases to a small shared set for playlist names, music routing, and analytics. Encourage variety across consecutive episodes while allowing useful follow-ups in the same category. Make the publish slot configurable. The current day-of-month `*/2` trigger can run on consecutive dates at month boundaries, so enforce the intended spacing using the last successful schedule before adding a new one. [GitHub Actions schedule syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule)

**Done when:** Equivalent category names use one playlist and analytics group, and scheduled uploads keep the configured spacing across a month boundary.
