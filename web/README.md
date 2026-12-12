# FolioCase Mission Control

Private Next.js dashboard for the FolioCase documentary pipeline. The dashboard lives in `web/` so pipeline source and workflows remain independent of the web deployment. All GitHub, Google Drive, ElevenLabs, and Pollinations requests are made from Node.js route handlers. The browser only receives dashboard data needed to render the authenticated UI; it never receives server environment credentials or GitHub secret values.

## Deploy to Vercel

1. Push this repository to GitHub and import it into Vercel.
2. Select **Root Directory: `web`**. Keep the framework preset as Next.js, set **Install Command: `npm install`**, and use **Build Command: `npm run build`**.
3. Add every variable from [Environment variables](#environment-variables) to the Vercel project for Production and Preview. Use a distinct OAuth callback domain for Preview if you enable previews; otherwise disable preview deployments to avoid publishing a second control surface.
4. Deploy. The app is serverless; it requires no separate backend or database. Workflow polling runs while an authenticated dashboard page is open.
5. To avoid redeploying for pipeline-only changes, set Vercel **Ignored Build Step** to:

   ```sh
   git diff HEAD^ HEAD --quiet -- .
   ```

   Run this from the configured Vercel root directory (`web`). Vercel skips the build when the latest commit did not change that directory. This command can be unsuitable for a repository's first commit or a shallow clone; if Vercel reports that `HEAD^` is unavailable, omit the ignored-build command initially or use a full-history checkout.

The application targets Vercel's Node.js serverless runtime. The media upload endpoint caps each file at 3 MB to stay within serverless request-size limits.

## Environment variables

Set these in Vercel and in `web/.env.local` for local development. `web/.env.example` lists the names without credentials.

| Variable | Purpose |
| --- | --- |
| `NEXTAUTH_URL` | Canonical dashboard URL, including `http://localhost:3000` locally |
| `NEXTAUTH_SECRET` | Random, high-entropy Auth.js session-signing secret |
| `GITHUB_OAUTH_ID`, `GITHUB_OAUTH_SECRET` | OAuth App credentials used only for sign-in |
| `ALLOWED_GITHUB_USER` | GitHub login permitted to access the dashboard; set to `krazy527` |
| `GITHUB_TOKEN` | Fine-grained PAT used by server routes for repository Actions, variables, secrets, and contents |
| `FOLIOCASE_GITHUB_TOKEN` | Optional dashboard-specific PAT override; takes precedence over `GITHUB_TOKEN`, useful in Codespaces where a shell token is injected |
| `GITHUB_OWNER`, `GITHUB_REPO` | Target repository; use `krazy527` and `FolioCase-uploader` |
| `GOOGLE_CLIENT_ID`, `GOOGLE_CLIENT_SECRET`, `GOOGLE_DRIVE_REFRESH_TOKEN` | Server-side Google Drive access for the FolioCase folder |
| `ELEVENLABS_PAID_API_KEY` | Optional server-side subscription balance check |
| `POLLINATIONS_API_KEY` | Optional server-side Quest balance check |

Never prefix credentials with `NEXT_PUBLIC_`. Rotatable pipeline secrets are managed in GitHub repository Actions Secrets; GitHub secret values cannot be read back and are never included in the settings API response.

## GitHub OAuth App

1. In GitHub, open **Settings → Developer settings → OAuth Apps → New OAuth App**.
2. Use `FolioCase Mission Control` for the application name and the deployed HTTPS origin for **Homepage URL**.
3. Set **Authorization callback URL** to `https://YOUR-DOMAIN/api/auth/callback/github` (for local development, create a separate local OAuth app with `http://localhost:3000/api/auth/callback/github`).
4. Save the OAuth App's client ID and secret as `GITHUB_OAUTH_ID` and `GITHUB_OAUTH_SECRET`.
5. Set `ALLOWED_GITHUB_USER=krazy527`. The OAuth sign-in callback rejects every other login; protected API handlers and middleware also enforce the allow-list.

OAuth is used only to establish the dashboard identity. Repository access uses the server-side fine-grained PAT below.

## Fine-grained PAT permissions

Create a fine-grained personal access token in GitHub and restrict **Repository access** to `krazy527/FolioCase-uploader` only. Grant:

| Repository permission | Access | Used for |
| --- | --- | --- |
| Actions | Read and write | List runs/jobs and dispatch workflows |
| Secrets | Read and write | List secret names/timestamps and encrypt/update secrets |
| Variables | Read and write | Read and update Actions variables |
| Contents | Read | Read `src/youtube_audio_library.json` |

Store it as `GITHUB_TOKEN` in Vercel. Do not put it in a client environment variable. The web application writes episode/queue/assets data to Google Drive, not GitHub contents.

## Google Drive OAuth setup

1. In Google Cloud Console, create/select a project and enable the **Google Drive API**.
2. Configure the OAuth consent screen and add the account that owns the `FolioCase` Drive folder as a test user while the app is in testing.
3. Create an OAuth client ID for a Web application. In **Google OAuth 2.0 Playground → Settings**, enable **Use your own OAuth credentials** and enter this client ID and secret. Save them as `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET`.
4. In OAuth Playground's scope step, enter `https://www.googleapis.com/auth/drive`, authorize using the account that can access `FolioCase`, and exchange the authorization code for tokens. Copy the refresh token and store it only as `GOOGLE_DRIVE_REFRESH_TOKEN`. If Google does not return a refresh token, revoke the existing app grant and repeat authorization with consent.
5. The broad Drive scope is needed to list, download, update, and create files in the pipeline's existing folder structure. Verify the account can access `FolioCase/buffer/` and `FolioCase/state/`. The app creates `bgm_library/` or `sfx_library/` only when uploading into a missing asset folder; it does not initialize pipeline state automatically.

Keep the refresh token private and rotate it if it is exposed. It is refreshed server-side at request time and is never returned to the browser.

## Local development and checks

```sh
cd web
cp .env.example .env.local
# Fill in the real credentials locally, then:
npm install
npm run dev
```

For a production smoke test, run `npm run build` followed by `npm run start`. Restart the server after changing environment variables. Keep the browser origin, `NEXTAUTH_URL`, and the GitHub OAuth callback origin identical. For forwarded localhost use `http://localhost:3000`; for a Codespaces HTTPS URL use that exact origin and `/api/auth/callback/github` as the OAuth callback path.

Run `npm test` for isolated regression checks. These use mock API boundaries and do not dispatch workflows, edit Drive files, or rotate real secrets. Run `npm run typecheck` for TypeScript validation and `npm run lint` for non-interactive ESLint checks.

### Codespaces: GitHub 403 despite a PAT in the env file

Shell environment variables take precedence over Next.js env files. A Codespaces-injected `GITHUB_TOKEN` may not have permission to list repository secrets. Set `FOLIOCASE_GITHUB_TOKEN` to your fine-grained PAT in `.env.local` (server-only), or start with `env -u GITHUB_TOKEN npm run start` to let Next.js read the file's `GITHUB_TOKEN`. Do not print either token. Confirm the token's selected repository and permissions using the checklist above.

## What “24/7” means

Vercel serves the private UI and API routes on demand; it is not a continuously running background process. UI polling stops when the page closes. Pipeline schedules continue through GitHub Actions independently of an open dashboard. Vercel Hobby has usage limits and eligibility conditions; zero cost is not an unlimited uptime or usage guarantee. Check [Vercel's current limits](https://vercel.com/docs/functions/limitations) before deployment.

## Channel history and provider balances

The Overview Channel section reads `FolioCase/state/history.json`, not the entire YouTube channel. It lists pipeline-recorded uploads, including scheduled publish times. M3 updates views/likes/comments and, when authorized, retention. Manual uploads and channel subscriber totals are not imported into Drive history. The separate `/youtube` page connects directly to YouTube, including non-pipeline uploads. A failed Drive connection is shown as an error, not as an empty channel.

M3 reads Google credentials from **GitHub Actions Secrets**, not the web app's env file. Configure `GOOGLE_YT_REFRESH_TOKEN` and the matching Google client credentials there; optional analytics uses `GOOGLE_YT_ANALYTICS_REFRESH_TOKEN` or falls back to the YouTube token with appropriate granted scopes. M3 also replenishes the book queue and cleans archive images: it is not a read-only analytics action. Do not run M0 to fix missing channel statistics; M0 initializes state, not channel imports.

ElevenLabs shows remaining characters (`character_limit - character_count`) and plan tier. Pollinations balance uses [`/account/balance`](https://github.com/pollinations/pollinations/blob/main/APIDOCS.md), rather than `/account/key` (key validity/permissions). The visible balance can be a key budget; Quest/paid balances are shown separately only when returned by the provider. Optional provider outages do not block other cards. Only allow-listed quota fields are returned to the browser.

## Review and upload behavior

- Unsaved scene edits disable approval/regeneration and episode switching. Save or discard them first. Saving changed narration/prompts invalidates the old editorial checkpoint; rerun editorial review before approving that script.
- Editorial approval writes a decision only when the stored held checkpoint and report fingerprints match. It does not auto-dispatch M1/M2.
- BGM and SFX accept drag-and-drop or file selection, one file at a time per request, up to 3 MB each. Use Drive directly for larger library files.
- Audio previews use bounded byte-range responses for seeking and to avoid sending a large FLAC in one serverless response. Non-range image previews are capped at 4 MB.
- Authenticated users outside the allow-list receive 403 on protected pages and APIs. Anonymous page visits redirect to login; anonymous protected APIs receive 403.

## Deployment acceptance checklist

1. Deploy with Vercel root directory `web`, configure server-only credentials and `NEXTAUTH_URL`, and update the OAuth callback to the production HTTPS domain.
2. Confirm anonymous API requests return 403, owner login works, and a different GitHub account cannot enter.
3. Confirm Overview reads workflow runs and Drive history; optional unconfigured balances should not fail the page.
4. Use a disposable buffered episode to verify scene saving and stale approval rejection; then review and approve its current fingerprint.
5. Confirm BGM/SFX previews and a small upload, and verify queue/lessons save and reload.
6. Use a disposable repository variable to verify PAT write access. Secret rotation and workflow dispatch change real infrastructure: verify them only with a deliberate target and input, not as a blind smoke test.

Local mocked tests and a successful build do not prove production OAuth or third-party permissions. This checklist must be completed against the deployed project with your actual accounts.

## Direct YouTube control (`/youtube`)

The sidebar's **YouTube control** page provides:

- **Open Studio**: channel-specific Studio link after connection, with a general Studio link available even before configuration; individual videos link directly to their Studio editor.
- Channel subscriber count (rounded/hidden according to YouTube), lifetime views, video count and paginated recent uploads, independent of Drive history. Refresh is on demand to conserve quota.
- Last 28 days of daily views, watch minutes, average duration, average percentage viewed and subscribers gained/lost. Analytics end yesterday and may be delayed or missing for recent uploads. Analytics failures do not hide the channel/video list.
- Metadata editing (title/description), privacy changes, eligible private-video scheduling, and JPEG/PNG thumbnail replacement up to 2 MB. Each operation has a separate review-and-confirm step. There is no delete-video operation or automatic publishing.

### Authorize the intended channel

1. In the same Google Cloud project as `GOOGLE_CLIENT_ID`/`GOOGLE_CLIENT_SECRET`, enable **YouTube Data API v3** and **YouTube Analytics API**.
2. Configure the OAuth consent screen/test user. For OAuth Playground, add `https://developers.google.com/oauthplayground` to your Web application's authorized redirect URIs, then enable **Use your own OAuth credentials** and **Offline** access in Playground.
3. Request these scopes together:

   ```text
   https://www.googleapis.com/auth/youtube.readonly
   https://www.googleapis.com/auth/youtube.force-ssl
   https://www.googleapis.com/auth/yt-analytics.readonly
   ```

4. Authorize with the correct Google/Brand Account and exchange the authorization code for tokens. Set **`GOOGLE_YT_REFRESH_TOKEN`** in the web app's `.env.local` or Vercel server environment. A Drive-only token cannot supply these permissions. Existing GitHub Actions secret values cannot be read back by the dashboard: configure the web deployment separately.
5. Optionally set **`GOOGLE_YT_ANALYTICS_REFRESH_TOKEN`** for a dedicated analytics authorization using the same OAuth client and channel; otherwise the main YouTube token is used. Optionally pin **`YOUTUBE_CHANNEL_ID=UC...`** to require that specific authorized channel. The app does not accept arbitrary target channel IDs from the browser.
6. Restart locally or redeploy after setting server variables. Open `/youtube` and verify the displayed channel identity before editing. Google Testing-mode refresh tokens can expire after seven days; use an appropriately configured production OAuth app for long-running access. Production tokens can still expire or be revoked.

All refreshes and YouTube requests execute in `/api/youtube`/server helpers. The browser receives display fields, not OAuth credentials. Mutations require the allow-listed GitHub session, matching request Origin, video ownership and a current video ETag. Metadata updates preserve tags/category/language; visibility updates preserve other writable status settings. Conflicting edits return 409 and require reload. Keep a single editor open to avoid concurrent operator edits.

Scheduling requires a future date/time and private visibility; YouTube must consider the video never-published and eligible. An empty publish time removes an existing schedule when saving visibility. Selecting Public publishes immediately. Thumbnail eligibility/processing restrictions and API quotas still apply; unsupported actions return actionable errors. Use Studio for features not implemented by this page (monetization, copyright checks, advanced editing, etc.). Studio itself uses your browser's Google login and may prompt you to select the correct channel.

API behavior references: [channel listing](https://developers.google.com/youtube/v3/docs/channels/list), [video updates](https://developers.google.com/youtube/v3/docs/videos/update), [thumbnails](https://developers.google.com/youtube/v3/docs/thumbnails/set), [analytics reports](https://developers.google.com/youtube/analytics/reference/reports/query). Regression tests mock YouTube writes; they never edit a live video.

## App capabilities

- Overview: recent GitHub Actions status, duration, commit and job failure-step names; optional provider balance checks; Drive history and BGM/SFX completeness.
- Buffer studio: scene narration and visual prompt editing, Drive image/audio previews, editorial findings, exact-fingerprint hold approval, and single-scene M1 refresh.
- Workflow runner: dispatches the six repository workflows with their declared inputs and polls active job steps every 30 seconds.
- Queue and lessons: updates `books.json`, reorders/prioritizes books, and manages `editorial_lessons.json`.
- Assets: exact BGM filename checklist and MP3/WAV uploads to Drive.
- Settings: allow-listed repository variables and write-only, libsodium-encrypted GitHub Actions secret rotation.

The workflow links, Drive schema, and file names are based on the current pipeline repository. Ensure the corresponding GitHub Actions workflows and Google Drive state are initialized before use.
