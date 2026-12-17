# Security

**Reporting a vulnerability:** use GitHub's private reporting (repository → *Security* → *Report a vulnerability*) rather than a public issue. Include steps to reproduce; never include real customer data or API keys.

## What is protected, and how (each item is covered by a test)
- **API keys** are stored only as SHA-256 hashes; the secret is shown once. Customer-scope keys cannot read internal documents, whatever the request says.
- **Abuse and cost:** per-client and per-key rate limits, optional daily question cap, request timeouts, request-size limits, trusted-proxy handling (`TRUST_PROXY_HOPS`; X-Forwarded-For is ignored by default), throttled admin and passcode sign-in.
- **Model output** is stripped of images, HTML and URLs that are not in the retrieved documents, so a poisoned document cannot exfiltrate data through a rendered image or link. The website widget renders server text as text only.
- **Browser hardening** on HTML responses: strict Content-Security-Policy, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `nosniff`.
- **Receipts** are signed (Ed25519, HMAC fallback) and hash-chained; signing-key creation is atomic (a race found by load testing was fixed).
- **Data:** personal-data masking in logs/receipts/model prompts, retention, export, wipe; the database and data directory are created owner-only; no telemetry.
- **Backups** are hash-verified and reject path-traversal or unexpected archive members.
- **Containers** run as an unprivileged user with `no-new-privileges` and dropped capabilities; services bind to localhost behind your reverse proxy; compose refuses to start without `ADMIN_PASSWORD`.

## Known limits – please read
- One shared admin password: throttled, but **no MFA, no SSO, no roles**.
- The receipt **signing key and API-key hashes live unencrypted in `data/pagely.db`** (owner-only permissions). Anyone who can read that file or a backup can forge receipts. Encrypt backups; restrict the host.
- Rate limits are in-memory per process.
- Terminate **TLS** at a reverse proxy; the bundled servers speak plain HTTP.
- Personal-data masking is pattern-based and imperfect. Documents are trusted input from administrators.
- **No independent penetration test has been done.** See [docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md).
