# Configurable channel workflow plan

## Target

Run the same pipeline for multiple independent channels. A channel owner selects one or more content presets, controls the queue and review policy, and supplies the account configuration. Story, poetry, children’s content and book narration share synthesis, timing and release services. Each format owns its script and review rules. Add other formats through a registered preset interface.

The existing FolioCase folder remains the default. The [channel portal roadmap](CHANNEL_PORTAL_ROADMAP.md) describes the single-workspace implementation, Drive-backed settings and authored formats. This plan covers future multi-account routing within one installation. The [module guide](MODULE_GUIDE.md) shows the existing pipeline entry points for this migration.

## Channel configuration

Start with one versioned profile per channel. Store public operational settings with the profile and resolve credentials from that channel’s secret environment. Validate the profile before queueing expensive work.

| Section | Fields and responsibility |
| --- | --- |
| Identity and storage | `schema_version`, stable internal `channel_id`, display name, expected YouTube channel ID, configured Drive root ID. |
| Content | Allowed presets, languages, category map, intake rules, default preset and per-episode override policy. Reference approved rights or owned original content when the preset uses it. |
| Voice and art | Per-language narrator, cast presets, audio and visual provider order, ratios, brand layout and fallback settings. |
| Runtime and output | Long and Short targets by preset, deliverable formats, subtitles, quality rules and release workflow. |
| Publishing | Channel time zone, optional local slot, Long interval, lead time and Short offset. Base future slots on successful receipts. |
| Review and audience | Preview approval by preset, audience declaration, required metadata, policy version, authorized editors and optional human handoff. |
| Operations | GitHub environment and credential references, provider budget, retry limits, permitted automation tasks and per-channel asset retention. |

Example profile shape for a story channel:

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
publishing:
  long_interval_hours: 48
  long_lead_hours: 48
  short_delay_hours: 12
  slot_timezone: Asia/Kolkata
  slot_local_time: "18:00"
review:
  require_preview_approval: true
```

An episode records the selected preset version, approved rights basis, language, audience decision, and resolved non-secret profile fingerprint. Use explicit channel selection at workflow dispatch, in the dashboard, and in each worker request. Reject an unknown channel or account mismatch before writes. Store credentials in channel-specific GitHub environments or equivalent secret storage. [GitHub deployment environments](https://docs.github.com/en/actions/reference/workflows-and-actions/deployments-and-environments)

## Content presets

| Preset | Script and editorial rules | Media and release |
| --- | --- | --- |
| Book narration and commentary | Book and author identity, edition, excerpts, rights and attribution. Keep claim tracing and the chosen opening and ending approach. | Existing Long and Short pipeline, documentary labels, source-aware packaging. |
| Original story | Original premise and rights record, simple story spine, cast and dialogue. Show the fictional disclosure when appropriate. | Character continuity, optional action effects, ending chosen by the episode. |
| Poetry | Versioned original or cleared poem text, title and credit. Preserve intended line breaks, rhythm and silence. | Line-aligned captions and optional visual holds. Choose readings and accompaniment for the poem. |
| Children’s story or rhyme | Named age range, vocabulary and themes suited to that audience, and a human editorial sign-off. Record the audience decision for each release. | Age-appropriate motion, mix and packaging. Apply the reviewed YouTube audience setting for both formats using the upload metadata. |
| Other format | Start from a generic original/evidence intake. Add a preset for the format’s structure, sources, output needs and review checks. | Reuse render and release services. Establish output behavior with private fixtures before enabling production. |

A children’s preset starts with explicit audience review. Check the declared setting on the actual uploaded video and account. Make age-appropriate CTA and metadata choices in review. Keep audience classification and rights decisions in the channel’s approved policy. [YouTube audience setting](https://support.google.com/youtube/answer/9527654) · [YouTube video metadata](https://developers.google.com/youtube/data/reference/rest/v3/videos#status.selfDeclaredMadeForKids)

## Pipeline and isolation

1. **Intake.** Resolve a channel context containing the validated profile, channel identity, storage adapter and credential references. Read the selected channel’s queue. Allocate IDs within the channel namespace.
2. **Draft and review.** Resolve the preset. Use its writer, evidence requirements and review policy to produce a common episode contract: transcript or score, ordered scenes, role turns, exact anchors and required editorial fields. Keep format-specific data in preset fields. Save progress beside the episode and bind it to the profile and preset versions.
3. **Produce.** Resolve voice, art, timing, caption and mix services from the preset. Reuse the audio-first renderer. Partition media caches by channel and all inputs that affect the asset. Cross-channel assets require deliberate sharing and a rights and provenance record.
4. **Approve and release.** Bind preview approvals to channel, assets, audience declaration, title and release metadata. Compare the authenticated YouTube identity with the expected ID. Then reserve a slot from that channel’s Long receipts and save results before continuing. Keep partial upload retries scoped to the original channel and video.
5. **Learn.** Query analytics through the selected channel’s credentials. Keep lessons, approval, calendar configuration, observations and deletion settings within that channel. Use the selected preset when interpreting what a retention change means.

Use one Drive root per channel with its own state, buffer, archive, trials, pilots, caches and previews. Use channel-specific workflow concurrency for writes. M1, M2 and M3 for the same channel share a state lock. Calls for different channels can run separately when provider budgets allow. Include the channel ID in outputs and summaries. The dashboard checks permissions and folder scope against that same ID.

## Delivery order

1. **Prepare the boundaries.** Complete the module-guide extraction for state access, writing, rendering and release. Add fixtures for the existing FolioCase profile and a second test channel.
2. **Introduce profiles and identity checks.** Run the legacy channel from the existing FolioCase Drive root through a default profile adapter. Verify receipts and approvals on a private dry run. Keep a rollback switch to legacy invocation for that channel.
3. **Add a second private story channel.** Give it its own Drive root and secrets. Verify isolation end to end using the same episode ID on both channels. Test account mismatch, missing credentials, retries and separate scheduling.
4. **Add poetry and kids presets.** Start with cleared short texts and private previews. Verify exact poetry captions and preserve meaningful silence. Verify children’s content review and the audience declaration from the released metadata before enabling scheduled production.
5. **Enable workflow routing.** Use a validated channel list to dispatch reusable stage jobs with the selected environment. Preserve explicit approval and make preview-only runs easy. Include a read-only status view with per-channel queue, schedule and costs.
6. **Move historical data only if needed.** Inventory the old root, previews, cache keys and receipts. Backfill mappings and record checksums. Compare counts and video IDs before switching any scheduled job. Roll back routing without copying or reuploading videos.

Acceptance covers the same episode ID in two isolated channels, preservation of existing FolioCase behavior, rejection of an incorrect YouTube account or cross-channel approval, independent month-boundary scheduling, and private fixtures for stories, poetry, book narration and children’s content. Add one new preset as a proof that the pipeline extends through its interfaces.
