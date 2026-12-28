# KODRIXA deployment

KODRIXA has two supported deployment targets with different roles:

- **GitHub Pages** publishes the static frontend from `docs/`. It runs the browser-based demo engine.
- **Wasmer** runs the Python backend from `backend/server.py` using the repository Dockerfile. This is the deployment that provides the authenticated live-AI API and account features.

## GitHub Pages

The `.github/workflows/pages.yml` workflow publishes `docs/` whenever changes reach `main`.
In the repository settings, set **Pages → Build and deployment → Source** to **GitHub Actions**.
The Pages copy is a static/demo deployment. It does not run Python or host the account database. It cannot provide account-backed project sync by itself.

## Wasmer backend

Deploy the repository's `Dockerfile` as a container service on Wasmer, exposing port `8000`.
Configure the service's persistent storage at `/data` and set `KODRIXA_DB_PATH=/data/kodrixa.sqlite3`.
Use the production environment variables documented in `.env.example`; generate fresh secrets for each environment.
Set `KODRIXA_HOST=0.0.0.0`, `KODRIXA_PORT=8000`, `KODRIXA_ENV=production`,
`KODRIXA_COOKIE_SECURE=1`, `KODRIXA_ALLOWED_HOSTS` to the Wasmer public hostname,
and configure Redis, SMTP, the Fernet MFA key, and trusted proxy CIDRs as required by
the production validation in `backend/server.py`.

The workspace feature adds per-user projects, saved source code, and revision history to the same SQLite database as accounts. Keep `/data` on persistent storage and keep the same `KODRIXA_DB_PATH` across restarts and redeployments; ephemeral container storage will lose projects. The generator page autosaves to this backend after sign-in. Cross-device sync works only when every device uses this same Wasmer-hosted origin and database.

Do not copy a production database, provider key, SMTP password, or encryption key into
the Git repository or the GitHub Pages environment.

## Important origin boundary

The GitHub Pages site and the Wasmer service are separate origins. The Pages copy
therefore remains a static/demo frontend; its relative `api/` requests do not
automatically reach the Wasmer service, and browser third-party-cookie restrictions
make account sessions unsafe to assume across these origins. Use the Wasmer-hosted
site as the full-stack/live-AI deployment until a deliberate same-site custom-domain
architecture and corresponding CORS, cookie, CSRF, and API-base configuration are
implemented and tested.
