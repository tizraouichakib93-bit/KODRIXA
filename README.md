# KODRIXA

**Your next idea. Already in code.**

KODRIXA is a bright, multi-page web platform of five focused code tools covering **30 programming languages** (C front and center ★):

| Tool | What it does |
|---|---|
| **Code Generator** | Describe any program in your own words — free-form input, no predefined examples — and get real, editable code. |
| **Code Translator** | Move code between languages, with honest limitation reports when a conversion can't be accurate. |
| **Code Debugger** | Scan for syntax errors with line numbers, plain-language explanations and applicable fixes. |
| **Code Explainer** | Turn any snippet into a beginner-friendly, line-by-line walkthrough. |
| **Hardware Projects** | Curated Arduino builds with components, wiring maps, safety notes and ready-to-upload sketches. |

Every result lands in a syntax-highlighted, fully editable editor with copy and download. Live AI tools require a KODRIXA account.

**Live demo:** https://tizraouichakib93-bit.github.io/KODRIXA/

## 30-language support

The registry includes 30 language/tooling entries, split into two honest tiers:

- **Local demo profiles (15):** C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Swift, Kotlin, PHP, Python, Ruby, SQL and HTML/CSS. The browser engine supports a limited set of patterns for these entries; it is not a general-purpose compiler.
- **Live-AI-only additions (15):** Dart, Scala, R, Lua, Perl, Bash, PowerShell, Elixir, Haskell, Julia, MATLAB, Objective-C, F#, VB.NET and Groovy. These are accepted by the backend and receive language-specific AI instructions. They require a configured Python backend and a signed-in account; local demo mode deliberately refuses to invent code or translations for them.

SQL is a query language and HTML/CSS is a markup/style technology; they are included as coding technologies in the product registry. Generated or translated code is **not** compiled or executed by the web server. Users must verify results with the target language's compiler/runtime.

## Two honest modes

