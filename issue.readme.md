# M1 script-generation failure: `ep_book_009_p1`

**Status:** Root cause identified; fix validated locally and merged (152 tests pass, 7 skipped). A later live M1 `prod`/`report` run on `main` (`49331097002`, sha `9d50edd`) completed successfully.  
**Run:** `49269085729` · job `build-buffer` (`151582390009`)  
**Reported episode:** `ep_book_009_p1` — *Never Split the Difference*  
**Mode in run log:** `prod`, editorial review mode `report`

## What actually happened

The job failed before `editorial_review` started. Although it selected the episode ID,
the log shows M1 generating a new 20-scene script: it completed an outline, generated
scenes 1-9, then failed while validating the second-half response. Thus the previous
description of a saved 16-scene draft, `enforce` mode, and an unavailable editorial
review was incorrect for this run. The job log explicitly shows
`FOLIOCASE_EDITORIAL_REVIEW: report`.

The cost receipt entries are multiple outline/scene-generation attempts, not repeated
editorial reviews. The job exited with code 1 before the script was returned to `main`
and written as a new `episode.json`. This run itself therefore does not establish that
an editorial-review 24-hour hold was created.

## Evidence from the run log

| Pass/provider | Reported outcome |
| --- | --- |
| Outline — OpenAI `gpt-6.2-sol` | 1,578 input / 2,400 output tokens; local validation failed with `ValueError`. |
| Outline — Gemini `gemini-3.5-flash-lite` | HTTP 503. |
| Outline — Gemini `gemini-3.1-flash-lite` | First response failed validation; retry succeeded and produced the Standard, 20-scene plan. |
| First half — Gemini `gemini-3.1-flash-lite` | The run progressed to the second half after this pass. |
| Second half — Gemini `gemini-3.5-flash-lite` | Response failed validation with `KeyError`. |
| Second half — Gemini `gemini-3.1-flash-lite` | Response failed validation with `TypeError`; retry failed the same way. |

The final traceback is specific:

```text
File "src/m1_write_buffer.py", line 859, in scene_list
    scenes = result["scenes"]
TypeError: list indices must be integers or slices, not str
```

The second-half validator expected an object shaped like `{"scenes": [...]}`, but the
provider returned a JSON array of scenes. The code indexed the array with `"scenes"`,
causing the `TypeError`. The 503s were transient provider failures; fallback continued
past them. The outline's initial validation failure also recovered on retry.

The OpenAI outline output count is exactly 2,400 tokens, which is the configured cap
for that outline request. It may have hit the output limit, but the available log only
reported `ValueError`; the incomplete-response reason was not recorded. This was a
recoverable outline failure, separate from the fatal second-half shape mismatch.

## Fix applied

- The second-half scene response now accepts either the expected object or a bare JSON
  array, normalizes the array, and still validates exact scene IDs, order, required
  fields, and character references. This does not relax validation of the scenes.
- Provider validation logs now include a bounded exception detail, so errors like
  `list indices must be integers or slices, not str` are visible without logging the
  full generated script or raw response.
- Incomplete OpenAI responses now include the provider's status and, when available,
  its short incomplete reason in the diagnostic.
- Regression coverage exercises a bare-array second-half response and checks that
  provider validation logs preserve useful error details.

The fix is committed and running on `main` (see the status above). Rerun the normal M1
production (`prod`) workflow if the episode still needs its second half regenerated. M1
can reuse the saved, validated outline/first-half passes and regenerate the failed second
half. The
`review_episode` input is for the saved-episode advisory/recheck path, not this
script-generation path.

## Separate notes

- Any existing hold for `ep_book_010_p1` is separate from this failure; this run log
  does not show it being selected or reviewed.
- The note about Meera and missing `editorial_sources` is an editorial/content question,
  not the cause of this crash. Only add source excerpts that are available and properly
  scoped; do not present invented negotiation events as sourced fact.
