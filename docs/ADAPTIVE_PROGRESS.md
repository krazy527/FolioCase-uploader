# Adaptive production progress

Follow the [delivery order](ADAPTIVE_VIDEO_PRODUCTION_PLAN.md#11-delivery-order). Keep test media private. Preserve previous preview receipts, release locks and provider checkpoints.

## Resume

Check the working tree before editing. The first local implementation covers the 14 delivery steps to the extent listed below. Next acceptance work is a real private pilot with the selected narrator and channel artwork. Keep existing approved releases and old Trial snapshots untouched. Listen to both cassette mixes on a phone and headphones before editorial sign-off.

| Step | Work | State |
| --- | --- | --- |
| 1 | Three baseline fixtures, private Long and Short, replay and release checks | Passed locally |
| 2 | Versioned plan, profile selection, locks and anchors | Passed locally for opt-in authored scripts |
| 3 | Authored cue editor and two Hindi mixes | Local render passed, listening pending |
| 4 | Format routing and writing | Local tests passed with simulated providers |
| 5 | Format review and M3 refill | Local tests passed |
| 6 | History and near duplicates | Opening, ending, first frame prompt, title and repeated scene checks added |
| 7 | Alternate selection and pinned retries | Tested with brief writer fixtures |
| 8 | Voice retakes | Channel dictionary, per-occurrence corrections, caption timing and selective voice cache changes tested |
| 9 | Visual continuity | Recurring setting and same-action references added |
| 10 | Sound edits and timeline repair | Adjustable gain, mute, optional tail trim and opt-in Short composition tested |
| 11 | Portal comparison and usage | Trial comparison, saved production copies, timed playback, scorecard and job receipts added |
| 12 | Actions parity and release recovery | Local dispatch checks, stale preview rejection and saved-ID recovery passed |
| 13 | Scoped lessons | M3 suggestions, signed-in approval, fingerprint parity, scope and revocation tested |
| 14 | Preset wizard and isolation | Preset creation, selection, new versions, removal and two simulated roots tested |

## Local checks on 18 December 2026

- The full suite with `FOLIOCASE_ADAPTIVE_PREVIEW=1` passed 241 tests and 68 subtests, including all four offline media tests. After adding the decimal and compound-word regression, the default `PYTHONPATH=src python -m pytest -q` passed 238 tests and 68 subtests. Its four skips are the opt-in media checks. These runs overlap.
- Both Python entry points accepted `--help`. The packaging, P0 production, Trial mode and channel portal suites passed 44 tests and 3 subtests. These cover exact preview selection, release retries, saved video IDs and release order.
- The web suite passed 61 tests. TypeScript, ESLint and the production build passed. The comparison tests used a simulated Drive, including a mid-copy checksum change, partial retry, foreign folder, changed video and playback position switching.
- A local Hindi voice check put `AI` in the original line and `एआई` in the spoken version. The two WAVs measured 5.706 s and 5.690 s and had different decoded audio hashes. The script and other voice tracks matched. The local files are `output/trials/adaptive/pronunciation/{original.wav,dictionary.wav,receipt.json}`. This manual check uses eSpeak NG. Listen with the intended channel voice before approving.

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

For a locked authored episode, choose a word occurrence in **Buffer → Pronunciation**. A local browser voice can audition the spelling when available. Use a Drive Preview to hear the production voice.

- **Apply to this occurrence** edits the draft. Save the episode to change the selected occurrence and invalidate its preview. This override takes priority over the draft’s dictionary. Remove it to restore the previous reading and reuse its cached track when available.
- **Save to dictionary for future drafts** writes a new rule to the active channel without editing the current episode. Use **Channel settings → Voice & art → Pronunciation dictionary** to add, revise or remove rules. Save channel settings after editing. A rule applies to one language code. For example, `hi` and `hi-IN` are independent. Uppercase and lowercase variants of the same word share an entry.
- Drive stores up to 100 entries in `state/brand.json` under `content.pronunciation_dictionary`. Each contains a language, word and one-word reading, for example `{"language":"hi","word":"AI","say":"एआई"}`. Both spellings allow letters, marks and numbers up to 60 characters. The one-word limit preserves word timing. A rule for `10` also matches `“10!”`. It leaves `1.0`, `1/0` and `1-0` alone.
- M1 and new Trial drafts copy only matching readings into each scene. Long, standalone Short excerpts and cinematic dialogue use these saved readings. Captions, pause markers and sound cues keep the original words. Already buffered episodes, Trial snapshots and approvals retain their previous settings. Fixed channel greetings and closing calls to action remain separate from scene narration.

Enter a recurring setting once and reuse it from the scene dropdown. Fictional continuous action can request the previous frame in the same chapter when the provider supports it. Other formats keep the text description. Existing visual reference, portrait and shared image limits apply.

## Short and review workflow

- For a brief, **Compose a standalone Short** asks the writer to select two or three distinct scenes in order. The cut uses exact full sentences from the selected script, 36–78 words in total. If the opening changes or the excerpts fail validation, the Short reuses the opening. The option defaults to off because a separate cut can require two or three additional voice takes.
- In **Buffer**, adjust each directed sound's level, mute it or allow a shorter tail before a protected word. Saving a change makes the old preview ineligible for approval. Run **M2 → Drive Preview** for the same episode. The saved approval still goes through the production fingerprint and media checks.
- In **Episodes → Preview**, inspect requested effects, skip reasons and review questions. Use the timestamp button to listen from one second before a mixed effect. Private trials can compare two existing renders belonging to the same episode. Reports show up to 12 recent job receipts with media attempts, cache hits and runner time. Billing amounts require provider records.

### Save a production comparison

1. Before changing the mix or regenerating a preview, open **Episodes → In production → Preview → Keep this version before rerendering**. Choose **Save comparison copy**. The operation uses additional Drive storage. It copies both cuts plus available thumbnail and timing boards into `buffer/<episode>/preview_versions/<preview hash>/`.
2. Wait for the saved confirmation before running M2 again. A retry reuses files with matching checksums. An incomplete or modified copy cannot play through the comparison API. If a copy fails, retry while the current version is still available. Partial files may remain in Drive.
3. After the new preview finishes, reopen the episode and select the earlier version under **Compare another private render**. Use **Play from the current Long position** to hear the saved Long at the same timestamp. Switching playback pauses the other players. The Shorts work the same way. This compares elapsed time, so a change in pacing can move the corresponding words. Changing the comparison clears the scheduling checkbox. Saved comparisons stay available when the episode folder moves into the archive. Existing Trial comparisons continue using `trials/<episode>/renders/`.
4. The saved copy is for playback only. Its `comparison.json` lists the copied files and checksums. It cannot restore an old script or approve an upload. Only the current production manifest can supply release choices. There is no automatic copy or cleanup.

## Presets and feedback

1. Open **Channel settings → Creative presets**. Choose a base, name, structure and review question. For example, create *Letters from home* with Custom narration and a greeting, memory and sign-off. The portal creates `state/creative_presets.json` on first save. A preset can reuse the existing media tools. It cannot add a new renderer or remove audience, rights or source requirements.
2. Select the preset in **Content queue**. The server looks up the saved version under the active Drive root. It copies the snapshot into the queue entry. Revisions and removal affect future selections. Older entries retain the version they used. Authored text bypasses writing instructions. The extra review question appears in the preview scorecard.
3. M3 groups comparable observations by format, language, category and duration. In **Content queue → Editorial lessons**, select a repeated finding or supply supporting episode IDs. Add an instruction and rationale. Only an explicit editor approval activates the rule. A custom preset uses its own lesson scope. Editing the signed content breaks the approval fingerprint. Revoking a lesson affects future drafts. Retries retain the rules saved at the original writing checkpoint.
4. Two test roots use the same episode ID and independent state, preset lookups, lesson files and writing checkpoints. These tests use simulated Drive and provider boundaries. Each deployment still uses its own configured Drive root and credentials.

## Remaining acceptance work

The samples verify media timing and reuse. They do not measure artistic quality or guarantee that a human listener understands the final mix. Live Drive and Actions runs, production voice and image providers, channel-specific rendering, YouTube uploads and the analytics observation window remain unverified. Review generated factual narration against the supplied evidence. The automated check verifies an excerpt match at outline time.

The current variation report covers text and frame prompts. Rendered image and sound similarity, full manual shot locking, previous draft restoration and resource reserves beyond the existing image pool are still follow-up work. Use the detailed [acceptance checklist](ADAPTIVE_VIDEO_PRODUCTION_PLAN.md#12-acceptance-tests) to track broader rollout goals.
