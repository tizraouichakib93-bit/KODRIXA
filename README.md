# KODRIXA

**Your next idea. Already in code.**

KODRIXA is a bright, multi-page web platform of five focused code tools covering **15 programming languages** (C front and center ★):

| Tool | What it does |
|---|---|
| **Code Generator** | Describe any program in your own words — free-form input, no predefined examples — and get real, editable code. |
| **Code Translator** | Move code between languages, with honest limitation reports when a conversion can't be accurate. |
| **Code Debugger** | Scan for syntax errors with line numbers, plain-language explanations and applicable fixes. |
| **Code Explainer** | Turn any snippet into a beginner-friendly, line-by-line walkthrough. |
| **Hardware Projects** | Curated Arduino builds with components, wiring maps, safety notes and ready-to-upload sketches. |

Every result lands in a syntax-highlighted, fully editable editor with copy and download. Live AI tools require a KODRIXA account.

**Live demo:** https://tizraouichakib93-bit.github.io/KODRIXA/

## 15-language support

The registry and backend support exactly these 15 language/tooling entries: C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Swift, Kotlin, PHP, Python, Ruby, SQL and HTML/CSS. C is featured first. The browser engine provides verified local patterns for common requests; the configured Live AI backend can also work with these same 15 languages.

SQL is a query language and HTML/CSS is a markup/style technology; they are included as coding technologies in the product registry. Generated or translated code is **not** compiled or executed by the web server. Users must verify results with the target language's compiler/runtime.

## Two honest modes

- **Demo mode (default):** a bundled engine runs entirely in your browser — no network, no keys, no pretending. Local generation supports a limited set of recognized patterns across the 15 supported languages; it is not a general-purpose compiler. Requests outside the supported subset are rejected clearly rather than returning a misleading starter.
- **Live AI mode:** run the Python backend with a provider key and the same interface switches to real AI generation, translation, debugging and explanation. The key stays server-side and never reaches frontend JavaScript. The header pill always tells you which engine answered.

## Repository structure

```
KODRIXA/
├── docs/                  # Frontend — static site, served by GitHub Pages
│   ├── account.html       # Sign in / registration
│   ├── index.html         # Home
│   ├── generator.html     # Tool 01 · Generate
│   ├── translator.html    # Tool 02 · Translate
│   ├── debugger.html      # Tool 03 · Debug
│   ├── explainer.html     # Tool 04 · Explain
│   ├── hardware.html      # Tool 05 · Hardware
│   ├── platform.css       # Shared design system (light theme, violet/blue gradients)
│   ├── js/                # Vanilla JS modules under the window.KX namespace
│   │   ├── core.js        # DOM, toast, clipboard, download, a11y helpers
│   │   ├── ui.js          # Header/footer chrome, mode badge, state helpers
│   │   ├── languages.js   # 15-language registry + capability matrix
│   │   ├── generate.js    # Intent detection + parameter extraction → IR
│   │   ├── synth.js       # IR → real source code, per-language emitters
│   │   ├── editor.js      # Editable editor (textarea over highlighted pre)
│   │   ├── highlight.js   # Syntax highlighting
│   │   ├── api.js         # Same-origin backend client + mode detection
│   │   └── pages/         # One controller per page
│   ├── assets/            # Self-hosted fonts (Inter, Space Grotesk, JetBrains Mono), favicon
│   └── index-legacy.html, app.js, engine.js, data.js, styles.css   # previous version, kept for reference
├── backend/
│   ├── server.py          # Static file server + authenticated AI proxy
│   └── auth.py            # SQLite users, scrypt password hashes and sessions
├── requirements.txt       # Cryptography and Redis security dependencies
├── .gitignore
└── README.md
```

The frontend folder is named `docs/` because GitHub Pages can serve it as a static site. The backend security dependencies are listed in `requirements.txt`.

See [Architecture and Security](docs/ARCHITECTURE.md) for the component map, request flow, security boundaries, performance decisions and deployment limitations.

## Quick start

### 1. Clone

```bash
git clone https://github.com/tizraouichakib93-bit/KODRIXA.git
cd KODRIXA
```

### 2. Run (demo mode — no key needed)

```bash
python backend/server.py
```

Open http://127.0.0.1:8000 — the header shows **Demo mode** and every tool works locally.

> You can also open `docs/index.html` directly in a browser; the site detects the absence of a backend and stays in demo mode.

### 3. Enable live AI (optional)

Set a provider key **in the server environment** (never in frontend code), then restart:

**Windows (PowerShell):**

```powershell
$env:KODRIXA_API_KEY = "sk-..."
python backend/server.py
```

**macOS / Linux (bash):**

```bash
KODRIXA_API_KEY="sk-..." python backend/server.py
```

The header switches to **AI connected** automatically. Live AI requests require a signed-in account.

### Environment variables

