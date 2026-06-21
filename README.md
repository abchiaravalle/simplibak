# SimpliBak — SimpliSafe Clip Vault

**Self-hosted, permanent archive of your SimpliSafe camera motion clips.**

SimpliSafe only keeps your recorded motion clips in the cloud for a limited
window (typically ~30 days, plan-dependent). SimpliBak logs into your SimpliSafe
account, polls for new clips every couple of minutes, and downloads every one of
them to disk **permanently** — with a never-delete policy — then gives you a
clean dark-themed web dashboard to browse, scrub, favorite, and download the
whole history.

> ⚠️ **Unofficial.** SimpliSafe has no public API. This project talks to the same
> private cloud endpoints the SimpliSafe mobile app uses, via the excellent
> [`bachya/simplisafe-python`](https://github.com/bachya/simplisafe-python)
> library. It can break any time SimpliSafe changes their backend. Use at your
> own risk. This project is not affiliated with or endorsed by SimpliSafe.

---

## Features

- 🎥 **Automatic capture** — polls SimpliSafe every 2 minutes, downloads new motion clips.
- ♾️ **Never deletes** — your archive outlives SimpliSafe's ~30-day cloud retention.
- 🗂️ **Dark dashboard** — thumbnail gallery, day-by-day browsing, calendar heatmap, activity log.
- ▶️ **In-browser playback** — clips stream with HTTP range requests (scrubbing/seeking works).
- ⭐ **Favorites** — flag clips you want to keep track of.
- 🐳 **Docker Compose** — backend (FastAPI) + frontend (React/nginx), one command up.

---

## Architecture

```
                         docker compose
  ┌────────────────────────────────────────────────────┐
  │                                                      │
  │   frontend (React + Vite, served by nginx :3000)     │
  │     • dark surveillance-console UI                    │
  │     • nginx proxies /api, /clips, /thumbnails  ──┐    │
  │                                                  │    │
  │   backend (FastAPI + APScheduler :8000)  ◄───────┘    │
  │     • every 2 min: discover + download new clips      │
  │     • SQLite metadata DB (clips.db)                   │
  │     • ffmpeg thumbnails                               │
  │     • serves clips/ and thumbnails/ on disk          │
  │                                                      │
  └──────────────────────┬───────────────────────────────┘
                         │  (private SimpliSafe cloud API
                         │   via simplisafe-python / OAuth)
                         ▼
                   SimpliSafe cloud
```

The frontend's own nginx (`frontend/nginx.conf`) proxies `/api/*`, `/clips/*`,
and `/thumbnails/*` to the backend over the compose network. So if you put this
behind your own reverse proxy, you only need to proxy to the **frontend**
container — it handles routing to the backend internally.

| Service  | Container port | Default host port |
|----------|----------------|-------------------|
| frontend | 3000           | 3001              |
| backend  | 8000           | 8001              |

---

## Requirements

- Docker + Docker Compose v2
- A SimpliSafe account with camera(s) on a plan that records motion clips
- A way to receive your MFA code (SMS or email) during first-time auth

---

## Quick start

```bash
git clone https://github.com/abchiaravalle/simplibak.git
cd simplibak

# 1. Provide your SimpliSafe credentials
cp backend/.env.example backend/.env
$EDITOR backend/.env          # set SIMPLISAFE_EMAIL and SIMPLISAFE_PASSWORD

# 2. Build + start
docker compose up -d --build

# 3. Authenticate (see "Authentication" below) — REQUIRED if you have MFA on.
#    Until you do, the backend runs in "mock mode" and downloads nothing.

# 4. Open the dashboard
open http://localhost:3001
```

---

## Authentication (the important part)

SimpliSafe uses **Auth0 OAuth2 with PKCE**, and almost every account has **MFA**
enabled. That means a plain email/password login is *not* enough — you have to
complete an interactive OAuth flow once to mint a long-lived **refresh token**.
The backend stores it in `backend/tokens.json` and refreshes it automatically
after that.

### How tokens work

- `backend/tokens.json` holds an `access_token` + `refresh_token` (gitignored).
- On every poll the backend uses the refresh token to get a fresh access token.
- Refresh tokens **do eventually go stale** (e.g. password change, long inactivity,
  SimpliSafe-side revocation). When that happens capture silently stops and the
  backend falls back to "mock mode" — so **monitor freshness** (see Caveats).

### ⚠️ The silent-failure trap

`GET /api/auth/status` returns `{"authenticated": true}` **merely because the
token file exists** — it does **not** prove the token still works. To actually
confirm capture is alive, trigger a real pull and read the logs:

```bash
curl -X POST http://localhost:8001/api/test/trigger-simplisafe-download
docker compose logs --tail 30 backend | grep -iE 'simplisafe|mock|discovery|download'
```

Good output contains `Discovery: ... Downloading N pending videos`.
Bad output contains `using mock mode` / `Invalid refresh token`.

### First-time auth: generate the token

The flow needs a browser to log in + complete MFA, and a `code_verifier` that
must match the login. Use the bundled helper, or the steps below.

**Option A — bundled helper script (recommended):**

```bash
# from the repo root
python3 scripts/get_auth_url.py
# → prints a verifier (saved to ./verifier.txt) and an auth URL
```

1. Open the printed `https://auth.simplisafe.com/authorize?...` URL in a browser.
2. Log in and complete MFA.
   - If it shows a **passkey / Touch ID** challenge you can't satisfy, click
     **"Try another method"** → choose **email or SMS code** instead.
3. After MFA, the browser redirects to
   `com.simplisafe.mobile://...?code=XXXXXXXX` and shows a **"can't open page"**
   error. **That's expected.** Copy the `code=` value from the address bar.
4. Exchange the code for tokens against the running backend:

   ```bash
   CODE='paste_the_code_here'
   VERIFIER="$(cat verifier.txt)"
   curl -X POST "http://localhost:8001/api/auth/setup-tokens?auth_code=$CODE&code_verifier=$VERIFIER"
   # → {"message":"Tokens saved successfully!","user_id":"..."}
   ```

Capture resumes within ~2 minutes (the scheduler runs every 2 minutes).

**Option B — fully automated (headed browser):**

`scripts/playwright_login.js` drives the whole login in a headed Chromium:
fills email + password, lands on the MFA screen, and waits for you to hand it
the 6-digit code via a file. See the comments at the top of that script. It
encodes a number of hard-won Auth0 quirks (see Caveats). You still supply the
MFA code (it can't receive your SMS/email for you).

---

## Configuration

| Env var (`backend/.env`) | Purpose |
|--------------------------|---------|
| `SIMPLISAFE_EMAIL`       | SimpliSafe account email (fallback login) |
| `SIMPLISAFE_PASSWORD`    | SimpliSafe account password (fallback login) |

Other knobs (currently edit-in-source):

- **Poll interval** — `scheduler.add_job(download_clips, 'interval', minutes=2)`
  in `backend/app/main.py`.
- **Timezone** — clip display times are hardcoded to `America/New_York`
  (`ZoneInfo('America/New_York')` in `backend/app/main.py`). Change it for your
  timezone, or PR it to an env var.
- **Ports** — `docker-compose.yml` (`3001:3000`, `8001:8000`).

---

## Caveats & gotchas

- **Unofficial / fragile.** No public API. SimpliSafe can change their backend
  and break this at any time.
- **Motion clips only, not 24/7.** SimpliSafe cameras record on motion events,
  not continuously. SimpliBak archives exactly the clips SimpliSafe captures.
- **The gap is unrecoverable.** SimpliBak can only download what's still in
  SimpliSafe's cloud (~30 days). Clips older than the retention window — or that
  expired while SimpliBak was down — are gone for good. Don't let capture sit
  broken.
- **`/api/auth/status` lies.** It only checks the token *file* exists. Verify
  with a real pull (see above). Consider a freshness monitor that alerts if the
  newest clip on disk is older than, say, 36 hours.
- **Refresh tokens expire.** Re-run the auth flow when capture stops.
- **MFA pitfalls (for the automated login):** SimpliSafe Auth0 is a strict
  two-step flow (email → Continue → password → Continue → MFA). The OTP field is
  a React controlled input with an overlapping `<label>`, so naive
  click/fill/`value=` approaches fail — type per character and verify the field
  before submitting. SimpliSafe also briefly **reuses** the same SMS code and
  **burns** it after a few attempts. `scripts/playwright_login.js` handles all of
  this.
- **Secrets.** `backend/.env` and `backend/tokens.json` are gitignored. **Never
  commit them.** They grant access to your security cameras.
- **Storage grows forever** (never-delete policy). A busy camera can be tens of
  GB. Put `clips/` on a volume with room, or prune manually.

---

## Project layout

```
backend/
  app/
    main.py              FastAPI app, scheduler, all API routes
    simplisafe_auth.py   token storage + OAuth/refresh-token auth manager
    video_discovery.py   discover + download clips from SimpliSafe
    clip_service.py      clip metadata / listing
    thumbnail_service.py ffmpeg thumbnail generation
    database.py          SQLite (SQLAlchemy async) clip records
  Dockerfile
  requirements.txt
  .env.example
frontend/
  src/                   React + TypeScript UI (App.tsx, icons, css)
  nginx.conf             serves SPA + proxies /api,/clips,/thumbnails -> backend
  Dockerfile
docker-compose.yml
scripts/
  get_auth_url.py        generate the OAuth URL + matching verifier
  playwright_login.js    automated headed-browser login helper
```

## API reference (selected)

| Method | Path | Purpose |
|--------|------|---------|
| GET  | `/api/archive-stats` | totals, size, per-camera counts, date range |
| GET  | `/api/clips/by-day` | clips for a day (defaults to latest) |
| GET  | `/api/clips/date/{date}` | clips for a specific date |
| GET  | `/api/calendar/{year}/{month}` | per-day clip counts for a month |
| GET  | `/api/logs` | recent backend log entries |
| GET  | `/api/auth/status` | token-file presence (see the "lies" caveat) |
| POST | `/api/auth/setup-tokens?auth_code=&code_verifier=` | save OAuth tokens |
| POST | `/api/test/trigger-simplisafe-download` | force a capture cycle now |
| GET  | `/clips/{date}/{filename}` | stream a clip (supports Range) |
| GET  | `/clips/{date}/{filename}/download` | download a clip |
| GET  | `/thumbnails/{filename}` | clip thumbnail |

## Credits

- [`bachya/simplisafe-python`](https://github.com/bachya/simplisafe-python) — the
  unofficial SimpliSafe API library that makes this possible.

## License

MIT — see [LICENSE](LICENSE).
