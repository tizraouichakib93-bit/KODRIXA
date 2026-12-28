# KODRIXA Architecture and Security

This document describes the current implementation on `main` and the deployment boundaries that remain before public production use. It is a modular-monolith architecture: the browser application and Python API are separate layers, while authentication and AI-provider responsibilities are isolated in backend modules. It intentionally avoids introducing a database server, framework, or build system for this student-project release.

## 1. Component map

| Layer | Location | Responsibility |
|---|---|---|
| User interface | `docs/*.html`, `docs/platform.css` | English multi-page interface and shared design system |
| Browser modules | `docs/js/` | Page controllers, language registry, local demo engine, editor and same-origin API client |
| HTTP boundary | `backend/server.py` | Static assets, API routing, origin/host checks, request limits, rate limiting and response validation |
| Identity and sessions | `backend/auth.py` | SQLite users, password hashing, opaque sessions, CSRF values and session cleanup |
| AI provider boundary | `backend/server.py` (`call_provider`) | Server-side credentials, provider request timeout, redirect refusal, response-size limit and JSON parsing |

The frontend never receives the provider API key. Live AI requests use the same-origin `/api/*` endpoints and require an authenticated session. The local demo engine remains available for supported local patterns; it is not presented as a full natural-language model.

## 2. Request flow

```mermaid
flowchart TD
  A[Browser UI] --> B[Same-origin KX API client]
  B --> C[Python HTTP boundary]
  C --> D[Origin and host validation]
  D --> E[Session and CSRF validation]
  E --> F[Input and language validation]
  F --> G[AI provider adapter]
  G --> H[External AI provider]
  H --> G
  G --> I[Output normalization and limits]
  I --> B
  B --> A
  C --> J[AuthStore / SQLite]
  E --> J
```

For registration and sign-in, the browser first obtains a CSRF token, then submits the token and cookie with the request. The server creates a new random session token and a new session-bound CSRF token after successful authentication. For AI operations, the server verifies the session and both CSRF values before contacting the provider.

## 3. Security controls in this branch

- Passwords are stored as per-user salted scrypt hashes; plaintext passwords are never stored.
- The SQLite account database is forced to owner-only mode (`0600`) on POSIX systems; startup fails closed if that private mode cannot be enforced.
- Session tokens are random, are sent in an HttpOnly cookie, and are stored in SQLite only as SHA-256 hashes.
- Session cookies use `SameSite=Strict`; enable `KODRIXA_COOKIE_SECURE=1` when served over HTTPS.
- Sessions expire after seven days. The store retains at most ten active sessions per user.
- State-changing API requests must include a matching `Origin` and use a hostname in `KODRIXA_ALLOWED_HOSTS`. Missing or cross-origin values are rejected.
- AI routes require an authenticated session and a session-bound CSRF token.
- JSON request bodies are capped at 1 MB. Inputs are length-checked and language identifiers are allowlisted.
- The per-process IP limiter is thread-safe and bounded. It allows at most 12 POST requests per IP in a 60-second window.
- The provider URL must use HTTPS, except localhost development. Redirects are refused so the bearer key is not forwarded to a redirect destination.
- Provider responses are capped at 512 KiB. Normalized model output is capped at 256 KiB and individual fields/lists are bounded.
- The static server disables directory listings, decodes paths before checking them, blocks dotfiles, private directories, database/WAL files and sensitive backend/configuration extensions. The auth database path is rejected if it resolves inside the public `docs/` tree.
- JSON API requests require a single valid `Content-Length`, reject chunked or compressed bodies, and reject unknown operation fields before provider calls.
- Request JSON rejects duplicate object keys and non-standard numeric constants such as `NaN` and `Infinity`; excessive nesting and incomplete bodies are returned as controlled client errors.
- State-changing requests require exactly one `Origin` and one `Host` header. User-info and malformed ports are rejected before the origin/host allowlist is checked.
- Static file resolution follows filesystem symlinks before serving and rejects any resolved target outside the public `docs/` root or resolving to a private/blocked path.
- Session and CSRF cookies are rejected when duplicate cookie names or duplicate `Cookie` headers are present; duplicate `X-CSRF-Token` headers are also rejected to prevent parser disagreement.
- Both the session and CSRF cookies are `HttpOnly` and `SameSite=Strict`; the browser receives the CSRF value in the same-origin JSON response and does not read cookies through JavaScript.
- Curated hardware HTML permits only explicitly escaped text plus exact `<strong>` tags. Wiring colors must be six-digit hexadecimal values, and displayed quantities must be bounded non-negative integers.
- Git ignores local SQLite databases and sidecars, database backups, logs and private certificate containers to reduce accidental publication of runtime data.
- Login and account creation have separate per-IP limits (5 sign-in attempts per 15 minutes; 3 registrations per hour), in addition to the general API limit. These in-memory limits are per process and must be supplemented at the reverse proxy for multi-worker deployments.
- Responses add a restrictive Content Security Policy, same-origin isolation/resource policies and additional browser hardening headers. HSTS is emitted only when `KODRIXA_COOKIE_SECURE=1`; GitHub Pages documents carry a CSP meta policy because GitHub Pages does not expose arbitrary response-header configuration.
- Public-interface binding fails closed unless secure cookies are enabled and explicit hostnames are configured. Secure-cookie mode rejects non-HTTPS Origin values.
- Access logs omit query strings, and the HTTP response no longer identifies its Python implementation in the Server header.