| Variable | Required | Default | Description |
|---|---|---|---|
| `KODRIXA_API_KEY` | for live AI | — | Provider API key. Read at request time; never logged, written to disk, or sent to the client. |
| `KODRIXA_API_BASE` | no | `https://api.openai.com/v1` | Any OpenAI-compatible API base URL. |
| `KODRIXA_MODEL` | no | `gpt-4o-mini` | Model name. |
| `KODRIXA_HOST` | no | `127.0.0.1` | Bind address. |
| `KODRIXA_PORT` | no | `8000` | Port. |
| `KODRIXA_DB_PATH` | no | `backend/kodrixa.sqlite3` | Private persistent SQLite database path. Keep it outside the public web root and back it up securely. |
| `KODRIXA_COOKIE_SECURE` | production | unset for local HTTP | Set to `1` behind HTTPS so session and CSRF cookies include the `Secure` attribute. |
| `KODRIXA_ALLOWED_HOSTS` | production | localhost / loopback | Comma-separated hostnames accepted by the API, for example `kodrixa.example.com`. Do not include a scheme or path. |
| `KODRIXA_ENV` | production | `development` | Set to `production` to require all production security dependencies and fail closed when configuration is incomplete. |
| `KODRIXA_REDIS_URL` | production | — | Private Redis URL used for atomic, cross-process request limits. The Compose stack creates this URL automatically. |
| `KODRIXA_REDIS_PASSWORD` | production | — | 64-character hexadecimal Redis ACL password. Keep it only in the server `.env`. |
| `KODRIXA_RATE_LIMIT_SECRET` | production | — | At least 32 random bytes used to HMAC client/account identities before using them as Redis keys. |
| `KODRIXA_MFA_ENCRYPTION_KEY` | production | — | Fernet key used to encrypt authenticator secrets at rest. Back it up separately; losing it makes enrolled MFA secrets unusable. |
| `KODRIXA_PUBLIC_URL` | production | — | Public HTTPS origin used in reset emails, for example `https://kodrixa.example.com`. |
| `KODRIXA_TRUSTED_PROXY_CIDRS` | production | — | Exact trusted proxy IPs only. The supplied Compose stack uses `172.30.0.2/32` for Caddy. |
| `KODRIXA_SMTP_HOST` | production | — | SMTP submission server with TLS support. |
| `KODRIXA_SMTP_PORT` | no | `587` | SMTP port: STARTTLS on 587 or implicit TLS on 465. |
| `KODRIXA_SMTP_USER` | production | — | SMTP authentication username. |
| `KODRIXA_SMTP_PASSWORD` | production | — | SMTP authentication password. |
| `KODRIXA_SMTP_FROM` | production | — | Verified sender address for password-reset emails. |

## Requirements

- **Backend:** Python **3.11+**. The secure deployment adds `cryptography` for encrypted authenticator secrets and `redis` for shared rate limits. The frontend remains vanilla JavaScript with no npm build step.
- **Frontend:** any modern browser. No build step, no bundler, no npm dependencies.

## Deployment

### GitHub Pages demo

GitHub Pages continues to serve the static frontend at https://tizraouichakib93-bit.github.io/KODRIXA/. GitHub Pages provides HTTPS for that static site, but it cannot run the Python API, Redis, MFA storage or password-reset mail service. The Pages URL therefore remains a static demo and does not provide live accounts by itself.

### Secure same-origin VPS deployment

For live accounts and AI, use a VPS or server with a public DNS name. The included Docker Compose stack places Caddy in front of the Python API, obtains and renews HTTPS certificates automatically, keeps Redis on a private network, and stores account data in a private persistent volume.

1. Point the domain's DNS **A** record to the VPS address. Remove any stale AAAA record unless IPv6 is configured. Allow inbound TCP ports 80 and 443 (and UDP 443 for HTTP/3).
2. Copy the repository to the server and prepare the environment file:

```bash
cp .env.example .env
python -m pip install -r requirements.txt
chmod 600 .env
openssl rand -hex 32
openssl rand -hex 32
python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"
```

Use the first random value for `KODRIXA_REDIS_PASSWORD`, the second for `KODRIXA_RATE_LIMIT_SECRET`, and the Fernet output for `KODRIXA_MFA_ENCRYPTION_KEY`. Edit `.env` and replace the example domain, SMTP host, SMTP username/password and sender address. Never commit `.env`.

3. Check the Compose configuration and start the stack:

```bash
docker compose config --quiet
docker compose up --build -d
docker compose ps
```

Caddy requests the TLS certificate after the domain resolves to the VPS and ports 80/443 are reachable. It redirects HTTP to HTTPS and adds HSTS. The backend and Redis ports are not published to the public host. Keep Docker, the host OS and Caddy updated.

4. Open `https://YOUR_DOMAIN/account.html`, create your account, and enable authenticator MFA from **Account security**. Save the one-time recovery codes offline. Password-reset emails use SMTP submission with certificate-validated TLS (STARTTLS on port 587 or implicit TLS on port 465).

The Compose setup is intentionally single-backend-node because account and session records currently live in SQLite. Redis rate-limit decisions are shared and atomic across processes, but do not scale the Python app to multiple hosts until account/session storage is migrated to a shared production database such as PostgreSQL.

