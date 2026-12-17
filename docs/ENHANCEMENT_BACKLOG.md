# Enhancement backlog

This file holds the open and completed enhancement checklist split out of the top-level [README](../README.md). The [Current pipeline](../README.md#current-pipeline), [Enhancement roadmap](../README.md#enhancement-roadmap), and operating sections stay in the README. Links like `#p0-...` below resolve within this file.

---

## Open enhancement backlog

Remove a task when its completion checks pass. Move durable settings and operating instructions into the relevant section above. The audit refers to a supplied *Bad Blood* draft, editorial report, logs, images and FLAC audio. Reproduce the reported media symptoms on a representative render as each task is implemented.

### P0 Background music library

- [x] Inventory Drive filenames against the [42-track catalog](../src/foliocase/audio/youtube_audio_library.json) during M2. Log missing folders, ambiguous or missing matches, unusable audio and missing credits. Resolve normalized artist-first and uniquely matching title-only names.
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

- [x] Escape apostrophes and backslashes in shared Drive file and folder query literals before interpolation. Preserve pagination and exact filename matching. Cover `The Emperor's Army`, `In The Bushes Creepin'` and a backslash in regression cases. Verify the actual BGM lookup still finds and credits the existing files through normalized matching. [Drive query syntax](https://developers.google.com/workspace/drive/api/guides/search-files)
- [x] Split lightweight Drive, image and API dependencies from the local Indic Parler stack. Install PyTorch, Parler and their runtime dependencies only in jobs that synthesize locally. Pin the tested Parler revision and verify the lightweight and HF paths in Actions.

**Done when** file and folder lookups work with the original names, lightweight jobs install without Torch or Parler, and the configured local voice fallback still synthesizes Hindi.

### P0 Serious evidence and real-person artwork

- [x] Promote serious unverified claims to blockers in every M1 mode. Try a bounded repair, recheck it with supplied excerpts, and hold unresolved drafts. Preserve complete issue and repair text.
- [x] Keep documentary artwork anonymous across scenes, Shorts and thumbnails, including refreshes of older buffered scripts. Use controlled artwork prompts and keep identifiable portraits available for fictional casts.
- [ ] Check a documented preview for a resolved unsupported claim, a source-backed claim that remains, and artwork that matches the spoken beats. Check that the next eligible draft proceeds when a claim stays held.

**Done when** a held draft removes or corrects an unsupported claim, keeps supported claims, uses artwork that matches the spoken beats, and the next eligible draft proceeds when a claim stays held.

### P0 Cloudflare access and image quality

- [x] Separate subscription diagnostics from inference diagnostics. Keep the Workers Free gate, Klein 4B for scenes, Shorts and portraits, and Klein 9B for the thumbnail. Log the model and reference count for successful assets. Preserve the fallbacks to Klein 4B, Cloudflare Schnell and the Quest-only Pollinations route. [Klein 4B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/) · [Klein 9B](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-9b/)
- [x] Direct image prompts toward blank unprinted props and simple hand framing. Keep the thumbnail's left headline area empty and tell Klein to preserve setting geometry from the previous frame while cleaning any visible lettering. Support separate refreshes for one scene, thumbnail or Short image.
- [x] Complete the live `cloudflare_check=samples` run. The 2026-12-14 run ([49363612416](https://github.com/krazy527/FolioCase-uploader/actions/runs/49363612416)) cleared the Workers Free gate in about a second and finished the five samples inside the 10-minute job budget. It saved `portrait.jpg`, `scene_01.jpg`, `scene_02.jpg` and `short.jpg` on Klein 4B and `thumbnail.jpg` on Klein 9B, each on the first attempt. The logged reference counts were 0 for the portrait, 1 for both scenes and the Short image, and 1 for the thumbnail. All five images are attached to the artifact.
- [x] Open and inspect the five sample files. The linked scenes preserve the face, coat and archive layout. The visible pages and folder surfaces remain blank. The portrait, vertical crop and left-side thumbnail space are usable. [Reviewed artifact](https://github.com/krazy527/FolioCase-uploader/actions/runs/49363612416/artifacts/16793884390)
- [ ] Confirm the action changes across the linked scenes. The second sample preserves the desk but does not clearly show the requested folder slide. Review replacement art on the next buffered episode. The affected production episode `ep_book_006_p1` has already reached the archive. [Production run](https://github.com/krazy527/FolioCase-uploader/actions/runs/49491419394)

**Done when** a sampled scene pair and thumbnail use the expected routes, continuity is visible where requested, and sampled long and Short images have believable hands and clean surfaces.

### P0 Live production preview and opening transition

- [ ] Render one private M2 production review preview using the configured production voice and final mix. On a phone speaker, check voice joins, BGM balance and attribution, SFX timing, and Hindi caption sync at the opening and first chapter change. Check artwork and the measured cut points against `timed_storyboard.json`. The free Meera audition remains a quick private regression sample.
- [x] Replace the full-screen intro for new drafts with a 0.9-second sting and a corner watermark on a measured hook-to-bridge transition. Preserve the narration timeline, caption and effect timings, and chapter start. Existing saved drafts use their established opening behavior.
- [ ] Verify the new transition in a credentialed production preview, then use the [public pilot comparison](#p3-compare-two-editorial-pilots) to assess early retention.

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
- [x] M2 includes the available alternatives and `thumbnail_160px.jpg` in the existing production review flow. The regular `thumbnail.jpg` is the upload asset. The [review steps](../README.md#production-review-before-scheduling) cover choosing an approval code.
- [x] M2 records the selected title and full-size thumbnail checksum in `approved_preview.json` and the upload receipt. M3 uses the existing reach reports to save impressions, impression-weighted CTR and report coverage for the first seven complete public days. Compare equally aged windows with sufficient impressions, and record the date of any title or thumbnail change made in Studio.
- [ ] Review the three alternatives and the 160 px thumbnail on a phone for one live production preview. Check Devanagari readability and whether the title and thumbnail tell the same story. Verify that the selected pair reaches the scheduled upload.

**Done when** one production preview presents three usable titles and a legible mobile-size thumbnail, and the chosen pair matches the scheduled upload.

### P1 Shorts-to-long video bridge

- [x] Keep the Short’s hook, turn and payoff. M1 can add one Hindi follow-up question with an exact answer sentence from the full episode, outside the Short’s excerpts. M2 uses that question in the spoken CTA, timed captions and upload description when the bridge still matches the final script. The existing channel CTA covers older drafts, non-standalone cuts and unavailable or stale bridges.
- [x] Keep the long-first schedule and record both video IDs in the upload receipt. M2’s **Shorts Related Video** summary links to the exact long target and the Short’s Studio editor, with both scheduled times.
- [ ] For a live release, select the long target as the Short’s **Related Video** in Studio after the target is public or unlisted. Channel advanced feature access is required. Verify the selected target before the Short goes public, then add the link mention to the description if desired. Check the rendered Short still delivers its own payoff and the follow-up is answered in the linked long video. [YouTube Shorts Related Video](https://support.google.com/youtube/answer/14075157)

**Done when** the Short delivers its own payoff, leaves a specific question, and the verified link opens the long video that answers it.

### P1 Book 008 review follow-up

Editorial review for `ep_book_008_p1`, *The Psychology of Money*. These recommendations apply to the saved Meera draft. The review covers a 14-scene, four-chapter script with an 8-minute outline target. The saved blocker repairs in Scenes 1 and 10 removed unsupported attribution to Morgan Housel. Five minor findings remained in report mode.

#### Findings from the saved draft

| Where | Recommended edit for this draft |
| --- | --- |
| **Upload descriptions** | Identify Meera as an original fictional example at the first mention in each `youtube_description*` field. Put the disclosure on line one so it survives M2's two-line opening. Hindi example “इस मौलिक काल्पनिक कहानी में दर्ज़ी मीरा को कल दुकान का किराया देना है।” English example “In an original fictional example, Meera, a tailor, has to pay her shop rent tomorrow.” |
| **Scenes 5-6** | Use Scene 5 to show that the rent depends on the unpaid order. In Scene 6, keep the ledger's new information that the amount covers the rent and move straight to whether it will arrive in time. The distinction sets up the delay in Scene 7. |
| **Scenes 9-10** | Let Scene 9 test whether the order payment would cover rent if it arrived on time. In Scene 10, retain the seam check. Use it to shift from the transfer Meera cannot control to the decision she can change. Trim the repeated payment history. |
| **Scene 11** | Keep the rewind and the same late payment. Once the alternate choice is established, show it through action. “वो किराये का पैसा अलग खाते में रखती है, ताकि कल वहीं से दे सके।” |
| **Scene 14** | Keep the receipt and shop key callback. Close on the answer to the opening rent dilemma. “किराये का पैसा पहले अलग रखती तो मीरा को आज शेयर नहीं बेचने पड़ते।” Let the branded outro follow. |

The strongest beat is in Scene 8. The rent deadline holds, the customer needs another week, and the shares have fallen. Keep that sequence clear and use the rewrite to sharpen what each surrounding scene adds. Scene 1 already opens on the sale and gives the spoken fiction disclosure. The saved review found the chapter handoffs clear at 3→4, 6→7 and 10→11.

The saved source check treats the episode as analysis and contains no supplied references. Keep the link to Housel's theme at that level. Meera's decisions and the alternate outcome belong to the fictional example.

#### Checks that need a render

If this draft gets a preview, inspect the Scene 8 deadline-to-price-drop sequence and the Scene 10→11 rewind. Check whether the planned cut follows the spoken reveal, the tension-to-reflection transition reads clearly, and the captions or retained Short excerpts still match the narration. A matched `episode.json`, `editorial_review.json`, `timed_storyboard.json` and affected clip would support those checks. The saved script evidence supports story and copy findings. Voice delivery, BGM, SFX, shot holds and retention remain unverified.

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
- [x] Plan 2-4 shots where speech supports the edit, use local crops and pans, and commission extra art for anchored story beats within the existing image budget.
- [x] Render a 12-scene Compact episode locally with synthetic narration. The 8:16 video had 48 shots and 5.87 visual changes per story minute. Checks covered the bumper, chapter starts, encoded picture changes, a timed sound cue, and captions through the voiced outro.
- [ ] Watch a live Hindi-narrated Compact or Deep Dive preview to check the 5-8 visual changes per story minute target, contrast between the hook and steady explanation, character continuity and runner time.

**Done when** a sampled episode with a variable scene count renders from the M1 script and M2 audio-derived shot plan. The cuts follow speech, the opening moves faster than the explanation, and the render stays within its duration, artwork quota and runner budget. A buffered episode with saved art still resumes.

### P2 AI art and documentary cards

- [x] Route shots to scene artwork or a local stat, attributed quote, dated timeline, or two-column comparison card.
- [x] Bind each card to the reviewed narration, exact evidence excerpts, and a readable audio-derived hold. Record evidence and display times for long and vertical edits. The *Bad Blood* fixtures accept sourced chronology and reject a valuation whose excerpt is missing.
- [x] Render each template in 16:9 and 9:16, check Hindi font shaping and safe areas, and verify cached assets and shot playback with local FFmpeg fixtures.
- [ ] Watch a live book preview with sourced cards, including the vertical edit with captions and the narrator avatar.

**Done when** a preview includes a readable stat or comparison card, quote card and timeline card on their spoken beats. Each card can be traced to its source, fits within the long-video and Short safe areas, and renders without an image-provider request.

### P2 Provider reliability

- [x] M1 and M3 share Gemini's bounded retry path. Each model gets up to one retry. The client honors `Retry-After` or Gemini's retry hint when it fits the request budget, and invalid output gets validation feedback. M1 resumes saved passes even when outline and script use the same model. M3 sends its key in the header and preserves the current queue when replenishment fails. Before changing model IDs, check `generateContent` availability with the workflow's key. [Gemini retry guidance](https://ai.google.dev/gemini-api/docs/troubleshooting#retry-strategy) · [Models API](https://ai.google.dev/api/models)
- [x] Drive reads, same-file writes, moves and resumable chunks use bounded transient retries. File and folder creates use a pre-generated Drive ID and check that ID after an ambiguous result, so a retry can recover the original file. [Drive upload recovery](https://developers.google.com/workspace/drive/api/guides/manage-uploads#use_a_pre-generated_id_to_upload_files)
- [ ] Verify the configured model and Drive credentials on a live Actions run. Check that a saved pass resumes, a temporary throttle recovers or defers cleanly, and the expected file is present once.

**Done when** saved passes resume, short throttles recover within the job budget, and a failed create followed by a retry leaves one file.

### P2 Per-episode cost and runtime receipt

- [x] M1 and M2 add a three-line **Cost & Time Receipt** to their Actions job summaries.
  - **Text** reports input and output tokens by provider and model. Counts returned by providers are marked as reported. Missing counts use a rough estimate of one token per four UTF-8 bytes when the text is available. Unavailable counts remain visible.
  - **Media** counts ElevenLabs characters sent and Cloudflare inference attempts, including requests made on retries. Saved scripts, visuals, audio and previews have distinct cache counters. Characters sent include failed attempts and are separate from billed credits.
  - **Runtime** reports elapsed runner minutes from the first Actions step. Jobs save separate `cost_receipt_*.json` files in the episode folder, keyed by mode, workflow run, attempt, job and shard. The summary adds the recorded runner minutes across M1 and M2 once both stages have receipts for that episode and mode.
- [x] Receipts flag budget overruns for review. The existing ElevenLabs credit preflight still estimates the missing requests for the current draft, and the long-video artwork cap stays in force.
- [ ] Compare one live fresh production preview and one cache-only rerun in Actions. Check the receipt for provider calls, cache hits and runner minutes against the existing budgets.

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

The comparison uses the first seven complete Pacific-time calendar days after each video went public, with two extra processing days before reporting. It records retention around 5% of runtime, average percentage viewed, average view duration, total watch minutes, impressions and impression-weighted CTR. Watch deltas require 100 views on each video. CTR deltas require seven days of reach reports and 100 impressions with CTR on each video. Missing or small samples still support a human editorial observation. In the human review, also record retention from 0:00-0:30 and at the first chapter switch where the curve provides those points. Use the encoded chapter timestamp and save the observation with the pilot decision. Two similarly aged videos can guide another experiment, while differences in the topic, thumbnail and audience can affect the result.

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

Trial audio uses Edge TTS with distinct Hindi voices or settings for the cast. It can fall back to gTTS. Production uses the existing ElevenLabs → Indic Parler → free provider routing. An unconfigured ElevenLabs cast role falls back to the episode narrator. Indic Parler picks a Hindi speaker per cinematic role, preserves the narrator configuration and times pauses between turns. In Long and Short dialogue scenes, measured turn boundaries limit the corner portrait and speaker label to the narrator. Character lines play over the scene artwork with captions, even when the character's voice falls back to the narrator. When authored dialogue lacks measured turn timing, the renderer leaves that section without a portrait rather than guessing. Full-screen cards retain their existing safe areas.

Music shifts use the loaded catalog when a track matches the authored mood. The renderer can also crossfade to a generated score or lower the existing bed. Foley is budgeted and voice-ducked. A cue without a reliable spoken boundary is recorded as skipped. Extra production artwork stays within the audio-first picture budget.

#### Step 1 · Story treatment and narrator

- [x] **Use the 90/10 creative rule for the cinematic pilot.** Aim for roughly 90% or more of the running time on story, suspense, decisions, consequences and emotional connection. Aim for 10% or less on direct teaching or summary. Let the book's insight emerge through what a character tries, loses, discovers or changes. Make the 90/10 target visible in the outline and check it in the finished cut. Keep the insight, needed context and ending payoff clear in concept-led stories.
- [x] **Cast the narrator as a सूत्रधार.** The narrator sets the mood, brings the listener into the character's predicament, guides the suspense and talks directly to the viewer in natural Devanagari Hindi with spoken English terms where they fit.
- [x] **Guide and review the written delivery in a grounded documentary or podcast register.** The cinematic writing pass uses precise reactions, measured pauses and the consequences in the scene. The editorial review can flag a line or beat for a delivery audition without automatically rewriting its transcript.
- [ ] **Listen to the grounded reading on a private preview.** Check that the opening projects above the bed without clipping, the handoff to the character is clear, and the reveal has room to land. Run M2 in trial mode with `trial_episode=meera-grounded` to compare against the existing `meera` audition. Locally, run `PYTHONPATH=src python -m foliocase.trials.cinematic_audition <output-dir> --grounded`. Compare `dialogue.wav` first, then check the mix in the rendered clips.
- [x] **Write direct viewer hooks in the voice of the scene.** Examples include “भुगतान अगले हफ़्ते आएगा। किराया कल देना है। मीरा अब किस पैसे से दुकान बचाएगी?” Ask the viewer to consider a choice, clue or consequence they can actually follow. Vary the wording and frequency according to the book and emotional turn, and review the result for conversational delivery.
- [x] **Give every scene a micro-hook at the midpoint or end.** A fresh question, a contradictory clue, an unexpected cost, a decision or a partial answer must give the viewer a reason to continue. Store its beat and intended payoff in the outline. Vary the hook according to that scene's story and emotional peak. When a scene has no new turn, combine it with the next useful beat or give it a clear consequence. Check that chapter bridges orient the listener and that the final payoff fulfills the episode's opening promise.
- [x] **Review the story before production.** Mark original scenarios before their first invented beat. Use [P1 Traceable script claims](#p1-traceable-script-claims) for consequential real-world facts and attributions. Use sourced dialogue for a real account or clearly mark a reconstruction. Use the intended emotional arc to guide the performance while preserving evidence, rights scope, spoken disclaimers and factual qualifications.

#### Step 2 · Performance cues and a multi-voice cast

- [x] **Put direction next to the spoken beat.** Support editorial cues such as `[hold]`, `[beat]`, `[gasp]`, `[dramatic pause]` and `[Pause]`. Support shocked, whispering or suspenseful, breathless, scared, angry and sarcastic delivery. Store intention and pause length separately from the spoken text. Give long holds and gasp-like cues a specific story purpose and bounded duration.
- [x] **Allow an earned repetition or interruption.** For example, `"दस लाख? [hold] इतने पैसे कहाँ से आएँगे?"` illustrates a shock beat. Author the clean words and intended repetition first, then map punctuation, silence and emphasis to the selected voice. Keep direction labels out of speech, captions and the published transcript.
- [x] **Hand the scene from narrator to character.** Let the narrator establish the situation and give dialogue to the person making the decision. Return to the narrator for the next clue, consequence or handoff. The narrator is a dramatic anchor. Meera can have a distinct female voice capable of panic, breathlessness, vulnerability or resolve. Give the customer and landlord distinct registers, such as everyday impatience and clipped firmness. Resolve voices by speaker ID and keep each identity consistent across scenes.
- [x] **Render a performed dialogue beat in context.** The live Meera audition plays `"[breathless] अब कैसे मैनेज करूँ इतने पैसे? [hold] कहाँ से लाऊँ?!"` with a measured 380 ms hold. The narrator sets up the call, Meera reacts in her own voice, and the narrator returns with what the register reveals. Both formats show Meera through the scene artwork while she speaks. The narrator inset is reserved for narration.
- [x] **Use ElevenLabs when configured and preserve the existing fallbacks.** Resolve each speaker to a configured voice and model, check the budget for missing voice requests, and synthesize by speaker turn. Map editorial cues to the capabilities of the configured model. For providers without that expressive control, use clean speech, supported delivery hints, punctuation and explicit FFmpeg silence where needed. Keep Hindi pronunciation, volume and pace consistent across joins. Choose a predictable fallback per speaker or a complete single-narrator preview when the cast is unavailable, and record which route rendered.

##### Voice catalog

Edit [`src/foliocase/audio/voice_catalog.json`](../src/foliocase/audio/voice_catalog.json) to add or maintain voices. Entries have a stable ID, display name, provider voice reference, language, roles and optional gender, perceived age and style. Treat age as how the voice sounds. Keep provider credentials in the existing secrets. M1 can record age and style in a fictional character’s brief. M2 picks an enabled Hindi preset for the role, then prefers age and style matches. Catalog order resolves ties. ElevenLabs speaker and role overrides still take precedence.

| Provider | Catalog behavior |
| --- | --- |
| ElevenLabs | Raju and Viraj retain the category defaults. Extra character IDs are catalogued as candidates. Set `casting_enabled` to `true` for a candidate after auditioning it with the production account. A character without an override or enabled match uses the episode narrator. |
| Edge TTS | Madhur and Swara keep the existing Hindi presets. Separate Madhur presets retain the normal and firm rates and pitches. The narrator keeps the settings in `brand.json`. |
| Indic Parler | Rohit is the default narrator. `brand.json` can override the narrator description. Divya and Rani are available for female roles and Aman and Rohit for male roles. M2 prefers a different voice from the narrator where available. Parallel HF jobs and local synthesis use the same cast. Standard episodes and retries for older Long uploads retain their narrator-only delivery. [Indic Parler model card](https://huggingface.co/ai4bharat/indic-parler-tts) |
| Gemini and gTTS | The catalog sets the default narrator for each route. These routes keep one narrator across character turns and preserve the transcript and timing. |

M2 records the resolved cast in production preview metadata and the upload receipt. Once the long video uploads, the Short retry reuses the saved cast for that provider. A provider change uses that provider’s own voices and the existing fallback review setting. The configured production cast still needs a private audition.

#### Step 3 · Layered foley, impacts and music

- [x] **Cue diegetic foley, the sounds made by the scene.** Cover a ringing phone, dropped keys, clinking coins, a sewing machine and a page turning. Pick effects only for actions that happen or are clearly implied on that beat. Reuse the existing scene SFX library, local synthesis and Drive cache where possible. Keep the asset, source, license or original generation record, trim and cue length in the episode report.
- [x] **Give emotional turns an editorial accent.** At a shock or reversal, choose between a cinematic impact hit, riser, reverse cymbal or heartbeat. Allow a motivated stack, such as room tone, one foreground action and a short impact on the reveal. Size the stack and silence to the scene, leave the reveal word clear, and coordinate with the page turn, opening transition, existing chapter transitions and sound cues on context labels.
- [x] **Change ambience and BGM at the emotional turn.** Let a safe moment become suspenseful as the pressure arrives, or let the bed fall away for a reveal. Plan the mood switch in M1 and trigger it on the resolved beat in M2. Use short fades or crossfades at that point to keep the shift clean. Keep narration on top with ducking and final loudness and peak checks. Check the emotional turn and narration clarity on a phone speaker.
- [x] **Synchronize effects with the words and picture.** Give every effect a beat ID, trigger action or spoken anchor, optional offset, duration and priority. Treat a phone ring, a cut and an emotional hit as separate cues that can intentionally share a resolved time. Clip each effect to its action, leave space around dialogue and record the reason when an effect is suppressed or unavailable.

#### Step 4 · Multi-shot visuals on emotional beats

- [x] **Write multiple shot intents per scene.** Give each intent its own stable shot ID, framing, action, beat anchor and prompt. Change the visual when the narrator's emotion or the story action changes. In active scenes, flag 15-20 seconds of unchanged still image for a reframe or a new story image. Allow a slower hold when the listener needs to read a card, absorb a reveal or sit with the performance. Preserve the Visual Bible, consistent character appearance and 16:9 and 9:16 safe areas.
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

The regression suite checks precise holds, authored cuts, narrator-only inset timing, and voice fallback behavior with deterministic waveforms. The private audition also runs with live Hindi voices. A fresh listener should confirm that they can follow the speaker changes and explain what Meera learns.

**Done when** a reviewed preview demonstrates the 90/10 story treatment, a distinct micro-hook in each scene, clear narrator-to-character dialogue, and a measurable emotional beat that aligns picture, sound and captions. The original-example framing, claim trace, voice fallback, cache reuse and existing Long/Short publishing safeguards pass their checks.

### P3 Director and editorial feedback loop

- [x] M0 seeds six editor-curated rules in `FolioCase/state/editorial_lessons.json`. Each includes a rationale, scope, supporting episode IDs and approval tied to the rule content. M1 pins applicable approved rules for a new writing checkpoint. After editing a rule, run `PYTHONPATH=src python -m foliocase.editorial.editorial_lessons --approve RULE_ID --editor NAME` with Drive credentials to approve that version.
- [x] M3 saves a separate `editorial_observations.json` record per Long and first-week reporting window. It records watch time and retention, aligns changes with encoded opening and chapter landmarks, and records impression-weighted CTR and report coverage. It links archived editorial findings and preserves incomplete observations. [YouTube reporting dates](https://developers.google.com/youtube/analytics/dimensions#Time_Periods) · [Retention metrics](https://developers.google.com/youtube/analytics/metrics#audienceWatchRatio)
- [x] The reassessment requires 15 public Longs, repeated findings in the same category and duration band, and the existing per-video and per-category view thresholds. It returns candidates for editor review. Sparse evidence stays in manual review, with another checkpoint at 20 public Longs. Rule approval and observation storage are separate.
- [ ] Confirm the first credentialed M3 observation and M1 use of its supporting editorial rules against the saved Drive records. An automated director and cached `production_plan.json` are later work once the channel has enough comparable evidence.

### P3 Category normalization and publishing cadence

- [x] Legacy aliases share the seven catalog categories for playlist resolution, music and analytics. New queue suggestions use canonical labels and retain the suggested source category. The playlist lookup prefers the canonical name and can reuse a recognized legacy alias. Episode IDs and existing history rows are retained.
- [x] M1 and M2 poll daily at their existing times. The queue and render cadence use the last successful scheduled Long, elapsed spacing, release lead time and an optional local publish time. Direct and approved uploads use the same scheduler. Short retries use their original Long receipt. The month-boundary tests cover the 48-hour default. [GitHub Actions schedule syntax](https://docs.github.com/en/actions/reference/workflows-and-actions/workflow-syntax#onschedule)
- [ ] Check the next credentialed month-boundary schedule and playlist on the published channel. The local patch does not change already-scheduled uploads.

For an existing `brand.json`, `publishing` is optional. Use `long_interval_hours`, `long_lead_hours` and `short_delay_hours` to override the 48, 48 and 12 hour defaults. To fix the time of day, include `slot_local_time` (for example `"18:00"`) and `slot_timezone` (for example `"Asia/Kolkata"`). The next eligible local slot is rounded forward to preserve the minimum spacing. The Short is scheduled relative to its Long and at least ten minutes in the future on a late retry.
