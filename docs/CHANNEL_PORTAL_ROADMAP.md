# Channel portal roadmap

The portal manages the channel selected by its Drive root and server-side credentials. A new installation can select an existing Drive folder. Existing installations keep using the FolioCase folder. Workspace routing and provider secrets belong to deployment configuration. The editor manages channel content and policy in Drive.

| Delivery | Scope | Acceptance |
| --- | --- | --- |
| 1. Regression baseline | Run Python and web checks. Replay the earlier prompt, voice and approval fixtures. Compare repository Actions inputs with the portal. | Existing FolioCase, trial and resume paths remain callable. Workflow input types and choices match the workflow files. |
| 2. Channel settings | Edit brand identity, theme, narrator, artwork guidance, YouTube defaults, release mode and cadence from the web. Persist them in `state/brand.json`. | Preserve unrecognized fields and reject stale editor saves. New episodes carry resolved content metadata. Theme-only edits preserve production preview signatures. |
| 3. Episode library | Browse buffer, archive, trials and upload history. Open stored scripts, editorial reports, release receipts, review previews and media. Link to the existing buffer editor. | Archive and trial entries are read-only. Release uses the exact saved preview or title approval code. |
| 4. Actions console | Dispatch each supported workflow, browse run history, inspect job steps, cancel active runs, and retry failed jobs. Show GitHub links for logs and artifacts. | The server validates actions against the configured repository, allow-listed workflows and the run state. Existing GitHub secrets remain write-only in the portal. |
| 5. Configurable formats | Keep generated book narration. Add creator-supplied original story, poetry, kids and custom scripts using the same media pipeline. | Supplied narration is preserved. Explicit rights and audience settings are stored with the episode. Authored production goes through a rendered preview. |
| 6. Live rollout | Connect each target Drive and YouTube account. Run a private preview, inspect both formats and metadata, then approve a release deliberately. | Verify account identity and compare Drive receipts with the published results. Run this separately for each installation. |

## Verification

The local release checks cover Python pipeline tests, portal route tests, TypeScript, lint and the production web build. Browser tests use fixture services. The authored smoke render uses saved Hindi audio and validates both encoded cuts. Live rollout requires the target credentials and a separately approved publish run.

## Storage

- `state/brand.json` stores identity, palette, portal theme, voice, artwork prompt guidance, publishing cadence and content settings. Existing optional fields survive portal updates.
- `state/books.json` remains the queue. Authored entries include a format, credit, rights reference, and ordered narration and image prompts.
- `buffer/<episode>/episode.json` stores the resolved episode content settings. Existing episodes keep their original content defaults. `production_review/` holds the preview and approved manifest. `archive/` retains the finished episode and `state/history.json` retains upload receipts.
- GitHub owns workflow schedules, secrets, job logs and artifact retention. Drive owns release cadence and content policy.

For a separate account, provision a separate portal/workflow installation with its own tokens and Drive root. A shared portal that switches between multiple accounts and their credentials follows the [channel workflow plan](CHANNEL_WORKFLOW_PLAN.md).

## Episode-targeted Actions

1. Resolve the requested buffered episode before any voice or image work. Pass the chosen ID through preflight, voice jobs and rendering. Keep queue selection for runs with an empty target.
2. Run Production and Drive Preview through the same render stages. Drive Preview saves the full review package and stops before release. Approve from the episode's saved preview to reuse its exact media.
3. Keep Trial isolated from production. Build both cuts with the shared renderers, reusing existing assets or using the trial image path, local cards and free narration paths.
4. Show task-specific controls in the portal. Load episode IDs, saved scene numbers and approval choices from Drive. A blank scene choice runs the whole trial or refreshes the full artwork set.