## 4. Language support model

The registry contains 30 languages. The original 15 have local demo profiles for a limited subset of patterns. The additional 15 (Dart, Scala, R, Lua, Perl, Bash, PowerShell, Elixir, Haskell, Julia, MATLAB, Objective-C, F#, VB.NET and Groovy) are live-AI-only: the backend accepts them and supplies language-specific prompting, but the browser deliberately refuses to fabricate local generation or translation without a verified parser/emitter. They require an authenticated, configured backend. Demo-mode debugging/explanation for these languages is limited and is not represented as compiler validation.

## 5. Output-quality boundary

Model text is untrusted output. Each operation is normalized to the JSON shape expected by the frontend before it is returned:

- Generation and translation require a non-empty program, except that translation may return an empty program only with an explicit limitation report.
- Debugger issue line numbers must be within the submitted source.
- All 30 registry entries have dedicated model guidance: C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Swift, Kotlin, PHP, Python, Ruby, SQL, HTML/CSS, Dart, Scala, R, Lua, Perl, Bash, PowerShell, Elixir, Haskell, Julia, MATLAB, Objective-C, F#, VB.NET and Groovy. Guidance covers language idioms, mutability, runtime conventions and relevant safety expectations.
- Provider requests use a lower generation temperature and operation-specific output-token budgets; responses marked as truncated by the provider are rejected instead of being presented as complete programs.
- Explainer output must account for every non-empty source line, use the corresponding 1-based line number, and quote that source line accurately.
- Unexpected field types, incomplete explanations and oversized content are rejected rather than displayed as successful results.

These checks improve response integrity, but they do **not** prove that generated or translated programs compile or behave correctly. KODRIXA does not execute arbitrary user/model code on the server. Code still needs language-specific compilation and tests before production use.

## 6. Performance and reliability decisions

- SQLite WAL mode allows concurrent reads while short writes are in progress; a busy timeout reduces transient lock failures.
- Indexes support session expiry cleanup and per-user session lookup.
- The shared in-memory rate-limit buckets are protected by a lock because the HTTP server handles requests concurrently.
- Request, provider-response and model-output limits bound memory use at the API boundary.
- The implementation uses Python's standard library to keep setup small and dependencies minimal.

## 7. Deployment requirements and known limits

1. GitHub Pages can serve the static frontend, but it cannot run the Python API. Live accounts and AI require the frontend and backend to be deployed under the same origin.
2. Use HTTPS, set `KODRIXA_COOKIE_SECURE=1`, and set `KODRIXA_ALLOWED_HOSTS` to the public hostname (comma-separated hostnames only).
3. Keep `KODRIXA_DB_PATH` on private persistent storage outside `docs/`, and configure backups.
4. The built-in `ThreadingHTTPServer` is for learning/development, not a hardened production server. Put it behind a maintained HTTPS reverse proxy, configure proxy-level connection/body timeouts and distributed IP/account throttling, and do not expose the development listener directly to the internet.
5. The in-memory IP rate limiter is per process and does not coordinate multiple workers or servers. Add proxy-level distributed limits, per-account quotas, monitoring and alerting before a public launch.
6. Email verification, password reset/recovery, MFA, project persistence, billing and production account support are not implemented yet.
7. Restrict `KODRIXA_API_BASE` to a provider you trust and keep the provider key only in server environment variables.

## 8. Validation

The GitHub Actions workflow checks every frontend JavaScript file with Node, runs frontend and generated-code tests, compiles backend Python modules, and runs the unit and HTTP-route test suite. Node verifies the 30-entry registry, the 15 local-demo boundaries, live-AI-only language registration, mutable-variable emission, and actual generated program behavior. It compiles and runs Fibonacci examples in C, C++, C#, Java, Go and Rust; runs JavaScript, Python, PHP and Ruby; and executes generated SQL in SQLite. The backend test suite covers all 30 language prompts, payload validation, model-output normalization, line accuracy, origin/host enforcement, registration, cookie/session behavior, CSRF rejection, password hashing and session limits. These tests validate representative programs, not every possible user prompt or every construct in all languages. An additional opt-in job, enabled only when repository variable `RUN_LIVE_AI_LANGUAGE_MATRIX=true` and secret `KODRIXA_API_KEY` are configured, asks the live provider to generate and compile/run one representative program for each of the 15 AI-only languages. It uses Dart, Scala, R, Lua, Perl, Bash, PowerShell, Elixir, GHC, Julia, GNU Octave, GNU Objective-C, .NET 10 F#/VB.NET and Groovy toolchains. Missing toolchains are reported as skipped; incorrect output or compiler/runtime errors fail the matrix. The model-generated source executes on an ephemeral CI runner with provider credentials stripped from its environment and checkout credentials disabled.


## 9. Additional hardening and performance controls

The HTTP entry point now uses a bounded threaded server rather than allowing an unlimited number of request threads. It caps active request handlers at 64, uses a finite accept backlog, and applies a socket read timeout so slow or abandoned clients cannot hold a worker indefinitely. When saturated, new connections receive a short 503 response and a retry hint. This is a defensive ceiling for the small built-in server, not a replacement for a production reverse proxy or application server.

Authentication endpoints accept only their documented fields: registration and login accept email/password, while logout accepts an empty object. AI operations have an additional per-account in-memory quota (20 requests per minute) on top of the per-IP limiter. Both controls are process-local; a multi-worker deployment must enforce shared limits at the gateway or in a shared data store.

Static HTML is revalidated rather than held stale, while CSS, JavaScript, fonts and image assets receive a one-hour browser cache policy. API responses remain non-cacheable. This improves repeat navigation without risking long-lived stale application shells.

## 10. Target production architecture

The current Python `http.server` implementation remains a development/reference server. The recommended production topology is:

1. CDN/static hosting for the browser bundle, with immutable content-hashed assets and strict response headers.
2. A maintained reverse proxy/API gateway terminating TLS, enforcing request/header/body/connection timeouts, distributed IP and account quotas, request IDs, and access-log redaction.
3. A production WSGI/ASGI application server with a bounded worker pool; do not expose the standard-library development listener directly to the internet.
4. Explicit service boundaries for identity, AI-provider orchestration, and project storage. Keep the current modular-monolith deployment until there is a measured need to split services.
5. Private managed relational storage with migrations, encrypted backups, retention rules and tested restore procedures. Keep session and account data outside the static deployment.
6. A secret manager for provider credentials, key rotation, environment separation, and a documented incident-response process.

Do not introduce microservices, Redis, or a heavier framework solely for fashion. Add them only when deployment scale, shared quotas, background jobs or measured bottlenecks justify their operational cost.

## 11. Performance measurement plan

Before claiming an optimization, record a baseline and compare it after the change:

- Frontend: Lighthouse/Web Vitals (LCP, INP, CLS), transfer size, cache hit ratio, and long tasks on a representative mobile device.
- API: p50/p95/p99 latency by route, queue saturation, 429/503 rates, provider latency, timeout rate and response size.
- SQLite: query plans for session lookups, database/WAL growth, write contention and backup/restore duration.
- AI provider: time-to-first-byte where supported, token usage, per-account cost, bounded retries with jitter, and explicit cancellation/timeout behavior.

The repository currently has functional tests, but no browser-level performance budget or production load-test environment. Those are prerequisites for defensible performance claims.

## 12. Security items still required before public launch

- Email verification and secure password reset with single-use, expiring tokens.
- MFA (prefer WebAuthn/passkeys; TOTP can be a compatible fallback) and recovery-code handling.
- Session inventory/revocation UI, reauthentication for sensitive actions, and password-change session invalidation.
- Shared rate limiting and abuse monitoring at the gateway; bot protection where justified.
- Dependency and source scanning, secret scanning, alert routing, backup restoration drills and a documented incident response plan.
- A production application server, TLS termination, private persistent database, and environment-specific configuration validation.

These are intentionally listed as outstanding work, not features that the current repository already provides.
