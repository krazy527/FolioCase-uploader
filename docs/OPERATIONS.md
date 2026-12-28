# Operations guide

How to run, configure and review FolioCase. Code locations are in the [module guide](MODULE_GUIDE.md), data files in [architecture](ARCHITECTURE.md), test commands in [testing](TESTING.md) and live verification status in [status](STATUS.md). Portal deployment and credentials are in the [portal guide](../web/README.md).

## Workflows

| Stage | Workflow | What it does |
| --- | --- | --- |
| M0 · Setup | `m0_init.yml` (manual) | Creates missing Drive state files with defaults and preserves existing settings, queue progress and history. Run it for first-time setup or to recreate missing files in `state/`. It shares one concurrency group with M1, M2 and M3, so only one of them runs at a time. |
| M1 · Write and buffer | `m1_write_buffer.yml` (daily 08:00 IST, manual) | Ranks eligible entries, plans length, writes and reviews the script, prepares thumbnail and Short art, and buffers the episode. |
| M2 · Render and upload | `m2_render_upload.yml` (daily 09:30 IST, manual) | Restores or synthesizes narration, plans shots, mixes BGM and effects, renders Long and Short, then previews or schedules them. |
| M3 · Learn and refill | `m3_autonomous_loop.yml` (Sundays 10:30 IST, manual) | Syncs stats and optional analytics, saves editorial observations, refills the queue and prunes archive images. It is not read-only. |
| Editorial pilots | `editorial_pilots.yml` (manual) | Drafts, previews and compares the two editorial pilots. |
| Narrator preview | `narrator_preview.yml` (manual) | Renders a narrator avatar preview. |

M1 and M2 poll daily. The queue and render cadence follow the last successful scheduled Long, elapsed spacing, release lead time and an optional local publish time. In `brand.json → publishing`, `long_interval_hours`, `long_lead_hours` and `short_delay_hours` override the 48, 48 and 12 hour defaults. `slot_local_time` (for example `"18:00"`) and `slot_timezone` (for example `"Asia/Kolkata"`) fix the time of day; the next eligible slot is rounded forward to keep the spacing. The Short is scheduled relative to its Long and at least ten minutes ahead on a late retry. Direct and approved uploads use the same scheduler.

**Work ahead.** A Video (TakeLab) episode needs several days of the free Cloudflare image allowance, so the scheduled M2 does not wait for the posting slot to start it. On a scheduled day when no Long is due, or when the due episode is only waiting (for preview approval, say), M2 advances the first of the next three buffered episodes in posting order that is a Video episode without a finished animated preview. That day's run uses the fresh daily allowances (the Cloudflare allowance resets at 00:00 UTC, before M2's 09:30 IST run) and resumes from the saved shots, and the hosted job only ever saves a Drive Preview. Approve that preview whenever it is ready: the upload is scheduled for the episode's own slot, so a video prepared early still publishes on time. Image and 2.5D episodes render in one run and still wait for their slot. Set the repository variable `FOLIOCASE_WORK_AHEAD` to `false` to wait for the slot every time. Manual runs are unaffected.

For a separate channel, set `FOLIOCASE_DRIVE_ROOT_ID` to its Drive folder in both the portal environment and the Actions repository variable, configure that account's credentials, then run M0. The legacy `FolioCase` folder is the default when the variable is empty. Set the expected YouTube channel ID in **Channel settings → Content & YouTube** to bind uploads to the intended account.

### Process one pending episode in M1

After importing JSON, follow **Select for M1** on the success message or the pending Queue entry. You can also open **Actions → M1 → Draft selected episode** and choose the title and part. Check the episode ID, then click **Run M1 for this episode**. Opening the link alone never starts a job.

This run skips the scheduled preparation window and keeps the automatic selection separate. It preserves authored narration and checks duplicate, rights and review holds. A stale or unavailable target stops the run. If the story needs approval, open **Buffer**, review it, choose **Approve story for artwork**, then follow **Continue in M1** and run the same episode again. Once buffered, use M2 Drive Preview for that episode.

In GitHub Actions, select M1 production mode and set the **episode** input to the pending part ID. Leave it blank for automatic selection.

### Local commands

Run from the repository root. The two launchers under `src/` keep the existing M1 and M2 flags.

| Task | Command |
| --- | --- |
| M0 Drive setup | `PYTHONPATH=src python -m foliocase.pipeline.m0_init` |
| M1 flags | `python src/m1_write_buffer.py --help` |
| M1 selected pending part | `python src/m1_write_buffer.py --episode ep_authored_123_p1` (replace the sample ID) |
| M2 flags | `python src/m2_render_upload.py --help` |
| M3 analytics and queue | `PYTHONPATH=src python -m foliocase.pipeline.m3_autonomous_loop` |
| Caption recovery | `PYTHONPATH=src python -m foliocase.publishing.youtube_captions EPISODE_ID` |
| Approve an editorial lesson | `PYTHONPATH=src python -m foliocase.editorial.editorial_lessons --approve RULE_ID --editor NAME` |
| Cinematic audition | `PYTHONPATH=src python -m foliocase.trials.cinematic_audition --help` |
| Narrator preview | `PYTHONPATH=src python -m foliocase.trials.narrator_preview --help` |
| Editorial pilots | `PYTHONPATH=src python -m foliocase.trials.editorial_pilots --help` |

## Content queue

The portal **Content queue** holds books, authored episodes and writing briefs. Its tabs are **Queue** (priority, status and series chips), **Add episode**, **Add book** and **Editorial lessons**. *Add episode* offers three methods: **Import JSON** (default; the scene-by-scene form stays hidden), **Write final narration** and **Writing brief**.

- **Books** use the generated book path below. Add `editorial_notes` to bring your own angle, and optional `editorial_sources` with exact excerpts.
- **Write final narration** queues authored text in a format (Original story, Poetry, Children’s story, Factual explainer, Custom narration) with a creator credit, rights reference and ordered chapters, narration and visual prompts. The writer is bypassed.
- **Writing brief** runs the `format_outline` and `format_script` passes in the channel's Hindi or English setting. M1 and Trial share the writer with separate provider policies, and both reuse the writing checkpoint.
- Explainers need a source reference and excerpt. Each generated outline beat must cite an exact passage. Check factual support against the final narration during review.
- Children’s stories require the channel's Made for Kids setting. Generated and authored non-book episodes always need a reviewed preview.
- M3 skips book refill for non-book channels and for older creator-only queues without a preset.

### Where queue content is stored

`state/books.json` keeps a light entry per episode: title, credit, category, status, parts, format, input type, story profile, rights, preset snapshot, refrain, thumbnail text and opening choice. The heavy content (scenes, Story Bible, sound directions, brief, source excerpt, chosen concept, part plan) is written to `state/submissions/<entry id>.json`, and the entry records the file name and its SHA-256 in `submission_ref`. M1 and Trial read the file back and stop with a clear message if it is missing or changed. Entries queued before this change keep their content inline and still work.

To move older entries, run **Workflow runner → Maintenance → Queue · Move content out of books.json** (Actions: `queue_migration.yml`) with `check` first: it reports how many entries carry inline content and their size. Then run `move`: it saves `state/books.backup-<time>.json`, writes each file and reads it back to verify the checksum, re-reads `books.json` so edits made meanwhile are kept, and slims only the verified entries. An entry whose upload fails stays inline. Running it again changes nothing. Locally: `PYTHONPATH=src python -m foliocase.channel.queue_submissions --migrate --dry-run` (omit `--dry-run` to move).

### Creative presets

In **Channel settings → Format presets**, choose a base format, name, structure and review question (for example *Letters from home* on Custom narration with a greeting, memory and sign-off). The portal creates `state/creative_presets.json` on first save. A preset reuses existing media tools; it cannot add a renderer or remove audience, rights or source requirements. *Start from the Mystery / Thriller / Suspense template* creates a preset on Original story with `genre` pinned.

Select the preset in **Content queue**. The server looks up the saved version under the active Drive root and copies that snapshot into the queue entry. Revisions and removal affect future selections only; older entries keep their version. Authored text bypasses writing instructions. The preset's review question appears in the preview scorecard.

### Authored direction

Choose **Lock spoken text after submission and direct scene sounds**. Select a spoken word and its occurrence, then an effect, offset and duration. Protect a word to reserve space at every occurrence. A scene can mute its directed effects without losing the selections. The first version supports up to 12 choices per scene from 9 local sounds; existing mix budgets still apply.

