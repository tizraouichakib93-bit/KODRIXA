# KODRIXA Architecture and Security

This document describes KODRIXA's modular-monolith design and its supported single-node production deployment. The browser application and Python API remain separate layers; account security and AI-provider concerns are isolated in backend modules. Caddy terminates HTTPS and Redis provides shared rate-limit state. SQLite remains the account/session store for the single backend node; multi-node deployment requires a shared relational database migration.

## 1. Component map

| Layer | Location | Responsibility |
|---|---|---|
| User interface | `docs/*.html`, `docs/platform.css` | English multi-page interface and shared design system |
| Browser modules | `docs/js/` | Page controllers, language registry, local demo engine, editor and same-origin API client |
| HTTP boundary | `backend/server.py` | Static assets, API routing, origin/host checks, request limits, Redis-backed rate limiting and response validation |
| Account security | `backend/auth.py`, `backend/security_features.py` | scrypt passwords, encrypted TOTP, one-time recovery codes, expiring reset tokens, SMTP TLS delivery and shared Redis sliding windows |
| HTTPS edge | `Caddyfile`, `compose.yaml` | Automatic ACME certificate issuance/renewal, HTTP-to-HTTPS redirect, security headers and private proxy-to-app networking |
| Identity and sessions | `backend/auth.py` | SQLite users, password hashing, opaque sessions, CSRF values and session cleanup |
| AI provider boundary | `backend/server.py` (`call_provider`) | Server-side credentials, provider timeout, redirect refusal, response-size limit, strict JSON parsing and a bounded provider-concurrency gate |

The frontend never receives provider, Redis, SMTP or MFA-encryption credentials. Live AI requests use the same-origin `/api/*` endpoints and require an authenticated session. When MFA is enabled for an account, password authentication only creates a short-lived pre-authentication challenge; it does not create a session until a valid TOTP or unused recovery code is supplied. The local demo engine remains available for supported local patterns.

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
- State-changing API requests must include a matching `Origin` and use a hostname in `KODRIXA_ALLOWED_HOSTS`. Missing or cross-origin values are rejected. The allowlist parser accepts only explicit DNS hostnames/IP addresses; wildcard entries, unspecified addresses, schemes, paths and ports fail closed even on loopback bindings.
- AI routes require an authenticated session and a session-bound CSRF token.
- Upstream AI calls are separately limited to eight concurrent requests process-wide. When all provider slots are occupied, the API returns `503` with `Retry-After` instead of allowing long provider waits to consume every available request worker.
- Production rate limits use Redis Lua scripts and Redis server time for atomic sliding-window decisions across processes. IP identities are HMACed before use as Redis keys. If Redis is configured but unavailable, the request is rejected; production never silently downgrades to process-local limits.
- The API trusts forwarded client IPs only from the exact trusted proxy CIDR configured for Caddy. Caddy overwrites `X-Forwarded-For` from its socket peer rather than accepting client-supplied values.
- JSON request bodies are capped at 1 MB. Inputs are length-checked and language identifiers are allowlisted.
- The per-process IP limiter is thread-safe and bounded. It allows at most 12 POST requests per IP in a 60-second window. Its bounded LRU bucket map retains recently active clients and evicts the least-recently-used identity when full.
- The provider URL must use HTTPS, except localhost development. Redirects are refused so the bearer key is not forwarded to a redirect destination.
- Provider responses are capped at 512 KiB. Normalized model output is capped at 256 KiB and individual fields/lists are bounded.
- The static server disables directory listings, decodes paths before checking them, blocks dotfiles, private directories, database/WAL files and sensitive backend/configuration extensions. The auth database path is rejected if it resolves inside the public `docs/` tree.
- JSON API requests require a single valid `Content-Length`, reject chunked or compressed bodies, and reject unknown operation fields before provider calls.
- Request JSON rejects duplicate object keys and non-standard numeric constants such as `NaN` and `Infinity`; excessive nesting and incomplete bodies are returned as controlled client errors.
- State-changing requests require exactly one `Origin` and one `Host` header. User-info and malformed ports are rejected before the origin/host allowlist is checked.
- Static file resolution follows filesystem symlinks before serving and rejects any resolved target outside the public `docs/` root or resolving to a private/blocked path.
- Session and CSRF cookies are rejected when duplicate cookie names or duplicate `Cookie` headers are present; duplicate `X-CSRF-Token` headers are also rejected to prevent parser disagreement.
- Both the session and CSRF cookies are `HttpOnly` and `SameSite=Strict`; the browser receives the CSRF value in the same-origin JSON response and does not read cookies through JavaScript.
- TOTP secrets are encrypted at rest with a dedicated Fernet key outside the database. TOTP counters are monotonic to reject replay, MFA login challenges expire after five minutes and are limited to five attempts, and ten high-entropy recovery codes are stored as salted scrypt hashes and consumed once.
- Password-reset tokens are random, stored only as SHA-256 hashes, expire after 30 minutes and are consumed once. Successful reset updates the scrypt password hash, deletes every active session and invalidates outstanding MFA login challenges. Reset requests return the same public message for known and unknown emails.
- Reset email is delivered through authenticated SMTP with TLS. A bounded in-memory delivery queue prevents reset requests from creating unbounded mail threads; SMTP credentials remain in server environment variables.
- Curated hardware HTML permits only explicitly escaped text plus exact `<strong>` tags. Wiring colors must be six-digit hexadecimal values, and displayed quantities must be bounded non-negative integers.
- Git ignores local SQLite databases and sidecars, database backups, logs and private certificate containers to reduce accidental publication of runtime data.
- Login, registration, MFA verification and password-reset requests have separate IP limits, with an additional per-email reset limit. In development these use a bounded local fallback; production requires Redis and shares the counters across processes.
- Responses add a restrictive Content Security Policy, same-origin isolation/resource policies and additional browser hardening headers. The Caddy edge issues and renews HTTPS certificates, redirects HTTP to HTTPS and emits HSTS. The account page uses `no-referrer` and `no-store` to protect password-reset tokens in the URL; GitHub Pages itself continues to serve only static assets.
- Public-interface binding fails closed unless secure cookies are enabled and explicit hostnames are configured. Secure-cookie mode rejects non-HTTPS Origin values.
- Access logs omit query strings, and the HTTP response no longer identifies its Python implementation in the Server header.

