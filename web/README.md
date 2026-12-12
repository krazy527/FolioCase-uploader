# FolioCase Mission Control

Private Next.js dashboard for the FolioCase documentary pipeline. The dashboard lives in `web/` so pipeline source and workflows remain independent of the web deployment. All GitHub, Google Drive, ElevenLabs, and Pollinations requests are made from Node.js route handlers. The browser only receives dashboard data needed to render the authenticated UI; it never receives server environment credentials or GitHub secret values.

## Deploy to Vercel

1. Push this repository to GitHub and import it into Vercel.
2. Select **Root Directory: `web`**. Keep the framework preset as Next.js, set **Install Command: `npm install`**, and use **Build Command: `npm run build`**.
3. Add every variable from [Environment variables](#environment-variables) to the Vercel project for Production and Preview. Use a distinct OAuth callback domain for Preview if you enable previews; otherwise disable preview deployments to avoid publishing a second control surface.
4. Deploy. The app is serverless; it requires no separate backend or database. Workflow polling runs while an authenticated dashboard page is open.
5. To avoid redeploying for pipeline-only changes, set Vercel **Ignored Build Step** to:

   ```sh
   git diff HEAD^ HEAD --quiet ./web
   ```

   Vercel skips the build when the latest commit did not change `web/`. This command can be unsuitable for a repository's first commit or a shallow clone; if Vercel reports that `HEAD^` is unavailable, use Vercel's Git settings to ignore the initial deployment check or use a full-history checkout.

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

## App capabilities

- Overview: recent GitHub Actions status, duration, commit and job failure-step names; optional provider balance checks; Drive history and BGM/SFX completeness.
- Buffer studio: scene narration and visual prompt editing, Drive image/audio previews, editorial findings, exact-fingerprint hold approval, and single-scene M1 refresh.
- Workflow runner: dispatches the six repository workflows with their declared inputs and polls active job steps every 30 seconds.
- Queue and lessons: updates `books.json`, reorders/prioritizes books, and manages `editorial_lessons.json`.
- Assets: exact BGM filename checklist and MP3/WAV uploads to Drive.
- Settings: allow-listed repository variables and write-only, libsodium-encrypted GitHub Actions secret rotation.

The workflow links, Drive schema, and file names are based on the current pipeline repository. Ensure the corresponding GitHub Actions workflows and Google Drive state are initialized before use.