M1 saves the active plan in `episode.json` and a readable `production_plan.json` copy. M2 checks the original text hashes, profile and anchors before rendering. Revise sounds in **Buffer**, then regenerate the Drive Preview; changes invalidate the previous preview selection. Trial folders keep their own snapshot. Legacy submissions without directions keep their existing edit behavior.

In **Buffer**, adjust each directed sound's level, mute it or allow a shorter tail before a protected word. Saving makes the old preview ineligible for approval. Run **M2 → Drive Preview** for the same episode; approval still goes through the production fingerprint and media checks.

### Creator controls

- **Creative mode** (Channel settings → Content & YouTube): *Auto* writes from a brief; *Guided* requires a story concept for fiction briefs and turns on portrait approval; *Manual* takes only final narration. Release approval follows the Publishing settings in every mode.
- **Inherited settings.** In a story profile, genre, tone and audience that differ from the channel defaults are marked *this episode*, with **Reset to channel default** and **Make channel default** (which saves the channel profile).
- **History.** Every Buffer save keeps the replaced version in the episode's `episode_history/` folder. **Buffer → History → Load into editor** stages an earlier version's narration, visual prompts and sound plan; **Save edits** makes it current, with the usual checks.
- **New variation.** On an unlocked scene, **✦ New variation** asks Gemini for a fresh telling with the same facts in the repair dialog; nothing applies until you accept it and save.
- **Shot locks.** Every Long render saves each scene's shot plan (`shot_plan.json`). In **Buffer**, *🔓 Lock shots* on a scene, or *Lock all shots* in the toolbar, pins that scene's cuts, framing and artwork as previewed: later M2 renders reuse the plan and M1 artwork refreshes skip locked scenes (a targeted refresh of a locked scene is refused until you unlock it). If the narration changed so the scene's length differs, M2 re-plans that scene and the storyboard's `shot_locks` report says so. **Channel settings → Content & YouTube → Lock every scene's shots after the first Drive Preview** locks all scenes automatically, so you never have to do it per episode. Locks alone do not invalidate an approved preview.
- **Auto-repair.** When the editorial review lists scene findings, **Buffer → Scenes → Auto-repair** runs one small Gemini edit per finding (up to eight), shows each before/after and which findings still need you, and stages the repairs you keep. Choose **Save edits**, then request a recheck; nothing reaches Drive before saving.
- **Sounds like recent episodes.** Each Drive Preview compares its music and effects with the newest uploads (`audio_signature` in receipts) and lists repeats such as the same opening music, the same first-30-second sounds or mostly the same effect types. It is advice only.
- **Estimate.** In the Workflow runner, a buffered episode chosen for Production, Drive Preview or artwork refresh shows new and reused images, new portraits, narration characters and custom sounds, with an optional 10-20% reserve for retakes.

### Variation and openings

For new non-book episodes, **Buffer → Writing decisions** tab shows the outline, evidence, opening choice and matched passages. Similarity compares normalized words and the first frame prompt against up to ten buffered and ten published scripts. Brief writers supply an alternate opening in the same pass; retries keep the selected opening. The queue supports an intentional refrain (kept verbatim) and a choice of primary, alternate or automatic opening.

### Pronunciation

- Use **Channel settings → Voice & pronunciation → Pronunciation dictionary** for future scripts. Drive stores up to 100 entries under `content.pronunciation_dictionary`, for example `{"language":"hi","word":"AI","say":"एआई"}`. A rule applies to one language code (`hi` and `hi-IN` are independent). Case variants share an entry. Both spellings allow letters, marks and numbers up to 60 characters, and the reading is one word to preserve timing. A rule for `10` matches `“10!”` but leaves `1.0`, `1/0` and `1-0` alone. Save channel settings after editing.
- For a locked authored episode, choose a word occurrence in **Buffer → Pronunciation**. A local browser voice can audition the spelling when available; use a Drive Preview to hear the production voice. **Apply to this occurrence** edits the draft and takes priority over the dictionary; removing it restores the previous reading and its cached track. **Save to dictionary for future drafts** writes a channel rule without changing the current episode.
- M1 and new Trial drafts copy only matching readings into each scene. Long, standalone Short excerpts and cinematic dialogue use them. Captions, pause markers and sound cues keep the original words. Buffered episodes, Trial snapshots and approvals keep their previous settings. Fixed greetings and closing calls to action are separate from scene narration.

### Recurring settings

Enter a recurring setting once and reuse it from the scene dropdown (up to six per episode). Fictional continuous action can request the previous frame in the same chapter when the provider supports it. Other formats keep the text description. Existing reference, portrait and image limits apply.

## Original fiction

1. **Channel settings → Fiction defaults.** Pick a default fiction genre, tone and audience. Intake copies them into each episode; later changes do not alter queued episodes.
2. **Content queue → Add episode.** For Original story, tick *Use a genre story profile*. Select the treatment and optional boundaries, then confirm originality. The channel supplies the initial genre, tone and audience. Mystery / Thriller / Suspense is the enabled genre. The output includes a Long and a Short. The opening is the default source for the Short.
3. **Optional brief controls.** *Propose 2-3 story concepts* uses `GEMINI_IDEATION_API_KEY`. The request includes the premises of the ten newest buffered and archived episodes as data, and each concept shows its closest recent episode when the premise overlaps. Pick a concept to pin it in the writing prompt, or submit the brief directly (Guided creative mode requires a concept). For an adapted Short, enable *Compose a standalone Short from exact script excerpts*. That is the current shared form label. A brief with a story profile uses it to request four or five adapted beats with their own hook, context, conflict and payoff. Invalid adapted plans fall back to the opening. When an adapted beat copies one of its scene's dialogue lines exactly inside quotation marks, that character's voice reads the line and the narrator reads the rest; a beat without such a line stays with the narrator.
   **Split into parts.** Under *Story length* choose 2 or 3 parts and **Plan the parts** (uses `GEMINI_IDEATION_API_KEY`). The plan gives a series title, the big question across all parts, the final payoff and, for each part, what happens, what it plants and how it ends; edit any field, then **Add N parts to queue**. The parts become one series (your Series ID or one made from the title) with consecutive episode numbers; every part but the last is marked `series_cliffhanger`. M1 writes each part to its slice of the plan: it answers its own smaller question (the Story Bible mystery), keeps the big question open and ends on the planned cliffhanger, while the last part ends on the payoff. Part 2 waits until part 1 is released, so it inherits the locked cast and a recap. Story review adds *Part N of M* questions about following the plan.