### Required production environment

`.env.example` lists all required values. In production the server refuses to start when Redis, the rate-limit secret, the MFA encryption key, HTTPS cookie mode, trusted proxy CIDRs, the public HTTPS URL or SMTP credentials are missing. Do not expose port 8000 or Redis 6379 directly to the internet.

## Security notes

- Caddy terminates TLS and renews certificates; the backend sets Secure, HttpOnly, SameSite=Strict session, CSRF and short-lived MFA challenge cookies.
- Production startup requires Redis. Per-IP, per-account, login, registration, MFA and password-reset limits use an atomic Redis sliding-window script. If Redis is unavailable, requests are rejected instead of falling back to per-process counters.
- The application trusts `X-Forwarded-For` only from the explicitly configured Caddy proxy address. Caddy overwrites that header from the connection peer; client-supplied forwarding headers are not trusted.
- Authenticator MFA uses RFC 6238 TOTP. The secret is encrypted at rest with a dedicated Fernet key. Enabling MFA returns ten one-time recovery codes; each is hashed in the database and consumed once. Login requires a fresh TOTP/recovery code when MFA is enabled.
- SQLite account and workspace data is stored outside the public web root. The database file is restricted to mode `0600`, a restrictive process umask protects SQLite WAL/SHM sidecars, and group/world-writable database directories are rejected unless they use sticky-directory semantics. Static serving also rejects private file extensions, hidden paths, backend directories and symlink escapes.
- Password reset links are random, stored only as SHA-256 token hashes, expire after 30 minutes, and can be used once. Requests return the same public response for known and unknown email addresses; SMTP delivery is queued with a bounded worker queue. A successful reset changes the password and revokes all active sessions.
- The account page uses `Referrer-Policy: no-referrer` and `Cache-Control: no-store` so reset tokens in the URL are not sent as referrer data or retained in a shared cache. The page removes the token from the visible address bar after reading it.
- Passwords continue to use per-user salted scrypt hashes. Session tokens are random, stored as SHA-256 hashes, expire after seven days, and are limited to ten active sessions per account.
- State-changing requests require the exact same-origin `Origin` and CSRF token. The API accepts strict JSON only, rejects duplicate/ambiguous security headers and caps request bodies at 1 MB.
- Provider API keys remain server-side; provider redirects are disabled, provider responses and normalized model output are size-limited, and provider concurrency is bounded.
- GitHub Pages continues to serve only the public static files. The private SQLite database, Redis store, SMTP credentials, Fernet key and AI provider key are not placed in `docs/`.

## Accounts and sessions

Open `account.html` to register or sign in. Passwords must be 12–128 characters and contain a letter and a number. After signing in, open **Account security** and enable an authenticator app using the displayed setup key. The setup is confirmed with a fresh six-digit code; ten one-time recovery codes are then displayed once. Keep those recovery codes offline. Disabling MFA requires the current password plus a valid authenticator or recovery code.

Use **Forgot your password?** to request an email link. The link expires after 30 minutes and works once. A successful password reset revokes all account sessions, so sign in again using the new password and MFA if it is enabled.

Keep a secure backup of the `KODRIXA_MFA_ENCRYPTION_KEY`. Losing or rotating that key without decrypting/re-encrypting stored MFA values makes existing authenticator enrollments unusable. Back up the SQLite database and test restores. Do not send backup codes or reset links to anyone.

## Remaining production controls

This is a substantial security upgrade, not a guarantee of perfect or 100% security. TOTP is supported; WebAuthn/passkeys, email-address verification, device/session management UI, automated security monitoring, an incident-response process, and a PostgreSQL migration for multi-node deployment remain separate work. Review generated code before execution, keep dependencies patched, and run periodic backups and restore drills.

## Code generation quality

The live generation prompt now includes explicit quality requirements: implement the requested behavior rather than a generic demo, use meaningful names, prefer mutable variables for changing/input values, reserve constants for genuinely immutable configuration, validate input, handle edge cases, include imports and entry points, and avoid placeholders. The backend adds separate language-specific instructions for all 15 registered languages (including Rust ownership, Kotlin null safety, SQL parameterization and HTML accessibility), uses operation-specific output budgets, and rejects provider-truncated responses. Translation prompts preserve mutability semantics. In demo mode, unrecognized free-form requests are rejected honestly instead of being presented as complete programs. The model can still make mistakes; generated code must be reviewed and compiled/tested before use. The registry and backend accept exactly the same 15 supported language IDs; Live AI uses the existing authenticated Python backend. The backend also bounds model output, validates debugger line ranges, and rejects incomplete or mismatched line-by-line explanations. These checks improve response integrity but do not replace compilation and language-specific tests. CI also checks frontend JavaScript syntax, verifies that the registry and backend accept exactly these 15 languages, and exercises representative generated programs, including an executed JavaScript Fibonacci sample. This does not yet mean every generated C/C++/Java/Rust/etc. program is compiled.