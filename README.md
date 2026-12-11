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
| `enforce` | Runs the same patch step and holds the draft before visuals if there is a blocker or the editor is unavailable. |

For scheduled M1 runs, set the optional repository variable `FOLIOCASE_EDITORIAL_REVIEW` to one of those modes. Already buffered episodes keep their existing script and assets. To release a held draft, edit the underlying issue and rerun M1, or add `editorial_decision.json` in the episode folder after a human checks it. Use the current `final_sha256` from the report as `script_sha256`.

```json
{"approved": true, "script_sha256": "<final_sha256 from editorial_review.json>"}
```

To give the editor evidence, add optional `editorial_sources` to the book's queue entry. Each item can provide an `id`, a useful `reference` such as an edition and page number, and the relevant `excerpt`. The reviewer checks claims against those excerpts. Even an excerpt that matches still needs human judgment where the claim is consequential.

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
