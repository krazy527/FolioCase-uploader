# FolioCase — Future Target: Original Hindi Fiction Storytelling Engine

**Document type:** Product + engineering roadmap  
**Target repository:** `krazy527/FolioCase-uploader`  
**Target branch:** `main`  
**Review baseline:** 18 December 2026  
**Primary objective:** Build a sustainable, original Hindi fictional-storytelling channel focused on organic audience growth and eventual YouTube monetization.  
**Initial production preset:** Mystery / Thriller / Suspense  
**Long-term channel identity:** Mixed original fiction across multiple genres  
**Initial visual direction:** Cinematic illustrated storytelling (AI-generated scene artwork, purposeful reframing/camera treatment, expressive narration, dialogue, ambience, foley, music and sound design).  
**Primary outputs:** Long-form episode + independently composed Short.  
**Publishing policy:** Human approval required until live production quality and release reliability are demonstrated.

The first implementation of phases B–H shipped in `016bf35`. Phase A, the private production pilot, is the next acceptance milestone. Phase I follows after the production and listening checks pass. Use [storytelling progress](STORYTELLING_PROGRESS.md) for implementation evidence, [operations](OPERATIONS.md#original-fiction) for the portal workflow and [testing](TESTING.md#private-fiction-pilot) for the runbook. The product requirements and examples below describe the intended experience, including capabilities still to be built.

---

## 0. Instruction for future implementation work

Treat this document as the product target for the original-fiction channel. Before changing code:

1. Read `AGENTS.md`, `README.md`, `docs/MODULE_GUIDE.md`, `docs/ADAPTIVE_VIDEO_PRODUCTION_PLAN.md`, `docs/ADAPTIVE_PROGRESS.md`, `latest-enhancement.md`, and the relevant enhancement backlog.
2. Inspect the current working tree, branch, recent commits, Drive schema, provider capabilities and tests. Do not assume that this document or an earlier implementation note describes the current code perfectly.
3. Preserve existing book-narration workflows, existing authored submissions, saved checkpoints, voice caches, episode IDs, trial receipts, approved previews, upload IDs and release recovery behavior.
4. Reuse the completed adaptive production foundation. Do not rebuild versioned production plans, creator locks, cue editing, preview comparison, scoped editorial lessons, preset creation, or release recovery unless a current regression proves a defect.
5. Implement one small vertical slice at a time. Each slice must include schema validation, migration/default handling, tests, private preview evidence and updated progress documentation.
6. Keep creator approval for publishing through the live provider, media, listening and YouTube acceptance checks.
7. At the end of every implementation session, record changed files, tests, local/private media evidence, provider requests, spend, remaining acceptance work and rollback instructions.

The repository's 18 December 2026 adaptive progress report records all 14 planned steps as locally implemented or tested. It also explicitly says that production providers, channel-specific media, live Drive/Actions, YouTube publishing, human listening and the analytics observation window remain unverified. This roadmap starts after that local foundation; it does not treat local completion as production approval.

---

## 1. Product vision

FolioCase should become a creator-controlled production studio for original Hindi fictional stories. The creator supplies a short story idea, a premise, or a more complete draft. FolioCase develops or packages the story, plans the performance, prepares the cast and visual references, directs each scene, renders a Long video and a separate Short, prepares the YouTube package, and learns from comparable audience feedback.

The product should feel like a small virtual production team:

- **Producer:** understands the brief, target viewer, output, rights and budget.
- **Story editor:** develops a distinct premise, conflict, character arc and payoff.
- **Writer:** writes natural spoken Hindi and meaningful dialogue.
- **Continuity editor:** protects character, prop, location and timeline consistency.
- **Director:** translates each story beat into a purposeful visual and sound decision.
- **Voice director:** assigns narrator and character voices and controls performance.
- **Picture and sound editors:** align artwork, captions, ambience, foley, music and effects to the measured narration timeline.
- **YouTube editor:** prepares titles, thumbnails, description, chapters and the Short.
- **Reviewer:** checks the result as a first-time viewer and approves, adjusts or blocks it.
- **Audience editor:** converts reliable analytics and human feedback into scoped, reversible editorial lessons.

### North-star experience

A first-time Hindi-speaking viewer should understand the situation without prior context, care about what the character wants, follow the cause-and-effect of the story, feel the intended emotion, and receive a satisfying payoff. The video should feel deliberately directed rather than like a sequence of unrelated AI images over generic narration.

### What FolioCase is not trying to be initially

- Not a full 2D character-animation or lip-sync engine.
- Not a fully autonomous channel that publishes every generated draft without review.
- Not a system that makes every video the same length or forces every story into one template.
- Not a system that optimizes only for clicks, loud effects, rapid cuts or AI-generated quality scores.
- Not a system that mixes children's content and general-audience suspense under one unclear audience identity.

The initial format is cinematic illustrated storytelling. Continuous character animation, complex body motion and automatic lip-sync are separate future capabilities requiring their own provider evaluation, cost model and acceptance tests.

---

## 2. Channel and content strategy

### 2.1 Channel-level configuration

The channel identity is **Mixed Hindi Fiction**. The channel can publish several genres over time, but each episode must have an explicit primary genre and creative treatment.

Recommended initial channel defaults:

```yaml
channel_identity: mixed_hindi_fiction
spoken_language: hi
script_language: Devanagari
metadata_language: hi
format: original_story
visual_style: cinematic_illustrated
primary_output: long_plus_short
publishing_mode: creator_approval
initial_genre: mystery_thriller_suspense
```

The values above describe the target configuration. Confirm the current portal's accepted enums and schema before adding them to Drive.

### 2.2 Genre roadmap

Start with one preset, but design the system so new genres can be added as configuration and review rules rather than duplicated renderers.

| Rollout | Genre | Typical story promise | Special review emphasis |
|---|---|---|---|
| First | Mystery / Thriller / Suspense | A question, danger, clue or decision whose answer matters | Fair clues, escalating stakes, comprehensible reveal, payoff |
| Next | Horror / Supernatural | An unsettling event or threat with a coherent rule or mystery | Atmosphere, restraint, coherent supernatural rules, no random jump-scare padding |
| Next | Emotional / Family / Relationship drama | A relationship or choice changes how a character sees someone | Believable motivation, emotional progression, earned ending |
| Next | Sci-fi / Fantasy / Adventure | A character faces a problem shaped by an unusual world, ability or technology | Consistent world rules, stakes, understandable exposition |
| Later | Comedy / Slice of life / Romance / Historical fiction | A distinct character-led experience | Genre-specific timing, tone, historical/real-world claim boundaries |

Do not enable every genre at once. Add a genre after its writer instructions, reviewer questions, sample stories, scene-direction guidance and private acceptance fixture exist.

### 2.3 Keep format, genre, tone and mood separate

Use these as different fields:

- `format`: the broad content structure, initially `original_story`.
- `genre`: the primary story category, initially `mystery_thriller_suspense`.
- `subgenre`: optional narrower classification, for example `psychological_thriller`, `detective_mystery` or `supernatural_mystery`.
- `tone`: how the story speaks, such as grounded, intimate, darkly comic or hopeful.
- `mood`: the emotional atmosphere of a scene, such as tense, warm, eerie or relieved.
- `audience_profile`: intended viewer and content suitability.

Horror should not be hard-coded as the channel's permanent identity. Mixed fiction means the episode chooses its creative treatment while the channel retains a recognizable production identity.

---

## 3. Current repository baseline and known gaps

This section records the starting point and the changes made in the first fiction implementation. See [storytelling progress](STORYTELLING_PROGRESS.md) for the latest checks.

### 3.1 Foundation already recorded as implemented or locally tested

The 18 December 2026 `docs/ADAPTIVE_PROGRESS.md` reports:

- 14/14 adaptive delivery steps locally implemented or tested.
- Versioned production plan, profile selection, locks and stable anchors for opt-in authored scripts.
- Authored scene cue editor and two local Hindi mixes (human listening still pending).
- Brief-based format routing and checkpointed outline/script writing, tested with simulated providers.
- Format review and M3 refill behavior tested locally.
- Opening, ending, title, first-frame prompt and repeated-scene checks.
- Alternate opening selection and pinned retry behavior.
- Channel pronunciation dictionary and per-occurrence correction tests.
- Recurring setting and same-action/previous-frame references.
- Sound gain, mute, optional tail trimming and opt-in Short composition.
- Portal preview comparison, timed playback, scorecards and job receipts.
- Actions dispatch parity, stale-preview rejection and saved-ID recovery.
- Scoped editorial lessons with explicit approval, fingerprints, scope and revocation.
- Preset creation, selection, versioning/removal and two simulated Drive-root isolation tests.

The same progress report records 241 tests and 68 subtests with adaptive preview enabled, 238 tests and 68 subtests in the default suite, 61 web tests, successful TypeScript/ESLint/build checks, and a manual Hindi pronunciation sample using eSpeak NG. These are repository-reported local results. They do not prove that the production narrator, image provider, live Drive, upload, phone playback or YouTube analytics path has passed.

### 3.2 Existing non-book format path

The current `src/foliocase/channel/content_formats.py` defines broad non-book formats including `original_story`, `poetry`, `kids_story`, `explainer` and `custom`. `original_story` is a broad story format, not yet a dedicated mystery/thriller genre system.

`src/foliocase/drafting/format_draft.py` supports authored input and brief input. The brief path currently:

1. Requires a brief.
2. Resolves Hindi or English from the channel profile.
3. Runs a checkpointed `format_outline` pass with 2–24 scenes.
4. Runs a checkpointed `format_script` pass.
5. Validates scene IDs, narration, visual prompt and limited recurring-setting continuity.
6. Supports a different alternate opening for the same first beat.
7. Reuses approved editorial lessons when the scope matches.

Explainers require supplied excerpts and exact support. That behavior must remain intact for factual content.

### 3.3 Fiction integration

A queue entry with a `story_profile` now uses `story_writer.py`, `story_bible.py` and `story_package.py` to carry validated character, location, prop, dialogue and shot data into the existing artwork and narration stages. The base authored path still packages plain narration when a creator supplies no story profile. The fiction branch can generate an adapted Short with its own beats and visual directions. The rollout still needs a private render with the intended cast and image provider. See the [current schema and handoff](ARCHITECTURE.md#original-fiction-story-bible-and-story-review).

### 3.4 Current variation and analytics limitations

The fiction review compares wording for premise, conflict, reveal, ending and scene order, plus shared cast names. The preview flags visually similar artwork using a 64-bit difference hash. Semantic plot similarity, wardrobe and face verification, and audio similarity remain follow-ups. M3 groups Long and Short observations by their own cohorts and can map a retention timestamp to a scene or beat when data is available. Audience learning still needs comparable live samples and human review.

M3 must not infer that a retention dip proves one particular edit caused it. It should show a timestamped observation, likely factors to inspect, evidence coverage and a proposed experiment.

### 3.5 Production-validation limitations

The adaptive test renders described in the progress report use local card artwork and synthetic speech, and the tests do not make model or publishing requests. The report explicitly leaves live Drive, paid voices, production image providers, approval, YouTube publishing and the analytics observation window unverified. The cassette-mix A/B test still needs phone and headphone listening with the intended channel voice.

### 3.6 Where to find current documentation

The [README](../README.md) introduces both production paths. The [module guide](MODULE_GUIDE.md) maps each fiction feature to code and tests, and the [operations guide](OPERATIONS.md#original-fiction) gives the creator steps. Record the live pilot outcome and deployment evidence in [status](STATUS.md#original-fiction).

---

## 4. Target user workflow

The creator workflow should remain simple:

**Content queue → Brief → Story options → Story direction → Preview → Fix or approve → Release**

### Step 1 — Create an episode brief

Required fields:

- Working title or idea.
- One-paragraph premise or creator prompt.
- Primary genre and optional subgenre.
- Intended audience profile.
- Spoken language and script language.
- Tone/mood.
- Approximate target length or `story_decides`.
- Long + Short, Long-only or Short-only only where current release/retry receipts support it.
- Must-include and avoid instructions.
- Rights/originality declaration and source references if any external source is used.

Optional fields:

- Setting, time period and region.
- Main character concept.
- Series/universe ID.
- Recurring character IDs.
- Desired ending type (resolved, bittersweet, ambiguous, twist with fair clues, cliffhanger for an intentional series).
- Content boundaries and intensity preferences.
- Creator-provided refrain or exact lines to preserve.

The system should use saved channel defaults for non-essential fields and ask only for missing information that blocks a safe or coherent draft.

### Step 2 — Propose genuinely different story angles

For a new brief, generate 2–3 distinct concepts. They must differ in central conflict, character choice, point of view or reveal—not merely substitute synonyms.

Each concept should show:

- One-line premise.
- Main character and goal.
- Central conflict and stakes.
- What makes the premise distinct from recent channel episodes.
- Possible emotional direction.
- What question the opening promises to answer.
- A plausible ending/payoff.
- Risks, clichés or continuity conflicts detected.

The creator chooses a concept, asks for another, or uses a supplied premise. Save the selected choice so retries do not silently switch direction.

### Step 3 — Build the story outline

Use a flexible scene sequence rather than one mandatory beat sheet. For every scene, record:

- Scene ID and chapter/sequence.
- Location and time.
- Point-of-view character.
- Character(s) present.
- What the viewer knows at the start.
- What changes during the scene.
- Character intention and obstacle.
- New clue, action, decision or emotional consequence.
- What question leads into the next scene.
- Setup/payoff references.
- Intended duration range, not a forced word count.
- Candidate visual and sound beats.

For Mystery/Thriller/Suspense, additionally record the central mystery, known facts, unknown facts, clue chain, red herrings, reveal logic, stakes and payoff. Avoid revealing a clue prematurely in the title, thumbnail, opening montage or Short unless that reveal is the deliberate hook.

### Step 4 — Write the Hindi script

Write spoken Hindi in natural Devanagari, using familiar everyday vocabulary and English names/terms where natural. Avoid overly formal Hindi, literal translations, generic introductions and repeated moral explanations.

Requirements:

- One coherent story spine per episode.
- Cause-and-effect between scenes.
- Characters speak when their own words carry a decision, reaction or relationship change.
- Dialogue must fit the character's age, knowledge, region and situation.
- Narration should guide the viewer without repeating what dialogue already communicates.
- Every important opening promise must have a documented payoff.
- No filler scenes to meet a target runtime.
- Preserve creator-locked wording exactly.
- Store script, direction and visual metadata in separate fields.

### Step 5 — Human story review

Before paid image or voice generation, show the outline, script, alternate opening, cast, continuity notes and review findings. The reviewer can approve, request revision or hold the draft.

### Step 6 — Performance and cinematic production

Generate or reuse character references, scene artwork, narrator/character tracks, ambience, foley, music and effects. Build the timeline from measured speech and stable anchors. Show requested, matched, placed, skipped and human-reviewed cues separately.

### Step 7 — Produce Long and Short

The Long is the complete story. The Short must have its own context, hook, progression and resolution. A Short can be adapted from the Long, but should not be a random vertical crop or an unexplained cliffhanger fragment.

### Step 8 — Preview and approval

Review audio-only, muted picture/captions and full playback. Inspect representative frames on a phone. Listen on phone speakers and headphones. Save the exact media and script fingerprints. The approved version must be the exact version released.

---

## 5. Proposed data model

The examples in this section describe the target contract. For accepted fields, storage paths and current constraints, use the [implemented data model](ARCHITECTURE.md#original-fiction-story-bible-and-story-review).

### 5.1 Episode content profile

```json
{
  "schema_version": 1,
  "format": "original_story",
  "input_kind": "brief",
  "genre": "mystery_thriller_suspense",
  "subgenre": "psychological_thriller",
  "tone": "grounded_cinematic",
  "mood": "suspenseful",
  "spoken_language": "hi",
  "script_language": "Devanagari",
  "audience_profile": "general_hindi_adult",
  "visual_style": "cinematic_illustrated",
  "delivery": {
    "long": true,
    "short": true,
    "duration_mode": "story_decides"
  },
  "publishing_mode": "creator_approval"
}
```

### 5.2 Story Bible

Create or extend a structured `story_bible` object. It may be persisted as `story_bible.json` if that fits the repository's Drive-file conventions.

```json
{
  "schema_version": 1,
  "story_id": "stable_story_id",
  "series_id": null,
  "world": {
    "summary": "The rules and context of this story world",
    "period": "present_day",
    "locations": [
      {"id": "location_01", "name": "Apartment", "visual_anchor": "...", "rules": ["..."]}
    ]
  },
  "characters": [
    {
      "id": "character_01",
      "name": "Arjun",
      "role": "protagonist",
      "age_band": "late_20s",
      "appearance_lock": "Stable non-sensitive visual description",
      "wardrobe_rules": ["..."],
      "personality": ["observant", "guarded"],
      "goal": "...",
      "fear_or_flaw": "...",
      "knowledge_boundaries": ["..."],
      "voice_id": "approved_voice_reference",
      "arc": "..."
    }
  ],
  "relationships": [],
  "props": [],
  "timeline": [],
  "continuity_rules": []
}
```

The example above is a schema illustration, not a production-ready story or voice assignment. Validate `age_band` as a controlled value or replace it with a documented safe description field.

### 5.3 Scene and beat contract

Every generated or authored scene should preserve a stable structure:

```json
{
  "scene_id": 1,
  "chapter": "The letter",
  "location_id": "location_01",
  "time_id": "night_01",
  "character_ids": ["character_01"],
  "prop_ids": ["prop_letter"],
  "narration": "...",
  "dialogue_turns": [
    {"character_id": "character_01", "text": "...", "intent": "restrained fear"}
  ],
  "beats": [
    {
      "beat_id": "scene_01_beat_01",
      "line_ids": ["line_001"],
      "intent": "Reveal an unfamiliar envelope",
      "action": "The character notices the envelope",
      "shot_type": "insert",
      "camera_direction": "slow push-in",
      "visual_prompt": "...",
      "continuity_ref": "...",
      "music_mood": "low_tension",
      "sound_cues": []
    }
  ],
  "setup_ids": [],
  "payoff_ids": [],
  "continuity": "Stable recurring setting description",
  "continue_frame": false
}
```

The actual renderer may consume a smaller normalized representation. Keep one authoritative schema and explicit transformation/validation. Do not silently discard `character_ids`, dialogue turns, prop IDs or beat metadata while packaging.

### 5.4 Production plan and approval fingerprints

Continue using the existing versioned production plan, locks, anchors, source hashes, preview fingerprints and exact approval flow. New fields must be included in the correct fingerprint so a character, script, visual or sound change invalidates only the dependent outputs and makes old approvals ineligible.

---

## 6. Mystery / Thriller / Suspense preset — first release

Create this as a saved creative preset over `format: original_story`, not a hard-coded channel format or a second video renderer.

### Writer instructions

- Open on a concrete anomaly, decision, threat, consequence or specific question.
- Establish the protagonist's immediate goal and what can be lost.
- Reveal information in a deliberate order.
- Every clue must be visible or audible before it is used in the solution.
- Distinguish clue, suspicion and confirmed fact.
- Red herrings must be plausible and must not depend on cheating the viewer.
- Escalate through consequences, decisions or new information—not only louder music or darker images.
- The protagonist's choices should affect the outcome.
- Resolve the central promise clearly. An ambiguous ending is acceptable only when the ambiguity is intentional and emotionally meaningful.
- Avoid a generic moral paragraph after the payoff.

### Mystery-specific validation questions

1. Can a first-time viewer state the central mystery?
2. Does the protagonist have a clear reason to investigate or respond?
3. Are clues introduced before the reveal uses them?
4. Does each important clue have a source scene and a payoff scene?
5. Are red herrings fair and distinguishable from missing information?
6. Does the reveal explain the key events without introducing an unearned new fact?
7. Does the ending answer the opening promise?
8. Is the story materially different from recent channel episodes?

### Thriller/suspense-specific validation questions

1. Is there a meaningful stake or deadline?
2. Does pressure increase through story events or decisions?
3. Does the audience understand what happens if the protagonist fails?
4. Are pauses and silence used deliberately?
5. Do edits preserve important information and avoid prematurely revealing a twist?

These are review questions, not a rigid mandatory formula. A quiet psychological mystery may not need a ticking clock or an action sequence.

---

## 7. Character and visual continuity engine

### Requirements

- Generate a character reference before scene production when the story needs a recurring visible character.
- Give each character a stable ID, approved reference image and concise appearance lock.
- Maintain per-scene wardrobe, injury, prop, emotion and time-of-day state separately from immutable identity.
- Store a location Bible with stable geography, lighting anchors and relevant props.
- Link each shot to its character IDs, setting ID, beat ID and source prompt.
- Reuse a previous frame only for continuous action in the same place and time and only when supported by the selected image provider.
- A new pose, camera angle or action should be requested when the narration changes the visual event; do not pretend a crop is a new action.
- Detect visual continuity failures where possible and send uncertain cases to human review.
- Keep the cinematic illustrated style coherent without forcing every frame to be dark or using the same camera movement repeatedly.

### Visual acceptance tests

- The same character remains recognizably consistent across at least five distinct shots.
- Wardrobe, hair, facial features and relevant props do not change without a story reason.
- Location geometry and time-of-day remain coherent.
- An action described in narration is visibly represented or explicitly reported as unavailable.
- Thumbnail and Short crops do not cut out the essential clue, face, caption or disclaimer.
- Image failures produce a recorded reframe/fallback and do not leave an unrelated stale image on screen.

The preview now uses artwork similarity as a reviewer signal. Human review still checks character appearance, actions, wardrobe and geography.

---

## 8. Voice, dialogue and sound production

### Voice direction

- Maintain one recognizable narrator identity across the channel or series unless a deliberate change is approved.
- Assign a consistent voice reference to recurring characters.
- Use character speech for meaningful decisions, reactions and exchanges; do not make the narrator explain every emotion twice.
- Define intent per important spoken beat rather than tagging every sentence.
- Keep dialogue natural, concise and grounded in what the character knows.
- Validate pronunciation of names, places, English terms and Hindi words with the intended production voice, not only a local test voice.
- If the intended character voice is unavailable, make the fallback visible and use a clear narrator paraphrase rather than an unintelligible voice imitation.

### Sound design

Keep the existing creator controls and sound-cue budget. Add genre-aware sound direction only where the story justifies it.

- **Speech:** reference layer; dialogue must remain intelligible.
- **Ambience:** room tone, street, weather, machine or location bed where appropriate.
- **Foley:** footsteps, latch, paper, phone, utensils or object action tied to a real scene beat.
- **Music:** enter, dip, change or stop based on emotional purpose and dialogue density.
- **Impact/texture:** limited accent for a justified reveal or transition.
- **Silence:** a deliberate option, especially for suspense, grief or emotional payoff.

Every cue should have anchor, occurrence, offset, duration, gain, provenance/license and used/skipped reason. Report `requested → matched → placed → human-reviewed`. Never equate more SFX with better production.

### Audio acceptance tests

- Review the final encoded mix on ordinary phone speakers and headphones.
- Important names and clue words remain audible.
- No music or transient masks the reveal.
- Narrator and character levels are consistent without flattening emotional delivery.
- No clipping, harsh peaks, unexplained silence or audible TTS seams.
- Captions match the final spoken wording and timing.
- Every licensed or externally sourced music/effect asset has documented rights and required attribution.

---

## 9. Long-form and Short-form strategy

### Long-form episode

- Complete story with sufficient setup, character motivation, escalation, payoff and ending.
- Duration determined by the story, not an arbitrary minimum.
- Each scene advances the mystery, changes a relationship, reveals information or gives the viewer time to absorb a consequence.
- Opening question must be answered or intentionally resolved.

### Standalone Short

Keep the current optional Short composition capability and improve it through measured pilots. The existing progress note describes a standalone Short option that selects 2–3 distinct scenes and uses exact full sentences totalling 36–78 words; it is opt-in because it may require extra voice takes.

For original fiction, the target Short should have:

1. Its own first-second hook.
2. Minimum context needed for a first-time viewer.
3. One clear conflict or question.
4. A distinct turn, reveal or emotional beat.
5. A mini-payoff or satisfying ending.
6. Optional natural connection to the Long episode.

Do not simply crop a Long excerpt vertically. Do not make the Short so incomplete that it feels like an advertisement with no value. If using rewritten dialogue rather than exact script sentences, validate that it preserves story facts, character voice and continuity, then generate its own narration/captions and review receipt.

### Shorts acceptance tests

- A viewer unfamiliar with the Long can understand the Short.
- The opening is not dependent on an unexplained proper noun or earlier scene.
- The Short has an ending/payoff.
- The vertical frame preserves important visual information and readable Devanagari captions.
- Long and Short use consistent character and narrator voices.
- Separate title, thumbnail/frame and review evidence are stored.

---

## 10. YouTube packaging and discovery

Each episode should create a release package that matches the actual cut:

- 3 title candidates with distinct, truthful viewer promises.
- 2–3 thumbnail concepts with a clear main subject and mobile-readable composition.
- Thumbnail text only when it adds information not already obvious in the title/image.
- Description in natural Hindi/Hinglish as appropriate, with credits and disclosures where required.
- Chapters only where they improve navigation and do not spoil the mystery.
- Accurate language, category, audience and synthetic-media declarations where applicable.
- Pinned comment prompt that invites a genuine response without engagement bait.
- Long and Short metadata stored separately.

Packaging review must check that the title/thumbnail do not reveal the twist unintentionally, misrepresent the story or promise a scene that is not in the final cut.

Run packaging experiments one major variable at a time. Do not change title, thumbnail, opening and length simultaneously and then claim to know which change caused a performance difference.

---

## 11. M3 audience learning and organic growth

M3 should become an editorial assistant, not an automatic viral-topic selector.

### Data to collect

For Long and Shorts separately, and within comparable genre/language/duration/launch windows, collect when available:

- Impressions and impressions click-through rate.
- Views and traffic source.
- First 30-second retention or the closest supported retention segment.
- Average view duration and average percentage viewed.
- Retention curve and notable exit/drop timestamps.
- Returning viewers and subscribers gained where available.
- Likes, comments and qualitative audience feedback.
- Title/thumbnail version and any controlled experiment.
- Story genre, subgenre, narrative structure and opening type.
- Human review notes, story-quality flags and production quality receipts.

Do not merge Shorts-feed performance with Long-form watch-hour analysis. Do not compare a 30-second Short with a 9-minute Long as if they were the same content cohort.

### Observation → recommendation → approval

1. M3 records a timestamped observation and its data coverage.
2. It proposes plausible factors to inspect in the script, shot, audio, title or thumbnail.
3. The editor checks the actual preview and may accept, reject or revise the recommendation.
4. An approved lesson is scoped by format, genre, language, category or preset as appropriate.
5. The lesson stores evidence episode IDs, rationale, approval fingerprint and revocation path.
6. Future drafts can use the approved instruction only when the scope matches.

### Sample-size protection

Keep the repository's existing analytics thresholds and review gates until a deliberate, tested change is approved. The current editorial lesson implementation defines a review threshold around 15 public Long videos and requires comparable evidence before promoting a repeated finding. Do not lower thresholds simply to make automation appear more intelligent.

### Editorial experiments

Start with one hypothesis per comparable pilot, such as:

- Does starting with the clue rather than the protagonist improve early retention?
- Does a quieter first line improve comprehension on phone speakers?
- Does a different thumbnail focal point improve CTR without increasing early exits?
- Does a standalone Short bring viewers to the related Long?

The system should not call correlation causation. Retention dips can be affected by script, delivery, visual clarity, music, title promise, traffic source or audience composition.

---

## 12. Originality, rights and monetization safety

The channel's moat should be original stories, recognizable creative identity and a consistently good viewer experience—not raw upload volume.

### Originality controls

- Store the creator's story brief, selected concept, outline, script revisions and creation receipts.
- Compare new ideas at premise, conflict, character, clue/reveal, scene-order and ending levels, not just exact wording.
- Flag close similarities for human review; do not claim that a similarity model proves plagiarism or proves originality.
- Preserve intentional series callbacks and recurring characters as declared exceptions.
- Avoid interchangeable scripts where only names, locations or adjectives change.
- Require a meaningful new creative decision for every new episode.

### Rights and assets

- Maintain a rights reference for creator-authored material and a source/rights reference for licensed material.
- Store provenance and license/credit details for BGM, SFX, artwork and external media.
- Do not use copyrighted characters, recognizable franchise worlds, scripts or dialogue without appropriate rights.
- Do not assume that AI-generated output is automatically free of third-party rights concerns.
- Keep fictional depictions clearly distinct from factual claims about real people or events.

### YouTube policy safeguards

- Avoid mass-produced, repetitive or minimally varied uploads.
- Keep human editorial review and meaningful creative choices visible in the workflow.
- Apply YouTube's altered/synthetic-content disclosure when realistic synthetic media depicts real people, places or events in ways that require disclosure.
- Do not treat disclosure as a substitute for rights, originality or quality review.
- Set the audience correctly. If creating genuinely child-directed stories, use the appropriate Made for Kids classification and understand feature/ad restrictions. Consider a separate channel and identity rather than mixing preschool content with general-audience suspense.

Policy and YPP requirements can change. Recheck current official YouTube policies before public launch and before any monetization-related automation.

---

## 13. Engineering implementation order

This is the original phase breakdown. Use the [phase status and remaining work](ROADMAP.md#original-fiction-phases) to schedule the next slice.

### Phase A — Production acceptance using the current foundation

**Goal:** Prove one generated original Hindi story can complete the real production path.

Tasks:
- Choose and lock the intended narrator voice and character voice strategy.
- Choose channel artwork and one approved visual style.
- Create one original mystery brief and generate outline/script using the real writing provider.
- Run a private M1/M2/Drive Preview using production image and voice providers.
- Verify story/script, artwork, voice, BGM/SFX, subtitles, Long, Short, timing boards, cost receipt and preview fingerprint.
- Listen on phone speakers and headphones; inspect muted captions/visuals and full playback.
- Confirm YouTube caption behavior on the exact test video if upload is used.

**Exit:** One complete human-approved private preview with no blocker. Do not publish merely to finish this phase.

### Phase B — Genre-aware creative profile

**Likely owners:** `channel/content_formats.py`, `channel/channel_profile.py`, preset registry/wizard, `web` channel settings and workflow validation.

Tasks:
- Add validated `genre`, `subgenre`, `tone`, `mood`, `audience_profile` and `visual_style` fields separately from `format`.
- Add the Mystery/Thriller/Suspense preset with writer instructions and review questions.
- Preserve channel-level Mixed Fiction defaults and per-episode overrides.
- Ensure preset version is copied into the queue/episode snapshot and old entries retain their original version.
- Validate enums and unsupported combinations in both portal and Python stages.
- Keep presets configuration-only; do not let a preset silently change renderer behavior or bypass rights/audience/release checks.

**Exit:** Same original-story format can produce two different genre treatments without changing the renderer or breaking legacy entries.

### Phase C — Story Bible and structured scene data

**Likely owners:** `drafting/format_draft.py`, `drafting/authored_draft.py`, `drafting/draft_progress.py`, episode packaging and related tests.

Tasks:
- Define and validate Story Bible schema for characters, relationships, settings, props and timeline.
- Extend the outline pass to produce character goals, stakes, conflict, clue/payoff map and story arc.
- Extend the script pass to produce structured dialogue turns and beat-level scene directions.
- Preserve `character_ids`, `setting_id`, `prop_ids`, `dialogue_turns`, `beats`, setup/payoff links and continuity through packaging.
- Add a compatibility adapter for legacy scenes with no character IDs.
- Keep creator-authored exact narration locked while allowing separate direction metadata.
- Make scene IDs and line IDs stable enough for targeted repair and cache invalidation.

**Exit:** A 5-scene test story maintains a stable cast, wardrobe, props, location and voice references from writing through storyboard and preview metadata.

### Phase D — Mystery quality evaluator and originality review

**Likely owners:** `editorial/`, `drafting/format_draft.py`, story-history and review UI.

Tasks:
- Add mystery-specific review questions from Section 6.
- Validate clue order, source/payoff references, reveal logic and opening-promise resolution.
- Add premise-level and plot-structure comparisons against recent episodes.
- Show matched passages/reasons and allow an intentional series/reprise exception.
- Separate hard blockers (rights, real-world false claims, invalid data) from creative suggestions (weak opening, predictable twist, repetitive composition).
- Require human decision on uncertain similarity flags.

**Exit:** Deliberately repeated story premise is flagged, an intentional recurring-character episode can be approved, and a story with a reveal unsupported by earlier clues is sent for revision.

### Phase E — Cinematic character and visual handoff

**Likely owners:** `artwork/visual_direction.py`, `artwork/visual_pool.py`, `artwork/artwork_assets.py`, `video/render_shared.py`, storyboard/review package.

Tasks:
- Generate and approve a character reference before recurring scene artwork.
- Attach every shot to a beat, character, setting, prop and intended action.
- Preserve reference images and prompt/version receipts.
- Use previous-frame continuation only for supported continuous action.
- Add explicit shot-purpose validation: new information/action/reaction or intentional hold.
- Report visual fallback, stale-image risk, image reuse and missing action.
- Add perceptual image similarity as a human-review signal after the existing prompt/text checks.

**Exit:** Same character and setting remain visually coherent across a representative episode; requested actions are either visible or transparently flagged.

### Phase F — Independent Short composition

**Likely owners:** `drafting/`, `video/render_short.py`, Short storyboard, web controls and acceptance tests.

Tasks:
- Preserve the current opt-in exact-sentence Short composition path.
- Add a fiction-specific Short plan with its own hook, context, conflict, turn and payoff.
- Permit rewritten/adapted lines only when story facts and character intent remain consistent; generate dependent voice/caption/timing outputs again.
- Add independent Short visual direction, title and quality review.
- Keep the Short-to-Long link optional and natural.

**Exit:** A viewer who has not seen the Long understands and enjoys the Short, and the Short provides a complete miniature experience.

### Phase G — Audio/voice finalization and production QA

**Likely owners:** `audio/voice_catalog.py`, `audio/speech_pipeline.py`, `audio/scene_sfx.py`, `video/render_long.py`, `video/render_short.py`, `publishing/production_review.py`.

Tasks:
- Confirm real narrator and character voice continuity across Long, Short and pickups.
- Recheck Hindi pronunciation with the production provider.
- Preserve scene-level sound controls and protected-word behavior.
- Report planned/matched/placed/skipped/played cue evidence distinctly.
- Add/verify encoded audio metrics, true-peak/clipping and caption alignment checks.
- Ensure every asset's provenance/license is present in the review package.

**Exit:** Phone, headphones, muted visual and full-playback reviews pass; no unresolved audio/caption/asset/rights blockers remain.

### Phase H — M3 growth intelligence for fiction

**Likely owners:** `pipeline/m3_autonomous_loop.py`, `publishing/youtube_analytics.py`, `editorial/editorial_lessons.py`, portal editorial lessons UI.

Tasks:
- Confirm format/genre/subgenre/language/duration are stored in the released history record.
- Compare Longs with Longs and Shorts with Shorts within comparable cohorts.
- Map retention timestamps to storyboard scene/beat IDs when analytics granularity permits.
- Include CTR, first-30-second retention, average view duration, average percentage viewed, returning viewers, subscriber gains and qualitative feedback when available.
- Add genre-scoped observations and recommendations.
- Preserve editor approval, content fingerprint, scope, rationale, supporting episode IDs and revocation.
- Keep recommendations advisory until sufficient real public data exists.

**Exit:** A real editor can inspect an observation, accept/reject it, see exactly which future drafts it will affect and revoke it without changing past approvals.

### Phase I — Public pilot and controlled scaling

**Tasks:**
- Produce a small batch of genuinely different mystery/thriller stories.
- Human-review every script and preview.
- Publish a sustainable schedule, not an arbitrary daily quota.
- Measure each Long and Short in separate comparable windows.
- Test one major creative/packaging change at a time.
- Reassess after the repository's existing public-Long threshold and sample requirements are met.
- Add the next genre only after a usable mystery preset and production acceptance checklist are stable.

**Exit:** Evidence of repeatable production quality and an audience response pattern sufficient to decide what to test next. Do not promise a subscriber/view target as an engineering acceptance criterion.

---

## 14. Code ownership and test map

Confirm exact paths in the current branch before editing; the following are starting points based on the current module guide.

| Capability | Likely code owner | Minimum test coverage |
|---|---|---|
| Format/genre profile | `channel/content_formats.py`, `channel/channel_profile.py`, preset registry | Schema validation, defaults, old queue compatibility, preset version snapshot |
| Brief writing | `drafting/format_draft.py`, `drafting/draft_progress.py` | Hindi brief, alternate opening, retry checkpoint, malformed output, provider failure |
| Authored packaging | `drafting/authored_draft.py` | Locked script unchanged; character/setting/beat metadata preserved; legacy scenes still render |
| Story Bible | Draft models/validation and episode packaging | Missing IDs, duplicate IDs, invalid references, cross-scene continuity and migration |
| Story editorial review | `editorial/` | Clue/payoff, promise, plot repeat, fair red herring, intentional series exception |
| Editorial lessons | `editorial/editorial_lessons.py` | Preset/genre scope, approval fingerprint, revoke, insufficient data |
| Artwork/continuity | `artwork/visual_direction.py`, `artwork/visual_pool.py` | Reference reuse, new action shot, missing image fallback, image budget |
| Voice and audio | `audio/voice_catalog.py`, `audio/speech_pipeline.py`, `audio/scene_sfx.py` | Dialogue speaker identity, pronunciation override, protected anchor, mix and cue fallback |
| Long/Short | `video/render_long.py`, `video/render_short.py` | Timings, captions, safe areas, independent Short, ordered frames, encode/decode |
| Release/approval | `publishing/production_review.py`, `publishing/episode_release.py` | Exact fingerprint, stale preview rejection, partial retry, duplicate-upload prevention |
| Analytics/M3 | `pipeline/m3_autonomous_loop.py`, `publishing/youtube_analytics.py` | Long/Short cohort separation, sparse data, scope, manual approval, undo |
| Portal | `web/` channel settings, queue, buffer and preview UI | Browser/server schema parity, stale state, preset version, comparison, accessible review controls |

### Regression commands

Use the repository's current test commands and environment instructions. The adaptive progress document currently lists examples such as:

```bash
PYTHONPATH=src FOLIOCASE_ADAPTIVE_PREVIEW=1 python -m pytest -q tests/test_adaptive_preview.py
PYTHONPATH=src python -m pytest -q tests/test_episode_packaging.py tests/test_p0_production.py
PYTHONPATH=src python -m pytest -q tests/test_production_plan.py tests/test_channel_portal.py
npm --prefix web test
```

Run the complete default Python suite, web suite, TypeScript, ESLint and production build after relevant changes. Do not claim a suite passed unless the current checkout produced the result.

---

## 15. Release gates and definition of done

### Gate 1 — Local engineering

- Schema and migrations pass.
- Legacy tests pass.
- New tests pass.
- Cache invalidation is precise.
- Replays do not create unnecessary paid requests.
- Trial roots do not mutate production state.

### Gate 2 — Private production preview

- Real brief-based original story has been generated.
- Actual configured narrator and artwork provider have been used.
- Story Bible survived packaging.
- Long and Short are rendered.
- Storyboards, captions, production receipts and review scorecard exist.
- No public upload occurs.

### Gate 3 — Human creative acceptance

Review in this order:

1. Audio only: story clarity, Hindi delivery, voice continuity, dialogue and sound.
2. Muted picture/captions: scene comprehension, character continuity, reveal timing and text readability.
3. Full playback: emotional effect, pacing and sound-picture alignment.
4. Phone speakers and headphones: intelligibility and mix quality.
5. Long and Short separately: first-time viewer comprehension and payoff.

For every defect, save timestamp, severity, affected scene/beat, before/after and correction owner.

### Gate 4 — Release safety

- Correct channel/account and audience setting.
- Accurate title, thumbnail, description, credits and disclosures.
- Exact approved preview fingerprint.
- Rights and content checks clear.
- Correct Long/Short IDs and caption attachment confirmed.
- Partial retry and saved-ID recovery behave correctly.

### Gate 5 — Audience learning

- Allow the appropriate reporting window.
- Compare like-for-like episodes.
- Record data coverage and sample size.
- Human approves any editorial lesson.
- Do not enable autonomous M3-to-M1 production until evidence gates are met.

---

## 16. Initial pilot specification

Use one original mystery/thriller story as the first end-to-end acceptance pilot. The example premise below is illustrative and must be rewritten and originality-checked before production.

**Working concept:** *Aakhri Chitthi* — A person receives letters predicting events that happen the next day. One letter arrives in their own handwriting and predicts that someone close to them will disappear.

The story must not rely on an arbitrary twist. The writer must define:

- Protagonist's goal and emotional stake.
- Why the letters matter.
- A clear rule or uncertainty around how the letters arrive.
- At least two clues introduced before the reveal.
- A plausible explanation or deliberately coherent supernatural rule.
- A payoff that answers the opening promise.
- Character and location references required for the visual pipeline.
- A standalone Short with its own hook and mini-payoff.

### Pilot deliverables

- Originality-reviewed concept and outline.
- Final conversational Hindi script.
- Story Bible and scene/beat metadata.
- Approved narrator and character voice plan.
- Character and setting reference images.
- Long and Short storyboards.
- Narration, dialogue, captions, ambience, foley, BGM and SFX receipts.
- Thumbnail/title options and final release package.
- Full private preview, timestamped scorecard and creator approval decision.
- Cost/runtime/cache receipt.
- A written post-pilot review with the next single improvement to test.

---

## 17. Success metrics

Engineering success and channel success must remain separate.

### Engineering metrics

- Percentage of episodes completing private preview without manual code repair.
- Number of failed provider calls and successful retries.
- Unnecessary fresh paid requests on unchanged rerun.
- Character/setting continuity defects found per episode.
- Voice/caption mismatch defects.
- Cue delivery and skipped-cue rate with reasons.
- Time and cost per approved Long and Short.
- Stale-preview and duplicate-release incidents.

### Creative metrics

- First-time listener can summarize the premise and central conflict.
- Opening promise is resolved.
- Viewers can follow the clue/reveal chain.
- Voice and dialogue feel distinct and understandable.
- Shots add information or emotion rather than random movement.
- Short is comprehensible without the Long.

### Channel metrics

- Impressions CTR.
- First 30-second retention.
- Average view duration and average percentage viewed.
- Retention curve and scene-level exits where available.
- Returning viewers.
- Subscribers gained per video and by traffic source where available.
- Long-to-Short and Short-to-Long traffic where measurable.
- Monetization eligibility and policy status.

Do not set guaranteed view, subscriber or revenue promises. Use the first 10–15 public Long episodes as an initial learning cohort, then continue measuring as the repository's existing analytics thresholds require. The goal is to identify repeatable audience signals, not to force a specific viral outcome.

---

## 18. Immediate next tasks

1. **Run the private original-story pilot** with the production writer, narrator and artwork provider. Record each actual provider or fallback, costs, both cuts and the review version. Follow the [pilot runbook](TESTING.md#private-fiction-pilot).
2. **Review both cuts on phone speakers and headphones.** Check whether a first-time Hindi listener can follow the stakes, clues, reveal and payoff. Review the standalone Short on its own and log any defect against a scene, beat or timestamp.
3. **Fix the highest-impact issue from the preview** in a small slice. Verify that the change reaches the dependent media and the preview approval. Use the [remaining follow-ups](ROADMAP.md#phases-bh--remaining-follow-ups) to track feature work.
4. **Start the public pilot after acceptance.** Review each release, then use M3's scoped lessons when comparable public data is available.

---

## 19. Reference documents

Use the current repository documents and re-check them before each implementation session:

- `README.md`
- `AGENTS.md`
- `docs/MODULE_GUIDE.md`
- `docs/ADAPTIVE_VIDEO_PRODUCTION_PLAN.md`
- `docs/ADAPTIVE_PROGRESS.md`
- `latest-enhancement.md`
- Relevant files under `docs/` for channel workflows, visual pools, production backlog and media acceptance.

External policy reference to re-check before public launch:

- YouTube channel monetization policies: https://support.google.com/youtube/answer/1311392
- YouTube altered or synthetic content disclosure: https://support.google.com/youtube/answer/14328491
- YouTube Partner Program overview and eligibility: https://support.google.com/youtube/answer/72851

**End state:** FolioCase remains a reliable book-video production system while gaining a separate, structured, genre-aware original Hindi fiction workflow. The first production preset is Mystery / Thriller / Suspense; the channel remains mixed fiction by design. Every episode is original, coherent, visually consistent, human-reviewed and measured against real viewer response before automation is expanded.
