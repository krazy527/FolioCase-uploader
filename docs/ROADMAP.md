# Roadmap

All future plans in one place. What is already done is in [status](STATUS.md); creative rules are in the [creative guide](CREATIVE_GUIDE.md); acceptance procedures are in [testing](TESTING.md).

## How to work on this roadmap

1. Read `AGENTS.md`, the [module guide](MODULE_GUIDE.md), [status](STATUS.md) and the relevant section below. Inspect the working tree, recent commits, Drive schema, provider capabilities and tests; do not assume a document describes the code perfectly.
2. Preserve book narration, authored submissions, saved checkpoints, voice caches, episode IDs, Trial receipts, approved previews, upload IDs and release recovery.
3. Reuse the adaptive and fiction foundation (versioned plans, locks, cue editing, preview comparison, scoped lessons, presets, release recovery, Story Bible, story review) unless a regression proves a defect.
4. Deliver one small vertical slice at a time, each with schema validation, migration or default handling, tests, private preview evidence and updated docs.
5. Never enable automatic public publishing because local tests pass.
6. At the end of each session record changed files, tests, local media evidence, provider requests, spend, remaining acceptance work and rollback in [status](STATUS.md).

## Product vision

FolioCase becomes a creator-controlled production studio for book videos and original Hindi fiction. The creator supplies an idea, premise, brief or complete draft; FolioCase develops or packages the story, plans the performance, prepares cast and visual references, directs each scene, renders a Long and a separate Short, prepares the YouTube package and learns from comparable audience feedback. It behaves like a small production team (producer, story editor, writer, continuity editor, director, voice director, picture and sound editors, YouTube editor, reviewer, audience editor).

Not initially in scope: full 2D character animation or lip-sync, a fully autonomous channel that publishes every draft, forcing every story into one length or template, optimizing only for clicks, loud effects, rapid cuts or AI quality scores, and mixing children's content with general-audience suspense.

Recommended channel defaults for the fiction channel (confirm accepted enums before adding to Drive):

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

## Original fiction phases

| Phase | Goal | State |
| --- | --- | --- |
| A | Prove one generated original Hindi story through the real production path | **Next** |
| B | Genre-aware creative profile | Done locally |
| C | Story Bible and structured scene data | Done locally |
| D | Mystery evaluator and originality review | Done locally |
| E | Character and visual handoff | Done locally; follow-ups below |
| F | Independent Short composition | Done locally |
| G | Audio, voice and production QA | Checks done locally; listening and provider checks open |
| H | M3 growth intelligence for fiction | Done locally; real data needed |
| I | Public pilot and controlled scaling | Not started |

### Phase A · Production acceptance

