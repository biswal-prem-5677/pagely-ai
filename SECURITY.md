# Security

**Reporting a vulnerability:** use GitHub's private reporting (repository → *Security* → *Report a vulnerability*) rather than a public issue. Include steps to reproduce; never include real customer data or API keys.

## What is protected, and how (each item is covered by a test)
- **API keys** are stored only as SHA-256 hashes; the secret is shown once. Customer-scope keys cannot read internal documents, whatever the request says.
- **Accounts:** named users with four roles and per-page permissions; PBKDF2-SHA256 passwords (600,000 iterations) with a strength policy; authenticator-app MFA (TOTP, RFC 6238 – tested against the standard's published vectors) with replay protection; persistent lockout after repeated failures; generic sign-in errors (no user enumeration); an audit log of who did what (never secrets); the last active admin cannot be removed.
- **Change control (optional):** with `REQUIRE_APPROVAL`, new documents and owner answers are invisible to every reader until approved; the submitter cannot approve their own (named accounts); deleting or re-targeting live documents then needs an approver.
- **Secrets at rest:** set `PAGELY_MASTER_KEY` and the receipt signing key and MFA secrets are encrypted in the database (Fernet, HKDF-derived key); a wrong or missing key fails loudly and never regenerates the signing key.
- **Abuse and cost:** per-client and per-key rate limits, optional daily question cap, request timeouts, request-size limits, trusted-proxy handling (`TRUST_PROXY_HOPS`; X-Forwarded-For is ignored by default), throttled admin and passcode sign-in.
- **Outbound alerts:** the optional escalation webhook omits the requester's name and contact, masks PII patterns, is HMAC-signed with a timestamp (when `WEBHOOK_SECRET` is set), never follows redirects, refuses non-http(s) URLs and never logs the URL. `GET /metrics` is off unless `METRICS_TOKEN` is set and contains no content.
- **Model output** is stripped of images, HTML and URLs that are not in the retrieved documents, so a poisoned document cannot exfiltrate data through a rendered image or link. The website widget renders server text as text only.
- **Browser hardening** on HTML responses: strict Content-Security-Policy, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `nosniff`.
- **Receipts** are signed (Ed25519, HMAC fallback) and hash-chained; signing-key creation is atomic (a race found by load testing was fixed).
- **Data:** personal-data masking in logs/receipts/model prompts, retention, export, wipe; the database and data directory are created owner-only; no telemetry.
- **Backups** are hash-verified and reject path-traversal or unexpected archive members.
- **Containers** run as an unprivileged user with `no-new-privileges` and dropped capabilities; services bind to localhost behind your reverse proxy; compose refuses to start without `ADMIN_PASSWORD`.

## Known limits – please read
- **No SSO/SAML and no WebAuthn/passkeys**: MFA is TOTP only. The shared `ADMIN_PASSWORD` is a break-glass login that works only until the first named user exists. Lost phone or password: use `scripts/manage_users.py` on the server (it is audited).
- Without `PAGELY_MASTER_KEY`, the receipt **signing key and MFA secrets live unencrypted in `data/pagely.db`** (owner-only permissions). Anyone who can read that file or a backup can forge receipts. With the master key set they are encrypted – but keep the key **out of `data/` and out of backups** (a secrets manager or Docker secret), and still encrypt backups.
- Rate limits are in-memory per process.
- Terminate **TLS** at a reverse proxy; the bundled servers speak plain HTTP.
- Personal-data masking is pattern-based and imperfect. Documents are trusted input from administrators.
- **No independent penetration test has been done.** See [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md).
