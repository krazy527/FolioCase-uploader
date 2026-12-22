# Dynamic On-Demand Custom SFX Specification (FolioCase)

**Status: implemented** (22 December 2026) in `audio/custom_sfx.py`, `audio/scene_sfx.py`, `drafting/production_plan.py`, `drafting/cinematic.py` and the portal cue editor; tests in `tests/test_custom_sfx.py`. Operator notes: [custom sounds](OPERATIONS.md#custom-sounds-described-in-words). Deviations: the cache stays in `state/sfx_library/`, sounds are stored as 24 kHz mono WAV like the built-in effects and levelled by peak, and paid generation is allowed only when `FOLIOCASE_M2_MODE` is not `trial` and the paid key is present.

Target repo: `krazy527/FolioCase-uploader` (base commit `592b9a2`)

## Goal

Eliminate per-episode Python patches (such as `Teesri-Thaap.patch`) by allowing any authored episode JSON to declare custom sound effects with a short text description (`prompt`). During M2 render, `SceneSoundCache` resolves each custom cue on demand using a cache-first, free-first waterfall:

1. **Google Drive SFX Cache** (existing `sfx/` folder under `state/`)
2. **Built-in Local Synth / Wikimedia Recordings** (`RECIPES` / `RECORDINGS` for the 9+ built-in kinds)
3. **Freesound.org API (CC0 license only)** — free studio Foley recordings searched by short description/tags
4. **ElevenLabs Sound Effects API (`POST /v1/sound-generation`)** — uses existing `ELEVENLABS_PAID_API_KEY` when Freesound has no match or `provider: "elevenlabs"` is requested (skipped automatically in Trial / noncommercial mode)
5. **Safe Skip Fallback** — if all providers fail or keys are missing, log the cue as `skipped` in `timed_storyboard.json` without failing the render

---

## 1. JSON Schema & Validation Changes

### Python (`src/foliocase/drafting/production_plan.py`)

* Keep `EFFECTS` (the 9 built-in kinds: `glass_clink`, `light_switch`, `door_close`, `clock_tick`, `page_rustle`, `footsteps`, `phone_vibrate`, `paper_flip`, `drawer_slide`) working identically with no `prompt` required.
* Allow custom cue `kind` values matching `^[a-z][a-z0-9_]{1,31}$` **only when** a valid `prompt` is provided on the cue:
  * `prompt`: non-empty string, `4..200` characters, plain English/ASCII sound description (e.g., `"Two crisp hollow hand claps echoing in a stone courtyard"`).
  * Optional `source`: `"auto"` (default), `"freesound"`, or `"elevenlabs"`.
* Update `validate_direction()` to accept optional `prompt` and `source` keys on each cue object, enforcing that:
  * Built-in `kind` → `prompt` optional (ignored unless explicitly overriding).
  * Custom `kind` (not in `EFFECTS`) → `prompt` is **required**.
* Keep existing limits intact: up to 12 cues per scene, `duration_ms` in `150..4000` (raise upper bound from `3000` to `4000` to match `cinematic.py` and allow bells/surf), `offset_ms` in `-1000..1000`, `gain_percent` in `0..100`.

### Web Portal (`web/lib/production-plan.ts`, `web/lib/episode-import.ts`, `web/components/cue-editor.tsx`)

* Update `Cue` type in `web/lib/production-plan.ts`:
  * `kind: string` (either built-in `keyof typeof effects` or custom lowercase snake_case `^[a-z][a-z0-9_]{1,31}$`).
  * `prompt?: string` (`4..200` chars; required when `kind` is not in `effects`).
  * `source?: "auto" | "freesound" | "elevenlabs"`.
* Update `validDirections()` to allow `"prompt"` and `"source"` keys and validate custom `kind` + `prompt`.
* Update `CueEditor` (`web/components/cue-editor.tsx`) to include a **"Custom sound"** option where the creator enters a `kind` slug and short sound description (`prompt`).
* Update `docs/episode-example.json`, `docs/episode-sound-example.json`, and `docs/story-sound-ai-prompt.txt` with one custom SFX cue example.

---

## 2. On-Demand SFX Resolution & Caching (`src/foliocase/audio/scene_sfx.py`)

### Deterministic Cache Key

* Compute `cache_key = f"custom_{kind}_{sha256(f'{kind}|{normalized_prompt}|{target_seconds}'.encode()).hexdigest()[:12]}"`.
* Store normalized mono/stereo 48 kHz WAV + provenance metadata (`sfx_manifest.json` or per-file `.json` sidecar) in the existing Drive `sfx/` cache folder.
* Every cached custom sound records provenance: `{ "kind", "prompt", "provider", "license", "source_id", "creator", "duration_seconds" }`.

### Provider 1 — Freesound.org CC0 Search (`FREESOUND_API_KEY`)

* Endpoint: `GET https://freesound.org/apiv2/search/text/`
  * Query params: `query=<prompt>`, `filter=license:"Creative Commons 0" duration:[0.2 TO 8.0]`, `fields=id,name,username,license,duration,previews`, `page_size=5`, `sort=score`.
  * Auth header: `Authorization: Token <FREESOUND_API_KEY>`.
* Download the `preview-hq-mp3` (or `preview-hq-ogg`) of the top match under `MAX_SOURCE_BYTES`, trim leading silence via existing `trim_recording()`, normalize loudness with `ffmpeg` to match local synth levels (e.g., `-18 LUFS` / `-3 dBTP` peak cap), save to Drive cache, and record CC0 provenance.
* Timeout: `10s` per request; fail softly to next provider on HTTP/network error or empty results.

### Provider 2 — ElevenLabs Sound Effects (`ELEVENLABS_PAID_API_KEY`)

* Triggered only when:
  * `commercial=True` (production paid key; skipped in free Trial unless explicitly enabled), AND
  * Freesound is unconfigured, returned 0 CC0 results, or cue `source == "elevenlabs"`.
* Endpoint: `POST https://api.elevenlabs.io/v1/sound-generation`
  * Headers: `xi-api-key: <ELEVENLABS_PAID_API_KEY>`, `Content-Type: application/json`.
  * Body: `{"text": prompt, "duration_seconds": max(0.5, min(5.0, duration_ms / 1000)), "prompt_influence": 0.45}`.
* Convert returned MP3 to normalized WAV via `ffmpeg`, trim leading silence, upload to Drive `sfx/` cache, and log usage in `cost_receipt`.
* Hard safety cap: max **12 uncached AI SFX generations per M2 run** (`MAX_AI_SFX_PER_RUN = 12`) to protect credits.

### `SceneSoundCache.get(kind, *, prompt=None, duration_ms=None, source="auto", allow_paid=False)`

* Preserve backwards compatibility when called as `cache.get(kind)` with no extra arguments.
* Update `select_scene_sounds(rows, cache)` and `authored_cues.py` to pass `prompt`, `duration_ms`, and `source` from each cue through to `cache.get(...)`.

---

## 3. GitHub Actions & Secrets (`.github/workflows/m2_render_upload.yml`)

* Pass optional `FREESOUND_API_KEY: ${{ secrets.FREESOUND_API_KEY }}` to the M2 render job.
* Pass `ELEVENLABS_PAID_API_KEY: ${{ secrets.ELEVENLABS_PAID_API_KEY }}` (or reuse `FOLIOCASE_ELEVENLABS_COMMERCIAL`) to the M2 render job only when custom SFX resolution is active.
* Ensure `production_review.py` surfaces custom SFX provenance (provider + license + prompt) in the Drive Preview review scorecard.

---

## 4. Acceptance Tests

1. **Python (`tests/test_production_plan.py` & `tests/test_p0_production.py`):**
   * Built-in 9 `EFFECTS` still pass without `prompt`.
   * Custom `kind` without `prompt` is rejected; custom `kind` with valid `prompt` passes `build_plan()` and `authored_cues()`.
   * `SceneSoundCache` hits Drive cache first without calling Freesound or ElevenLabs.
   * Mocked Freesound CC0 download trims, normalizes, caches to Drive, and records `license: "CC0"`.
   * Mocked ElevenLabs `/v1/sound-generation` triggers on Freesound miss when `allow_paid=True`, respects `MAX_AI_SFX_PER_RUN`, and is skipped when `allow_paid=False` (Trial).
   * Network/API failure marks cue `skipped` with a clear reason without crashing render.
2. **Web (`web/tests/regressions.test.cjs`):**
   * `parseEpisode()` and `validDirections()` accept custom `kind` + `prompt` and reject custom `kind` without `prompt` or invalid slug characters.