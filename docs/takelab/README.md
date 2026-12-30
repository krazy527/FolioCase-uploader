# TakeLab Cloud in FolioCase

This is the implementation guide for bringing TakeLab's picture and finishing techniques into FolioCase. It records the selected six-stage FolioCase design, maps it to the current code and defines a private pilot. The [TakeLab reference](#takelab-archive-reference) covers the reviewed external project and its original media and delivery contracts.

| Status | Scope |
| --- | --- |
| FolioCase today | Drive-backed M1/M2, measured narration, image and 2.5D picture routes, private Trial, distinct Long and Short cuts, Drive Preview and approval-aware release. |
| TakeLab reviewed | Local preflight, CPU finishing, alpha layers, timed effects, stems, encoded QC, immutable storage, simulated worker retries and resume. Real R2, GitHub and Modal inference still need live acceptance. |
| Selected FolioCase v2 | Real generated scene motion with role-specific models, 1080p finishing, aligned Foley, spatial sound, isolated title overlays and a resumable assembly path. Pending implementation and benchmark. |

## Selected flow

```mermaid
flowchart TD
    A["Drive buffer or private Trial<br/>episode, locked text, voices and assets"] --> B["0 · Compile render_plan.json<br/>read-only adapter, alignment, shot and tier selection"]
    B --> C["R2 · Private assets and manifests<br/>content hashes, cache validation and miss list"]
    C --> D["1 · Modal keyframes<br/>cast anchors, regional conditioning and image QA"]
    D --> E["2 · Modal motion and Foley<br/>tier routing, conformance, continuity QA and MMAudio"]
    E --> F["3 · CPU audio<br/>voice, Foley, BGM, outro and master candidate"]
    E --> G["4 · CPU picture<br/>title overlays, locked clips and concat"]
    F --> H["Mux and final QA"]
    G --> H
    H --> I["FolioCase Drive Preview<br/>Long, Short, captions, thumbnail and exact approval"]
    I --> J["5 · FolioCase release<br/>scheduled Long, Short, archive and retention"]
```

### What the creator selected

| Decision | Selected direction and parameters |
| --- | --- |
| Orchestration | GitHub Actions on Ubuntu for CPU stages, private R2 for content-addressed assets, Modal L40S for on-demand shot work. Keep one run per selected episode and revision. The proposal names up to 10 L40S containers, `scaledown_window=30`, one ordered reconciliation after fan-out, and `foliocase-models-v2` for persisted weights. Start pilot at one GPU. |
| Input and clock | Drive `episode.json`, measured voice tracks, BGM and `outro.mp4`. Keep the existing JSON keys. Derive a separate versioned render plan and normalize working audio to stereo 48 kHz WAV. WhisperX `medium` with forced alignment is the selected alignment candidate, with `int8` on CPU and `fp16` where tested on a compatible GPU. Max shot target 4.5 s. |
| Keyframe and visual identity | Headless ComfyUI worker with graph reuse, FLUX.1-dev FP8, pinned 2D cel-shaded style LoRA, `pulid_flux_v0.9.1` and `ConditioningSetArea` for left/right character isolation. Preserve canonical cast, wardrobe, props, gaze and screen sides. |
| Before motion | PaddleOCR for accidental readable text, OpenCLIP `ViT-L-14` threshold `0.72` as a starting signal and structured Gemini Flash Vision or Qwen2.5-VL review for required props and character trait bleed. Rework rejected keyframes with bounded prompt changes. |
| Hero / climax | About 15% of shots in the planning mix. `hero_14b` uses Wan2.1 I2V 14B 720p FP8 via ComfyUI WanVideoWrapper, 25 steps and CFG 5.5. First/last conditioning and TeaCache depend on the pinned graph. |
| On-camera dialogue | About 20%. `dialogue_14b` uses Wan2.1 I2V 14B with the selected 8-step Fast LoRA, then a LatentSync pass when face visibility allows. Use the tested voice interval for that speaker. A side-angle exception uses a separately reviewed reaction or other approved framing with the same audio. |
| Narration and atmosphere | About 65%. `narration_fast` uses a proven lightweight image-conditioned animation graph selected from the named Wan2.1 1.3B or LTX-Video candidates. Real moving picture is the selected route for all story shots, including narration. Deliberate motion restraint must still read as animated. |
| Picture finish | Generate up to 0.5 s beyond the target and inspect the last 10 frames for drift. Fit the accepted segment to the exact plan length. Selected finish is RealESRGAN Anime 6B, a 1440p intermediate where useful, 1080p output, master `.cube` LUT, subtle 35 mm-style grain and optional vignette. Dialogue may be animated on twos. Locked output is silent H.264, 1920 × 1080, CFR 24 fps, timescale 24000, CRF 17, `yuv420p`. |
| After motion | FFmpeg `freezedetect` and a three-frame continuity audit. Use MMAudio on the accepted cut for local-frame-aligned Foley. Reject stray speech, music and duplicate impacts during audio review. |
| Spatial mix | Support dry warm narration and the selected `cathedral`, `battlefield` or `interior_room` environments. Evaluate Pedalboard convolution using three synthetic IRs, EQ and compression. Use an authorized BGM source with isolated or Demucs-derived stems when suitable. Target a selective −5.5 dB pocket around 2.5 kHz with a 200 Hz envelope, 40 ms attack and 180 ms release. Recover BGM through the line ends and apply the selected 1.5 s outro fade where intended. |
| Master and graphics | Proposed audio target −14.0 LUFS and peak ≤ −1.0 dBTP with a 48 kHz premaster and final AAC 320 kb/s. `ffmpeg-normalize` and `pyloudnorm` are the proposed tooling. Use literal `title_overlay` data for 3–5 planned titles, with Remotion `TitleCard.tsx` and ProRes 4444 alpha as the selected candidate. |
| Assembly and release | Standardize shots and the outro, re-encode title-bearing segments during compositing, concatenate compatible silent clips by packet copy, mux the master audio and run encoded QA. Release by exact FolioCase Drive Preview approval, resumable scheduled Long and Short, thumbnail and captions. Archive verified outputs before intermediate cleanup. |

### Decisions to validate before scaling

