# Adaptive production progress

Follow the [delivery order](ADAPTIVE_VIDEO_PRODUCTION_PLAN.md#11-delivery-order). Keep test media private. Preserve previous preview receipts, release locks and provider checkpoints.

## Resume

Check the working tree before editing. Continue with scoped lessons and preset creation. The two cassette mixes still need human listening.

| Step | Work | State |
| --- | --- | --- |
| 1 | Three baseline fixtures, private Long and Short, replay and release checks | Passed locally |
| 2 | Versioned plan, profile selection, locks and anchors | Passed locally for opt-in authored scripts |
| 3 | Authored cue editor and two Hindi mixes | Local render passed, listening pending |
| 4 | Format routing and writing | Local tests passed with simulated providers |
| 5 | Format review and M3 refill | Local tests passed |
| 6 | History and near duplicates | Opening, ending, first frame prompt, title and repeated scene checks added |
| 7 | Alternate selection and pinned retries | Tested with brief writer fixtures |
| 8 | Voice retakes | One-word pronunciation corrections and scene cache tests passed |
| 9 | Visual continuity | Recurring setting and same-action references added |
| 10 | Sound edits and timeline repair | Adjustable gain, mute and optional tail trim tested |
| 11 | Portal comparison and usage | Trial comparison, timed playback and job receipts added |
| 12 | Actions parity and release recovery | Edit invalidation added, complete suite to rerun |
| 13 | Scoped lessons | Pending |
| 14 | Preset wizard and isolation | Pending |

## Baseline

Use Python dependencies, FFmpeg, FFprobe, eSpeak NG with Hindi data and Noto Sans Devanagari. Set `FOLIOCASE_TEST_HINDI_FONTS` to the Noto directory if needed.

```sh
PYTHONPATH=src FOLIOCASE_ADAPTIVE_PREVIEW=1 python -m pytest -q tests/test_adaptive_preview.py
PYTHONPATH=src python -m pytest -q tests/test_episode_packaging.py tests/test_p0_production.py
```

Local results are under `output/trials/adaptive/<sample>/{original,replay}/`. Each contains `final_video.mp4`, `final_short.mp4`, both timing boards and `receipt.json` with the script, asset hashes, checks and reviewer scorecard. The book uses the existing generated-format packaging fixture. The two authored inputs live in `tests/fixtures/adaptive.json`. No model or publishing request is made. These short technical samples use local card artwork and synthetic speech. A listening review remains separate.

| Sample | Long seconds | Short seconds | Replay hits | Fresh on replay |
| --- | ---: | ---: | ---: | ---: |
| book | 14.39 | 15.95 | 5 | 0 |
| cassette | 26.72 | 27.78 | 5 | 0 |
| poem | 12.08 | 13.17 | 5 | 0 |

All three matched on script, source hashes, media checks and scorecard. No prolonged black frames or silence were detected. Paid spend was zero. The packaging and production suites passed 26 tests and 3 subtests, covering preview approval, saved upload IDs and release order.

## Authored direction

In Content queue → Add an authored episode, select **Lock spoken text after submission and direct scene sounds**. Select a spoken word and its occurrence, effect, offset and duration. Protect a word to reserve space for every occurrence. A scene can mute its directed effects without losing the selections. The first version supports up to 12 choices per scene, with 9 local sounds. Existing mix budgets still apply.

M1 saves the active version inside `episode.json` with a readable `production_plan.json` copy. The copy alone does not change the edit. M2 checks the original text hashes, profile and anchors before rendering. Use Buffer to revise sounds and regenerate Drive Preview. Changes invalidate previous preview selection. Existing Trial folders keep their independent snapshot. Legacy submissions without directions keep their existing edit behavior.

For the offline A/B test, compare `cassette/original` to `cassette/with-cue`. The glass clink starts at 15.90 s in Long and 15.73 s in Short. It lasts 0.325 s. Both cuts reported it used. The source text, voice and artwork hashes matched and the second mix made zero fresh voice or artwork requests. Listen for both occurrences of “रानी” before sign-off. One early attempt skipped the effect because the comma pause competed with a sentence boundary. The protection check now accepts an additional measured boundary only when longer pauses resolve every sentence and agree with prior matches.

Test the plan and portal with `PYTHONPATH=src python -m pytest -q tests/test_production_plan.py tests/test_channel_portal.py` and `npm --prefix web test`. Live Drive, paid voices, approval and YouTube publishing have not been exercised.

## Format routing

Choose final narration or a writing brief from Content queue. A brief uses the channel's Hindi or English setting. M1 and Trial share the same writer with separate provider policies. The `format_outline` and `format_script` passes reuse the existing writing checkpoint. Generated and creator-supplied non-book episodes require private review. Explainers need a source reference and excerpt. Each generated outline beat must cite an exact passage. Check factual support against the final narration during human review.

The book path keeps the existing stages. M3 skips book refill for non-book channels and older creator-only queues without a preset. Run `tests/test_format_draft.py` for routing, source validation, retries, review questions and refill checks.

## Variation, pronunciation and picture

For new non-book episodes, Buffer → Writing decisions shows the initial outline, evidence, opening choice and matched passages. Similarity uses normalized words and the first frame prompt, with up to ten buffered and ten published scripts. It does not measure rendered pixel or audio similarity. Brief writers supply the alternate in the same writing pass. Retries retain the selected opening. The queue supports an intentional refrain and a choice of primary or alternate.

For a locked authored episode, choose a word occurrence in Buffer → Pronunciation. A local browser voice can audition the spelling when available. The production voice still needs Drive Preview. Saving changes one scene's synthesis input and preserves caption spelling. The current dictionary is per scene. The original speech cache remains available when a correction is removed.

Enter a recurring setting once and reuse it from the scene dropdown. Fictional continuous action can request the previous frame in the same chapter when the provider supports it. Other formats keep the text description. Existing visual reference, portrait and shared image limits apply.
