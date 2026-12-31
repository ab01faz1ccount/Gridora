# Gridora — Security Model

## Assets

User workbooks and tables (potentially sensitive), credentials, the server file system.

## Principles

Self-hosted, no outbound data flows, least privilege, all uploads hostile.

## Controls

**Authentication/session:** argon2id hashes; server-side sessions; HttpOnly + Secure + SameSite cookies; CSRF token on mutating requests; login rate limiting.

**Authorization / isolation:** every resource has `owner_id`; every query is filtered by the session user; other users' resources return `404`. Admin role cannot read user files via the API. Isolation tests are mandatory in CI.

**File storage:** UUID-addressed files, paths never returned; no user-controlled path components; originals immutable; atomic writes (temp file + fsync + rename).

**Untrusted parsing (XLSX/CSV):**
- Upload size cap; decompressed-size and compression-ratio caps; entry-count cap; reject path traversal in zip entries.
- XML parsed with external entities and DTDs disabled (e.g. defusedxml-class behavior in Python; equivalent in any native code).
- Sheet dimension and cell-count caps; timeouts; imports run in a job. There is **no per-import memory limit yet** (see below); the API container as a whole is capped (`API_MEM_LIMIT`).
- v1 (Phase 3): import runs in a worker thread with the engine's budgeted limits and a timeout. OS-level isolation (separate process with RLIMIT) is a **Phase 4** target because a `WorkbookHandle` cannot cross processes; it requires an engine snapshot format (ADR-011). Until then this is a documented limitation.
- VBA/macros and embedded objects are preserved as opaque data and **never executed**.

**Formula safety:** no network, file, or shell functions; external workbook links not followed.

**Transport:** TLS at Nginx (internal CA or provided certificates); security headers; strict CSP for the web app.

**API hygiene:** schema validation on all input; consistent error envelope without stack traces; request IDs; audit log of sign-ins, sign-outs, sign-ups, password changes, workspace changes, uploads, renames and deletes. Exports, downloads and share links are **not** audited yet.

**Supply chain:** pinned lockfiles, a license and vulnerability report in CI (it does **not** fail the build), dependency review recorded in DECISIONS.md.

**Backups:** encrypted at rest if the host provides disk encryption; backup access limited to admins.

**Accounts and sign-up:** anyone may create a plain `user` account (`POST /auth/register`; admins can only be made on the server, a request cannot ask for a role). Sign-up is limited per IP, capped by `MAX_USERS`, can be switched off, refuses short or very common passwords and reserved names, and every account is limited in workspaces and storage (admins exempt). Each sign-in or sign-up creates its own server-side session (random token, only its hash stored, HttpOnly, SameSite=Strict, CSRF header on every change); one account never reaches another's data (ownership is checked before any work, covered by the isolation tests). Changing the password needs the current one and ends all other sessions of the account.

## Known gaps (to be closed in later phases)

No e-mail address on accounts, so there is no self-service password reset and no e-mail verification; a forgotten password is reset by an administrator. No CAPTCHA; the per-IP limit is the only brake on scripted sign-up (behind a proxy, `TRUST_PROXY_HEADERS` must be on so the limit sees the real address).


Malware scanning of uploads, SSO, per-field encryption, sharing between users (not offered in v1).


## Share links (contract 0.19.0)
- The secret is 256 random bits (`secrets.token_urlsafe(32)`); only its SHA-256 is stored, so a database leak gives no working links. It is shown once, to the owner, in the answer that makes the link.
- The two `/shared/...` routes are the only routes with no sign-in. They are read only, resolve the secret to one workbook and nothing else, and answer 404 alike for unknown, revoked and expired secrets. They are listed in `PUBLIC_ROUTES` of the isolation tests and tested in `test_shares_api.py`.
- Answers carry `Cache-Control: no-store`, `Referrer-Policy: no-referrer`, `X-Robots-Tag: noindex`; nginx also sends `no-referrer`, so the secret in the page address is not passed to other sites.
- The secret is kept out of logs: the API's access log writes `/api/v1/shared/[secret]`, uvicorn runs with `--no-access-log`, and nginx's `log_format gridora` (a `map` on `$request`) writes `/s/[secret]` and `/api/v1/shared/[secret]`; the nginx map was checked against a real nginx 1.24.
- A visitor gets values only: no hidden sheets, no hidden rows, no formulas. Columns hidden in Excel are not read by the engine and show, as they do in the editor. A disabled account's links answer 404.
- Abuse limit: 120 requests a minute per address, counted in the API process (not shared between processes).

## Reading a page for a price (2026-12)
The server fetches a web address that a signed-in person typed, which is a server-side request forgery risk, so the fetch is guarded (`services/price_scrape.py`):
- Only `http` and `https`, only ports 80 and 443, no credentials in the address.
- The host is resolved and every address must be public: loopback, private, link-local (including the cloud metadata address) and other non-global addresses are refused, and so is `localhost`. A literal IP address is checked the same way. Each redirect (at most 3) is checked again before it is followed, and redirects are never followed automatically.
- The answer is read in a stream and cut at 2 MB; the request times out after 10 seconds; the page is parsed as text (HTML parser, no scripts run, no sub-requests for images or frames).
- A refresh reads at most 60 links, six at a time, and the account's normal rate limits apply.
- The name is resolved once, every answer is checked, and the connection is made to that checked address (with the site's name for TLS), so DNS rebinding cannot redirect it. With `GRIDORA_PRICE_PROXY` set, the proxy resolves names: restrict what that proxy can reach.
- The API container has outbound network for this feature. `GRIDORA_PRICE_LINKS=false` turns the feature off; block the `egress` network too if nothing else should leave the server.
- Hosts whose DNS or VPN answers real sites with fake addresses (for example 198.18.0.0/15) are refused unless listed in `GRIDORA_PRICE_ALLOW_NETS` (comma-separated CIDRs; the Docker deployment lists 198.18.0.0/15 by default). A name that does not resolve at all is reported as `price.dns_failed`, not as an internal address.
- Errors never show the page's text; only a code and, for an unknown unit, the number found.