- **Narration model.** Official Wan2.1 1.3B is a T2V checkpoint. A custom I2V graph would need its own pinned weights and acceptance. Test a pinned LTX-Video image-conditioned graph for reference adherence, action, runtime and L40S memory before selecting any 1.3B route. [Wan2.1 official model list](https://github.com/Wan-Video/Wan2.1#model-download) · [LTX-Video conditioning](https://github.com/Lightricks/LTX-Video)
- **Dialogue cadence.** The proposal uses both a 25 fps lip-sync working pass and 12 fps dialogue acting. Test LatentSync on the model-specific working grid and retain 24 fps delivery. Test twos as picture cadence inside a 24 fps stream and inspect the mouth after conversion to prevent phoneme drift. Pin the exact LatentSync release and verify Hindi/Hinglish, front/three-quarter framing and profiles. [LatentSync README](https://github.com/bytedance/LatentSync#data-processing-pipeline)
- **Tail budget.** At 24 fps, 0.5 s is 12 frames. Ten trimmed frames leave two extra frames if exactly 12 were generated. Use exact output length as the acceptance condition and log generated, removed and retained frames. Prefer sampling the accepted contact again if the crop moves it.
- **Foley and score split.** MMAudio acceptance requires event accuracy, level and listening review. Treat Demucs' `drums` plus residual as a drums/non-drums split. If bass must stay at full level, keep bass out of the ducked bus using the four-stem result or supplied isolated stems. Measure artifacts and skip separation when clean stems already exist. [Demucs stem and CLI reference](https://github.com/facebookresearch/demucs#separating-tracks)
- **Peak and preview policy.** Study the selected −14.0 LUFS target against FolioCase's current −13.5 LUFS target and ≤ −1.0 dBTP ceiling. Measure after AAC and use the one target chosen for that cut. A sample peak reading and a true-peak reading measure different things. Join matching streams, including dimensions, codec parameters and time base, and verify decoded frame counts and timestamps. [FFmpeg concat contract](https://ffmpeg.org/ffmpeg-formats.html#concat)
- **Cost and retention.** The proposal's free-tier, zero-cost, cold-start, disk reclamation, minutes and per-video prices are planning assumptions. Check account permissions and budgets at rollout, measure actual bills, and record overhead and cache hits separately. Archive and verify before applying retention to unreferenced intermediates.

## Map onto the repo

| Boundary | Existing owner | Proposed change |
| --- | --- | --- |
| Episode selection, script and cast | [M1 workflow](../../src/foliocase/pipeline/buffer_workflow.py), [M2 selection](../../src/foliocase/pipeline/render_queue.py), [Story Bible packaging](../../src/foliocase/drafting/story_package.py) | Read a selected buffered or private Trial episode, its derived plans and exact canonical refs. Preserve queue ordering, approved story text, cast and art locks. |
| Voice and edit timing | [Speech preparation](../../src/foliocase/audio/speech_pipeline.py), [M2 orchestration](../../src/foliocase/pipeline/render_workflow.py), [Long renderer](../../src/foliocase/video/render_long.py) | Compile after real narration and pauses are known. Reuse saved provider timings where valid. Run WhisperX as a pinned alignment adapter when needed. |
| Shot planning and cache | [Motion jobs](../../src/foliocase/pipeline/motion_jobs.py), [motion clip specs](../../src/foliocase/video/motion/renderer.py), [shot locks](../../src/foliocase/video/shot_locks.py) | Follow the existing plan/run/verify boundary. Give cloud video its own versioned manifest and cache namespace. The current `image` and `2.5d` choices and on-disk cache keys remain valid for existing episodes. `video` is currently reserved. |
| Cloud assets and cost | [Drive service](../../src/foliocase/services/drive_utils.py), [cost receipts](../../src/foliocase/services/cost_receipt.py) | Put scoped R2 transfer and Modal dispatch inside the services and pipeline boundaries. Carry digests, failure reasons, model commits, paid work counts, retries and spend into review evidence. |
| Compositing and mix | [Render clips](../../src/foliocase/video/render_clips.py), [Short renderer](../../src/foliocase/video/render_short.py), [mix](../../src/foliocase/audio/media_mix.py), [mastering](../../src/foliocase/audio/mastering.py) | Add a verified picture input and optional Foley stem at the owning steps. Keep captions, authored cues, timed cards, cut-specific reframing and thumbnail under FolioCase. |
| Trial, QA and publication | [Trial pipeline](../../src/foliocase/trials/trial_pipeline.py), [preview manifest and QA](../../src/foliocase/publishing/production_review.py), [episode release](../../src/foliocase/publishing/episode_release.py) | Store the pilot under the existing Trial path. Save finished bytes as an exact Drive Preview. Approve those bytes and continue with the saved YouTube receipt. |

The pasted repo map names `m2_render_v2.yml`, `shared/`, `workers_gpu/`, `pipeline_cpu/`, `config/styles/`, `config/ir_reverbs/` and `remotion_overlays/`. Treat the file names below as responsibilities from the design. Python implementation belongs in the corresponding existing `src/foliocase/` packages. Start with a manually invoked private path under the existing [M2 workflow](../../.github/workflows/m2_render_upload.yml) or an isolated pilot entry point. Preserve all current M1/M2 flags and release entry points.

### TakeLab techniques to carry over

| Technique | FolioCase integration |
| --- | --- |
| Exact narration-led clock | Borrow the fixed frame/sample mapping and authored contact overrides. Use FolioCase's measured voice timeline, locked holds and caption timings as source. |
| Cast and adjacent-shot checks | Carry the existing cast anchors, screen sides and prop ownership into the new graph's requests. Retain samples from the previous endpoint and the full proposed take metrics. |
| Separate image, motion and sound checks | Apply TakeLab's staged rejection and bounded replay pattern in both v2 QA gates. Preserve author-intended holds and record the specific reason and evidence for each repair. |
| Aligned stems and encoded QC | Keep the TakeLab pattern of isolated sound tracks, onset compensation and post-AAC measurement. Use FolioCase's mixer, authored sound intents and preview QA for the final deliverable. |
| Immutable, verifiable delivery | Carry over hashes, manifest-last commits and interrupted-work reuse. Attach worker provenance to the FolioCase scene and keep the existing exact-preview release approval as the authoritative decision. |

## 0 · Compile and select

`00_compile_plan.py`, `DriveToR2Bridge`, `drive_bridge.py`, `r2_state.py` and `episode_adapter.py` describe the compile and transfer responsibilities in the proposal.

1. Resolve the episode exactly once from M2 or Trial and save its ID, Drive folder ID, source file IDs and `sha256` of actual consumed bytes. Read only authorized selected episode assets and required shared assets from Drive `state/`. Keep production and Trial source records isolated. Reuse the existing episode JSON format. Produce a derived plan without writing normalized data back to the legacy episode.
2. Keep original text, `scene_id`, speaker and line IDs, cast anchors, visual locks, caption boundaries and CTA. Extract an `environment` from `narrator`, `cathedral`, `battlefield` or `interior_room`. Put approved on-screen words in `title_overlay`. Remove accidental lettering instructions from the generation request while preserving the source prompt and authored title.
3. Prepare dry scene PCM at 48 kHz, with authored pauses. Split the existing brand outro to `outro_locked_v.mp4` and `outro_locked_a.wav` by source digest and encode profile. Include its duration and FolioCase outro voice separately so it is attached once. Keep the isolated CTA and Short voice plans.
4. Align measured speech, reusing valid timing first and storing alignment confidence, source audio hash, model and revision. Respect intentional silence. If an unsupported language or uncertain word occurs, keep timing from the existing cut or flag the interval for review. Match generated motion to the span and leave FolioCase's caption authority intact.
5. Compile a second-level human view and a frame/sample exact worker view. In the v2 24 fps clock, a frame is 2,000 samples at 48 kHz. Establish boundaries from the measured audio timeline, then derive frame counts from differences of adjacent boundaries. Store episode-relative frame start, source-audio sample interval and local cue frame separately. The current FolioCase 2.5D renderer uses 25 fps for Long and 24 fps for Short, so conform at the consumer boundary and test joins before adopting 24 fps throughout v2.
6. For the first planner, author or override a shot tier explicitly when needed. Otherwise route visible climax or major action to `hero_14b`, a visible active speaker to `dialogue_14b` and narration, moving environment or cutaways to `narration_fast`. The proposed 15/20/65 distribution estimates load. Scene performance determines the actual split. An important spoken cue in a hero shot still needs a reviewed mouth-sync decision. Cap each shot at 4.5 s, splitting on meaningful action rather than truncating dialogue. Compile a distinct portrait plan whenever using v2 for Short.
7. Stage immutable files and publish the plan last with its own hash and a work estimate. A changed asset, model or edit creates a new plan revision. Do not start a paid job for a plan that cannot fit the configured budget.

For a six-second 24 fps reel split into two three-second shots, the absolute frame spans are `[0, 72)` and `[72, 144)`. A cue at frame `32` in shot 2 maps to absolute frame `104`, sample `208000` and reel time `4.33333 s`. Add the reel's original episode offset when recording its FolioCase position. Local cue frames stay relative to their shot.

Suggested manifest groups for the adapter implementation:

| Group | Required evidence |
| --- | --- |
| Plan | Schema version, source episode and cut, plan hash, source preview/episode identity as applicable, edit FPS, audio sample rate, output dimensions and total frames. |
| Assets | Role, Drive ID when applicable, object key, file size, SHA-256, licence or approved provenance reference. |
| Shot | Stable FolioCase scene and shot IDs, contiguous start/end frames, relative cue frames, dry voice sample interval, environment, tier, seed, canonical ref digests, prompt/graph hashes, previous/next continuity references and approved title settings. |
| Job and result | Plan and shot keys, stage and version, model commits, cache hit or attempt number, input/output digests, ordered QA decisions, expected/actual encoded spec and approved fallback if any. |
| Delivery and receipt | Final paths and hashes, preview identity recorded by FolioCase, master stats, skipped/fallback work, runtime, cost, review status and existing FolioCase release receipt links. |

## 1–2 · Dispatch picture and Foley

The selected `setup_models_volume.py`, `comfy_builders.py`, `post_processors.py`, `qa_gate.py`, `dispatch_modal_fanout.py` and `modal_render_engine.py` roles cover pinned weight preparation, graph execution, QA and resumption.

1. Build a cold/miss list on CPU. The pasted cache seed is `sha256(prompt + char_ref + seed + style_ver)`. Use a canonical, versioned structured digest with every output-affecting field, including all reference bytes, graph and model revisions, ordered negative prompt, seed, frame count, tier, voice segment used for lip sync, and finish parameters. Apply separate cache identities for keyframe, motion, conformed picture and Foley, so changing Foley does not invalidate useful motion. Check the matching manifest and content before dispatch. A complete cache hit should schedule zero new GPU tasks. Measure dispatcher and storage overhead separately.
2. Prepare weights on the persistent volume. Pin worker image and ComfyUI nodes and verify each model with one small real job. Start the graph service when a worker enters and reuse it across requests the container actually serves. Record image build, weight load, container start, queue and allocated GPU time separately. Start one L40S for acceptance and increase only after measuring memory, concurrent capacity and cost. Reconcile async completions by shot ID and preserve the edit order from the plan.
3. Generate first-pose reference-relative images. Run cheap OCR and embedding checks before VLM and motion work. OCR target is zero unintended readable text. Treat `0.72` as a provisional score and calibrate by cast and art style on good and bad samples. Authoritative QA checks continuity, face, screen side, prop owner and permitted labels. Log calibrated metrics and the reviewer decision.
4. Use bounded corrections. The phrase “max 3x” is recorded as up to three corrective keyframe retries after the first take in this implementation plan. Count initial and repeated work in the cap. Keep corrections targeted and stable, with each attempt saved. If repeated quality failure persists, hold that shot or use a creator-approved alternate take for the same duration. Report infrastructure errors separately from quality rejections.
5. Generate motion with the selected tier. Review the first pose, main action, follow-through and end pose, with particular attention to adjacent shots, the prop contact and visible dialogue. Validate intentional holds separately from frozen anatomy. Re-run pixel/codec checks after ESRGAN, cadence conversion, grade and grain. Save all delivered picture patches silent with the same media spec. Motion fallback for the selected full-video cut requires an explicit review decision.
6. Run MMAudio on the accepted, trimmed clip and align its output to the final local frames. Save a separate Foley file with bounded duration and a model and input receipt. Reuse it only when its exact accepted picture matches. Audit muted voices/music, attack placement, repeats across edits and overlap with FolioCase authored cues. Use the cue's owning stage and retain optional stems when approval requires comparison.
7. Upload verified bytes, then commit per-shot manifests. A failed worker can be retried without re-rendering confirmed unrelated shots. A corrupt or partial object has no complete manifest. Confirm no scheduled work remains after cancellation before counting an aborted run as complete.

### Run Phase 2 keyframes locally

Use an extracted [private scene bundle](#run-the-private-scene-adapter). `plan` preserves the source frame timeline, reuses authored shot prompts and character IDs when available, splits generated shots at 4.5 seconds and keeps existing card intervals outside generation. Older bundles still work with their scene prompt as the fallback. Work is written under the bundle's `keyframes/` directory.

```powershell
$env:PYTHONPATH = 'src'
python -m foliocase.trials.takelab_keyframes plan PATH_TO_BUNDLE
```

Run a trusted ComfyUI graph on the loopback server with the chosen FLUX.1 checkpoint, style LoRA, PuLID and any region conditioning installed. Export it in **API format**. In that JSON set the positive text input to `__FOLIOCASE_PROMPT__`, sampler seed to `__FOLIOCASE_SEED__` and the selected `SaveImage` node's filename prefix to `__FOLIOCASE_OUTPUT__`. The optional negative text marker is `__FOLIOCASE_NEGATIVE__`. For each approved reference, set the corresponding image input to `__FOLIOCASE_REF_<character-id>__`. Configure one opaque 1280 × 720 PNG from the selected output node. Pass the actual checkpoint, LoRA and workflow environment revision as `--engine`. The adapter records that revision and the workflow digest. Your graph controls the model and node versions. [ComfyUI local server routes](https://docs.comfy.org/development/comfyui-server/comms_routes)

```powershell
python -m foliocase.trials.takelab_keyframes render PATH_TO_BUNDLE --shot shot-001 --workflow API_GRAPH.json --output-node SAVE_IMAGE_NODE_ID --engine PINNED_ENGINE_REVISION --reference courier=PORTRAIT.png
```

Use one `--reference CHARACTER=PATH` per approved portrait. A planned cast entry requires all its declared references. The local adapter submits one take, saves its prompt ID and resumes polling that ID on a timeout. The same completed request reuses its checked PNG. For a verified rejection or confirmed execution failure, increment `--attempt` and specify `--correction`. A shot has at most four takes. If the connection fails before a prompt ID is saved, check the local queue before retrying a submission.

Read `image_sha256` from the take's `keyframe.json`. Save the evidence for that exact image using this format. Record the actual OCR and vision engine revisions. Use identity scores per supplied reference. Shots with no references can omit `identity`. Include `reviewer` when an editor also reviewed the frame.

```json
{
  "image_sha256": "REPLACE_WITH_KEYFRAME_SHA256",
  "reviewer": "Editor name",
  "ocr": {"engine": "PaddleOCR revision", "text": []},
  "identity": {"engine": "OpenCLIP revision", "scores": {"courier": 0.84}},
  "visual": {"engine": "Vision audit revision", "verdict": "pass"}
}
```

```powershell
python -m foliocase.trials.takelab_keyframes review PATH_TO_BUNDLE --shot shot-001 --attempt 1 --evidence AUDIT.json
python -m foliocase.trials.takelab_keyframes motion-input PATH_TO_BUNDLE
```

The optional `audit` command runs PaddleOCR first, then OpenCLIP where references apply, then a selected Gemini vision model for props, faces, wardrobe, screen direction and anatomy. Use a separate Python environment with the FolioCase requirements and compatible PaddlePaddle, PaddleOCR 3, PyTorch and OpenCLIP packages. Supply local OCR model directories and OpenCLIP ViT-L-14 weights. Use the same `--reference` inputs as the render. For multiple faces pass `--regions` with a JSON mapping from character ID to `[left, top, right, bottom]` coordinates normalized to 0–1. For one face the crop is optional. [PaddleOCR local models](https://www.paddleocr.ai/latest/en/version3.x/pipeline_usage/OCR.html) · [OpenCLIP checkpoint loading](https://github.com/mlfoundations/open_clip#loading-models)

```powershell
python -m foliocase.trials.takelab_keyframes audit PATH_TO_BUNDLE --shot shot-001 --attempt 1 --ocr-detection LOCAL_DETECTION_DIR --ocr-recognition LOCAL_RECOGNITION_DIR --clip-weights LOCAL_CLIP_WEIGHTS --reference courier=PORTRAIT.png --vision-model GEMINI_MODEL_ID
```

An explicit `audit` run sends the keyframe and shot description to the chosen Gemini model when the earlier checks pass. It needs `GEMINI_API_KEY`. OCR or identity rejection skips the vision request. Use `review` to load evidence produced elsewhere. The gate rejects visible text, failed visual verdicts and identity scores below 0.72. It holds a take when required evidence is absent. The motion manifest is available only after all generated shots qualify. It pins the approved picture and review digests for the next stage.

### Run Phase 3 motion, lip-sync and Foley locally

Start with a private bundle whose generated shots passed Phase 2. Plans preserve the scene's 24 fps clock and keep card spans for assembly. The default picture tier is `narration_fast`. To select a hero or dialogue tier, supply a JSON file keyed by shot ID. The dialogue window uses zero-based frames relative to the shot and an exclusive end. `speech: false` is available for a dialogue-tier reaction or profile where the speaker's mouth is out of view. For visible dialogue choose an interval containing only the intended speaker.

```json
{
  "shot-001": {
    "tier": "dialogue_14b",
    "action": "The courier looks up, speaks, then relaxes their shoulders.",
    "speech": {"speaker": "courier", "start_frame": 4, "end_frame": 25},
    "foley": true,
    "foley_prompt": "A wooden latch clicks as the hand releases it."
  }
}
```

```powershell
$env:PYTHONPATH = 'src'
python -m foliocase.trials.takelab_motion plan PATH_TO_BUNDLE --directions DIRECTIONS.json
```

Configure profiles for the stages the shot uses. Paths are relative to the profile JSON. `engine` records the pinned checkpoint and graph environment revision, `fps` describes the generation clock and `frame_step` supports models that need a length of `1 + frame_step × k`. Use the values required by the installed graph. The following example selects a Wan dialogue graph, a LatentSync graph and an MMAudio graph. Use `hero_14b` or `narration_fast` keys when those tiers appear in the plan. [ComfyUI media routes](https://docs.comfy.org/development/comfyui-server/comms_routes) · [LatentSync](https://github.com/bytedance/LatentSync) · [MMAudio](https://github.com/hkchengrex/MMAudio)

```json
{
  "dialogue_14b": {"workflow": "wan-dialogue.json", "output_node": "20", "engine": "PINNED_WAN_REVISION", "fps": 16, "frame_step": 4},
  "lip-sync": {"workflow": "latentsync.json", "output_node": "21", "engine": "PINNED_LATENTSYNC_REVISION"},
  "foley": {"workflow": "mmaudio.json", "output_node": "22", "engine": "PINNED_MMAUDIO_REVISION"}
}
```

Bind the following `__FOLIOCASE_<KEY>__` input values in each trusted local ComfyUI API graph. `OUTPUT` goes on the selected output node's `filename_prefix`. Video graphs save one MP4 through `SaveVideo` or `VHS_VideoCombine`. The Foley graph saves one FLAC or WAV through `SaveAudio` or `SaveAudioAdvanced`.

| Stage | Required marker keys and QA |
| --- | --- |
| `animate` | `KEYFRAME`, `PROMPT`, `FRAMES`, `FPS`, `SEED`, `OUTPUT`. The request adds half a second and rounds to the model's frame step. Conformance checks that at least 10 extra frames exist on the delivery clock, then retains the planned picture span. |
| `lip-sync` | `VIDEO`, `AUDIO`, `OUTPUT`. The graph receives only the accepted motion clip plus an exactly timed dry WAV with silence outside the chosen speaker interval. Configure any 25 fps and 16 kHz model-specific processing inside the graph and review the conformed result at 24 fps. |
| `foley` | `VIDEO`, `PROMPT`, `NEGATIVE`, `SECONDS`, `OUTPUT`. The graph sees the accepted final clip. Prompt and negative text limit the requested track to visible sound effects. The runner conforms to 48 kHz stereo and keeps the stem separate. |

```powershell
python -m foliocase.trials.takelab_motion render MOTION_PLAN.json --shot shot-001 --stage animate --profiles PROFILES.json
python -m foliocase.trials.takelab_motion review MOTION_PLAN.json --shot shot-001 --stage animate --evidence MOTION_REVIEW.json
```

The runner checks frame count, unintended black and freezes. It outputs a silent 1920 × 1080 H.264 clip on the 24 fps `1/24000` clock and extracts up to three frames for continuity review. An authored `allow_hold: true` keeps a planned still pose eligible for review. See `result.json` beside the clip for the digest and test results. Evidence for an animated take uses `{"sha256":"DELIVERED_SHA256","verdict":"pass","continuity":true,"motion":true}`. Lip-sync approval also requires `"lip_sync":true` after watching the mouth against the dry dialogue. Foley approval uses `"sync":true,"foley_only":true` after checking the contact and listening for any voices or music. Use `"verdict":"fail"` when a take needs repair. A confirmed rejection or execution failure allows one corrective `--attempt 2 --correction "SHORT_FIX"`. A lip-sync graph with fixed controls needs an edited graph for that retry. Repeating the exact render resumes its saved prompt or reuses the verified output.

Repeat `render` and `review` with `--stage lip-sync` and `--stage foley` where the plan calls for them. Lip-sync waits for reviewed motion. Foley waits for reviewed final picture. Then run:

```powershell
python -m foliocase.trials.takelab_motion assembly-input MOTION_PLAN.json
```

The assembly manifest pins the silent clips, review receipts, preserved card ranges, dry voice identity and optional Foley start samples. This is a private scene handoff for the mixer and assembler. The current runner uses a deliberately configured local ComfyUI service. Live Wan/LTX, LatentSync, MMAudio and Modal throughput still need a measured pilot.

### Run Phase 4 audio mixing and mastering locally

Use the `assembly-input-*.json` path from Phase 3. The mixer checks the current approved picture and Foley reviews before reading the saved dry narration. Every output track has exactly 2,000 stereo samples per picture frame at 48 kHz. Reviewed Foley starts on the locked shot boundary at a default gain of −12 dB. The dry stem keeps the source samples, padding and pauses. This runs on CPU with the FolioCase Python dependencies and FFmpeg.

```powershell
$env:PYTHONPATH = 'src'
python -m foliocase.trials.takelab_audio PATH_TO_ASSEMBLY_INPUT.json
python -m foliocase.trials.takelab_audio PATH_TO_ASSEMBLY_INPUT.json --settings mix-settings.json
```

The default mix uses dry narration and approved Foley. To include locally authorized beds or evaluate a room, supply authored frame windows and existing files. Paths are relative to the settings file. The following settings illustrate a scene of at least 120 frames.

```json
{
  "target_lufs": -14.0,
  "foley_gain_db": -12,
  "duck_melody": true,
  "beds": {
    "melody": {"file": "stems/melody.wav", "start_frame": 0, "end_frame": 120},
    "rhythm": {"file": "stems/drums-and-bass.wav", "start_frame": 0, "end_frame": 120},
    "ambience": {"file": "stems/interior-tone.wav", "start_frame": 12, "end_frame": 110, "gain_db": -27}
  },
  "rooms": [
    {"file": "irs/interior_room.wav", "start_frame": 24, "end_frame": 108, "gain_db": -18}
  ]
}
```

- Optional bed windows default to the entire scene. A file plays once from its beginning, bounded by its authored window. Melody and rhythm fade over the final 1.5 seconds, capped at half the played region. Each bed has a gain in −60 to 0 dB. The default is −18 dB for melody and rhythm and −27 dB for ambience. Leave windows clear where the scene calls for silence.
- Give melody and drums/bass as separate assets to evaluate the speech duck. The dry narration drives a 200 Hz RMS envelope with a 40 ms attack and 180 ms release. It attenuates the melody around 2.5 kHz by up to 5.5 dB. Set `duck_melody` to `false` for the bypass take. The baseline applies to pre-separated stems. Automatic Demucs separation and A/B listening on the selected score are pending.
- Use a local room impulse response of up to two seconds and an explicit window for the intended dialogue and tail. Choose the cathedral, outdoor or interior response for that window. The mixer convolves the dry samples within that window into `room.wav` with a short tail fade and retains the original dry samples in `voice.wav`. Room windows are disjoint. Omit `rooms` for a dry comparison.
- The default listening master uses the existing FolioCase target of −13.5 LUFS and its −15 to −12 LUFS window. Set `target_lufs` to `-14` for the proposed A/B with a −15 to −13 LUFS window. Keep the other settings identical when comparing the two targets. Both use an oversampled limiter and a measured −1 dBTP ceiling. A silent scene or one that cannot meet the loudness window is labeled in `mix.json`.

The command prints `mix.json` under `motion/<motion-revision>/audio/<mix-revision>/`. It records the assembly and source digests, Foley sample ranges and reviews, mastering measurements, mono loss, and the output file inventory. `voice.wav`, `foley.wav`, `melody.wav`, `rhythm.wav`, `ambience.wav` and `room.wav` are aligned float PCM stems. `premaster.wav` is their unmastered sum for Phase 5 assembly and mastering across the combined soundtrack, including the outro. `master_audio.wav` is the measured 24-bit PCM scene copy for listening. The final mux needs its own encoded loudness and true-peak measurements. Repeating the same inputs verifies and reuses the saved revision. A different source checksum or mix setting selects a new revision.

### Run Phase 5 assembly and delivery checks locally

Pass the current Phase 3 `assembly-input-*.json` and its Phase 4 `mix.json`. The assembler rechecks approved media and source digests before placing every shot. Preserved cards come from the original scene picture at their locked frame ranges. The output is a private scene candidate for review.

```powershell
$env:PYTHONPATH = 'src'
python -m foliocase.trials.takelab_assemble PATH_TO_ASSEMBLY_INPUT.json PATH_TO_MIX.json
python -m foliocase.trials.takelab_assemble PATH_TO_ASSEMBLY_INPUT.json PATH_TO_MIX.json --settings delivery.json
```

All delivery settings are optional. The following sample marks frames `[6,30)` of an approved shot and adds local assets. File paths are relative to the settings file.

```json
{
  "latin_font": "fonts/DejaVuSans-Bold.ttf",
  "hindi_font": "fonts/NotoSansDevanagari-Bold.ttf",
  "titles": [{"shot": "shot-001", "text": "Courier at the gate", "start_frame": 6, "end_frame": 30}],
  "outro": {"video": "outro.mp4", "audio": "outro_locked_a.wav"},
  "captions": "scene.srt"
}
```

- Author up to five titles, one per approved motion shot. Type the exact reviewed text. Frame numbers are absolute within the scene, with exclusive ends. When omitted, the title uses the whole shot. The local renderer draws a transparent, safe-area title with a short fade where the window permits. Default fonts come from FolioCase's Linux renderer. On Windows, supply local font paths. Devanagari requires a shaping-capable Pillow build with libraqm. Check names, dates and layout at playback.
- An optional outro follows the final scene frame. The separate `audio` file takes precedence over embedded outro audio. Omitting it uses the embedded stream, or silence for a picture-only outro. The scene premaster and outro are joined before mastering, and a source mismatch greater than one frame requires fixing the outro pair. A supplied UTF-8 SRT is validated within the scene and saved as a sidecar for review.
- Compatible H.264 clips use packet-verified stream copy. The assembler encodes sections that need a title or source-card conformance and, when headers or timestamps prevent safe concat, normalizes the join to BT.709 SDR. Untagged input in this fallback is interpreted as limited-range BT.709. Work runs in a temporary directory with a disk-space check. The receipt records the concat method and the affected sections.
- The MP4 has 1920 × 1080 picture at 24 fps and stereo 48 kHz AAC at a 320 kb/s encoder setting. QA checks decoded frame count, presentation and decode order, unchanged picture packets through mux, AAC priming and padding, effective A/V endpoints, and measured encoded loudness and true peak. It checks every picture frame for black. Preserved cards and explicit `"allow_black": [[START_FRAME, END_FRAME]]` scene ranges cover intentional black. Use authored ranges only where the editor intends black. The silent-scene premaster remains available for a larger cut that can pass the loudness gate.

The command prints `receipt.json` under `motion/<motion-revision>/assembly/<delivery-revision>/`. The receipt pins `preview.mp4`, optional `captions.srt`, the input revisions and encoded QA. Repeating the exact inputs verifies and reuses the saved files. This scene path uses local title compositing. The selected Remotion template and show LUT still need playback validation. Use Phase 6 to place the verified scene in a full FolioCase preview.

## 3–4 · Assemble picture and audio

`03_audio_master.py`, `generate_irs.py`, `04_assemble_fast.py`, `dark_cinematic_v2.cube` and `TitleCard.tsx` are the selected stage responsibilities.

- **Audio.** Feed exact dry voice, authored cues and accepted Foley into the current FolioCase mix boundary. Evaluate the three IRs (`stone_cathedral_1.2s.wav`, `outdoor_slapback.wav`, `interior_room.wav`) and speech-band duck as controlled options. Keep dry/bypass comparison, cue sample positions and voice clarity. Apply the outro splice once and preserve authored silence and the native FolioCase Short mix. Compare pre-master stems and use one final mastering pass per cut. For a first picture pilot use FolioCase's current mastering and carry the selected −14 LUFS result as an A/B candidate.
- **Titles.** Render literal title text only in approved marked shots. `HUNGARY 1514` is the proposal's placeholder. Confirm dates and script context from the episode. Check Hindi font shaping, safe areas, duration, animation and letter positions. Composite the alpha overlay only where needed, normalize that segment to the same locked picture spec, then clear the temporary alpha after a verified render.
- **Picture concat.** Check available disk against plan needs up front and stream batches or delete verified scratch artifacts to stay within capacity. The proposal calls for 22 GB runner reclamation. Measure free disk on the actual runner before selecting cleanup steps. Validate clip SHA-256, colorspace, video-only stream layout, dimensions, frame count, CFR, timescale and compatible codec parameters before joining with FFmpeg concat and `-c:v copy`. Add the matching outro. Where a clip cannot safely be copied, normalize that segment or use the existing conformance path and log it.
- **Mux and gate.** Mux 48 kHz master audio at the selected AAC rate and verify encoded true peak and loudness. The proposed acceptance window is −15 to −13 LUFS with ≤ −1 dBTP. Confirm decoded frames, DTS/PTS where applicable, effective durations, start and end A/V agreement, black intervals, planned dark/hold frames, captions and spatial continuity. Flag drift or unresolved defects. Keep FolioCase's `episode.mp4`, standalone `short.mp4`, thumbnail, captions, metadata, storyboards and scorecard attributable to the same saved preview.

## 5 · Preview, release and retention

The proposal's `05_youtube_upload.py` and `youtube_receipt.json` describe an idempotent release stage. Use the existing FolioCase release mechanism and receipt, with the accepted manifest as provenance.

### Run Phase 6 with a saved buffered episode

The deployment target is a hosted workflow. The current one-scene pilot can run on a single hosted GPU VM with FolioCase and ComfyUI on that VM. The `127.0.0.1:8188` endpoint refers to the host running the FolioCase commands, so use the VM's terminal for the pilot. Install the FolioCase environment, FFmpeg/FFprobe, ComfyUI, the selected model weights and nodes, and the API graphs and motion profiles on the VM. Keep the bundle on the VM's persistent workspace through review and assembly.

GitHub Actions supports the hosted one-scene pilot described below and approval of an existing Drive Preview through the normal M2 release workflow. For a single-VM comparison, configure the existing Drive OAuth values (`GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_DRIVE_REFRESH_TOKEN`) in the VM's secret environment. Keep `GOOGLE_YT_REFRESH_TOKEN` with the release job.

Select an eligible episode by its existing ID and one of its scene numbers. Capture the scene from the native Long renderer with the same voice settings intended for the preview. This export records the paced narration, native shot plan and scene fingerprint under `output/trials/takelab/`. It stops after the selected scene and gives you the bundle path.

```powershell
python src/m2_render_upload.py --mode preview --episode EPISODE_ID --takelab-export-scene SCENE_NUMBER
```

Use that bundle for Phases 2 through 5. Keep the bundle, approved shot takes, mix and assembly files together. When the scene passes playback review, use the Phase 5 receipt to generate both cuts and save the standard Drive Preview.

```powershell
python src/m2_render_upload.py --mode preview --episode EPISODE_ID --takelab-preview-delivery PATH_TO_RECEIPT.json
```

- M2 verifies the current shot approvals, scene fingerprint, source voice, frame plan and exact delivery digests before adopting the scene. If the voice, scene or shot plan changes, export a fresh source bundle.
- The Long uses the TakeLab picture on the locked scene timeline and the reviewed Foley stem when present. Native documentary cards, overlays, captions, narration, soundtrack and bookends continue through FolioCase's renderer. The full Short follows its own native edit. The Phase 5 scene listening mix and optional scene outro are for local review. M2 masters the full cuts and checks encoded loudness and true peak for both before saving the preview.
- Review the Long, Short, thumbnail and selected title in the existing Drive Preview. Use its exact approval code through the normal portal approval flow. The code binds the two media files and the checksummed TakeLab provenance. A different delivery gets a fresh code. Approval consumes the saved Drive files directly. Release uses the existing upload receipt and the saved Long ID on retry, then uploads the Short.
- While a TakeLab delivery is selected, a missing or stale preview holds the episode for a rebuilt preview. To return the episode to native picture, use `python src/m2_render_upload.py --mode preview --episode EPISODE_ID --takelab-native-preview` before any release approval. Then review the newly saved package and use its code. Keep the private bundle and receipts while the candidate is pending review or needed for recovery.

The fixtures cover both cuts at the packaging boundary and simulated approval, upload order and retry. A live hosted walkthrough with a saved episode is still needed for provider behavior, review of the two full cuts on a phone, and end-to-end Drive delivery. Pass the receipt path on the VM that has the motion bundle.

### Run the hosted Actions, Modal and R2 pilot

Use the manual **TakeLab - Private hosted scene** workflow. CPU operations run in GitHub Actions, GPU operations run one selected shot on a Modal L40S, and each step prints an immutable R2 state key in the job summary. Review operations are separate dispatches. The preview step assembles the approved scene, creates the existing full Drive Preview through M2, and confirms the uploaded preview identifies the exact delivery receipt. Release approval remains in the existing M2 workflow. [Modal GPU configuration](https://modal.com/docs/examples/basic_gpus) · [Cloudflare R2 authentication](https://developers.cloudflare.com/r2/api/tokens/)

Configure these on the hosted repository and in the Modal workspace before the first GPU run.

| Where | Setting |
| --- | --- |
| GitHub Actions secrets | `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY`, `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` and the existing three Google OAuth values for Drive. Give the R2 token object read/write access scoped to the private bucket. |
| GitHub Actions secrets or variables | `R2_ACCOUNT_ID`, `R2_BUCKET`. |
| GitHub Actions variables | `TAKELAB_COMFY_IMAGE` is a trusted, preferably digest-pinned container image with Python 3.11, ComfyUI and its custom nodes, FFmpeg and FFprobe 6 or newer. `TAKELAB_COMFY_ENTRY` defaults to `/opt/ComfyUI/main.py`. `TAKELAB_MODAL_VOLUME` names an existing Modal Volume mounted read-only at `/takelab-config`. |
| Modal Volume | `keyframes.json` with `workflow`, `output_node`, `engine` and optional `references` mapping character IDs to image files. `profiles.json` for motion. Copy their API graphs, referenced image files and required weights to the volume. Use `extra_model_paths.yaml` at the volume root to point ComfyUI to those weight folders. Paths in `keyframes.json` and `profiles.json` are relative to the volume root. |

#### Build the ComfyUI worker image on GitHub

1. In this repository's **Actions**, manually run **TakeLab - Build ComfyUI image**. Its Dockerfile in `docker/takelab-comfy/` installs the pinned ComfyUI base, CUDA PyTorch and FFmpeg. For graphs using custom nodes, add each trusted GitHub repository and its exact commit to `docker/takelab-comfy/nodes.lock` before building. Model weights and scene assets go in the Modal Volume.
2. Copy the digest-qualified `ghcr.io/...@sha256:...` reference from the build summary into the GitHub Actions variable `TAKELAB_COMFY_IMAGE`. The build uses the workflow's GitHub token to publish the repository package. [GitHub Container Registry publishing](https://docs.github.com/en/actions/tutorials/publish-packages/publish-docker-images)
3. For a private GHCR package, create a Modal Secret such as `takelab-ghcr-read` with `REGISTRY_USERNAME` set to the GitHub account that can read the package and `REGISTRY_PASSWORD` set to its classic GitHub token with `read:packages`. In GitHub Actions Variables, set `TAKELAB_COMFY_REGISTRY_SECRET` to the **Modal Secret name**. Use the same Modal workspace as the model volume. [GitHub package access](https://docs.github.com/en/packages/working-with-a-github-packages-registry/working-with-the-container-registry) · [Modal private image pulls](https://modal.com/docs/guide/existing-images)

#### Run the scene stages

For a first keyframe on a shot with no required character reference IDs, run **TakeLab - Prepare first keyframe model** once. The CPU worker downloads and verifies the 17.24 GB FLUX.1 Schnell FP8 checkpoint inside Modal and seeds the 1280 × 720 graph and model paths in the existing Volume. It reuses a matching checkpoint and stops if the Volume contains a different graph configuration. The setup uses the existing Modal token secrets and `TAKELAB_MODAL_VOLUME`. Inference is a separate `keyframe` dispatch. This pilot uses ComfyUI's built-in nodes and leaves motion profiles for the motion stage. [ComfyUI Schnell checkpoint](https://huggingface.co/Comfy-Org/Flux-1-Schnell) · [Modal model storage](https://modal.com/docs/guide/model-weights)

1. Run `capture` with a buffered episode ID and scene number. Keep the state key printed in the summary.
2. Run `keyframe` for each authored shot, using the latest state key and the shot ID from `keyframes/*/plan.json`. Inspect the PNG in the state ZIP and run `review-keyframe` using the exact evidence JSON from Phase 2. Use the new state key after each accepted review.
3. Run `plan-motion` once. Its `evidence` input accepts the optional motion directions object from Phase 3. Run `motion` and `review-motion` in the required order for each shot, checking the exact output digest and including lip-sync and Foley where the plan calls for them.
4. Run `preview` from the last reviewed state. Open the Drive Preview and review both full cuts. Use the normal M2 approval code and selected title if you decide to release.

R2 stores the original and successive scene states. Use the latest state key to continue your branch of the review. The GPU worker receives time-limited URLs for the exact input and a temporary output object. GitHub Actions validates and publishes the returned state and clears the temporary upload. A failed take can return a state key for inspection or correction. An unfinished prompt queue stops when its worker exits. Re-submit the same settings from the newest state to retry it. The hosted preview currently uses the default scene mix and assembly settings. The workflow uses one-shot dispatches to measure the pilot before automating multi-shot dispatch. Live Modal image, model and R2 acceptance is still pending.

### Use TakeLab on the daily M2 schedule

**Video (TakeLab)** animates every Long story scene and a separate Short built around its own narration. It uses the timed story and shot actions for prompts, checks character identity and story action, and makes portrait LTX clips for the Short. M2 saves the Drive Preview after all cuts pass media checks and have verified assembly receipts. Review the exact Long and Short before releasing. Branding and captions are still composited by M2. [Gemini media input](https://ai.google.dev/gemini-api/docs/video-understanding)

Scheduled M2 runs work ahead on Video episodes: on days without a due Long, or while the due episode waits for approval, they advance the next Video episode whose animated preview is missing or stale, so the free daily image and GPU allowances are used every day and the preview is usually ready before the posting slot. See [work ahead](../OPERATIONS.md#workflows).

1. In GitHub **Actions**, run **TakeLab - Prepare motion model** once. It uses `TAKELAB_MODAL_VOLUME` and the same Modal token secrets as the keyframe setup. A hosted CPU worker installs the `narration_fast` profile, its ComfyUI graph, model paths, and about 16.1 GB of pinned LTX-Video 2B v0.9.5 and T5-XXL FP16 weights. It verifies size and SHA-256 and can reuse finished downloads. The FLUX graph and checkpoint stay in the same Volume. This workflow prepares files and does not run GPU inference. The graph uses built-in ComfyUI nodes at 512 × 288 and 24 fps. FolioCase conforms it to the Long's delivery format. [ComfyUI LTX-Video guide](https://docs.comfy.org/tutorials/video/ltxv)
2. In **Settings → Secrets and variables → Actions**, set `TAKELAB_DAILY_REVIEW_MODEL` in **Variables** and confirm that `GEMINI_API_KEY` is in **Secrets**. Set `FOLIOCASE_TAKELAB_DAILY=true` after the motion setup succeeds. The flag enables the Video route, and M2 keeps its regular schedule.
3. In **FolioCase → Buffer**, choose **Video (TakeLab)** for a queued episode. Use **Drive Preview** or let scheduled M2 pick it up. The first full render captures narration and timed shot plans for the Long and Short. TakeLab generates the keyframes from those plans and character references. Later runs resume individual scene and Short checkpoints from R2. A held scene does not discard completed cuts. To apply the style to future first previews, use **Channel settings → Images → Video style**.

| Variable | Value |
| --- | --- |
| `FOLIOCASE_TAKELAB_DAILY` | `true` enables hosted Video previews. A new Video preview stays queued while the flag is unset. Image and 2.5D episodes use their regular M2 route. |
| `TAKELAB_DAILY_REVIEW_MODEL` | `gemini-3.8-flash` if your key has access, or another Gemini model with image/video input and structured JSON output. The selected scene's generated images and clips go to Gemini for QA. [Gemini 3.8 Flash](https://ai.google.dev/gemini-api/docs/models/gemini-3.8-flash) |
| `TAKELAB_DAILY_REVIEW_FALLBACK_MODEL` | Optional second Gemini model with the same media and JSON capabilities. Daily previews and private comparisons switch to it after two transient failures on the primary. Leave blank to keep all attempts on the primary. |
| `TAKELAB_DAILY_SCENE` | Long scene for an explicit keyframe retry, default `1`. Shots with cast IDs need approved references and compatible keyframe graphs on the Modal Volume. |
| Shot budget | The full episode workflow caps each Long scene and the Short at 60 shots. Each shot allows up to four keyframe takes and two standard animation takes. Confirmed animation failures can qualify for one recovery take. |
| `TAKELAB_DAILY_MOTION_TIER` | `narration_fast` at 512 × 288 or `narration_detail` at 832 × 480. Both use the same installed LTX weights. The detailed profile costs more compute and uses scene-change-aware interpolation at the native Long's 25 fps boundary. |
| `TAKELAB_DAILY_DIRECTIONS` | Optional per-episode map of cuts to shot directions. Use Long scene numbers as strings and `short` for the Short, then map shot IDs to direction objects. A top-level shot map remains usable for Long scene 1. |
| `TAKELAB_DAILY_SEED_STATE` | Used by the legacy single-scene runner. Animated episodes resume the matching source and cut automatically. |

**Recovering from a Gemini outage.** Each review can make up to five requests. After a network error or HTTP 408, 429, 500, 502, 503 or 504, the runner waits 5, 15, 30 and 60 seconds in sequence. A longer `Retry-After` takes precedence. The runner stops scheduling retries after five minutes or if the requested wait exceeds the remaining time. Actions logs show the model and delay. The cost receipt counts each request, and the evidence records the model that reviewed the shot. A failed visual check or incomplete evidence never triggers a switch to another reviewer.

If transient errors exhaust the retry budget, the daily job marks the verified media pending creator review. This includes picture, animation, lip-sync and Foley. The Actions summary and portal list the checks to perform before approving the exact Drive Preview. Invalid credentials, malformed evidence and technical failures still stop the job. Private comparisons retain strict automated review.

The worker keeps ComfyUI and loaded model state alive between shots while its container stays warm. It can generate one independent keyframe ahead while Gemini reviews the current keyframe. The review reads the immutable state for that image and is then applied to the latest state by its exact digest. The Actions summary separates read/unpack, server startup, render/technical QC and pack/write time, and reports sampled GPU utilization and peak VRAM when available. Remote wall seconds include overhead and differ from Modal's billed time. Each successful shot still checkpoints to R2. Review compares adjacent shot frames where they meet. TakeLab Drive Preview holds on unexpected black or silence detected by final media QC as well as the existing loudness checks.

Full-episode M2 uses the buffered episode's saved Drive portraits for cast shots and sends up to four references to FLUX.2 Klein through the existing Cloudflare Workers AI credentials. Series characters keep their canonical portraits. Where cast approval is enabled, approve the saved portraits in **Buffer → Cast**. With approval disabled, the existing portrait-only artwork step fills any missing portraits. TakeLab records the reference hashes for review and resumes from the saved episode shot plans. [Cloudflare FLUX.2 Klein](https://developers.cloudflare.com/workers-ai/models/flux-2-klein-4b/)

If Cloudflare refuses a portrait keyframe (HTTP 400, usually its filter flagging the generated picture of a tense scene), TakeLab retries that take up to twice with the same portraits, the next seeds and a shorter prompt that asks for non-graphic, all-ages staging; `keyframe.json` records the retry, seed and Cloudflare's reason (`provider_retry`), and the visual review still checks the action. A busy provider (HTTP 429 rate limit or 5xx) gets one more try after 20 seconds. If a shot is still refused, only its scene holds for this run and the other scenes continue; the log shows Cloudflare's code and message, for example `HTTP 400, code 3030: Your output has been flagged`.

When the Workers AI free allowance is used up (HTTP 429, code 4006), the run stops at once with a clear message instead of failing every later scene. Every finished shot is already saved in R2, so the next run continues from the same shot. The free allowance is 10,000 neurons a day and resets at 00:00 UTC; a full episode needs several days of it. The Workers Paid plan removes the daily cap at a small per-image cost. A refused or quota-stopped prefetch of the next shot only logs a warning: the current review continues and the next shot renders in its own turn.

The manual Modal route supports approved image files mapped by character ID in `keyframes.json` under `references`. Set `character_workflows` to an object keyed by the comma-separated, sorted cast IDs for each combination. Each entry has `workflow`, `output_node` and `engine`, with the graph binding the relevant `__FOLIOCASE_REF_<character-id>__` markers. This route handles cast sets without complete supported Drive inputs. The built-in FLUX Schnell graph handles reference-free shots.

### Review flagged shots in a private preview

Start **M2 → Drive Preview** on the same episode with its source, scene, tier and directions unchanged. Leave approval, seed and retry fields blank. The job can resume an existing four-take creative hold from R2. It keeps the original rejected reviews and records the selected image and review hashes separately.

Full-episode previews can send eligible takes with cosmetic issues to creator review. The original reviews remain in the checkpoint.

- Minor positioning differences, and lettering on an otherwise correct picture, go to creator review at once. Lettering or staging misses get one corrective take; the better of the two is then used, because more takes rarely remove generated lettering.
- Identity misses (wrong character, or a face or wardrobe unlike the approved portrait) can use all four takes. Full episodes hold when all takes have identity flags.
- After the fourth take the runner prefers images without identity flags, then without visible text, then a completed review, then minor placement issues, then the latest take.
- Blank or corrupt images are never used. The runner retries invalid generated images within the take limit, and holds only when no usable image remains. Older visual audits may lack explicit identity checks. Verify the characters yourself, especially when Gemini was unavailable.
- After two animation failures on a story cut, an eligible take may go to creator review. Confirmed motion, action or identity failures can trigger one more targeted take using the installed hero profile or the detailed LTX profile. A completely frozen clip, an identified cast mismatch or a keyframe with a camera push cannot fill a story shot in the full episode. A brief pause within an animated clip can go to review. Existing still or least-flawed selections are reopened from their saved takes, and completed cuts with eligible selections are reused.
- Final Drive Preview logs identify the scene being finished. FFmpeg calls through the preview render helper have a 15-minute deadline.
- Scenes and shots held by an older run resume under these rules on the next ordinary Drive Preview, with no manual state or retry input.
- Open **Actions → run → Artifacts → takelab-keyframes** for side-by-side JPGs with the shot ID, take numbers, findings and selected image. These artifacts are available for seven days for runs with flagged images, including failed jobs that produced sheets. Check the actual moving scene and audio in Drive before using the preview approval code. The workflow never grants approval on your behalf.

### Recover a daily worker failure

Use a fresh M2 Drive Preview on the same episode, scene, tier and directions. Leave seed, retry shot, correction and approval empty. The runner reads the latest R2 checkpoint and checks its source. The Actions summary lists confirmed motion failures by shot, stage and take. The worker also logs where an exception occurred without printing raw commands or signed URLs.

- A confirmed invalid keyframe can use the remaining attempts. If the last image is invalid, an earlier eligible reviewed image can still be selected for creator review.
- A short animation or Foley take gets an extra half-second of source generation on the second attempt. The delivered duration stays locked. Black frames, frozen video and silent Foley get targeted corrections. The first failure can be recovered in the same run or from a held checkpoint.
- A technically failed take can never supply preview media. If the other animation take passed local checks and has a creative rejection, it remains eligible for creator review subject to the identity checks above.
- Both technical attempts failing, an unresolved submission, a changed request, an unknown worker error or a fixed lip-sync graph need investigation. Inspect the Actions summary and worker location before changing the graph or supplying a corrected state. Repeating the same held run does not grant more attempts.

### Review a saved storyboard offline

Run from the repository with `PYTHONPATH=src` and a local, unpacked TakeLab bundle.

```sh
python -m foliocase.trials.takelab_storyboard_report PATH_TO_BUNDLE --output output/trials/takelab-storyboard/review
```

Open `index.html` to compare revised story briefs and prompts with the saved stills, clips, and reviews. `storyboard.json` includes native model settings, request provenance, and holds. Use `--corrections PATH_TO_JSON` to propose changes using an object keyed by shot ID. Each correction can specify `opening`, `action`, `ending`, `framing`, `camera_angle`, `camera_movement`, `props`, and `requires_end_frame`. The report reads the source bundle and writes local review files. It makes no provider or Modal calls. Proposed corrections in a report are drafts for the timed shot plan.

For a new shot that requires an ending, put a reviewed, full-size PNG into the exact keyframe plan with `python -m foliocase.trials.takelab_keyframes approve-ending PATH_TO_BUNDLE --shot shot-001 --image ending.png`. The approval is tied to the image and the storyboard revision. The built-in LTX I2V profile then guides both endpoints. The normal Wan 5B recovery profile is for shots that take an opening image only.

### Plan shots that are easier to animate

Use a medium or close shot of one foreground subject for most dialogue and reactions. Use a wide for new geography or an action that needs the group. Place a clue insert when the viewer learns something new, then show the consequence. Keep background extras anonymous unless the viewer needs to identify them. The fiction writer uses this guidance on new drafts. Existing writing passes can still reuse their saved results.

Compose an opening still around the subject, position, props and framing. Give the motion model one observable action, its result and at most one camera move. For example, in a tight insert Kabir's fingers hold the silver coin flush against the receiver. The coin trembles slightly while the grip and camera stay steady. Keep the intended clue visible. Use a required ending image when a reveal or physical change depends on the final frame. The [LTX-Video prompt guide](https://github.com/Lightricks/LTX-Video#-prompt-engineering) and [ComfyUI workflow examples](https://github.com/Lightricks/ComfyUI-LTXVideo#example-workflows) show the underlying image-to-video approach.

A new storyboard assigns clear hands-only and waveform-only inserts detail framing and an empty shot-level face cast. The scene still retains its cast and narration. The separate visual review checks composition, props and action. Face shots keep their reference and identity checks. A close-up that could include a visible person keeps its planned cast. Narration and beat context stay available in the storyboard for timing and review. Image generation uses the opening composition and motion generation starts with the requested action.

Run a fresh private preview from the branch with the updated compiler and leave shot retry, correction and approval empty. The daily runner keys its source index by storyboard version and logs which version it captures or reuses. This recaptures sources on a compiler upgrade and gives changed source bundles their own generation checkpoints. Saved pre-storyboard and version 1 deliveries can still reconstruct their original prompts for playback. Earlier held archives remain available for comparison. A changed native shot plan may require new keyframes and clips. For an illustrated episode dominated by dialogue and inserts, the existing **2.5D** style provides camera movement from stills without running generative video for every shot.

### Validate, install and test two-round animation

Run **TakeLab - Validate and prepare motion** with its default `validate` operation for offline fixtures. `validate_and_install_wan_flf` runs the same checks and installs the pinned Wan 14B FP8 experts, Lightx2v LoRAs, encoder and VAE into the configured Modal Volume. Installation is an explicit cloud operation and stores about 38 GB. The same setup is available as `profile=wan_flf` in **TakeLab - Prepare motion model**.

For a paid private test, start **M2** in `preview` mode with a buffered episode and `takelab_pilot=batch` or `takelab_pilot=wan_flf`. The pilot selects Long scenes 1 and 4 from matching saved storyboard sources and stops if those sources need a fresh full export. Open **Artifacts → takelab-batch-review** for the review manifest and any finished scene MP4s. The full-episode Drive approval flow applies after every required cut is ready.

The batch loads a saved scene once per bounded chunk. The Actions runner reviews rendered snapshots with up to three concurrent reviews and saves receipts against the latest cumulative revision. A confirmed failure with an actionable correction can run in round two. Reviewer outages keep the rendered result for a later review. A changed predecessor triggers a fresh continuity check on the next accepted clip. The Modal worker stays warm across picture QC rejections. Its configured idle scale-down still applies after the batch returns.

The ending-image pass edits the exact approved opening only for shots whose brief requires an ending. It saves the candidate before review and preserves its hash for retry or inspection. The usual Cloudflare quota pause applies, with saved candidates reused on resume. The optional Wan profile uses the documented 16 fps, four-step two-expert workflow. GPU quality is reviewed on the delivered clip, including its final frame. For scheduled runs, `TAKELAB_BATCH_MOTION` and `TAKELAB_WAN_FLF` are explicit repository options.

### Pilot Wan recovery on one held animation shot

1. Run **TakeLab - Prepare motion model** with `profile=wan_recovery`. This one-time Modal Volume setup verifies about 18.1 GB of model files.
2. Run **TakeLab - Private hosted scene** with `step=recover-motion`, `state` set to the latest R2 checkpoint for the held cut and `shot` set to the exhausted animation shot ID. Leave `correction` empty to use the saved review direction. The runner verifies the previous rejections and the approved source keyframe before generating one Wan2.2 take. It reuses the previous shot's reviewed ending for continuity where applicable.
3. Open **Artifacts → takelab-motion-recovery** on the Actions run to play the clip and read its review or see a technical failure report. The result is saved with the cut in R2. If Gemini was unavailable after the render, rerun the recovery step with the latest checkpoint to review the saved clip. Once you have reviewed the pilot, setting `TAKELAB_WAN_RECOVERY=true` as a repository Actions variable enables one Wan take for each other eligible held animation shot on a fresh full-episode M2 Drive Preview.

The episode still requires a reviewed animation for every shot and uses the regular Drive Preview approval before release. Use the keyframe recovery flow for holds that occurred before motion planning.

### Recover a rejected daily keyframe

Actions logs show the shot, take, failed checks and suggested correction for each rejected keyframe. An ordinary run that encounters an existing four-take hold reads the saved review from R2 and prints the latest rejection. No manual ZIP download is needed. The log contains the correction, so keep private information out of correction text.

1. Open **M2 → Run workflow** on the updated branch. Select **preview** and the same buffered episode. Keep its source, scene, tier and directions unchanged. Leave approval and `TAKELAB_DAILY_SEED_STATE` empty.
2. Set `takelab_retry_shot` to the held ID, for example `shot-005`. Leave `takelab_correction` blank for automatic correction. The runner combines the latest reviewer suggestion with guidance for recurring issues. Visible lettering on a held shot triggers a plain, softly blurred background. Repeated identity failures emphasize reference matching, and repeated visual failures simplify the staging. These rules run locally without a separate model call. An explicit direction of up to 400 characters overrides the rules. Repeating the previous manual direction stops before GPU dispatch.
3. The job verifies the four rejected reviews and their exact images, then creates a new R2 revision with a replacement fourth take. The original archive stays intact. Approved shots and their reviews are reused. The replacement must pass the usual checks before the scene can proceed to motion and Drive Preview.

Each new recovery advances the rejected take's seed. The shot's `recovery.json` in the new R2 revision preserves that seed and direction across resumes. Existing archives without that file keep their original seed calculation. Each recovery dispatch can incur GPU and review charges. If review was interrupted after the replacement was saved, resume with both retry inputs empty. These inputs apply only to held keyframes before motion planning. Technical and motion holds still require separate recovery.

### Compare the two motion profiles

Run **TakeLab - Private hosted scene → compare** once with the exact R2 key from `capture` or a keyframe checkpoint before motion planning. The workflow shares reviewed keyframes, shot timings and seeds across both variants and returns private scene MP4s in the `takelab-motion-comparison` Actions artifact. A rejected variant has a hold record with its checkpoint. Comparison uses separate checkpoints and leaves the production Drive Preview and YouTube queue untouched. Compare faces, cuts, motion and voice timing at playback speed. Use the Actions receipt with Modal usage to measure cost per accepted scene.

### Audio routing

The Long and Short keep their existing FolioCase voice and music paths. ElevenLabs, Indic Parler or other configured TTS creates narration and spoken character lines. Background music comes from the selected FolioCase music source and is timed and ducked by FFmpeg on the runner. Stock SFX and room or street textures use cached assets, licensed recordings or existing local recipes. A described crowd murmur can use the custom sound cue path, with an approved recording or the configured sound provider. Treat intelligible background dialogue as a separate voice cue.

Optional generated Foley and lip-sync use their own configured ComfyUI profiles on Modal. The standard motion installer provides picture motion and leaves those optional model installs separate. Reviewed Foley replaces only explicitly matched stock cue kinds inside its shot. Authored story cues, background ambience and cues in other shots stay in the mix. FFmpeg places the stems and masters the output. The first full hosted motion comparison and Drive Preview still need live acceptance.

### Preview and release handoff

1. Private pilots write through the existing `FolioCase/trials/` path or a virtualenv/local fixture under existing `output/trials/` conventions. A paid cloud pilot is a separate opt-in integration exercise. The stock FolioCase Trial remains the free-resource route.
2. M2 creates the actual Drive Preview from final Long and Short bytes. `preview_sha256` is FolioCase's approval identity. Keep cloud plan and clip hashes as linked provenance. A changed output or metadata choice needs a new preview and decision.
3. Route release through `episode_release.py`. Use only the exact selected title and saved preview. Reuse a stored `youtube_video_id`, upload Long before Short, attach captions to the saved Long, preserve scheduling and archival. The proposed 8 MB resumable chunks are a throughput setting to verify separately in the existing uploader. A remote upload can succeed before a local receipt write. Reconcile unknown outcomes against YouTube before resending and hold ambiguous attempts for operator review.
4. Keep the authoritative receipt in FolioCase. An auxiliary cloud receipt may reference the same IDs and digest if needed for retention. After verifying the archive and its links, expire unreferenced clips and Foley through the chosen retention policy. Hold objects referenced by pending approvals, active jobs or recoverable releases. Never expose YouTube OAuth credentials to render workers.

## Pilot order and acceptance

1. **Offline adapter and picture import.** Use a single authored private scene and a compatible supplied plate or the offline TakeLab fixture below. Verify source schema, output frame count, timeline mapping, hashes, captions and no extra sound layers. Run twice and inspect immutable result reuse where a persistent store is in use.
2. **One paid L40S scene.** Use a reviewed close-up, hand/prop contact and a narrator cutaway. Validate frozen motion detection, clean lines, identities, Hindi dialogue and contact timing. Record the cold plan, actual fresh calls, retries, model VRAM, elapsed time and invoice units. Repeat from the same plan to confirm a zero-GPU-dispatch cache hit. Change one input and verify only dependent stages miss.
3. **Matched private comparison.** Compare the current FolioCase baseline, TakeLab finishing and the selected v2 candidate at matched loudness. Keep the same narration, cut durations and canonical refs. Review audio-only, silent picture with captions, full playback, phone and headphones. Log timestamp, scene or shot, issue, expected behavior, keep/adjust/block, active retake minutes and owner.
4. **Full Drive Preview.** After one scene passes, test multiple reels and both cuts. Check vertical crop and separate Short performance. Validate the existing story approvals, cache/receipt persistence and release fixtures before any production toggle. Rollback routes a new render to the prior picture engine and keeps the saved approvals and receipts.

### Run the private scene adapter

In the portal, choose **M2 → Private Trial**, select a saved episode and one scene, then set **Trial output** to **Drive preview and TakeLab bundle**. In GitHub Actions use `mode=trial`, `trial_episode`, `trial_scene` and `trial_takelab=true`. The workflow uses its existing Drive credentials. It saves the verified ZIP under `FolioCase/trials/<episode>/takelab/` using the Trial folder's existing access. Identical ZIP bytes reuse the saved file. Download and extract the ZIP on the host where you will finish the scene. Use the `finish` command below with that directory as the bundle. The finishing host needs the external TakeLab checkout and its CPU dependencies.

The local M2 Trial entry point can export one saved FolioCase scene. Use it from the repository root with the usual FolioCase Drive credentials and FFmpeg. `TRIAL_ID` can be a prepared Trial or the ID of a saved buffered episode that the Trial path can copy. An entry still in Content queue goes through ordinary Trial preparation first.

```powershell
python src/m2_render_upload.py --mode trial --trial-episode TRIAL_ID --trial-scene SCENE_NUMBER --trial-art reuse --trial-takelab
```

Use `--trial-takelab-drive` instead of `--trial-takelab` when the destination is the private Drive Trial ZIP folder.

The command prints a bundle path under `output/trials/takelab/<episode>/scene-<number>/<revision>/`. The adapter works from the scene clip before the intro and outro are added. The bundle has a 24 fps silent picture, the dry 48 kHz voice with end padding as needed, and the source-shot frame and sample mapping in `render_plan.json`. FolioCase's native picture cuts remain in the supplied clip. TakeLab uses a timed scene beat to finish it. The bundle turns off TakeLab score, room and Foley so the result can be compared with the existing FolioCase mix. An existing matching Drive Trial preview is reused and kept intact.

If the saved `episode.json`, isolated scene voice and matching scene-only picture are already available locally, compile without Drive or TTS. From the repo root in PowerShell:

```powershell
$env:PYTHONPATH = 'src'
python -m foliocase.trials.takelab export PATH_TO_EPISODE_JSON --scene SCENE_NUMBER --voice PATH_TO_DRY_VOICE --picture PATH_TO_SCENE_CLIP
python -m foliocase.trials.takelab finish PATH_TO_PRINTED_BUNDLE --checkout PATH_TO_TAKELAB --python PATH_TO_TAKELAB_VENV_PYTHON
```

The external Python environment needs TakeLab's CPU requirements. `finish` launches its local compositor, verifies the exported file digests, and prints the silent candidate `results/<engine-revision>/picture.mp4`. The same result directory keeps the TakeLab delivery and `receipt.json`. Repeating the same bundle and engine verifies and reuses the result. The candidate is for private comparison. Import into a production cut, automated Drive preview packaging for the candidate and Modal inference are subsequent milestones.

| Quality to demonstrate | Evidence |
| --- | --- |
| Motion, staging and continuity | No unmotivated freezes, broken anatomy, stray text or switched faces in the reviewed scenes. A shot's action and reaction have readable anticipation, contact, settle and neighboring screen direction. Distinct legitimate holds stay intentional. |
| Voice, Foley, music and room | Clear Hindi words and names, appropriate spatial reverb, cues at their intended action, intentional silence maintained, no doubled accents, and separate post-mux loudness and true-peak measurements. |
| Picture and delivery | Matched frame spec and exact expected totals, no unintended black gaps, correct A/V endpoints and join timestamps, readable captions/title, valid Long/Short shape, digest verification and repeatable approved bytes. |
| Recovery and approvals | A partial worker retry reuses verified jobs, a stale preview or wrong title is held, an existing Long ID is reused and a Short is issued only after its Long. A Trial produces no uploads. |
| Runtime and spend | Record p50/p95 shot times by tier, queue and startup, sum of allocated GPU-seconds, total wall time, R2 bytes/ops, model-volume size, VLM usage and manual retake time. |

The proposal estimates Stage 0 at about 2 minutes, Stage 1–2 at 10–18 minutes, Stage 3 and Stage 4 at about 3 minutes each, and Stage 5 at about 2 minutes. It mentions around 45–55 GB in the model volume and a 20–30 s compatible concat. These are figures to measure, including how overlaps affect end-to-end wall time.

| Proposed runtime tier | Clip estimate | Wall-clock estimate | GPU + VLM estimate |
| --- | ---: | --- | --- |
| 3.5 min | ~57 | 10–12 min | ₹165–₹190 |
| 6 min | ~90 | 14–16 min | ₹240–₹275 |
| 10 min | ~145 | 18–22 min | ₹380–₹430 |
| 15 min | ~210 | 24–28 min | ₹540–₹620 |

The pasted proposal also assumes Modal credits, R2 under 10 GB, free egress and a volume allowance, and names RunPod L40S as a possible later comparison at 15–20+ videos per month. Use these as hypotheses. Keep a log for billed usage and rejection-driven waste, and require a measured pilot before raising concurrency or making price or throughput commitments.

Use [FolioCase testing](../TESTING.md) and the existing `test_trial_mode.py`, `test_video_style.py`, `test_production_qa.py`, `test_episode_packaging.py` and `test_p0_production.py`. Add targeted adapter coverage for legacy/no-new-fields episodes, cut and frame mapping, shot tier overrides, cache invalidation, partial results and phase-specific budgets when implementing the feature. Exercise exact saved preview approval, existing YouTube ID reuse and Long-before-Short release order.

## Nine-minute compatibility and cost

A nine-minute Long needs an episode-level FolioCase assembly. The stock TakeLab CLI limits one reel to 240 seconds and 100 shots, exports 1280 × 720 at 24 fps and configures up to two GPU workers per app. The proposed 1080p, ten-worker v2 needs its own dispatch and conformance. At the proposed 4.5-second maximum, nine minutes of all-generated picture needs at least 120 shots. Use short reels for archive-based testing, for example three roughly three-minute segments aligned to scene boundaries. Keep one absolute edit clock and validate the joins. The existing Long picture clock is 25 fps and the Short clock is 24 fps. Remap picture at the cut boundary and preserve caption times, narration length and scene/cue positions. Use a separate portrait plan for the Short.

Start with the picture-only adapter and existing FolioCase audio. Benchmark the concrete narration I2V graph, a 14B hero shot and a visible Hindi dialogue shot on one L40S. Then check the combined keyframe, animation, post-processing and Foley pipeline for GPU memory, retries and measured time. Gate the full cut on the results. Test WhisperX only where saved voice timings are insufficient. Compare optional lip sync, Foley, spatial mix and mastering changes separately so faults can be traced to the stage that introduced them.

For budgeting, Modal's published Starter allowance is $30/month in compute credits, with an L40S base rate of $0.000553/second. The rate depends on summed billable container time. Ten L40S containers billed for 15 minutes each consume 150 GPU-minutes. Startup, retries and time before scale-down count when billed. Modal Model APIs and third-party TTS, VLM, Actions and R2 usage have their own billing. [Modal pricing and included usage](https://modal.com/pricing)

| Summed L40S minutes per nine-minute job | Example Modal compute per job | Jobs in $30 |
| ---: | ---: | ---: |
| 100 | $3.69 | 8 |
| 120 | $4.43 | 6 |
| 150 | $5.53 | 5 |
| 180 | $6.64 | 4 |

The example adds two physical CPU cores and 16 GiB RAM per active GPU worker at published base rates, or about $0.03688 per GPU-worker-minute. It omits separate CPU-only preparation, other runs, storage, regional premiums, external services and Short compute unless it is already included in the measured minutes. The 120–180 minute scenario supports planning around 4–6 Longs, subject to actual usage. To fit eight or ten jobs within the allowance, total Modal compute must average at most $3.75 or $3.00 per job. Under the example worker profile, those budgets allow about 102 or 81 GPU-worker-minutes before any additional compute. Measure all stages and retries on an actual job before scheduling the backlog. The Workspace usage budget applies before credits and the spend limit caps out-of-pocket charges on Modal. [Modal rates](https://modal.com/pricing) · [Modal budget definitions](https://modal.com/docs/guide/budgets)

## Episodes already in the FolioCase queue

The rollout design accepts existing submissions and buffered episodes by their original IDs. With v2 off by default, queue processing stays on the existing M1 and M2 paths. Enable v2 only for a deliberately selected private pilot or eligible preview candidate. The adapter writes a separate plan and worker artifacts from read-only inputs. Existing entries can be used without re-import or JSON migration.

| Current state | Handling |
| --- | --- |
| JSON imported through Content queue | M1 reads legacy inline content or hydrates `submission_ref` from `state/submissions/` using its saved digest. Authored final narration bypasses rewriting. Briefs follow the existing writing path. M1 and editorial state determine whether the episode is ready for M2. |
| Waiting for story, claims, cast, visuals or runtime | Resolve the existing hold in FolioCase. The new picture backend cannot clear it or change selection order. |
| Buffered and eligible | Target the existing episode ID. Reuse matching voice, timing, approved references, authored cues and shot locks. Legacy missing v2 tags receive adapter defaults. Review missing data needed for lip sync or canonical refs as a pilot finding. |
| Existing Drive Preview | Keep the saved preview and its digest. Try alternate footage in Trial first. Changed output bytes require a fresh Drive Preview and matching creator approval. |
| Approved, partially uploaded or archived | Preserve approval and upload state. Resume from the stored YouTube ID where applicable and finish release with the original approved media. Keep archived episodes out of v2 batch selection. |

Before a batch rollout, inventory the 8–10 existing entries by ID and state in the portal or through a read-only Drive check. Confirm which ones already have voices, previews, claim/story decisions or upload receipts. A queued submission does not consume Modal credits until it is selected for actual cloud work. Shared assets and matching results can be reused. A different action, audio segment or finished picture generally needs new worker output. [FolioCase queue storage](../OPERATIONS.md#where-queue-content-is-stored)

## TakeLab archive reference

These sections describe the separate TakeLab snapshot that was reviewed. File names in this reference resolve within that snapshot. On this workstation it lives at `C:\Users\KARAN\Downloads\TakeLab-Cloud\TakeLab-Cloud`. Keep trial inputs private and use the existing `output/trials/` location for FolioCase artifacts. The archive's example paths are placeholders for those private inputs and exports.

TakeLab is the working reference for measured voice-led edits, cast anchors, bounded retry, per-shot visual QC, exact effect offsets, clean layer compositing, stems, encoded QC and immutable delivery. Its worker stack and output spec are different from the selected v2 candidates. Use the measurements here as a baseline for comparisons. The v2 targets and thresholds above require their own proofs.

### Setup

Run archive commands from the TakeLab directory. Use Python 3.12 to match the GitHub dispatcher. The CPU tools use NumPy and SciPy. The cloud dispatcher additionally uses Modal and boto3. Its Modal images use Python 3.11 and carry their own model dependencies. FFmpeg and FFprobe need to be on `PATH`. Choose a build with `libx264`, `drawtext`, `ebur128` and the codecs and filters needed for your media. Ubuntu CI installs `fonts-dejavu-core`. For Hindi labels, test Devanagari glyph coverage and shaping on the actual runner. TakeLab calls `drawtext` without a `fontfile` override.

**Windows PowerShell**

```powershell
python -m venv .venv
$python = '.\.venv\Scripts\python.exe'
$env:PYTHONUTF8 = '1'
& $python -m pip install -r requirements.txt
ffmpeg -version
ffprobe -version
& $python -m unittest -v test_bridge
```

`PYTHONUTF8=1` handles the scripts' default-encoding JSON reads and writes on Windows, especially Hindi episode text and delivery documents. Save the input JSON and story as UTF-8 without BOM.

**Ubuntu**

```bash
sudo apt-get update
sudo apt-get install -y python3-venv ffmpeg fonts-dejavu-core
python3 -m venv .venv
source .venv/bin/activate
export PYTHONUTF8=1
python -m pip install -r requirements.txt
python -m unittest -v test_bridge
```

Use the same virtual environment to install `requirements-cloud.txt` when staging, using the cloud CLI or downloading. It includes `requirements.txt`.

### First offline reel

Create a private input folder. Supply a short, dry `voice.wav` and a matching `picture.mp4` from your own or authorized assets. The picture's audio is discarded. This example assumes exactly six seconds of narration and picture. Put the following in `episode.json`. Update both timing boundaries for your footage. The sound settings here leave only the voice.

```json
{
  "style": "western_ink",
  "seed": 417,
  "grade": false,
  "music": "off",
  "room": "off",
  "foley": "off",
  "cast": {},
  "beats": [
    {"text": "The courier stops at the window.", "end": 3, "events": []},
    {"text": "The courier opens the letter.", "end": 6, "events": []}
  ]
}
```

```bash
python local_finish.py ../trial01
python local_finish.py ../trial01 --out ../trial01-preview
```

In PowerShell use `& $python` in place of `python` to call the virtual environment set up above. The first command should show `supplied_picture: true`, `alignment: "timed"`, `144` frames, `2` shots and `hardware_calls_upper_bound: 0`. The second command requires a fresh output directory. Start review with `preview.mp4`, `report.json`, `preview.qc.json` and `timeline.json`. The supplied-picture route adds a staging and continuity review note by design. The working directory and local object store are temporary, so subsequent local exports start with a fresh store.

The two templates cover other input paths. `examples/pilot/episode.json` has two timed three-second beats, one cast member, and a 16-request cold plan with no supplied picture or reference. `examples/minimal/episode.json` uses `examples/minimal/story.txt`, automatic cast extraction and estimated cut times. Both templates need your own `voice.wav`.

### Episode contract

```text
trial01/
  episode.json
  voice.wav
  story.txt          # required if beats is absent or empty
  score.wav          # required with music=file
  room.wav           # required with room=file
  picture.mp4        # optional full picture
  background.mp4     # alternative base, requires actor.mov
  actor.mov          # alpha layer
  atmosphere.mov     # optional alpha layer
  foreground.mov     # optional alpha layer
  refs/
    courier.png      # optional PNG for a declared cast ID
```

#### Top-level JSON

The validator rejects extra JSON keys. In particular, `fps`, `size`, `max_shot_s` and `story` are assigned internally. The CLI always uses 1280 × 720 and 24 fps.

| Field | Accepted value and default |
| --- | --- |
| `style` | Preset ID from `styles.json`. Default `western_ink`. |
| `seed` | Integer `0` to `1000000`. Default `417`. |
| `grade` | JSON boolean. Default `true`. Uses the selected preset's global grade. An explicit `ink` effect still applies independently. |
| `cast` | Object mapping up to eight IDs to non-empty visual descriptions of up to 420 characters. Omit it for cloud cast extraction. Use `{}` when the episode declares no characters. |
| `beats` | Array of beat objects. If missing or `[]`, supply `story.txt`. Omit the field or supply an array. |
| `music` | `procedural` (default), `file`, `ace`, `off`. |
| `room` | `auto` (default), `file`, `off`. |
| `foley` | `local` (default), `hunyuan`, `off`. `hunyuan` is rejected for supplied full picture or supplied background. |

Episode and cast IDs match `^[A-Za-z0-9][A-Za-z0-9_-]{0,47}$`. Use distinct IDs for revised uploads and stable character IDs for references. A provided `refs/<cast_id>.png` must match a declared cast member, begin with a PNG signature and fit within 8,000,000 bytes. Worker image decoding separately rejects images above 20 megapixels. The plan checks the PNG signature and size, with decoding deferred until a worker reads the image. On the auto-extraction path, supply an explicit cast if total original beat text plus separators exceeds 18,000 characters.

#### Beat JSON and the frame clock

| Field | Contract |
| --- | --- |
| `text` | Required. Non-empty, up to 1,600 characters, with no NUL. Use it to describe the action or story beat. |
| `end` | Optional, non-negative absolute seconds from the reel start. Give it on every beat or omit it from every beat. |
| `events` | Optional array of up to 12 cues on a single-shot beat. `[]` suppresses automatic accents. |
| `allow_hold` | Optional JSON boolean. Overrides the preset hold allowance during generated-take technical checks. |
| `particles` | `off`, `dust`, `embers` or `rain`. An explicit value wins over the planner. |
| `ink` | Optional JSON boolean. In `anime_manga`, `true` desaturates the final eight frames of each resulting shot. |
| `label` | Optional non-empty, single-line literal title of up to 40 characters. Use on a single-shot beat. |

The first audio stream of `voice.wav` is decoded to stereo float at 48,000 samples per second. TakeLab requires 1–240 seconds of audible audio with RMS above `0.0001`. It uses `total_frames = ceil(voice_samples / 2000)` and pads only the end up to the next frame. It preserves narration timing. Supply actual measured timings after narration and intentional pauses are fixed.

`end` is rounded to the nearest 24 fps frame. The last rounded boundary must match the narration grid within one frame and is then set to `total_frames`. Boundaries must increase and every beat must occupy at least 24 frames through these CLIs, including the supplied-picture route. If `end` is omitted, beats receive time proportional to whitespace-separated word counts. `story.txt` paragraphs split on blank lines. Estimated timing adds a review note. The code has no speech or word aligner.

A beat longer than its preset limit is split into evenly spaced shots on the same timeline. For example, an eight-second `western_ink` beat becomes two four-second shots. Shot IDs follow `b001_01`, `b001_02`, `b002_01`. `start_frame` is absolute and `frames` is the segment length. Use at most 100 shots after splitting. A `label` or an `events` key, even `events: []`, requires a single resulting shot. Keep a beat with `ink` or forced particles short if you want the effect only once.

#### Cue JSON

```json
{"kind": "paper", "frame": 32, "pan": 0.25}
```

- `kind` accepts `paper`, `cloth`, `step`, `wood`, `metal`, `swoosh`, `bell`, `door` or `none`. `none` is ignored by finishing.
- `frame` is a zero-based integer relative to the shot and must be less than its frame count. `pan` defaults to `0` and accepts `-0.6` to `0.6`.
- Cue onset lands on `(start_frame + frame) × 2000` samples. A cue on relative frame 32 in a shot starting at absolute frame 72 hits sample 208,000, or 4.33333 s. The mixer compensates for leading time in the effect and clips sound at the reel boundaries.
- On supplied picture, authored events are the only accent source. With generated shots, omit `events` to let the visual contact pass propose an accent. Leave `foley: "off"` and use `events: []` when both cue and Foley layers must be empty. `foley: "off"` alone leaves the accents stage active.

#### Media sizes and validation

| Input | Limit or rule |
| --- | --- |
| Files in an inbox episode | 20 objects. Staging recognizes only the named media files and PNGs under `refs/`. |
| `episode.json` | Up to 500,000 bytes at load. |
| `story.txt` | Up to 24,000 bytes at load. |
| `voice.wav` | Up to 120,000,000 bytes at load, besides duration and RMS checks. |
| `score.wav` | For `music: "file"`, at least narration length and RMS above `0.00002`. Prepare it through the last frame boundary for continuous coverage. |
| `room.wav` | For `room: "file"`, at least 0.5 s and RMS above `0.00002`. Short ambience loops with crossfades. |
| Layers | A probeable video stream duration. Preflight allows half a frame of tolerance. Compositing checks exact per-shot frame counts. Supply full-duration, 24 fps tracks aligned from reel time zero. |
| Generic object | Up to 500,000,000 bytes. `Bridge.getj()` caps JSON reads at 2,000,000 bytes. |

`picture.mp4` is scaled to fill and center-cropped. `background.mp4` and each `.mov` must be approximately 16:9, with aspect-ratio difference below `0.01`. A `.mov` must report an alpha-capable format such as `argb`, `rgba`, `yuva*` or `gbrap*` in FFprobe. QuickTime Animation (`qtrle`) is one candidate. Supply either `picture.mp4` or `background.mp4`. Background replacement requires an existing `actor.mov` matte. The matte can also overlay a full picture or generated shot.

### Picture processing

| Style ID | Picture direction | Max shot | Default hold | BPM |
| --- | --- | ---: | --- | ---: |
| `painted_fantasy` | Watercolor architecture, botanical detail, gentle drift | 4.75 s | Off | 78 |
| `anime` | Cel shadows, decisive action, controlled reaction push | 3.75 s | Off | 104 |
| `manga` | Monochrome ink, hatching, restrained movement | 4.25 s | On | 66 |
| `chibi` | Compact silhouettes, springy reaction, pastel fill | 3 s | Off | 116 |
| `western_ink` | Hand-inked historical cartoon, bold silhouettes | 4 s | Off | 84 |
| `anime_manga` | Color cel animation with optional brief ink emphasis | 3.5 s | On | 94 |

Each profile in `styles.json` owns art and motion prompts, negative prompt, shot limit, hold default, color filter, room type and music parameters.

1. Qwen3-VL 4B optionally extracts a cast registry, then directs groups of up to six shots using the prior two descriptions as context. Directions carry ID, initial pose and location (`picture`), physical action (`motion`), screen position and props (`blocking`), cast IDs, Foley prompt, intensity, accent, contact description and optional particles. A shot can list at most three cast IDs. Planning uses supplied text and the calculated frame grid. Speech alignment and lip sync are outside its scope.
2. FLUX.2 Klein 4B makes missing references for used cast members at 768 × 1024 and shot keyframes at 1280 × 704. The still stage uses four inference steps and request-specific seeds.
3. Wan2.2 TI2V 5B requests `max(33, 4 × ceil((shot_frames − 1)/4) + 1)` frames at 1280 × 704, with 40 steps. The worker trims surplus frames and the conformer converts to 24 fps and center-crops to 1280 × 720. Check edge framing and essential props.
4. Technical checks decode every frame at reduced luminance resolution. Frame-count mismatch rejects a take. A black run longer than `max(4, frames × 0.12)` or an unapproved hold longer than `max(9, frames × 0.56)` also rejects. Suspected brightness flashes are flagged.
5. Vision evaluates up to nine sampled frames, relevant cast anchors and a previous-shot endpoint when available. A veto or a component score below 60 rejects. Identity, motion, staging and line stability are weighted 35/25/25/15 with a flash penalty capped at eight points. Score below 78 or flashes trigger manual inspection.
6. A rejected shot gets one corrective keyframe and animation attempt with a new seed. Two rejected takes stop the render and write failed-shot metrics to `review/<episode>/<hash>.json`. Worker errors or malformed replies can stop a job before a creative retry. Review cuts around regenerated takes.
7. For an automatic accent, vision rechecks up to six frames on either side of its contact estimate. If no exact frame inside that window is confirmed, the cue is omitted and flagged. An explicit `events` key takes precedence.

#### CPU layer order

The base is generated picture or a supplied base. Actor, atmosphere, optional dust/rain/embers and foreground are composited in that order. Full-length tracks are sought to each shot's absolute offset. The CPU particle field uses global reel time and the episode seed, independent of scene geometry. Grade, optional `ink` and the literal `label` follow. Titles use a UTF-8 text file with FFmpeg expansion disabled. Each shot's frame count and dimensions are checked before the concat. The joined picture is checked against the total frame count and duration.

### Audio and mastering

| Stem | Source and behavior |
| --- | --- |
| `voice` | Fixed narration resampled to 48 kHz stereo and padded on the final frame boundary. Input video audio is discarded. |
| `score` | The shipped `procedural` default uses an episode-length score engine. `file` reads `score.wav`. `ace` is the optional Modal score stage. `off` leaves this stem silent. |
| `ambience` | `auto` supplies a local room bed. `file` reads `room.wav`, including looping if needed. `off` leaves this stem silent. |
| `foley` | `local` adds textures shortly before qualifying `paper`, `wood`, `door`, `step` and `metal` contacts. `hunyuan` reads video-conditioned Foley per generated shot and requires audio covering at least 90% of that shot. `off` disables this stem. |
| `accents` | Authored or visually confirmed actions mapped to local effects. Missing events leave this stem silent. |

The mixer normalizes beds using active RMS and peak ceilings. The internal defaults are −28 dB for music and −36 dB for room. Voice activity uses 10 ms blocks with roughly 50 ms lookahead. Speech ducks score by up to 7 dB, room by 2 dB, Foley by 3 dB and accents by 1.5 dB. Impacts can reduce score by a further 4 dB and Foley by 3 dB. `mix.json` measures background contrast during the first 120 ms of a cue and reports voice RMS separately. Check dialogue intelligibility by listening. A mono loss beyond 5 dB triggers a note.

Mastering measures EBU R128 loudness, applies gain within ±9 dB, limits at 192 kHz and encodes 48 kHz stereo AAC at 320 kb/s. It measures the encoded result, with up to three passes toward −16 LUFS ±0.55 LU and ≤ −1.2 dBTP. A configuration requiring more than 6 dB of peak shaving stops. The report tracks audio/video endpoint offset above 65 ms, start offset above 50 ms, loudness or peak outside target, black, freeze, silence and possible cut times. Possible cuts are informational. Mastering verifies the output video packet hash against the assembled picture.

`python media.py SOURCE.mp4 NEW.mp4 --target -16` masters an authorized existing video into a fresh MP4 and `NEW.qc.json`. It accepts targets from −24 to −12 LUFS and preserves video packets. [Decisions to validate](#decisions-to-validate-before-scaling) covers the separate FolioCase mastering target.

### Private cloud operation

#### Services and credentials

The dispatcher expects a dedicated private R2 bucket and the global S3-compatible endpoint. A paid GPU run uses a Modal workspace. For the optional GitHub workflow, place the contents of this folder, including `.github`, in a private repository. Configure the following settings in the dispatcher environment or as Secrets for the workflow. Check input usage rights and the model repositories' terms before a live pilot.

| Setting | Purpose |
| --- | --- |
| `R2_ACCOUNT_ID` | 32 lowercase hexadecimal characters. Used to construct the Cloudflare S3 host. |
| `R2_BUCKET` | Dedicated private bucket. |
| `R2_ACCESS_KEY_ID`, `R2_SECRET_ACCESS_KEY` | Bucket-scoped credentials. Stage and render need write access. Plan and fetch use inventory and reads. |
| `MODAL_TOKEN_ID`, `MODAL_TOKEN_SECRET` | Modal credentials for nonzero model plans when rendering. |
| `TAKELAB_LIVE=YES` | Required by `cloud.py render`, including against R2 with zero worker requests. |
| `TAKELAB_GPU`, `TAKELAB_HUNYUAN` | Set by the dispatcher before Modal import. Control via `--gpu` and the episode Foley setting. |

Modal workers receive request payloads and model paths. The dispatcher keeps R2 credentials and handles R2 transfers, FFmpeg and packaging. Model requests may contain story text, reference pictures, sampled frames or generated shot video. For a plan or fetch only the R2 settings are needed.

#### Stage, plan, render and fetch

```bash
python -m pip install -r requirements-cloud.txt
python storage.py pilot01 ../pilot01
python cloud.py plan pilot01
TAKELAB_LIVE=YES python cloud.py render pilot01 --gpu L40S --cap 16
python cloud.py fetch pilot01 --revision REVISION_FROM_LOG --out ../pilot01-result
```

In PowerShell set `$env:TAKELAB_LIVE = 'YES'` before render and clear it afterward with `Remove-Item Env:TAKELAB_LIVE`. The cap example is for the six-second generative pilot template. Use the bound printed for your own episode. Copy the revision from the `renders/<episode>/<revision>/` path in the log. Fetch requires a new destination, including when retrying a partial download.

`storage.py EPISODE LOCAL_FOLDER` stages recognized inputs under `inbox/<episode>/` and uploads `episode.json` last. An identical rerun is safe. Use a fresh episode ID if staged file bytes or the file set changes. Keep one writer per bucket across the manual dispatcher and GitHub. A GitHub concurrency group serializes workflow runs, with manual CLI processes outside that group.

`cloud.py plan` reports episode, style, frames, seconds, shots, alignment, `hardware_calls_upper_bound`, `animation_attempts_max`, `bucket_bytes`, `input_layers`, `music`, `foley` and `supplied_picture`. It decodes audio and probes video. Actual compositing and inference happen during render. `render --cap` defaults to 32 and accepts 1–800. The cold bound must fit the cap even when results are already cached. Split jobs whose bound exceeds 800. `--gpu` supports `L40S` (default) and `A100-80GB`.

For `S` generated shots, the conservative bound is `cast discovery + ceil(S / 6) + missing reference allowance + 7 × S`. Cast discovery is one request when `cast` is omitted. The missing-reference allowance is up to eight for automatically extracted cast, or the declared cast count minus supplied PNG count. Seven per shot covers two keyframes, two animations, two vision reviews and one dense contact check. Supplied picture contributes zero visual requests. Add one for `music: "ace"` and `S` for `foley: "hunyuan"` when valid. A zero bound uses CPU identity `provided-layers-v1` with no Modal session. Application request count and provider billing measure different things. Review actual billable resource time and the provider account's spend settings.

#### GitHub Actions and Modal

`.github/workflows/film.yml` defines **TakeLab film integration** as a manual workflow. Inputs are `mode` (`verify`, `plan`, `render`), `episode`, `gpu`, `max_calls` and `live`. Defaults are `verify`, `pilot01`, `L40S`, `32` and `false`. Verification runs on Ubuntu 24.04 with Python 3.12 and a 15-minute limit. It compiles code, runs the storage tests and executes CPU smoke. The cloud integration job runs on the default branch in the `takelab` environment, after verification, with a 300-minute limit. `render` requires the live checkbox. CLI dispatch is available outside GitHub for regular runs.

| Stage | Model repository ID |
| --- | --- |
| Direction, vision review and contact | `Qwen/Qwen3-VL-4B-Instruct` |
| Keyframes and references | `black-forest-labs/FLUX.2-klein-4B` |
| Animation | `Wan-AI/Wan2.2-TI2V-5B-Diffusers` |
| Optional score | `ACE-Music/acestep-v15-xl-turbo-diffusers` |
| Optional Foley | `tencent/HunyuanVideo-Foley` |

The ephemeral `takelab-cloud` app mounts `takelab-models-v1` at `/models`. A CPU task resolves model commits, caches weights under `/models/takelab-v1`, records stage locks and commits the volume. It reuses valid existing locks. CPU preparation allows one container and 5,400 seconds. The GPU stage allows up to two containers, zero minimum, a 1,800-second task timeout, five-second scaledown and zero configured retries. Ordered request groups have up to four items. A worker caches one active model at a time. The heavy environment pins PyTorch and a Diffusers commit. Optional Foley installs a separate upstream source revision and Python dependency stack. See `fleet.py` and `gpu.py`.

### Storage, delivery and recovery

| Key prefix | Role |
| --- | --- |
| `inbox/<episode>/` | Staged input assets and episode config. |
| `cache/<kind>/<hash>.bin` | Worker output keyed by Python revision, request content, provider, GPU and stage model. Byte payloads contribute their SHA-256. Duplicate requests in one batch are coalesced. |
| `review/<episode>/<hash>.json` | Rejected-take metrics after both attempts fail. |
| `renders/<episode>/<revision>/` | Private export whose `complete.json` is written last. |

The bridge inventories the whole bucket, uses an 8,000,000,000-byte total guard and counts up to 12,000 logical operations per process. Generic files are capped at 500,000,000 bytes. Remote puts conditionally create new objects. Repeated puts compare hashes. Read checks use inventory size and the object's SHA-256 metadata when present. Render preflight reserves `frames × 47000 + 20000000` bytes, and an additional check uses actual output sizes before uploads. These are application-level guards. The code installs no retention policy. Keep a verified archive before expiring cloud inputs or outputs.

A delivery revision is a 32-hex-character digest derived from the consumed input hashes, selected style content, renderer revision and backend identity. `RUN_REV` uses root Python files except `smoke.py` and `preview_audio.py`. The request cache uses per-stage model identity, so eligible picture results can be reused after an audio-mode change. Cloud execution can still resolve models or open a Modal session before detecting a prior export. Completed-export reuse checks the inventory sizes. The `fetch` command verifies each asset against its manifest SHA-256.

| File | Contents |
| --- | --- |
| `preview.mp4` | 1280 × 720 H.264 `yuv420p` at 24 fps, with 48 kHz stereo AAC. |
| `voice.flac`, `score.flac`, `ambience.flac`, `foley.flac`, `accents.flac` | Five aligned 24-bit pre-master stems. Disabled stems contain silence. |
| `timeline.json` | Shot IDs, absolute frame starts and lengths, events and resolved sound entries. Generated shots include directions, cast and attempt metrics. The referenced per-shot cue WAV files are temporary. |
| `mix.json` | Sample rate and length, cue frame/sample/time, onset compensation, basis, masking and clipped-tail flags, pre-master peak and mono loss. |
| `preview.qc.json` | Input and encoded loudness, limiter passes, stream data, packet hash match, A/V offsets and detected events. |
| `report.json` | FPS, size, style, encoded metrics, preview SHA-256 and review notes. An empty list yields `TECHNICAL_PASS`. Notes yield `REVIEW`. |
| `production.json` | Plan summary, cast, backend identity, renderer revision and consumed input hashes. |
| `ref_*.png` | Supplied and generated character anchors present in the job reference map. |
| `complete.json` | Status, per-file bytes and SHA-256, new model tasks, cache hits and batch wall time. |

Working picture, cue WAVs, premaster WAV, FFmpeg concat files and shot intermediates remain in temporary storage. A complete delivery is evidence of export integrity. Creative and publication approvals happen separately.

#### Troubleshooting

| Symptom | Check or recovery |
| --- | --- |
| Missing or oversized episode input | Check filenames and limits. Supply `story.txt` when there are no beats. |
| Invalid text or Unicode error | Check limits and UTF-8 mode. For label failures, test font coverage, shaping and `drawtext` in the runner. |
| Last beat differs from narration | Calculate all boundaries from the decoded voice and account for the final 24 fps frame. |
| Cue or label on split beat | Shorten the beat to fit the preset's shot limit. Recompute relative cue frames. |
| Short overlay or missing alpha | Verify video stream duration, frame count, aspect ratio, reel start and alpha pixel format. |
| Cold plan above cap | Review the plan, reduce shot count or use an authorized cap that covers the bound. |
| Interrupted worker or upload | Retry the same immutable inputs, code, GPU and model commits to reuse saved task results. Check the completion marker first. |
| Two failed takes | Open the `review/` artifact and revise the shot, reference or seed under a fresh episode ID. |
| Malformed model response | Syntactically valid JSON can be cached before downstream schema checks. A new episode ID alone may reuse the same response. Change the affected request through the relevant beat, reference or code. |
| Immutable object conflict, incomplete export or bad digest | Restore exact files from a verified archive or rebuild under a fresh episode ID. Fetch to a new local destination. |
| Dedicated bucket guard | Inspect the whole bucket inventory and reserved render size. Archive and clear unused objects through the bucket owner's process. |
| Peak shave or loudness warning | Inspect and rebalance stems, then remeasure. Check narration intelligibility against actual playback. |

### Archive file map

| File | Responsibility |
| --- | --- |
| `cloud.py` | CLI, JSON/media validation, planning, request limits, cached dispatch, take retry, contact detection and delivery. |
| `storage.py` | Local/S3 bridge, object guards, hashes, conditional writes and staging command. |
| `timeline.py` | Beat allocation, conform, per-frame checks, ranking, concat and the reference-specific color-entry helper. |
| `gpu.py`, `fleet.py` | Model registry, commit locks and inference, Modal environments, scheduling and model volume. |
| `finish.py`, `particles.py` | CPU compositing, grades, labels, export and seeded RGBA weather or dust layers. |
| `soundstage.py`, `mix.py` | Shipped music and room modes, action effects, 48 kHz onset placement, ducking, five stems and mix metrics. |
| `media.py` | FFmpeg and FFprobe wrappers, hashes, standalone audio master and encoded QC. |
| `local_finish.py` | Temporary local bridge, plan-only and zero-worker delivery. |
| `test_bridge.py` | Fake-S3 corruption, write race, limit and invalid-key tests. |
| `smoke.py` | Moving and black pattern worker fixtures, one mock interruption, retries, cache, cue offsets, style filters and alpha-track tests. Takes an optional proof JSON output path. |
| `palace_test.py` | Local test for a specific authorized 240-frame clip and ten-second matching audio. Detects parchment using a fixed region and saves delivery under the supplied new run directory's `export/`. |
| `preview_audio.py` | Historical A/B fixture, two 240-frame passes and a comparison master in a fresh directory. |
| `styles.json`, `requirements.txt`, `requirements-cloud.txt` | Six presets, CPU dependencies and cloud dispatcher dependencies. |
| `.github/workflows/film.yml`, `.gitignore` | Manual verification and integration workflow, ignored environments, media, credentials and local outputs. |
| `WORKFLOW.md`, `REFERENCE.md` | Design, historical reference conditions and comparison methods. The executable code is the authority for accepted inputs. |

### Archive verification and proof files

The shipped GitHub verifier runs `python -m compileall -q .`, `python -m unittest -v test_bridge` and `python smoke.py`. Its smoke uses a test-pattern worker and test audio. The bridge unit tests use an S3 double. The archive review passed all four bridge tests, parsed the 15 Python and eight JSON files, and verified the six-second pilot plan at 16 requests. On Windows, both a supplied picture and a replacement background with an alpha actor and dust completed at 144 frames with five FLAC stems each. Each delivery verified 11 file hashes, packet identity during mastering and zero A/V endpoint drift. The artificial input measured −15.0 LUFS after encoding, so both exports correctly included a loudness review note. The checked-in results below come from the archive's earlier runs.

| Proof | Recorded evidence |
| --- | --- |
| `proof/smoke.json` | 96 frames at 1280 × 720, −16.0 LUFS, −7.5 dBTP and 0 ms A/V endpoint drift. Cue samples 24,000 and 148,000. Five non-silent stems. Three simulated animation calls, four reused tasks after interruption, zero new calls on repeated delivery, six grades and three alpha tracks. |
| `proof/source.qc.json` | Historical 640 × 360 clip, 4,793 frames at `24000/1001`. `input_audio` records −17.8 LUFS and −1.1 dBTP. `encoded` describes a prior master at −16.0 LUFS, −1.8 dBTP and −31.04 ms end offset. |
| `proof/palace.qc.json` | Historical ten-second 240-frame reference mix at 1280 × 720, −16.0 LUFS and −2.2 dBTP, 0 ms end offset and matching picture packets during mastering. |
| `proof/palace-mix.json` | Cloth at global frame 67, sample 134,000. Paper at global frame 184, sample 368,000. Paper is +9.36 dB over the added beds. Original mixed audio occupies the voice input in this test. |
| `proof/music-ab.qc.json` | Historical 480-frame comparison across two ten-second passes, −22.0 LUFS and −3.3 dBTP. This experiment uses a different picture format and skips packet matching. |

Source and demo media, pilot narration, model weights and credentials are absent from the archive. These proofs capture local work. Live GitHub dispatch, real R2 access, Modal image build, GPU output quality, runtime and billable cost remain unverified.