Choose and lock the narrator and character voice strategy and one approved visual style; create one original mystery brief and write it with the real writing provider; run a private M1, M2 and Drive Preview with production image and voice providers; verify story, artwork, voice, BGM and SFX, subtitles, Long, Short, timing boards, cost receipt and preview fingerprint; listen on phone speakers and headphones and inspect muted captions and full playback; confirm YouTube caption behavior on the exact video if an upload is used. **Exit:** one complete human-approved private preview with no blocker, without publishing. Runbook and deliverables: [private fiction pilot](TESTING.md#private-fiction-pilot).

The pilot concept is illustrative and must be rewritten and originality-checked: *Aakhri Chitthi* — a person receives letters predicting the next day; one arrives in their own handwriting and predicts that someone close will disappear. The writer defines the protagonist's goal and stake, why the letters matter, a clear rule or uncertainty about how they arrive, at least two clues before the reveal, a plausible explanation or coherent supernatural rule, a payoff that answers the opening, character and location references, and a standalone Short with its own hook and mini-payoff.

### Phases B-H · remaining follow-ups

- **B.** Enable the next genre only after its writer instructions, review questions, sample stories, scene-direction guidance and acceptance fixture exist ([genre rollout](CREATIVE_GUIDE.md#genre-rollout)).
- **C.** Done 22 December 2026: a guided Story Bible editor in the portal (JSON paste stays as an option) and portal-side reference, clue and voice checks before an episode is queued.
- **D.** Done: paraphrase-aware plot comparison (stems, order-free bag and character trigrams; optional Gemini embeddings with `FOLIOCASE_PLOT_EMBEDDINGS=gemini`); a separate real-world statement gate in story review; per-question answers saved with the approval. *Next:* tune thresholds on real channel history.
- **E.** Done: optional portrait approval before scene art (Buffer → Cast, with retakes) and a colour-palette look check for single-character frames that sends departures to a human. *Next:* face comparison needs a face model and its own evaluation; not started.
- **F.** Done: character voices for exact quoted dialogue in adapted Short beats, and an optional full-episode link in every Short. *Next:* measured pilots of adapted Shorts.
- **G.** Confirm narrator and character voice continuity across Long, Short and pickups with the production provider; recheck Hindi pronunciation with it; report played cue evidence; pass phone, headphone, muted and full-playback reviews with no unresolved audio, caption, asset or rights blocker.
- **H.** Returning viewers when an API source exists; a real editor inspecting an observation, approving or rejecting it, seeing which drafts it affects and revoking it without changing past approvals; recommendations stay advisory until enough public data exists.

### Phase I · Public pilot

Produce a small batch of genuinely different mystery and thriller stories; human-review every script and preview; publish on a sustainable schedule, not a daily quota; measure each Long and Short in separate comparable windows; test one major creative or packaging change at a time; reassess after the existing public-Long threshold; add the next genre only after the mystery preset and production checklist are stable. **Exit:** repeatable production quality and an audience response pattern sufficient to decide the next test. Subscriber or view targets are never engineering acceptance criteria.

### Immediate next tasks

Follow the [quality plan](QUALITY_PLAN.md): a two-to-three-week feature freeze while three to five pilot episodes are produced, benchmarked and tuned.

1. Run the Phase A private pilot and record which stages were live and which used fixtures or fallbacks.
2. Complete phone and headphone listening and real-provider QA before publishing.
3. Use M3's scoped lessons with real comparable data.

CI and the FFmpeg guard were added on 22 December 2026 (see [infrastructure](#infrastructure)).

Do not spend the next cycle adding generic SFX, hook templates or image count; the highest-value work is proving that characters, plot logic and genre direction survive into a real rendered episode.

## Fiction workflow target

**Content queue → Brief → Story options → Story direction → Preview → Fix or approve → Release.** Saved channel defaults fill non-essential fields; ask only for information that blocks a safe or coherent draft. A brief can also be split into a planned two- or three-part series (done 22 December 2026).

- **Brief.** Required: working title or idea, premise, genre and optional subgenre, audience, spoken and script language, tone and mood, length or `story_decides`, output, must-include and avoid lists, rights and originality declaration with sources if any. Optional: setting, period and region, main character, series and recurring characters, ending type (resolved, bittersweet, ambiguous, fair twist, intentional series cliffhanger), boundaries and intensity, exact lines to preserve. Long-only or Short-only output waits until release receipts and retries support it.
- **Story options.** Two or three concepts that differ in conflict, choice, point of view or reveal, each with premise, protagonist and goal, conflict and stakes, distinctness from recent episodes, emotional direction, opening question, payoff and risks. The chosen concept is saved so retries keep it. Concepts are generated with the ten newest buffered and archived premises as data and each shows its closest recent episode.
- **Outline, script and story review** as in the [creative guide](CREATIVE_GUIDE.md#original-fiction), reviewed before any paid image or voice generation.
- **Production, Long and Short, preview and approval** as in [operations](OPERATIONS.md#original-fiction); the approved version is the exact version released.

Target data contracts (episode content profile, Story Bible, scene and beat contract, fingerprints) are implemented as described in [architecture](ARCHITECTURE.md#original-fiction-story-bible-and-story-review). Future additions must stay additive, keep legacy fields optional and enter the correct fingerprint so a change invalidates only dependent outputs and old approvals.

## Audience learning

M3 is an editorial assistant, not a viral-topic selector.

- Collect for Longs and Shorts separately, within comparable genre, language, duration and launch windows: impressions and CTR, views and traffic source, first-30-second retention, average view duration and percentage, the retention curve with exit timestamps, returning viewers and subscribers, likes, comments and qualitative feedback, title and thumbnail versions, genre, subgenre, structure and opening type, review notes and production receipts. Never merge Shorts-feed performance with Long watch-hour analysis.
- **Observation → recommendation → approval:** record a timestamped observation with coverage; propose factors to inspect in script, shot, audio, title or thumbnail; the editor checks the preview and accepts, rejects or revises; an approved lesson is scoped by format, genre, language, category or preset and stores evidence IDs, rationale, fingerprint and revocation; future drafts use it only when the scope matches.
- Keep the existing thresholds (review around 15 public Longs, repeated comparable evidence). A retention dip is an observation, not proof of a cause; script, delivery, visuals, music, title promise, traffic source and audience all play a part.
- Example experiments, one hypothesis per comparable pilot: start with the clue rather than the protagonist; a quieter first line for phone comprehension; a different thumbnail focal point without more early exits; whether a standalone Short brings viewers to the Long; whether late music entry makes the first line clearer (two matched-level private cuts, the listener repeats the first line).
- Analytics comparisons use the same format, language, approximate duration and launch window, and include reach, CTR, opening retention, average percentage viewed, key scene exits and review notes.

### Success metrics

- **Engineering:** share of episodes reaching private preview without manual code repair; failed provider calls and successful retries; unnecessary paid requests on unchanged reruns; continuity defects per episode; voice and caption mismatches; cue delivery and skip rates with reasons; time and cost per approved Long and Short; stale-preview and duplicate-release incidents.
- **Creative:** a first-time listener can summarize premise and conflict; the opening promise is resolved; viewers follow the clue chain; voices are distinct and clear; shots add information or emotion; the Short works without the Long.
- **Channel:** CTR, first-30-second retention, average view duration and percentage, scene-level exits, returning viewers, subscribers per video and traffic source, Long-to-Short traffic, monetization eligibility and policy status. Use the first 10-15 public Longs as a learning cohort; never promise views, subscribers or revenue.

## Creator controls

Daily flow: **Queue → Brief → Direction → Preview → Fix or approve**, showing only input, format, audience, tone and review choice with saved defaults; advanced panels open on demand.

| Mode | Creator | Automation |
| --- | --- | --- |
| Auto | Sets the brief and stable defaults. | Chooses the best-fit plan and follows the release policy. |
| Guided | Compares openings, a voice sample and a representative scene. | Pins the choices and completes the episode. |
| Manual | Locks script, line, shot, soundtrack, effect or title. | Fills unlocked details and reports mismatches. |

Creative mode and publishing permission stay separate; Auto never skips required approval.

| Portal area | Normal controls | Advanced controls |
| --- | --- | --- |
| Channel | Language, audience, formats, brand kit, narrator, publishing mode. | Pronunciation dictionary, allowed assets, cost ceiling, variation preferences, series defaults. |
| Queue | Topic, sources, exact script or improve-my-draft. | Must-include, avoid, named characters, recurring motif, original media and credits. |
| Direction | Opening alternatives, story order, pacing, mood. | Scene purpose, speaker, pauses, camera, reference image, continuity notes. |
| Sound | Audio sample, music picker, effect density (Off, Light, Natural, Cinematic), silence. | Per-cue play, move, gain, replace, mute, voice-only playback. |
| Episode review | Long and Short player, jump to issue, A/B compare, approve a title. | Change log, cost, actual provider, reuse report, restore a prior draft, scene repair. |
| History | Recent similarities and releases. | Allow a repeated pattern, approve lessons, undo decisions. |

- **Override order:** channel defaults → format → series → episode → scene → line or cue. A lock stays effective at lower levels; unlocking first shows affected assets and likely cost. Each setting shows its source and **Reset to inherited**; **Keep for this episode** and **Make channel default** are separate actions. Rights, audience, channel identity and a started release cannot be overridden creatively.
- **Manual Actions:** the full direction lives in Drive; web dropdowns list eligible episodes, scenes, music and saved options; GitHub loads the same decisions by episode ID without dozens of new inputs. UI labels distinguish **Use saved** from **Automatic** for music.
- **Repair example:** select a mispronounced word in Scene 6, hear the correction, **Apply to this line**; the system shows the changed unit and timestamps. **Save to dictionary** is separate; other episodes and approved packages stay untouched.
- Proposed `state/creative_history.json`: channel-scoped compact summaries by episode ID, rebuildable from the archive, with active drafts read separately.
- Proposed plan fields beyond today's authored plan: `promise`, per-beat `intent`, `shot`, `music` and `protect_words`, plus `narrator` locks. Staged writes verify revision, source hash and asset checksums before switching the active reference; a second editor saving the same revision gets a diff and reload.
- **Resource reserves:** writing revisions, narration retakes, SFX and render time get separate estimates with an optional 10-20% reserve where the creator allows. Show base, reserve, estimated fresh requests and cache hits before a run, with paid requests separate. Retries carry allowance forward without re-adding reserve; headroom never exceeds the creator's spend limit, provider quota or Trial policy. When a reserve runs out, offer a saved take, a fallback or deferral, and record actual use and skipped work.
- **Variation follow-ups:** restoring previous drafts (Buffer → History) and **New variation** for one unlocked scene are done. Shot locks, the auto-repair pass and an audio-repeat check are done too.
- **Done 22 December 2026:** Auto, Guided and Manual creative modes in Channel settings (Guided requires a concept for fiction briefs and turns on portrait approval; Manual takes only final narration); story-profile fields show which values override the channel defaults with **Reset to channel default** and **Make channel default**; a pre-run estimate in the Workflow runner with an optional 10-20% reserve.
- **Rollout:** per-preset opt-in; run new planners read-only first; then Trial, Drive Preview, creator sign-off and limited production. Old drafts resume on their original plan. Rollback disables new planning while preserving receipts, checkpoints and approved assets.

The adaptive delivery estimated 50-84 active hours over 14 steps in seven phases (baseline 3-4, plan and cue editor 7-11, format writing 8-14, variation 5-9, performance and cut 12-20, portal and release 9-15, lessons and isolation 6-11), or 13-21 five-hour sessions. Use it as a reference for future estimates; live provider access, listening, publishing and analytics windows are extra elapsed time.

## Multiple channels

Today each installation serves one Drive root and one account. The target is one installation running several independent channels: each owner selects presets, controls queue and review policy and supplies account configuration, while stories, poetry, children's content and book narration share synthesis, timing and release services and each format owns its script and review rules.

| Profile section | Fields |
| --- | --- |
| Identity and storage | `schema_version`, stable `channel_id`, display name, expected YouTube channel ID, Drive root ID. |
| Content | Allowed presets, languages, category map, intake rules, default preset, per-episode override policy, rights basis. |
| Voice and art | Per-language narrator, cast presets, provider order, ratios, brand layout, fallbacks. |
| Runtime and output | Long and Short targets by preset, deliverables, subtitles, quality rules, release workflow. |
| Publishing | Time zone, optional local slot, Long interval, lead time, Short offset, based on successful receipts. |
| Review and audience | Preview approval by preset, audience declaration, required metadata, policy version, authorized editors, human handoff. |
| Operations | GitHub environment and credential references, provider budget, retry limits, permitted automation, asset retention. |

```yaml
schema_version: 1
channel_id: hindi-stories
youtube_channel_id: "<configured YouTube channel ID>"
storage_root_id: "<configured Drive folder ID>"
environment: hindi-stories-private
default_preset: original_story
allowed_presets: [original_story, poetry]
languages: [hi]
audience: general
publishing: {long_interval_hours: 48, long_lead_hours: 48, short_delay_hours: 12, slot_timezone: Asia/Kolkata, slot_local_time: "18:00"}
review: {require_preview_approval: true}
```

- An episode records the preset version, rights basis, language, audience decision and non-secret profile fingerprint. Channel selection is explicit at dispatch, in the dashboard and in each worker request; unknown channels and account mismatches are rejected before writes. Credentials live in channel-specific [GitHub environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments).
- Presets: book narration (identity, edition, excerpts, rights, claim tracing); original story (premise and rights, cast, disclosure, continuity); poetry (cleared text, line breaks, rhythm, silence, line-aligned captions); children's story (named age range, vocabulary, human sign-off, reviewed [audience setting](https://support.google.com/youtube/answer/9527654) checked on the uploaded video via [`selfDeclaredMadeForKids`](https://developers.google.com/youtube/data/reference/rest/v3/videos#status.selfDeclaredMadeForKids)); other formats start from a generic intake and prove output with private fixtures.
- Pipeline: intake resolves a channel context; drafting produces a common episode contract bound to profile and preset versions; production partitions caches by channel and asset inputs (cross-channel sharing needs a rights record); approval binds channel, assets, audience, title and metadata and compares the authenticated YouTube identity; learning uses that channel's credentials, lessons and calendar.
- One Drive root per channel with its own state, buffer, archive, trials, pilots, caches and previews; channel-specific concurrency; channel IDs in outputs; dashboard permission checks against the same ID.

Delivery order: (1) finish module boundaries and add fixtures for the existing profile and a second test channel; (2) run the legacy channel through a default profile adapter with a rollback switch; (3) add a second private story channel and verify isolation with the same episode ID, account mismatch, missing credentials, retries and scheduling; (4) add poetry and kids presets with cleared texts, exact captions and audience review; (5) route workflows from a validated channel list with a read-only status view; (6) migrate historical data only if needed, with inventories, checksums and count comparisons and no re-uploads. Acceptance: two isolated channels with the same episode ID, unchanged FolioCase behavior, rejected wrong accounts and cross-channel approvals, independent month-boundary scheduling, private fixtures for each format and one new preset added through the interfaces.

## Portal

| Delivery | Scope | State |
| --- | --- | --- |
| Regression baseline | Python and web checks; replay prompt, voice and approval fixtures; Actions inputs match the portal. | Done |
| Channel settings | Identity, theme, narrator, art guidance, YouTube defaults, release mode, cadence and fiction defaults in `brand.json`, preserving unknown fields and rejecting stale saves. | Done |
| Episode library | Buffer, archive, trials and history with scripts, reports, receipts, previews and media; read-only archive and trials; exact-code release. | Done |
| Actions console | Dispatch, history, steps, cancel, retry, enable and disable, validated against allow-listed workflows. | Done |
| Configurable formats | Authored story, poetry, kids and custom; presets; briefs; fiction profiles and story review. | Done |
| Live rollout | Connect each Drive and YouTube account, run a private preview, inspect both formats and metadata, approve a release deliberately, compare receipts with published results. | Per installation |

Episode-targeted Actions resolve the requested episode before voice or image work and pass it through preflight, voice jobs and rendering; production and Drive Preview share render stages; Trial stays isolated; the portal loads episode IDs, scene numbers and approval choices from Drive, and a blank scene runs the whole trial or refreshes all art.

## Infrastructure

- **CI test workflow:** done (`.github/workflows/tests.yml`): the Python suite with FFmpeg, fonts and eSpeak NG from apt on `ubuntu-latest`, both launchers, and the portal's tests, typecheck, lint and build on every push and pull request.
- **FFmpeg version guard:** done: encoded media tests skip with the reason on FFmpeg older than 6.0, and M2 stops early with a readable error.
- Record the private fiction pilot results in [status](STATUS.md#original-fiction) and update the deployment checklist with the observed credentials and provider requirements.

## Series follow-ups

Done 22 December 2026: the portal **Series** page (cast and portraits with approve, replace and retire; world and rules; episodes), an optional portrait-approval hold for later episodes, an optional Shorts playlist, Short-to-Long and previous-episode links, recurring locations and continuity rules carried between episodes, and a previously-on recap for later episodes. *Next:* a live series release to confirm playlists and links in Studio.

## Sound follow-ups

The [dynamic on-demand SFX specification](dynamic-sfx-spec.md) is implemented: described custom cues resolve from the Drive cache, built-in sounds, Freesound CC0 and paid ElevenLabs generation. *Next:* listen to a preview with custom sounds and confirm the licences in the asset list.

## Deferred

- Folklore, “what if?” stories, documentaries and viewer-choice episodes until both editorial pilots have results.
- Character animation, complex motion and automatic lip-sync, each needing provider evaluation, a cost model and acceptance tests. A layered 2.5D prototype exists for one scene ([operations](OPERATIONS.md#layered-25d-prototype)). The per-channel and per-episode video style is in [video style](VIDEO_STYLE.md): image or 2.5D depth parallax with parallel render shards is implemented (phases 1–3); layered characters (phases 4–7) follow that document's phases after the pilot's verdict.
- Long-only, Short-only and other duration profiles until they have their own receipts, review rules, scheduling and retry tests.
- New capabilities such as screen-recording ingest or multi-camera sync, added as tested modules.
- An automated director and a cached `production_plan.json` for books once enough comparable evidence exists.

### Implementation references

- Audio-first storyboards with word timestamps and beat-level asset planning for SFX cues: [prajwal-y/video_explainer](https://github.com/prajwal-y/video_explainer).
- Low-resolution previews, per-beat narration caching, scene-level rerenders, match cuts and continuity: [joaopauloschuler/schu-video-generator](https://github.com/joaopauloschuler/schu-video-generator).
- Timestamped ElevenLabs narration, local Piper beside Edge, ElevenLabs SFX and FFmpeg transitions: [sharmiladevi888/full-automation](https://github.com/sharmiladevi888/full-automation).