## 4. Language support model

The registry and backend support exactly 15 language/tooling entries: C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Swift, Kotlin, PHP, Python, Ruby, SQL and HTML/CSS. The browser provides verified local demo patterns for a limited subset of common requests. An authenticated, configured Live AI backend can also process requests in these same 15 languages. No additional AI-only language IDs are registered or accepted by the backend.

## 5. Output-quality boundary

Model text is untrusted output. Each operation is normalized to the JSON shape expected by the frontend before it is returned:

- Generation and translation require a non-empty program, except that translation may return an empty program only with an explicit limitation report.
- Debugger issue line numbers must be within the submitted source.
- All 15 supported registry entries have dedicated model guidance: C, C++, C#, Java, JavaScript, TypeScript, Go, Rust, Swift, Kotlin, PHP, Python, Ruby, SQL and HTML/CSS. Guidance covers language idioms, mutability, runtime conventions and relevant safety expectations.
- Provider requests use a lower generation temperature and operation-specific output-token budgets; responses marked as truncated by the provider are rejected instead of being presented as complete programs.
- Explainer output must account for every non-empty source line, use the corresponding 1-based line number, and quote that source line accurately.
- Unexpected field types, incomplete explanations and oversized content are rejected rather than displayed as successful results.

These checks improve response integrity, but they do **not** prove that generated or translated programs compile or behave correctly. KODRIXA does not execute arbitrary user/model code on the server. Code still needs language-specific compilation and tests before production use.

## 6. Performance and reliability decisions