4. **M1 writing.** The outline also returns the Story Bible and per-scene location, cast, intention, obstacle, turn and next question. The script returns one-paragraph narration, dialogue turns copied from it, shot plans with a stated purpose, character states, props and exact clue evidence. Invalid IDs, missing evidence, overlapping or glued dialogue, or a reveal using clues the viewer has not received make the validator reject the response so the writer revises it. Approved lessons apply when their format, language and genre scope match.
5. **Story gate.** When a draft carries a Story Bible, M1 saves it as `awaiting_visuals` for story review. In **Buffer → Story review**, read the cast, clues and findings, decide each similarity flag and choose **Approve story for artwork**. Similarity flags name the signal that matched: `wording`, `paraphrase` (reworded or reordered plot) or `meaning` (Gemini embeddings, only with `FOLIOCASE_PLOT_EMBEDDINGS=gemini`). **Real-world statements** lists sentences that read like facts (years, statistics, attributions, “true story” framing); mark each as part of the fiction or as verified with a source, and edit the script for anything inaccurate — approval waits until every statement is decided. A *promised but not heard* suggestion names a scene whose narration mentions a key sound (हँसी, ताली, घंटी, चीख, दस्तक, laugh, bell, clap…) with no cue in the same sentence: add a cue on that word or rephrase. Sound words count only at the start of a word, so “सैंतालीस” is not a clap and “सीसीटीवी” is not a whistle. Genre review questions take Yes, No or Not sure with a note; the answers are saved with the approval. A matching `story_decision.json` makes the draft eligible to resume when M1 selects it. A *clue not audible* blocker shows the clue's expected line and the closest words the scene actually says. To fix a blocked review, edit the scene in **Buffer** and **Save edits**, or, when the narration is locked by its sound direction, type words the scene really says under the clue in Story review (the scene's narration is shown there) and choose **Use this line** (the portal refuses words the scene does not say as whole words). A blocked review made by older checks offers **Re-check story** straight away, which also clears false sound alarms. The Story review then says the findings are out of date and offers **Re-check story**, which runs M1 for that episode only to review the edited story (no paid step runs before approval). Approval waits for the new review, and an edit after approval needs a new approval unless the text is restored exactly. M1 keeps drafts awaiting approval in Drive and can select other eligible entries; an edited draft is selected again for its re-check. The portal's import and manual checks match clue lines the same way M1 does (whole words, spaces collapsed) and require a line for every clue.
6. **Cast approval (optional).** With *Approve character portraits* on in **Channel settings → Fiction defaults**, or in Guided creative mode, M1 draws only the episode's character portraits after story approval and waits. In **Buffer → Cast**, approve all portraits or redraw one (each redraw uses a new seed, up to nine); then run M1 again for this episode to draw the scene art with the approved portraits. Series portraits approved earlier are reused without asking.
7. **M2 Drive Preview.** Characters reach portrait references and image prompts, locations become recurring settings, dialogue turns become speaker beats for Hindi episodes, planned shots become timed shot intents. The preview adds genre questions, a continuity item with unplaced and missing planned actions, similar-looking frames, a *check a character's look* list (single-character frames whose colouring departs from that character's other frames; a colour signal only, faces are not compared), caption coverage, loudness, true peak and asset licences.
8. **Final preview.** Select the buffered episode in **M2 → Drive Preview**. Review the two cuts before scheduling with the exact preview approval. For the private pilot, record the review decision and keep the files in Drive. See [review and release](#review-and-release) and [pilot acceptance](TESTING.md#private-fiction-pilot).

Authored fiction may supply a Story Bible with the **Guided editor** (premise and world, locations, characters with role, age band, appearance, wardrobe and voice, the mystery's clues and reveal, and each scene's location, characters and mood) or by pasting `story_bible` and per-scene metadata as JSON, with one `scenes` entry per scene. Both paths and the JSON import run the portal's Story Bible check before queueing: unknown IDs, missing protagonist or voices, dialogue not found in the narration, clue evidence not quoted from its scene and reveals without two earlier clues are listed and block the queue. M1 checks everything again. The spoken text stays exactly as submitted. With a genre profile alone, M1 keeps the authored narration and profile and proceeds to artwork without the Story Bible review. Character voices need Hindi, single-paragraph narration and unlocked sound directions. Where those conditions are unmet, all lines use the narrator and the draft records `dialogue_voice_note`. Dialogue joined directly to narrator words stays with the narrator and is listed in `unvoiced_line_ids`.

### Import a finished Hindi story from JSON

Open **Import JSON → Hindi mystery**. Start with the [complete episode](episode-example.json) or copy the [AI prompt](story-ai-prompt.txt); the narrator-and-effects variant is [episode-sound-example.json](episode-sound-example.json) with [its prompt](story-sound-ai-prompt.txt). The prompts are generated from `web/lib/episode-examples.ts`, and a portal test keeps the files in step. One authored submission can carry a Story Bible, character dialogue, reusable frames and manual effects.

1. Include `story_profile` and `story_bible` for an original Hindi mystery. Give each speaker a voice. Use single spaces and keep stage instructions and line breaks out of the narration.
2. Copy each spoken line exactly once from its scene into `dialogue_turns`; M1 derives the speaker beats. Leave out `beats`, `beat_id`, `shots`, `scene_id` and image filenames.
3. For multiple frames, define `visual_pool` on that scene with episode-wide unique IDs, a role, framing, visible character IDs and a prompt; speaker frames name the visible character as `speaker`. Place each `shot_plan` anchor inside one speaker turn and reference a frame from that scene. Scenes without a pool use shot prompts.
4. To direct effects, add an episode-level `directions` array in scene order, including quiet scenes. Each cue selects a spoken word and its occurrence. With manual effects the cast still reads its own lines. Mark the sounds the story depends on with `room`, one climax with `moment: "climax"` and a remembered sound with `echo` (see [story sounds](#story-sounds-climax-and-memory)). Fiction ends on a silent title card; `"ending_card": false` at the top level turns it off.
5. For a series episode, set `series_id`, `episode_number`, optional `series_title` and `recurring_character_ids` in `story_profile`. A top-level `series_id` or `episode_number`, or the same fields in `story_bible`, are copied into the profile; conflicting values are rejected.

In the example's scene 1 the shop bell on “बजी” is a story sound, and in scene 3 the bell returns as a memory on “घंटी” before the music box climax on “घुमाया”. In scene 2, five shots reference four frames: `s2_shop → s2_dev → s2_ira → s2_dev → s2_drawer`. The second “देव” starts the drawer sentence and the effect is requested 250 ms after that word. The renderer can skip an effect when timing is unavailable or protected speech would overlap; image budgets and minimum holds can also change the final cuts.

### Series

A series keeps recurring characters identical across episodes and collects the Longs in one playlist.

1. In the story profile set **Series ID** (lowercase, digits and underscores, for example `atharahwaan_musafir`), **Episode number** (1–999), an optional **Series title** for the playlist (for example “अठारहवाँ मुसाफ़िर”) and the **Recurring character IDs** (up to five). The portal rejects a second queued entry with the same series and episode number; M1 rejects a number already registered to another released episode.
2. **Episode 1** is written normally. Its Story Bible must include the recurring characters. When its approved Long and Short are released, M2 copies each character's portrait to `series/<series_id>/characters/<character_id>.jpg` and records the cast, portraits, episode and video IDs in `series/<series_id>/series.json`.
3. **Later episodes** wait in M1 until every earlier queued episode of the series is released and promoted; the selection report and a targeted M1 run show the reason, and M1 moves on to other entries meanwhile. Then they read that record. The writer receives the locked cast; after writing, the recurring characters' name, age band, appearance lock, wardrobe and voice are overwritten from the series, while goals and arcs can change. The cast is pinned in the writing checkpoint, so a retry keeps its prompt even if another episode is released meanwhile. Artwork reuses the canonical portrait as the identity reference instead of generating a new one; scene images are still generated, so continuity is much stronger but not pixel-identical. New characters get their own portraits and join the series when their episode is released. Existing portraits and cast entries are never overwritten.
4. **Playlist.** After each Long upload, M2 adds it to the playlist `<channel> — <series title>` (created public if missing), positioned after earlier episodes. Shorts stay out of it. The upload receipt records `series_playlist`; a failure is logged and M3 retries it on its next run, which also adds earlier series Longs. Before inserting, M2 and M3 check whether the video is already in the playlist, so a lost receipt never causes a duplicate. If Studio sorts the playlist automatically, M2 appends instead. M3 writes playlists only after the credential is verified against the expected channel.
5. If portrait promotion fails at release, M3 promotes the episode from its archive folder on its next run; later episodes keep waiting until it succeeds.
6. Trials read the series cast and portraits but never write to the series folder.

7. **Recap and series world.** Each release records a short summary (title, premise and, for a mystery, its resolution), adds new Story Bible locations to the series record and, on the first release, seeds the series continuity rules. Later episodes get a *previously in this series* note for up to the three most recent earlier episodes (at most two short recap sentences, readable by a new viewer), the recurring locations and the continuity rules. A location that reuses a series ID takes the series name, visual anchor and rules. All of this is pinned in the writing checkpoint with the cast, so retries keep their prompt.
8. **Links.** At upload a series Short's description gains `पूरा एपिसोड: https://youtu.be/<Long ID>` and a later Long's description gains `पिछला एपिसोड: …` for the previous episode (English labels for English channels). These lines are added after the approved text; the approved text itself does not change.

#### Series page in the portal

**Series** in the portal lists every `series/<series_id>/series.json` with three tabs:

- **Cast & portraits** shows each recurring character's locked identity and canonical portrait. *Approve portrait* marks it reviewed; *Replace with JPEG* uploads your own portrait (4 MB or less) and approves it; *Retire portrait* renames the file so the next released episode supplies a new one. *Edit identity* changes the name, stable appearance and wardrobe for future episodes; changing the look retires the portrait automatically.
- **World & rules** edits the series title (used for playlist names), up to eight continuity rules and up to 24 recurring locations. *Hold later episodes until every portrait is approved* makes M1 wait with a clear reason until each portrait is approved or replaced. *Also collect the Shorts* adds each released Short to a separate `<channel> — <title> · Shorts` playlist (M3 backfills earlier Shorts).
- **Episodes** lists released episodes with summaries, links and playlist state.

Saves check the record's revision, so a change made in Drive or by a release meanwhile asks you to reload. Approve Episode 1's portraits carefully, because they become the series reference.

## Book episodes

### Choosing the next episode

M1 selection starts with the creative case for each book. The editor sees title, author, category, notes and source references, without channel metrics, and proposes a concrete hook, an angle, a reason it fits the audience and what needs research. M1 caches profiles and uses neutral scores if no assessment is available.

| Initial scoring factor | Weight |
| --- | ---: |
| Clear story, conflict, scene potential and a strong angle | 35% |
| Relevance and accessibility for this audience | 20% |
| Research confidence and source availability | 20% |
| Comparable past audience performance | 15% |
| Variety compared with recent topics | 10% |

The audience factor first requires five qualifying Longs in a recent shared reporting window, each at least seven days after publication with 100 watch views. A category also needs two qualifying Longs and 300 combined watch views. Until then 100% of the score comes from editorial factors. Qualified data uses average view duration, average percentage viewed and early retention; CTR is reported alongside impressions for packaging. Shorts and raw lifetime views do not drive ranking.

Use M1's `selection_only` input to rank the queue without writing or generating images; review `state/selection_preview.json`. A regular run saves `selection_report.json`, carries the angle into the script and resumes the same selection on retry. Duplicates and explicit rights holds are screened first. Books default to analysis with clearly labeled original examples. A retelling needs an approved `rights_status` (`verified_public_domain` or `licensed`) and `rights_reference`; a guessed public-domain flag does not clear it. For an editorial experiment, record one main change per episode and compare it with the chosen baseline.

### M0.5 source excerpt packs

Queue entries can add `editorial_sources` with `id`, `reference`, `excerpt` and optional `locator` and `scope`. [Bundled packs](../src/foliocase/editorial/editorial_sources.json) are matched by title and author.

| Title | Proposed focus | Evidence |
| --- | --- | --- |
| *Bad Blood* | The gap between the company’s pitch and results that warranted comparison. | Court records, SEC allegations and attributed reporting. Covers the device comparison, Walgreens timeline, commercial analyzers, thyroid retest and voided Edison results. |
| *The Psychology of Money* | An original household example about having room for a setback. | The 2020 publisher description and separately attributed Morgan Housel essays. |
| *Shoe Dog* | The transition from distribution to a brand with its own identity. | NIKE archives and the company’s retrospective annual report. |
| *The Count of Monte Cristo* | How captivity and help change Dantès’ choices. | Project Gutenberg’s identified English edition. |
| *The Tell-Tale Heart* | How the narrator’s certainty about a sound leads to the confession. | The Poe Museum’s transcription. |

Each pack records an edition basis, verified excerpts, a suggested angle and its limits. New outlines save hook and scene evidence links with exact excerpts and an `evidence_gaps` array. The checkpoint fingerprint includes title, author, edition, excerpts and rights scope. The *Bad Blood* bundle also has source-backed narration and art edits matched to an exact held draft and script fingerprint. A book without excerpts starts from one idea with a clearly labeled original example, which avoids names used in recent examples. For a new book without excerpts, M1 checks [Open Library](https://openlibrary.org/dev/docs/api/search) for a title-and-author match and caches the context or an empty match in the queue entry; documented events and material claims still need excerpts.

### Editorial review

[M1 editorial review](../src/foliocase/editorial/editorial_review.py) runs after script and length checks and before image generation. Find `editorial_review.json` beside `episode.json`. It lists scene IDs, suggested fixes, evidence status and the final script fingerprint; identical drafts reuse results.

- `claim_trace` lists every reviewed scene. For each material claim it records the spoken sentence and words, support or attribution status, and the source reference, excerpt and locator. It records the spoken framing of original examples and links continuing examples to their introduction. If an editorial rewrite changes narration, M1 rechecks the affected scenes. For a buffered draft, M2 checks that the reviewed narration, release text and source snapshot still match before new voice or render work; edited inputs go back through M1 `review_episode` without rewriting or refreshing art.
- `chapter_transitions` checks each chapter change as spoken audio and suggests a short Hindi bridge for an unclear handoff. In `revise` mode the incoming scene can get it within the four-scene limit.

| M1 input `editorial_review` | Behavior |
| --- | --- |
| `report` (default) | Saves findings. Serious unverified claims can trigger a targeted repair and a hold. |
| `revise` | Also patches up to four flagged scenes. Edits that need coordinated visual or audio changes are listed. |
| `enforce` | Patches, then attempts one focused repair of up to four scenes with blockers and independently rechecks before visuals. |

In every mode, major unverified findings become blockers: consequential allegations or motives about real people and material claims about health, finance or real events. M1 attempts one repair of up to four scenes and checks whether the claim was removed or corrected with a supplied excerpt. Episode-wide blockers can trigger a metadata-only repair, such as removing an unsupported attribution from the description. `blocker_repair` records changes and follow-up checks. If one unsupported claim spans scenes, the reviewer can group them for a single repair.

A pre-visuals draft with a detailed-retelling rights blocker and unverified rights gets one automatic recovery: it is regenerated as original, clearly labeled analysis with an original dramatic illustration and reviewed again. It does not invent events or rights. If blockers remain, the episode stays held and `automatic_reframe` prevents repeated rewrites.

An unchanged hold leaves the draft in Drive while M1 selects the next eligible book; the selection report records the deferral and M3 counts eligible books when deciding to refill. A script edit or new evidence makes it eligible again. Temporary provider failures get one automatic retry after at least 24 hours. To retry sooner, enter the ID in M1 `review_episode` with `editorial_review: revise`. For scheduled runs set the repository variable `FOLIOCASE_EDITORIAL_REVIEW`. For an approvable hold, save `editorial_decision.json` in the episode folder:

```json
{"approved": true, "script_sha256": "<final_sha256 from editorial_review.json>"}
```

### Second review and ideation

For an additional production review, set the secret `NVIDIA_REVIEW_API_KEY` and variable `NVIDIA_REVIEW_ENDPOINT` (an HTTPS chat-completions endpoint authorized for production). `NVIDIA_REVIEW_MODEL` defaults to `nvidia/nemotron-3-ultra-550b-a55b`. The request has a 90-second timeout; it falls back to structured Gemini (`GEMINI_API_KEY`), then OpenAI (`OPENAI_API_KEY`), with the same validator. M1 runs it after a primary review that cleared the draft and saves up to six suggestions in `editorial_suggestions.json`, keyed by the draft fingerprint. Zero suggestions means the model found nothing; "unavailable" means the request did not complete (see the workflow warning). Retry with **Buffer → Request second review** or M1 `review_episode`.

For book ideas, use **Queue → New book → Generate episode ideas** with the dashboard variable `GEMINI_IDEATION_API_KEY` (a Gemini Free Tier project key). Gemini 3.8 Flash proposes three hooks, progressions and research questions, with Gemini 3.5 Flash-Lite as fallback. **Use in notes** copies one angle into the form; it reaches `books.json` only when saved.

Production writing uses `gpt-6.2-sol` for outline and narration through `OPENAI_API_KEY`; Gemini covers unfinished passes. M1 reuses saved, valid passes on rerun.

## Picture

### Scene direction and timing

1. **Write the spoken beat.** M1 saves `emotion`, `tension`, `visual_anchor`, `shot_type` and optional `music_mood`. An optional `shot_intent` describes one distinct angle or action in the same setting and cast, anchored to the start of a later sentence.
2. **Measure before editing.** M2 uses timestamps from new ElevenLabs narration or measured silence for other voices. Pooled scenes can cut as often as the 1.8-second hold allows; ordinary scenes keep their six-shot edit. Without a good cut point, M2 holds the image with motion.
3. **Share artwork across dialogue.** M1 prepares [visual pools](ARCHITECTURE.md#visual-pools); M2 reuses a returning speaker's frame. **Channel settings → Images → Long image budget** controls the shared budget. A missing image falls back to the speaker or scene artwork.
4. **Inspect timing.** `timed_storyboard.json` lists shots, scenes, assets, start and end times, aligned speech, chapter starts, brand clips and music and SFX cues. The logged visual changes per story minute exclude brand clips.

### Corner labels, badges and cards

- M1 can mark a shift of date, era, relative time or location with an exact narration cue; M2 also recognizes clear references in older scripts. Hindi stays in Devanagari, names keep their spelling, relative phrases stay relative. The lower-left strip appears on the beat and the label types itself in key by key, like “कुछ महीने पहले” or “Mumbai, 1998”: about 0.085 seconds per letter (a Devanagari akshara with its vowel signs counts as one key, so marks stay attached), at most 1.5 seconds per label, with a cursor at the typing edge, and at least a second to read the finished line. Each key has its own local typewriter tap in sync with the letter (a space is a softer thud). The taps play when the mix has room: up to six labels in a Long and two in a Short, at least 7 seconds apart, and never on top of another effect; otherwise the label still types, silently.
- M1 can mark a character's first introduction (name and role) or an attribution with a matching excerpt. A compact verified figure can use a top-right pill. M2 adds an illustration or metaphor flag from the artwork actually shown. One corner is the default; two may share a frame only in opposite corners for different information. The chapter lower-third finds an open window. Storyboards record each badge's corner, timing and linked evidence or sound.
- `documentary_card` cues need supporting sources: **Stat** (spoken figure matches the excerpt with unit and qualifier), **Quote** (verbatim and spoken, with attribution), **Timeline** (one to three matched dates), **Comparison** (two labeled sides with their own passages, spoken in one beat). M2 holds cards with reading time; missing evidence, ambiguous timing or overflow falls back to artwork. The local Pillow renderer uses charcoal, cream and crimson, saves separate 16:9 and 9:16 PNGs keyed by content and template version, and records references and display times in both storyboards.

### Video style: image or 2.5D

Each episode's picture is made in one of two styles ([design](VIDEO_STYLE.md)):
- **Image:** still pictures with a slow push or pan, as before.
- **2.5D:** depth parallax. Each picture is split into far, middle and near layers that move by different amounts
  with the same camera move, plus rain, dust, a flickering flame or fog when the scene's words call for it. No new
  artwork is drawn; labels, captions, the narrator portrait and all sound are unchanged.

Choose the defaults in **Channel settings → Images → Video style**: book episodes default to 2.5D, Story Bible fiction
to Image (*Video* is listed as coming later). M2 pins the default into `episode.json` just before an episode's first
preview, so a later change of the default never invalidates an approved preview; episodes previewed before this
feature keep still images. To change one episode, use the *Video style* select in the **Buffer** toolbar; it needs a
new Drive Preview and is locked once a release starts. The preview shows how many shots used 2.5D and why any shot kept
the still image.

- **Parallel render:** for a 2.5D episode whose voices were made earlier in the run, M2's *motion-plan* job plans the
  clips with the render's own timing and up to `FOLIOCASE_MOTION_SHARDS` *2.5D clips* jobs (repository variable,
  default 8, up to 16, 0 turns them off) render them into the episode's `motion_clips` Drive folder. The render job
  checks each clip's frame count before use, makes any missing clip itself and deletes the folder once the preview
  is saved or the Long is uploaded.
  Sound never leaves the render job, so picture and narration stay in sync. Without shards the render job makes every
  clip on its own cores.
- **Engine:** Depth Anything V2 Small (Apache-2.0, int8 ONNX, CPU), installed by `scripts/install_motion_models.sh`
  at a pinned revision and checksum and cached by Actions. Without it, or without `numpy`, `onnxruntime` and
  `opencv-python-headless`, the episode renders still images and the preview records why.
- **Locally:** run `bash scripts/install_motion_models.sh` once (the model goes to
  `~/.cache/foliocase/motion-models`, or set `FOLIOCASE_MOTION_MODELS`). `FOLIOCASE_MOTION_WORKERS` limits the render
  processes.

### Layered 2.5D prototype

A one-scene prototype shows the layered style before it is built into the pipeline: a background plate with rain and a flickering lamp, two character cutouts on their own layers (breathing, blinking, expressions, a hand gesture and lip sync when they speak, lit to match the room), drifting dust and a vignette in front, a camera that pushes in, leans toward the speaker and moves each layer by a different amount, a story sound with its own pause and a small camera jolt, the typed corner label with its taps, and loudness mastering. It uses the project's own artwork in `assets/narrator_preview` and the Trial's neural Edge TTS voices with the pipeline's voice processing: Madhur for the narrator and Kabir (catalog narrator and character settings), Swara for Aanya, each line with its delivery tone. Without a network, or with `--voices espeak`, it falls back to eSpeak NG, which sounds robotic; `layered-prototype.json` records which voices were used.

- **Actions:** run **Trial - Layered 2.5D Prototype** and download the `foliocase-layered-prototype` artifact (video, four stills and `layered-prototype.json`). The run summary reports the render speed and the estimated time for a 12-minute episode on the runner. Rhubarb supplies the mouth shapes there.
- **Locally:** `PYTHONPATH=src python -m foliocase.trials.layered_prototype output/trials/layered` (without Rhubarb the mouth follows the speech level; add `--voices espeak` to stay offline).

On a local CPU the 24-second scene rendered in about 22 seconds (about 36 ms a frame, one core), so a 12-minute episode would take about 11 minutes to render, well inside the M2 job limit. The prototype's limits are the artwork's: the cutouts face the camera and wear the presenter's jacket. In the pipeline the cutouts, poses and plates would come from the Story Bible and the approved portraits, in three-quarter views that face each other.

### Artwork providers and refresh

M1 and M2 prefer Cloudflare FLUX.2 Klein 4B for scenes, Shorts and portraits and Klein 9B for the thumbnail after the Workers Free plan check. A failed 9B thumbnail can use 4B, then Cloudflare Schnell; Pollinations Quest is the fallback when Cloudflare is unavailable. Saved images are reused on retry.

With `reuse_previous_frame: true` in the same setting and chapter, Klein can use the previous scene's base image as a layout reference; an alternate shot can use its own scene's base. Portraits guide identity and the prompt controls action and framing. Each request sends at most three portraits and one private layout reference. Documented episodes and real-case shots use anonymous artwork (an object or empty setting from a controlled description) without cast references; fictional casts keep their continuity references. Story Bible episodes also send structured scene continuity: time of day, scene wardrobe or condition and recurring props.

### Continuity checks for story episodes

Story Bible episodes buffered from 23 December 2026 carry `visual_continuity: 1`, which adds three safeguards. Older episodes keep their prompts, so their saved art is reused.

1. **Prompt lines.** Each scene prompt states the head count with each person's age band (“Exactly 2 named people in frame: neel (Neel, young adult), maa (Maa, older adult)”), a separate `<id> facial expression` line from the scene's `character_states` emotion, and a closing style lock (one illustrated look, never a photograph).
2. **Prompt review before art.** After story approval and before any scene image, M1 asks Gemini (`GEMINI_API_KEY`) to compare every scene prompt and pool frame with its narration for place, action, named props, expression, head count, out-of-period objects and character looks. A contradictory prompt is replaced by the corrected one; the writer's text stays in `visual_prompt_original` and `visual_review` records each change. The review runs once per episode. When Gemini is unavailable the writer's prompts are used and `status: "unavailable"` is recorded; a later M1 run asks again only while no Long scene image exists, so prompts never change under finished art. `FOLIOCASE_VISUAL_REVIEW=off` turns it off.
3. **Image check after generation.** Each new Long scene or pool frame, the thumbnail's key art and each Short frame is shown to Gemini vision with its prompt, narration (none for the thumbnail, which is judged as key art with its intended dark empty area), named people and period. A frame that looks photographic, shows a modern object, the wrong expression or head count, blended characters, a missing prop, the wrong place, a broken figure or lettering is regenerated once with a new seed; the better of the two is kept. Long frames may use at most 36 checks, 8 regenerations and 4 minutes per run; the thumbnail and Short frames have their own 8 checks, 4 regenerations and 90 seconds, so neither starves the other. Without a key or on any error the image is used as generated, and two provider failures in a row turn the check off for the rest of the run. A frame that could not be checked (budget spent, provider error, check turned off mid-run) is recorded as `unchecked` with the reason. A regenerated image counts as a new image in the cost receipt. Rows go to `visual_qa`; thumbnail and Short rows carry `asset` (`thumbnail`, `short_1`…). The check runs in M1 for pool frames, the thumbnail and the Short frames, and in M2 for the Long scene images drawn after the voice; both workflows pass `GEMINI_API_KEY`. The repository variable `FOLIOCASE_IMAGE_QA=off` turns it off (`FOLIOCASE_VISUAL_REVIEW=off` for the prompt review).

**Buffer → Scenes** shows each scene's prompt corrections (with the original) and image-check results, with the thumbnail and Short image checks listed above the scenes. Edit the visual prompt and refresh the image when a flagged frame still needs work.

In M1, `cloudflare_check=access` checks the Workers Free subscription; `samples` also generates a portrait, two linked scenes, a vertical Short image and a thumbnail in the `cloudflare-art-check` artifact. A subscription HTTP 403 means checking account-scoped **Billing Read** and that the token matches `CLOUDFLARE_ACCOUNT_ID`; an inference 403 points to Workers AI model access. [Subscription permissions](https://developers.cloudflare.com/api/accounts/subscriptions/methods/get/) · [Workers AI setup](https://developers.cloudflare.com/workers-ai/get-started/rest-api/)

For a buffered episode awaiting upload, set `refresh_episode` and either `refresh_scene` or `refresh_asset` (`thumbnail`, `short_1`-`short_3`, or `all`). A single scene refresh can read the saved preceding image when continuity cues match. M1 saves replacement files before switching references.

## Voice, captions and Shorts

New scripts mark the opening sentences and carry the question into a brief context bridge. M2 places a 0.9-second sting and a corner watermark at the measured boundary while picture and narration continue; the storyboard records the timing or the reason it was skipped. Narration and captions use the same Hindi wording. An invented example is identified on screen; documented hooks use no fictional cue. The opening gets a more energetic delivery and about a 4 dB lift in both mixes, easing back with peak limiting.

M2 splits the Long SRT into readable phrases aligned to measured pauses, accounting for playback speed, the intro and the spoken outro, and attempts to attach it when uploading the Long. Moving shots use their full duration and planned close-ups can hold still.

Book drafts can pick three passages for a standalone Short with a hook, turn and payoff. Briefs can opt in to **Compose a standalone Short** (two or three exact full sentences from distinct scenes, 36-78 words; off by default because it adds voice takes). Fiction story profiles use an adapted Short plan instead. If excerpts fail validation the Short reuses the opening. Shorts use Noto Sans Devanagari captions and cut or reframe at spoken beats. The Shorts bridge can add one Hindi follow-up question answered by an exact sentence in the Long; M2 uses it in the CTA, captions and description while it still matches the script.

### Voice settings

The optional Actions variable `FOLIOCASE_ELEVENLABS_MODEL` selects the ElevenLabs mode:

| Value | Delivery |
| --- | --- |
| `auto` or unset | Multilingual v2 on eligible paid accounts, Flash v2.5 on the Free route, or a complete matching Flash recording already saved. |
| `eleven_multilingual_v2` | A restrained change in stability, style and speed per marked beat; neighboring text keeps the voice flowing across joins. |
| `eleven_v3` | Sparse audio tags within a scene request; captions use the original script. |
| `eleven_flash_v2_5` | The original low-latency profile, for a baseline or to reuse matching tracks. |

The delivery plan considers chapter tone, scene emotion and tension, then applies up to two `line_delivery` cues. Story scenes take their acting from the Story Bible `mood` when no explicit delivery is set: suspenseful → `mystery` (slow, curious, controlled), eerie → `horror` (near whisper), tense → `danger` (short, urgent), melancholic → `tragedy` (tired, long pauses), warm or hopeful → `tender`, reflective or relieved → `reflective`; `discovery` (surprise) is available for line cues. In story scenes (a Story Bible mood or a story tone) slow tones leave longer gaps between sentences (tragedy and reflective ×1.6, horror ×1.4, mystery ×1.25, tender ×1.2) and, with ElevenLabs v2 and Flash, a 0.5-second breath after every third sentence; cinematic beats get the same minimum. Book scenes keep their existing voice requests. Re-rendering a fiction episode buffered before 23 December 2026 regenerates the narration of scenes whose acting changed (ElevenLabs credits) and adds the ending card; an approved preview is released as it is. Indic Parler and Gemini receive delivery descriptions; Edge and gTTS use the words and punctuation. The voice job checks reported credits for missing ElevenLabs requests (the subscription's included quota; a Pay As You Go wallet needs a verified balance) and reuses completed tracks. A restricted key needs model list, subscription read and speech permissions. Preview and upload receipts record `narration` and `audio_mix` (integrated LUFS, true peak, loudness range) for each cut.

### Cinematic profile and cast

The cinematic profile gives Hindi/Hinglish episodes a सूत्रधार narrator, character dialogue where the story supports it, and edits tied to the performance.

| Where | How to use it |
| --- | --- |
| Private draft | Run **M1 → mode: trial** with a pending book without a saved trial; new trial drafts default to cinematic. |
| One-scene audition | **M2 → mode: trial** with `trial_scene`; saves a Long sample, vertical Short and timing reports under `trials/`. |
| Meera audition | **M2 → trial → trial_episode: meera** (or `meera-grounded`); download the `meera-dialogue-audition` artifact. Locally: `python -m foliocase.trials.cinematic_audition <dir> --grounded`. |
| Production | Set `FOLIOCASE_PRESENTATION_PROFILE=cinematic` or `"presentation_profile": "cinematic"` on one book (`standard` opts out). Saved drafts keep their profile. Original fiction with dialogue turns uses it automatically for Hindi. |
| Production cast | Optional `ELEVENLABS_CAST_VOICE_IDS`, a JSON object keyed by speaker ID or by `female`, `male` and `male_firm`; speaker IDs win. |

Fiction and framed original examples can use character voices; documented cases use the narrator. Health and finance qualifications use calm narration without effects. Trial uses Edge TTS with distinct Hindi voices, falling back to gTTS. Production uses ElevenLabs → Indic Parler → free providers; an unconfigured cast role uses the narrator. Measured turn boundaries limit the corner portrait to narrator lines; character lines play over scene artwork with captions. The narrator is not named on screen (the former “सूत्रधार” tag is gone).

Voices live in [`voice_catalog.json`](../src/foliocase/audio/voice_catalog.json): stable ID, display name, provider voice reference, language, roles and optional gender, perceived age and style. M2 picks an enabled Hindi voice for the role and prefers age and style matches; catalog order breaks ties.

| Provider | Catalog behavior |
| --- | --- |
| ElevenLabs | Raju and Viraj keep the category narrator defaults. Other IDs are candidates; set `casting_enabled: true` after auditioning with the production account. |
| Edge TTS | Madhur and Swara keep the Hindi presets, with separate normal and firm Madhur settings. The narrator uses `brand.json`. |
| Indic Parler | Rohit narrates by default (`brand.json` can override the description). Divya and Rani for female roles, Aman and Rohit for male roles; M2 prefers a voice different from the narrator. [Model card](https://huggingface.co/ai4bharat/indic-parler-tts) |
| Gemini, gTTS | One narrator across all turns, preserving transcript and timing. |

M2 records the resolved cast in preview metadata and the upload receipt; a Short retry reuses it.

### Hook delivery

With ElevenLabs the hook (the first one or two sentences) takes its manner from the opening scene: a tense, investigative or `subtle_suspense` opening (or tension 4-5) is read low and unhurried with the final question left hanging; a reflective, quiet or warm opening is read warmly to one listener; other openings keep the energetic storyteller read. The narrator pauses about 0.4 seconds after the hook. Only the opening tracks are regenerated when an existing episode is re-rendered.

### Narrator avatar

Fiction episodes (a story profile or Story Bible) show no narrator portrait: a modern presenter breaks a period story. **Channel settings → Fiction defaults → Show the narrator portrait in fiction episodes** (`content.narrator_avatar_fiction`) brings it back; book episodes are unchanged. The voice waveform badge has been removed from all episodes.

M2 uses **auto** to match the avatar to the recorded voice. Overlays hold head and body still and animate mouth, eyes and brows; [Rhubarb Lip Sync](https://github.com/DanielSWolf/rhubarb-lip-sync) supplies mouth cues. A brief open palm can mark a question or reveal and a temple touch a reflective line, with a cooldown. If the lip-sync tool or overlay fails, the video still renders. In cinematic episodes measured speaker turns decide when the portrait shows.

For a manual M2 run choose **auto**, **male**, **female** or **off** under **Narrator avatar**; the matched avatar wins over a conflicting manual choice and M2 skips the avatar when the voice has no mapping. `FOLIOCASE_NARRATOR_AVATAR=off` disables it on scheduled runs. Map custom voices under `voice.narrator_avatars` in `brand.json`, for example `{"your-voice-id": "female"}`; `gtts` covers the Hindi gTTS voice.

Run **M2 - Narrator Avatar Preview** in Actions for a demo or to preview a Drive voice track by file ID. Locally: `PYTHONPATH=src python -m foliocase.trials.narrator_preview --audio scene.wav --avatar male --side right` (samples up to 30 seconds; the built-in Hindi demo uses eSpeak NG). Artwork provenance is in [`assets/narrator_preview/`](../assets/narrator_preview/README.md).

## Sound

### Background music

Put Audio Library MP3s in `state/bgm_library/` as `Track - Artist.mp3`; normalized artist-first names and unique title-only matches also work. Put attribution in a `.txt` file with the same stem. M2 logs duplicates, credit problems and unreadable audio, then tries the next candidate. The [42-track catalog](../src/foliocase/audio/youtube_audio_library.json) ranks `tension`, `investigative`, `momentum`, `reflective` and `triumph` across categories.

For a custom episode, upload an MP3 under **Asset library → Background music**, then choose it in **Workflow runner → M2 → Drive Preview**. In Actions set `episode` and the exact filename in `background_music`; `horror_piano` selects the built-in original score, `auto` resets to automatic and blank keeps the saved choice. Production and Drive Preview save an explicit choice; Trial applies it privately. When automatic, `<book_id>.mp3` overrides the catalog for that book; without a playable match M2 tries `state/bgm.mp3`, then the FFmpeg ambient synth. Both cuts keep the track through mood changes and duck it under dialogue. `background_music_mix` records the actual sections.

### Effects

M1 can mark an action, hook, reveal, tension or chapter change with an `sfx` cue anchored to the first 4-8 words of the sentence. M2 can infer a subtle accent from a reveal or high-tension line; `"sfx": false` keeps a scene quiet.

```json
{"sfx": {"kind": "boom_impact", "beat": "reveal", "anchor": "लेकिन आख़िरी रसीद पर किसी और"}}
```

Effects sit about 8 dB under the narration (raised on 22 December 2026 from about 14 dB, which hid them): a wider frequency range keeps clicks and impacts crisp, the voice compresses them only lightly, and the music dips a little more while an effect plays. For authored cues, `gain_percent` 60-90 is clearly audible; below 30 an effect is mostly masked. Re-rendering an older preview uses the new mix.

The scene-level path places up to four effects per Long, 26 seconds apart, each used once. Cinematic `beats[].sfx_triggers` have a separate cap that scales with the cut: 35 cues at 8 minutes, 55 at 12 and 80 at 13 minutes or more; cinematic Shorts take up to three. Effects duck under narration. Check `sound_effects` in each storyboard for placements and skip reasons. **Horror piano** turns anchored impacts into piano stings; `ghost_whisper` and `ghost_growl` are local nonverbal effects for supernatural fiction.

#### Custom sounds described in words

An authored cue (in `directions`, the portal **Scene sounds** editor's *Custom sound* option, or a cinematic `sfx_triggers` entry) may use any kind name of 2-32 lowercase letters, digits or underscores when it adds `prompt`, a plain English description of 4-200 characters, and optionally `source` (`auto`, `freesound` or `elevenlabs`). Built-in kinds need no description. Example: `{"kind": "gate_creak", "prompt": "An old iron garden gate creaking slowly", "anchor": "थम", "occurrence": 1, "offset_ms": 250, "duration_ms": 900}`. Cue lengths run 150-4000 ms.

M2 resolves each described sound in this order and stops at the first that works:

1. the Drive cache `state/sfx_library/custom_<kind>_<hash>.wav` (hash of kind, description and length);
2. the built-in sound of the same kind, when `source` is `auto`;
3. a Creative Commons 0 recording from Freesound (`FREESOUND_API_KEY`, free; allowed in Trial too);
4. ElevenLabs sound generation with `ELEVENLABS_PAID_API_KEY`, only in production and Drive Preview renders, at most 12 new sounds per run.

Downloads are trimmed, levelled and saved to Drive with their provider, licence, source and description, so the next render reuses them without a request. When nothing works the cue is skipped with the reason in `sound_effects` and the render continues. The preview's asset rights list shows each custom sound's description, provider and licence; check the fit there before approving. The Teesri Thaap patch module has been removed: an episode buffered with it loses those synthetic cues on re-render, so re-import its JSON with described cues. Its synthesized sounds stay available: a described cue named `double_clap`, `distant_clap`, `hand_clap`, `bronze_bell`, `surf_wave`, `rope_ladder`, `running_feet` or `bowls_clink` with `source: "auto"` uses that local sound before any download.

#### Story sounds, climax and memory

A sound the story depends on should not play under the words. Give its cue `"room": true` (portal: *Give this sound its own moment*; cinematic `sfx_triggers`: `"priority": "story"`) and anchor it on the last word of a sentence. The narrator stops after the anchor, about 0.45 seconds of silence follow, the sound plays, 0.7 seconds let it land, and the narration resumes; the music falls to near silence (92%) across the gap. The hold is saved on the scene as `story_holds` so every voice provider sees it; the portal recomputes it when cues change. Every narrator ends a request at the hold and leaves the hold as silence before the next one: ElevenLabs (v3, Multilingual v2 and Flash), Edge, Indic Parler (local and the parallel Actions jobs), Gemini and gTTS, in narrator-only and cinematic episodes alike; a hold on a scene's last word stays as trailing silence. Scenes without story sounds keep their exact voice requests and cached tracks. Indic Parler never receives a one-word request: a hold right after a scene's first word is skipped there. When a voice still leaves no measured pause after the anchor (that case, or a pronunciation entry that replaced the anchor word), the sound falls back to an ordinary overlay and `sound_effects` records `room_status`.

**In the Short.** A standalone Short (adapted beats) keeps the story sounds its beats speak: an exact excerpt maps each anchor by position, and an adapted line keeps it when the word appears once in the scene and once in the beat. The Short holds at most 2 seconds, plays the part of the sound that fits (also when no pause is found and it plays over the words), and has no climax treatment; the sound is still fetched at its cue length, so the Long's cached custom sound is reused when the Long played it in full. Only story sounds (`room`) play in a standalone Short. The older hook Short reuses the Long's narration, so it already carries the Long's holds.

- **Climax.** `"moment": "climax"` (needs `room`; one per episode) holds 0.6 seconds before and 2.5 seconds after the sound, fades the music out 1.5 seconds early and keeps it down to the scene end, adds a reverb tail and a soft 2.6-second ear ring. Put the build-up (wood strain, breath) in ordinary cues before it.
- **Character sounds.** A laugh, sigh or sob is a described custom sound, for example `{"kind": "neel_laugh", "prompt": "Short nasal laugh of a young man"}`.
- **Memory.** `"echo": true` replays the same kind and description (the same cached file) muffled, with an echo and about 6 dB softer, for a callback.
- **Eyes-closed check.** Listen with the screen off: every sound the narration names should be heard. Story review lists the ones that are not.

Story sounds are chosen before other effects when the effect budget is tight.

### Loudness

After each Long and Short is assembled, M2 measures it (EBU R128) and applies one fixed gain and a true-peak limiter (oversampled 4×) so the cut lands on **−13.5 LUFS integrated, accepted between −15 and −12, with true peak at or below −1 dBTP**. A fixed gain keeps every relation in the mix (ducking, story-sound silences, the ending card); only the loudest peaks are limited. The gain is fitted on a decoded copy and applied once to the original, so the soundtrack is re-encoded once (AAC 192 kb/s), twice only when the encoder pushes a peak over the ceiling. A cut already within 0.5 LU of the target with a safe peak is left untouched, so a re-run changes nothing.

The storyboard's `loudness_master` records the input and output loudness, true peak, gain, limiter ceiling and `limiter_loss_lu` (loudness the limiter took; above about 3 the mix is peaky and worth a listen). The gain is capped at 12 dB; a very quiet mix ends as `outside_target` and the preview's `loudness_outside_range` warning flags it. A failed measurement or encode keeps the cut as rendered.

The preview records each cut's level in `media_checks` (integrated LUFS, true peak, `loudness_master` summary and `audio_warnings`). `heavy_limiting` means the limiter took more than 3 LU, so the mix is peaky; `loudness_not_mastered` means mastering failed. The portal shows each cut's level under its player (warnings in amber), and the Actions run summary prints the level and warnings in plain words beside the black and silence checks. `FOLIOCASE_LOUDNESS_MASTER=off` turns mastering off. Trial renders are mastered too.

### Ending card

A fiction episode with a story profile or Story Bible ends on five silent seconds: black for 1.8 seconds, then the story title fades in over black, before the channel outro and its spoken invitation. The music falls to near silence over the card. `"ending_card": false` at the top level of the JSON (or in the queue submission) turns it off. The storyboard's `brand` list records the card as `ending_card`.

`state/sfx_library/` fills on demand with a trimmed WAV and a JSON sidecar (source, creator, license, credit, trim). [Doorbell](https://commons.wikimedia.org/wiki/File:Sound_Effect_-_Door_Bell.ogg) · [Rain](https://commons.wikimedia.org/wiki/File:Rain_clip.theora.ogv) · [Wind](https://commons.wikimedia.org/wiki/File:Joseph_SARDIN_-_Vent.ogg) · [Steam whistle](https://commons.wikimedia.org/wiki/File:Parovoz_sound.ogg)

## Review and release

Under **Settings → Secrets and variables → Actions → Variables**, set `FOLIOCASE_REVIEW_REQUIRED`:

| Value | Behavior |
| --- | --- |
| `false` or unset | Scheduled M2 renders and schedules; M1 uses its configured review mode. |
| `true` | M1 enforces script review. M2 renders both cuts to `production_review/` and waits for approval; scheduled runs reuse a current preview. |

`FOLIOCASE_REVIEW_ON_VOICE_FALLBACK=true` requires approval only when the voice route falls back. The release mode in **Channel settings → Publishing** (schedule, approve every preview, private previews only) applies too. Authored, Made for Kids and fiction episodes always need a reviewed preview.

1. Run **M2 → Drive Preview** for the episode (Actions: `mode=preview`, `episode=<id>`; blank uses the next eligible draft). The Drive folder holds both cuts, a voice sample, storyboards, thumbnail and 160 px mobile copy, captions, script, metadata, outline and findings. The summary reports extended silence and black frames outside the intro and outro.
2. Check both cuts and the mobile thumbnail. In **Episodes → Preview**, review requested effects, skip reasons, the scorecard and story items; the timestamp button plays from one second before a mixed effect. To replace an image, run M1 refresh and then M2 with approval blank. Edited narration reuses unchanged tracks and images.
3. Approve with **Approve saved preview**, choosing the title (Actions: `mode=prod`, the episode, and the title's code in `approve_preview`). Each code binds one title to the reviewed videos and full-size thumbnail. Changed source or media need a fresh preview. M2 schedules the package and saves each receipt before moving on. The Long uploads before the Short; a partial retry reuses saved IDs.

Thumbnails: M2 renders one of twelve layouts (spotlight, bottom band, stacked words, diagonal panel, focus ring, angled ribbon, accent frame, big question mark, highlighted word, cinema bars, glow, duotone) with a single short line, never the full title or tagline. The language follows the video (`content_profile.youtube_language`), else the channel: Hindi videos get Devanagari text. The line comes from the episode's *Thumbnail text* (portal field or `thumbnail_text` in imported JSON, up to six words), then the writer's Hindi hook, the mystery's central question or the Short title when short enough, then a varied default. **Channel settings → Content & YouTube → Thumbnail layout** pins one layout; *Rotate* picks a layout different from the last three uploads, recorded as `packaging.thumbnail_style` in each receipt.

Titles: M1 proposes book-led, viewer-question and concrete-dilemma alternatives with their hook and payoff excerpts in `title_packaging.json` (`review_episode` prepares them for an existing draft). M2 records the chosen title and thumbnail checksum in `approved_preview.json` and the receipt; M3 saves first-week impressions, impression-weighted CTR and report coverage. Record the date of any Studio title or thumbnail change.

For a Short's **Related Video**, select the Long target in Studio once it is public or unlisted (requires advanced features), before the Short goes public. M2's summary links the target and the Short editor with both scheduled times. [Shorts Related Video](https://support.google.com/youtube/answer/14075157)

Captions: M2 saves the SRT beside the episode before upload. `retry_captions_episode` attaches it to the saved video ID, checking for the named track first and skipping voice and render. The upload token needs `https://www.googleapis.com/auth/youtube.force-ssl`; a `403 insufficientPermissions` is logged and scheduling can finish. [Caption scopes](https://developers.google.com/youtube/data/reference/rest/v3/captions/insert)

### Comparison copies

Before changing a mix, open **Episodes → In production → Preview → Keep this version before rerendering → Save comparison copy**. It copies both cuts, thumbnail and timing boards to `preview_versions/<preview hash>/` (extra Drive storage). Wait for confirmation before rerunning M2; retries reuse files with matching checksums and an incomplete copy cannot play. After the new preview, select the earlier version under **Compare another private render** and use **Play from the current Long position**; switching pauses the other players and clears the scheduling checkbox. Copies survive archiving, are playback only and cannot restore a script or approve an upload. Trial comparisons use `trials/<episode>/renders/`. Reports show up to 12 recent job receipts with media attempts, cache hits and runner time.

### Episode length

Outlines save a story-based estimate and rationale in `script.episode_length`. The writer plans 2-24 scenes with Compact, Standard and Deep Dive as planning profiles and can split the two passes at a nearby chapter boundary. M2 measures speech, padding, voice and branding and keeps the natural tempo. A runtime outside the profile is flagged; an encoded Long outside 8-15 minutes goes to `duration_review`, and scheduled production defers an unchanged hold. Authored formats use `authored_min_seconds` (10-480). Trial can render the natural cut privately. Saved drafts and checkpoints keep their original rules.

### Story quality previews

Drafts use 15 hook approaches, five book bridges and seven closing invitations (see the [creative guide](CREATIVE_GUIDE.md)). Fiction disclosures appear on screen in both cuts. Storyboards report turns, voice and artwork fallbacks and sound cues with anchors and provenance. The scorecard marks playback points for listening and visual checks. Render the local three-scene audition with `PYTHONPATH=src python -m foliocase.trials.cinematic_audition output/story-quality-preview --story` (FFmpeg with libass and a Devanagari font).

## Trial mode

1. Run **M1 → mode=trial**. Select a pending episode in the portal to draft it privately, or select a buffered or archived episode to copy its saved script. Leaving the episode blank lets Trial select a pending entry. Drafts and checkpoints go to `trials/<episode_id>`. The production queue and history are read only.
2. Run **M2 → mode=trial** with the same ID (blank uses the latest trial). `trial_art=reuse` uses saved art first; `klein`, `schnell` or `dev` samples an NVIDIA model; `cards` uses local graphics. M2 can also copy a saved production episode by ID. Leave approval, HF audio-only and caption fields empty.
3. Open the Drive link. A full trial renders both cuts with captions, BGM, effects, artwork provenance and a thumbnail at 720p; the portal also offers a single-scene sample. Caches stay with the trial and unchanged runs reuse verified files.

Trial text uses the `NVIDIA_API_KEY` secret with `nvidia/nemotron-3-ultra-550b-a55b` by default (`NVIDIA_TRIAL_TEXT_MODEL` overrides), with optional `GEMINI_TRIAL_API_KEY` from a Gemini Free Tier project. Trials attempt at most six new NVIDIA images per run including the thumbnail and fall back to saved art or local cards. Trial outputs are for internal evaluation; generate publishable stories with the production provider. [NVIDIA API Trial Terms](https://assets.ngc.nvidia.com/products/api-catalog/legal/NVIDIA%20API%20Trial%20Terms%20of%20Service.pdf) · [Image models](https://docs.api.nvidia.com/nim/reference/visual-models-apis)

## Editorial pilots

Run **Actions → FolioCase - Editorial Pilots** one at a time: first `book_idea` (*किसने सच में टिफ़िन मँगाया?*, an original tiffin-business example of one idea from *The Mom Test*), then `original_mystery` (*नीली रसीद*, a missing cash envelope that tests whether the audience follows the clues).

| Action | What to do |
| --- | --- |
| `draft` | Saves the script and enforced review in `pilots/<pilot>/`. Resolve a hold or use the exact-version approval file. Reruns reuse the saved passes. |
| `preview` | Download MP4, captions, thumbnail and metadata from the artifact. Review opening, handoffs, disclosure and payoff before uploading the approved Long in Studio. |
| `compare` | Enter the public pilot video ID and a published book Long within 25% of its runtime. Saves `pilot_comparison.json`. Rerun with an observation and `repeat`, `revise` or `retire`; the second pilot opens after that decision. |

Drafts use the configured Gemini API; previews use free artwork routes and Edge TTS with gTTS fallback. The comparison uses the first seven complete Pacific-time days after publication plus two processing days, and records retention near 5% of runtime, average percentage viewed, average view duration, watch minutes, impressions and impression-weighted CTR. Watch deltas need 100 views per video; CTR deltas need seven days of reach reports and 100 impressions each. Also record retention for 0:00-0:30 and at the first chapter switch.

## Analytics and lessons

M3 syncs Long and Short stats and publish dates, first-week watch time, retention and subscriber change, and saves `editorial_observations.json`: one row per Long (`<video>:<window>`) or Short (`short:<video>:<window>`) with format, language, genre, CTR coverage, first-30-second retention and retention drops mapped to scene and beat IDs. Promotion review starts at 15 public Longs, compares only within the same cut, format, genre, language, category and two-minute band, and returns candidates for an editor (another checkpoint at 20).

In **Content queue → Editorial lessons**, select a repeated finding or supply episode IDs, add an instruction and rationale, optionally scope it to a genre, and approve as the signed-in editor. Only explicit approval activates a rule; editing its signed content breaks the fingerprint. A custom preset uses its own lesson scope. Revoking affects future drafts only; retries keep the rules saved at the original checkpoint. M0 seeds six editor-curated rules.