- **Demo mode (default):** a bundled engine runs entirely in your browser — no network, no keys, no pretending. Local generation is available only for the 15 languages with a verified local emitter and a limited set of recognized patterns. The additional 15 languages are clearly marked as live-AI-only; generation, translation and explanation are not faked in demo mode. Requests outside the supported subset are rejected clearly rather than returning a misleading starter.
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
│   │   ├── languages.js   # 30-language registry + capability matrix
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
├── requirements.txt       # Empty by design — no third-party dependencies
├── .gitignore
└── README.md
```

The frontend folder is named `docs/` because GitHub Pages can only serve from the repository root or a `docs/` folder — this keeps the live URL clean.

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

## Optional live-AI compiler matrix for the 15 new languages

The repository includes `tests/live_ai_language_smoke.py`. It asks the configured AI provider to generate the same small Fibonacci program in Dart, Scala, R, Lua, Perl, Bash, PowerShell, Elixir, Haskell, Julia, MATLAB-compatible syntax (GNU Octave), Objective-C, F#, VB.NET and Groovy, then invokes the corresponding compiler or interpreter and checks the exact output.

Run it manually after installing those toolchains and configuring the backend environment:

```bash
KODRIXA_API_KEY="your-server-side-provider-key" python tests/live_ai_language_smoke.py
```

Never commit the key or place it in frontend code. The generated source runs only in temporary CI workspaces; the test process strips provider credentials from compiler/interpreter environments, uses a temporary home directory and disables persisted Git checkout credentials. The optional GitHub Actions job is deliberately opt-in: configure the repository secret `KODRIXA_API_KEY` and repository variable `RUN_LIVE_AI_LANGUAGE_MATRIX=true`, then use **Actions → Tests → Run workflow**. It reports missing toolchains as skips and fails when generated code does not compile/run or prints the wrong output. MATLAB is tested only against GNU Octave's MATLAB-compatible subset, not proprietary MATLAB itself.

## Requirements

- **Backend:** Python **3.8+**, standard library only. `requirements.txt` is intentionally empty — there is nothing to `pip install`.
- **Frontend:** any modern browser. No build step, no bundler, no npm dependencies.

## Deployment

- **Frontend (GitHub Pages):** already configured to serve from `main` → `/docs`. Every `git push` to `main` redeploys https://tizraouichakib93-bit.github.io/KODRIXA/ automatically.
- **Backend:** GitHub Pages is static-only and cannot run `server.py`. For live AI online, deploy `backend/` to any Python host (Render, Railway, Fly.io, a VPS…) with `KODRIXA_API_KEY` set, and serve `docs/` from the same origin so the `/api/*` proxy stays same-origin.

## Security notes

- The provider key lives exclusively in server environment variables and is never returned to the browser.
- The browser talks only to the same-origin `/api/*` proxy. Browser requests with a mismatched Origin are rejected.
- The proxy accepts JSON requests only, validates required fields and supported language IDs, caps operation inputs and request bodies at 1 MB, and applies a thread-safe per-IP in-memory rate limit (12 requests per 60 seconds; bounded bucket storage).
- State-changing API requests must include an exact same-origin `Origin` header and use a hostname listed in `KODRIXA_ALLOWED_HOSTS`. Requests without `Origin` are rejected. Non-browser clients must send the expected `Origin` header explicitly.
- Provider redirects are disabled so the server-side bearer key is not forwarded to another URL. Provider responses and normalized model output have hard size limits, and every operation's response shape is validated before it is sent to the browser.
- Provider endpoints must use HTTPS; plain HTTP is accepted only for localhost development.
- Responses include baseline browser security headers (nosniff, frame denial, referrer policy and restricted permissions).
- Accounts use scrypt password hashing with per-user random salts, generic login errors, server-side SQLite sessions, hashed session tokens, seven-day expiry, HttpOnly/SameSite cookies, CSRF tokens on state-changing requests, and a limit of ten active sessions per account.
- SQLite uses WAL journaling, a bounded busy timeout and indexes for session cleanup and lookup.
- AI API operations require a valid session and session-bound CSRF token. Sign-up and login are also protected by a double-submit CSRF token. The database is stored outside the served `docs/` directory.
- The static server refuses to serve `.py`, `.env`, `.key`, `.pem` and dotfiles; directory listing is disabled.

**Production note:** the built-in Python server is a learning/development server, not a complete production deployment. Put it behind a maintained HTTPS reverse proxy, set `KODRIXA_COOKIE_SECURE=1` and `KODRIXA_ALLOWED_HOSTS` for the public hostname, add a shared/distributed rate limiter and monitoring, configure a trusted provider-host allowlist, and add email verification, password reset, account recovery and per-account quotas before offering public accounts or paid plans. The in-memory IP limiter is defense-in-depth; behind a reverse proxy, enforce client-aware limits at the proxy rather than blindly trusting `X-Forwarded-For`.

## Accounts and sessions

Open `account.html` to create an account or sign in. Passwords must be 12–128 characters and contain a letter and a number. Sessions expire after seven days and can be revoked by signing out. For public deployment, use HTTPS, set `KODRIXA_COOKIE_SECURE=1`, store the SQLite database on private persistent storage, and configure backups. This initial account release does not yet include email verification, password reset, multi-factor authentication, project persistence or billing.

## Code generation quality

The live generation prompt now includes explicit quality requirements: implement the requested behavior rather than a generic demo, use meaningful names, prefer mutable variables for changing/input values, reserve constants for genuinely immutable configuration, validate input, handle edge cases, include imports and entry points, and avoid placeholders. The backend adds separate language-specific instructions for all 30 registered languages (including Rust ownership, Kotlin null safety, SQL parameterization and HTML accessibility), uses operation-specific output budgets, and rejects provider-truncated responses. Translation prompts preserve mutability semantics. In demo mode, unrecognized free-form requests are rejected honestly instead of being presented as complete programs. The model can still make mistakes; generated code must be reviewed and compiled/tested before use. The 30-language registry contains 15 local-demo profiles and 15 additional live-AI-only languages; the latter require the authenticated Python backend. The backend also bounds model output, validates debugger line ranges, and rejects incomplete or mismatched line-by-line explanations. These checks improve response integrity but do not replace compilation and language-specific tests. CI also checks frontend JavaScript syntax and exercises the local generator across its 15 verified local profiles and explicitly verifies that the 15 additional AI-only languages are rejected in demo mode, including an executed JavaScript Fibonacci sample. This does not yet mean every generated C/C++/Java/Rust/etc. program is compiled.