- SQLite WAL mode allows concurrent reads while short writes are in progress; a busy timeout reduces transient lock failures.
- Redis stores the IP/account/authentication sliding windows using atomic Lua scripts so independent app processes see the same request counters.
- Indexes support session expiry cleanup and per-user session lookup.
- The shared in-memory LRU rate-limit buckets are protected by a lock because the HTTP server handles requests concurrently; eviction remains bounded at 5,000 identities.
- A non-blocking provider semaphore caps upstream concurrency at eight, keeping long external calls from starving all request workers and bounding concurrent provider-response memory.
- Request, provider-response and model-output limits bound memory use at the API boundary.
- The core HTTP and account modules use Python standard-library facilities; `cryptography` supplies authenticated encryption for TOTP secrets and `redis` supplies atomic shared throttling. The production Compose stack includes Caddy and Redis.

## 7. Deployment requirements and known limits

1. GitHub Pages can serve the static frontend but cannot run the Python API, Redis or SMTP worker. The Compose deployment serves `docs/` and the API from one HTTPS origin behind Caddy.
2. Point a public DNS A record at the VPS, open inbound TCP 80/443 (and optional UDP 443), and set `KODRIXA_DOMAIN`, `KODRIXA_PUBLIC_URL` and `KODRIXA_ALLOWED_HOSTS` to that exact hostname. Caddy manages ACME certificates and renewal.
3. Use the provided `compose.yaml`; only Caddy publishes host ports. The Python API and Redis are private on Docker networks. Keep Redis authenticated and private, use persistent named volumes, and store `.env` only on the VPS.
4. Production mode fails closed unless Redis, its HMAC secret, a Fernet MFA key, trusted proxy CIDRs, secure cookies, an HTTPS public URL and TLS SMTP credentials are configured.
5. The included `ThreadingHTTPServer` remains a bounded reference HTTP server behind Caddy; it is not exposed directly. Apply host firewall rules, keep Docker and images patched, and monitor edge/app/Redis logs.
6. The account database remains SQLite and the Compose file intentionally deploys a single backend node. Redis counters are shared across processes, but do not horizontally scale application nodes until account/session storage is migrated to PostgreSQL or another shared transactional database.
7. Configure encrypted/off-host backups for `/data`, Redis and Caddy state. Test restores and retain the Fernet key securely; losing it makes stored TOTP secrets undecryptable.
8. Email verification, WebAuthn/passkeys, session inventory UI, project persistence, billing, incident response and security monitoring remain separate work.

## 8. Validation

The GitHub Actions workflow checks every frontend JavaScript file with Node, runs frontend and generated-code tests, compiles backend Python modules, and runs the unit and HTTP-route test suite. Node verifies the exact 15-entry registry, mutable-variable emission, and actual generated program behavior. It compiles and runs Fibonacci examples in C, C++, C#, Java, Go and Rust; runs JavaScript, Python, PHP and Ruby; and executes generated SQL in SQLite. The backend test suite covers all 15 supported language prompts, payload validation, model-output normalization, line accuracy, origin/host enforcement, registration, cookie/session behavior, CSRF rejection, password hashing, MFA enrollment/replay prevention/recovery codes, password-reset expiry/one-time use/session revocation, trusted-proxy IP handling and session limits. These tests validate representative programs, not every possible user prompt or every construct in all languages.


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

## 12. Security work remaining after this upgrade

- Email-address verification with single-use, expiring verification tokens.
- WebAuthn/passkeys as a phishing-resistant second factor; current authenticator MFA uses TOTP with one-time recovery codes.
- Session inventory/revocation UI, reauthentication for sensitive account actions, and alerts on suspicious sign-in attempts.
- Monitoring, alert routing, a documented incident-response process, and regular encrypted backup/restore drills.
- A maintained production WSGI/ASGI application server and a migration from SQLite to a shared transactional database before running multiple backend nodes.
- Security testing of the live VPS edge configuration, including TLS certificate renewal, SMTP delivery, Redis availability, firewall exposure and restore procedures.

The repository now contains code and deployment configuration for Caddy HTTPS, Redis-backed shared throttling, TOTP MFA/recovery codes and email-based password resets. These protections are not active on the GitHub Pages static site. They become operational only after the Compose stack is deployed on a public VPS, DNS/ports are correct, and real server secrets and SMTP credentials are configured. No security design can promise 100% protection.
