# Original fiction progress

Tracks the [storytelling roadmap](FOLIOCASE_FUTURE_STORYTELLING_ROADMAP.md). **Resume at Phase A**, the private pilot with the real writing, voice and image providers. Use the [operations guide](OPERATIONS.md#original-fiction) for creator steps, [architecture](ARCHITECTURE.md#original-fiction-story-bible-and-story-review) for the data fields and [module guide](MODULE_GUIDE.md) for code and tests.

## Status on 18 December 2026

| Phase | Work | State |
| --- | --- | --- |
| A | Real private pilot with production narrator and artwork | Not run. Needs live Drive, paid providers and human listening. Runbook below |
| B | Genre profile, Mystery / Thriller / Suspense preset, channel defaults | Implemented, tested locally |
| C | Story Bible, structured scenes, dialogue turns, shot plans | Implemented, tested locally with the 5-scene pilot fixture |
| D | Mystery evaluator, plot similarity, editor story gate | Implemented, tested locally |
| E | Character and visual handoff | Wired into the existing portrait, setting and shot pipeline. Frame similarity added. Not rendered with a production image provider |
| F | Independent fiction Short | Draft and voice-track tests passed. The adapted fixture also rendered as a 34.88-second local Short |
| G | Audio and caption QA | Loudness, true peak, caption coverage and asset licences recorded. Phone and headphone listening pending |
| H | M3 for fiction | Cohorts, genre scope, scene-mapped drops, retention, optional subscriber change and genre lessons tested with simulated analytics |
| I | Public pilot | Not started. Requires A and G |

## Creator decisions

- Channel defaults and versioned presets fill the fiction profile. Picking a concept and requesting an adapted Short are optional.
- M1 auto-generates the outline, Story Bible, narration and creative directions from a brief. The signed-in editor approves the production story in Buffer before artwork. Similarity flags need a decision and a blocked story needs a revised submission.
- M1 and M2 handle artwork, performance, mixing and both cuts. The creator reviews the exact preview for release. The current portal has this workflow and episode controls. Separate Auto, Guided and Manual switches are still proposed.

A dialogue line joined to narrator words without a space, for example by a dash, cannot become its own speaker beat. Brief mode sends it back to the writer. Authored text keeps it with the narrator, records `unvoiced_line_ids` and shows a story review suggestion.

Authored episodes may supply `story_bible` and per-scene metadata as JSON in the intake. The spoken text stays exactly as submitted. Dialogue voices need Hindi, single-paragraph narration and no locked sound directions. Otherwise the narrator reads every line and the draft records `dialogue_voice_note`.

## Data added

- `content_submission.story_profile`: `schema_version`, `genre`, `subgenre`, `tone`, `mood`, `audience_profile`, `visual_style`, `intensity`, `ending_type`, `delivery`, `series_id`, `recurring_character_ids`, bounded text fields and `originality_declared`. Validated by `channel/story_profile.py` and `web/lib/story-profile.ts`.
- `content_submission.selected_concept` (brief) or `story_bible` plus scene metadata (authored).
- `script.story_bible`: premise, world and locations, characters (role, `age_band`, `appearance_lock`, wardrobe, goal, knowledge boundaries, optional voice), relationships, props, timeline, setups, continuity rules and, for mysteries, central question, stakes, clues with evidence, reveal, payoff and spoiler terms.
- Scene fields: `location_id`, `time_id`, `character_ids`, `prop_ids`, `character_states`, `dialogue_turns` with stable `line_id`, `shot_plan`, `setup_ids`, `payoff_ids`, `mood`, derived `continuity_notes`.
- `script.short_plan` for an adapted standalone Short with hook, context, conflict, optional turn and payoff.
- `content_profile.genre`, `subgenre`, `tone`, `audience_profile`, `visual_style`, `series_id`. History, observations and lessons use these.
- `episode.story_review` and `buffer/<episode>/story_decision.json`.
- Observations: `cut`, `genre`, `subgenre`, landmark `scene_id`/`beat_id`, `first_30s_retention`, `subscribers`. Short rows use `short:<video>:<window>` keys. Long keys are unchanged.
- Lessons: optional `genre`. It is signed only when present, so existing approvals keep their fingerprints.

## Local checks

Run with Python 3.11, a current FFmpeg and the web dependencies described in [testing](TESTING.md#environment).

```sh
PYTHONPATH=src python -m pytest -q tests/test_story_fiction.py tests/test_story_analytics.py tests/test_production_qa.py
PYTHONPATH=src python -m pytest -q
npm --prefix web test && npm --prefix web run typecheck && npm --prefix web run lint && npm --prefix web run build
```

- On Python 3.11 and FFmpeg 7.0.2, the full suite with `FOLIOCASE_ADAPTIVE_PREVIEW=1` passed 284 tests and 68 subtests. This includes all four opt-in adaptive media checks. The older FFmpeg 4.4 run had eight encoded-test failures due to missing render features. See the [FFmpeg compatibility notes](TESTING.md#ffmpeg).
- The portal recheck on Node 20.20.2 passed 68 tests, TypeScript, ESLint and the production build.
- The local *Aakhri Chitthi* fixture rendered both cuts with eSpeak NG Hindi and local placeholder artwork. The Long ran 128.60 s with 12 shots and 46 in-bounds captions. It measured −19.5 LUFS and −1.1 dBTP without an audio warning. The adapted four-beat Short ran 34.88 s with 10 shots. It measured −18.0 LUFS and −0.8 dBTP, above the −1.0 dBTP target, and recorded `true_peak_above_ceiling`. Both decoded with ordered shot times and no prolonged black frames or silence. The Long used synthesized ambience and placed zero SFX. Recheck the mix with real voices and music in the pilot.
- This checkout's sample files are under `output/trials/adaptive/story-fiction-doc-check/`. The folder includes `final_video.mp4`, `final_short.mp4`, `captions.srt`, both timed storyboards and `receipt.json`.
- Provider requests and paid spend for these checks were zero. See [status](STATUS.md#local-verification) for the full regression result.

The pilot fixture `tests/fixtures/story_pilot.json` is a simulated writer response for an illustrative *Aakhri Chitthi* story. Rewrite and originality-check it before any production use.

## Phase A pilot runbook

Follow the [private fiction pilot runbook](TESTING.md#private-fiction-pilot). Save the production episode ID, preview fingerprint, actual providers, fallbacks and receipts in the [pilot review record](TESTING.md#pilot-review-record). The exit is one creator-reviewed private Long and Short with the intended voice, artwork and intelligible sound.

## Remaining acceptance work

- Live Drive, Actions, production narrator and image provider, and the YouTube caption path have not been exercised.
- Character voices are cast from the Hindi voice catalog by role, age and style. Confirm continuity across Long, Short and pickups with the production provider. Adapted Short lines use the narrator.
- Concept distinctness is the model's claim. Plot similarity compares wording of premise, conflict, reveal, ending and scene order, plus shared cast names. It does not detect paraphrased plots.
- Frame similarity compares rendered artwork assets with a 64-bit difference hash. It does not judge faces or wardrobe.
- Character reference portraits are generated by the existing pipeline. There is no separate portrait approval step yet. The story approval happens before them.
- The first-week sync now also fetches Short watch time and retention, up to two extra Analytics calls per public Short. All Longs are fetched before any Short so the shared time budget does not reduce Long coverage.
- Returning viewers are not available from the Analytics API queries used here. Subscriber change is collected by a separate optional query; a rejection is logged and does not affect other analytics.

## Rollback

New fiction episodes opt in through `content_submission.story_profile`. To pause the rollout, stop adding profiled entries and leave pending fiction drafts held before artwork. Retain their Drive files and versioned preset snapshots so they can be resumed later. Disabling a genre changes validation for saved entries that still reference it. A code rollback should account for pending profiled entries before resuming scheduled M1 runs.
