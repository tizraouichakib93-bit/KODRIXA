# KODRIXA deployment

KODRIXA currently has two deployment modes with different capabilities:

- **GitHub Pages** publishes the static frontend from `docs/`. It runs the browser-based demo engine only.
- **Single-host Docker Compose** runs the Python backend, Redis rate limiter, reverse proxy, and SQLite account/workspace database on one host with a durable Docker volume.

## GitHub Pages

The `.github/workflows/pages.yml` workflow publishes `docs/` when changes reach `main`.
In repository settings, set **Pages → Build and deployment → Source** to **GitHub Actions**.

The Pages copy is a static/demo deployment. It does not run Python, authenticate against the backend, or host the account database. It cannot provide account-backed project sync by itself.

## Single-host Docker Compose

The current backend uses SQLite for accounts, sessions, projects, and project revisions. SQLite is intended here for a single backend host with a durable local/block-backed disk.

1. Copy `.env.example` to `.env`.
2. Set a real `KODRIXA_DOMAIN` and generate unique secrets for Redis, rate limiting, and MFA.
3. Set the AI provider key and SMTP credentials only if those services are required.
4. Start the stack with `docker compose up -d --build`.
5. Keep the Docker named volume `kodrixa_data` attached to `/data`; keep `KODRIXA_DB_PATH=/data/kodrixa.sqlite3` unchanged across upgrades.
6. Back up the database and test a restore before relying on it for user data.

The backend refuses to bind to a public interface unless HTTPS-only cookies, an explicit host allowlist, and an authenticated shared Redis rate limiter with a 32-byte secret are configured. Non-private Redis hosts must use TLS (`rediss://`). Public deployments never fall back to per-process in-memory rate limits. Production mode additionally validates the Redis credentials, MFA encryption key, trusted proxy, public URL, and SMTP configuration.

The compose stack is a single-host deployment design. Do not run multiple independent app containers against the same SQLite file.
The backend restricts the SQLite database file to POSIX mode `0600` and applies a restrictive process umask before SQLite opens it so WAL/SHM sidecars are not created with permissive defaults. Group/world-writable database directories are rejected unless they use sticky-directory semantics; existing source-code and home directories are not chmodded. Keep the volume private and do not mount it into the reverse proxy or static web container.

## Wasmer Edge: not ready for the current SQLite backend

Do **not** deploy the current SQLite backend by mounting a Wasmer Edge volume at `/data`. Wasmer documents that Edge volumes currently have read-write-many semantics and are not well-suited to databases requiring a single writer. Edge app instances are also stateless/ephemeral and automatically scale.

To support Wasmer Edge safely, KODRIXA still needs a separate production database implementation using Wasmer's managed PostgreSQL connection variables (`DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USERNAME`, `DB_PASSWORD`), a migration path that preserves existing users and sessions, and a shared rate-limit implementation compatible with Edge instances. The current application still uses SQLite and Redis; setting a volume path alone does not make it Wasmer Edge compatible.

Until that migration and its integration tests are complete, use the single-host Docker Compose deployment for account-backed project saving, or keep the GitHub Pages deployment in demo mode.

## Data safety

The workspace feature stores each user's projects and code in the same database as account data and keeps up to 100 recent revisions per project. The API checks ownership on every project and revision read/write. The database file itself must never be committed to Git or served from the public `docs/` directory.

Never put a production database, provider key, SMTP password, Redis password, or MFA encryption key in the Git repository or GitHub Pages environment.
