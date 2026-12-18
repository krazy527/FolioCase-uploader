# Original fiction progress

Tracks the [storytelling roadmap](FOLIOCASE_FUTURE_STORYTELLING_ROADMAP.md). Builds on the [adaptive foundation](ADAPTIVE_PROGRESS.md) without replacing it. Queue entries without a story profile keep their previous prompts, checkpoints, drafts and preview fingerprints.

## Status on 18 December 2026

| Phase | Work | State |
| --- | --- | --- |
| A | Real private pilot with production narrator and artwork | Not run. Needs live Drive, paid providers and human listening. Runbook below |
| B | Genre profile, Mystery / Thriller / Suspense preset, channel defaults | Implemented, tested locally |
| C | Story Bible, structured scenes, dialogue turns, shot plans | Implemented, tested locally with the 5-scene pilot fixture |
| D | Mystery evaluator, plot similarity, editor story gate | Implemented, tested locally |
| E | Character and visual handoff | Wired into the existing portrait, setting and shot pipeline. Frame similarity added. Not rendered with a production image provider |
| F | Independent fiction Short | Implemented, tested at draft and voice-track level. Encoded render not run on this machine |
| G | Audio and caption QA | Loudness, true peak, caption coverage and asset licences recorded. Phone and headphone listening pending |
| H | M3 for fiction | Long and Short cohorts, genre scope, scene-mapped drops, first-30-second retention, optional subscriber change, genre lessons |
| I | Public pilot | Not started. Requires A and G |

## How the workflow runs

1. **Channel settings → Content.** Pick a default fiction genre, tone and audience. Intake copies them into each episode. Changing them later does not alter queued episodes.
2. **Channel settings → Creative presets.** *Start from the Mystery / Thriller / Suspense template* creates an ordinary versioned preset with `genre` pinned. Genre presets must build on Original story. An episode using it must choose the same genre.
3. **Content queue → Add an authored episode or writing brief.** For Original story, tick *Use a genre story profile*. Fill genre, subgenre, tone, mood, audience, intensity, ending, length and optional boundaries, then confirm originality. Only Mystery / Thriller / Suspense is enabled. Other genres are listed in `story_catalog.json` with `enabled: false` until their writer instructions, review questions and acceptance fixture exist.
4. **Story concepts (brief mode).** *Propose 2–3 story concepts* calls the ideation endpoint in fiction mode with `GEMINI_IDEATION_API_KEY`. The chosen concept is saved in the queue entry as `selected_concept`. It is part of the writing prompt, so retries keep its direction.
5. **M1 writing.** The outline pass also returns the Story Bible and per-scene location, cast, intention, turn and next question. The script pass returns dialogue turns copied from the narration, shot plans with a stated purpose, character states, props and exact clue evidence. Invalid IDs, missing clue evidence or a reveal that uses clues the viewer has not received make the validator reject the response, so the writer revises it.
6. **Story gate.** M1 saves the draft with `story_review` and stops before paid artwork. In **Buffer → Story review**, read the cast, clue chain, findings and genre questions, decide every similarity flag (*Distinct enough* or, for the same series ID, *Intentional series callback*) and approve. This writes `story_decision.json` bound to `review_sha256`. The next M1 run generates artwork. Blocked reviews cannot be approved. Resubmit the episode instead. While a story waits, M1 keeps its saved draft and moves on to the next eligible queue entry, the same way it treats an editorial hold.
7. **M2 Drive Preview.** Characters reach portrait references and image prompts, locations become recurring settings, dialogue turns become speaker beats for Hindi episodes, and planned shots become timed shot intents. The preview adds genre questions, a continuity item with missing planned actions, frame similarity, caption coverage, loudness, true peak and asset licences. Loudness is measured in a separate audio-only FFmpeg pass for every preview. If that pass fails, the preview records `loudness_unmeasured` and continues.
8. **Approval and release** are unchanged: exact preview approval, saved YouTube IDs, Long before Short.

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

Run on this checkout with Python 3.11, FFmpeg 4.4 and Node 22:

```sh
PYTHONPATH=src python -m pytest -q tests/test_story_fiction.py tests/test_story_analytics.py tests/test_production_qa.py
PYTHONPATH=src python -m pytest -q
npm --prefix web test && npm --prefix web run typecheck && npm --prefix web run lint
```

- New Python tests: 42 passed (29 story, 8 analytics, 5 QA).
- Full default suite: 271 passed, 5 skipped, 8 failed. The 8 failures are the encoded-media tests. They fail on this machine before and after these changes because FFmpeg 4.4 lacks `alimiter latency`. CI installs a newer FFmpeg. Run them there before merging.
- Both entry points accept `--help`.
- Web: 68 tests passed. TypeScript, ESLint and the production build passed.
- No model, Drive, YouTube or paid provider request was made. Spend: zero.

The pilot fixture `tests/fixtures/story_pilot.json` is a simulated writer response for an illustrative *Aakhri Chitthi* story. Rewrite and originality-check it before any production use.

## Phase A pilot runbook

1. Choose and record the narrator voice and character casting (`ELEVENLABS_CAST_VOICE_IDS` or the Edge/Indic catalog) and the channel visual style.
2. Add one original mystery brief with a story profile. Use M1 Trial first. Record which stages used live providers and which used fallbacks.
3. Approve the story in Buffer. Run M1 production for artwork, then M2 Drive Preview.
4. Check the preview: story questions, continuity, missing actions, similar frames, caption coverage, loudness, true peak and licences.
5. Listen to audio only, then watch muted with captions, then full playback, on phone speakers and on headphones. Review the Long and the Short separately. Save timestamp, severity, scene or beat, and owner for every defect.
6. Do not publish to complete this phase.

## Remaining acceptance work

- Live Drive, Actions, production narrator and image provider, and the YouTube caption path have not been exercised.
- Character voices are cast from the Hindi voice catalog by role, age and style. Confirm continuity across Long, Short and pickups with the production provider. Adapted Short lines use the narrator.
- Concept distinctness is the model's claim. Plot similarity compares wording of premise, conflict, reveal, ending and scene order, plus shared cast names. It does not detect paraphrased plots.
- Frame similarity compares rendered artwork assets with a 64-bit difference hash. It does not judge faces or wardrobe.
- Character reference portraits are generated by the existing pipeline. There is no separate portrait approval step yet. The story approval happens before them.
- The first-week sync now also fetches Short watch time and retention, up to two extra Analytics calls per public Short. All Longs are fetched before any Short so the shared time budget does not reduce Long coverage.
- Returning viewers are not available from the Analytics API queries used here. Subscriber change is collected by a separate optional query; a rejection is logged and does not affect other analytics.
- Update README and the deployment notes only after the live pilot is accepted.

## Rollback

All changes are additive and opt-in by `story_profile`. To stop new fiction drafts, remove the story profile option from intake or set every genre to `enabled: false` in both catalogs. Existing story episodes can be removed from the queue. Book and non-story episodes need no action. Observation files tolerate the extra fields, and lessons without `genre` keep their fingerprints.
