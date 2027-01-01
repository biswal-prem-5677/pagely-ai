# Changelog

## 0.5.0

### Fixed
- **The default Gemini model was unusable for new users.** Google no longer opens the 2.5 models to new projects; the default is now `gemini-3.8-flash`.
- Without an AI model, a Hindi or Hinglish question was refused as if the documents lacked the answer. The refusal now says only English words can be matched (found by running the real embedding model in CI).

### Added
- CI runs the real app in the Streamlit engine and builds and exercises the Docker image with the real embedding model.
- A manual **evaluate with a real model** GitHub workflow (uses a repository secret), and an evaluation metric counting silent fallbacks.

## 0.4.0

### Added
- **Escalation alerts:** a signed, Slack-compatible webhook for every new ticket, sent in the background (`ESCALATION_WEBHOOK_URL`, `WEBHOOK_SECRET`); contact details omitted and PII masked.
- **Prometheus metrics** at `GET /metrics`, off unless `METRICS_TOKEN` is set.
- **Optional trained factual-consistency check** (`ENTAILMENT_MODEL`): a local NLI cross-encoder must support every sentence of a model-written English answer, or the answer is flagged (withheld in strict mode). Reports "not checked" rather than passing when it cannot run; no remote model code. Quality depends on the model and is unmeasured.
- **Approval workflow** (optional): pending uploads and owner answers are invisible to readers until a second person approves; replacements keep the current version live; reviewers see the verified changes; live deletion and audience changes need an approver.

### Fixed (security)
- **A running server could answer from deleted documents.** The search index was cached against a counter that "Wipe workspace" reset (a backup restore could repeat numbers too), so after wiping and adding one file, the old content could be quoted again. Every change now gets a unique token and the cache is tied to the database file. Regression tests reproduce the leak on the previous code.

### Changed
- Complaint detection (ticket priority and "needs a human") now recognises first-person problem reports such as "my parcel never arrived", "I was charged twice" or "mera order nahi aaya", while policy questions like "can I return an item that arrived damaged?" stay normal.

## 0.3.0

### Added
- **Named users, four roles and authenticator-app MFA.** Admin / editor / support / viewer with per-page permissions; TOTP checked against the RFC 6238 published test vectors, with replay protection; persistent lockout; self-service password and MFA (My account); Users page; `scripts/manage_users.py` for recovery. The shared `ADMIN_PASSWORD` is now a break-glass login that stops working once the first user exists, so MFA cannot be bypassed.
- **Per-user audit log** of sign-ins, failed sign-ins, user/role changes and document, answer, setting, key and data actions (never secrets); downloadable; included in the data export (without hashes or keys).
- **Encrypted secrets at rest**: optional `PAGELY_MASTER_KEY` encrypts the receipt signing key and MFA secrets; existing keys are migrated in place; a wrong or missing key fails loudly and never regenerates the signing key.
- **Head-to-head benchmark** (`scripts/compare_systems.py`, docs/BENCHMARK.md): score any system's answers to the same question bank with the same deterministic rules, Wilson intervals and an exact paired McNemar test.
- Static check now flags local variables that shadow imports.

### Fixed
- A start-up crash in the new role-aware navigation (a local variable hid the imported `manage` module) – caught by the UI smoke test before release.
- In shared-password mode, access now depends only on the sign-in flag, so stale session data can never keep a locked-out visitor signed in.

## 0.2.0 – security, operations and honesty pass
- **Fixed (found by load testing):** a race that created several receipt-signing keys when requests arrived together, leaving early receipts unverifiable; a listen queue of 5 that reset connections under bursts.
- **Security:** model output sanitised (no images/HTML/ungrounded URLs); per-client and per-key rate limits, daily question cap, request timeouts and size limits, trusted-proxy handling, CSP and other headers, sign-in throttling, owner-only data files, Streamlit telemetry off, non-root containers, compose requires `ADMIN_PASSWORD`, Dependabot.
- **Operations:** verified backup/restore (`scripts/backup.py`), `/health?deep=1`, opt-in JSON request logs, `scripts/loadtest_api.py`, `docs/DEPLOY.md`, `docs/PRIVACY.md`, `docs/PRODUCTION_READINESS.md`, `docs/COMPETITIVE_ANALYSIS.md`.
- **Quality gates:** config-file tests (found a YAML syntax error in the CI workflow), documentation-consistency tests, static undefined-name check.
- Renamed from the working title to **Pagely AI**.

## 0.1.0 – first version

**Answers you can verify**
- Grounded answering with page-level citations; quotes verified word-for-word; each statement and figure checked against its source; explicit evidence checks (never a hidden score); honest refusal; optional second-pass verifier and strict mode.
- Signed, hash-chained answer receipts (Ed25519, HMAC fallback), in-app verification, offline verifier script.
- Version awareness: conflicts surfaced, answers *as of a date*, "what changed?" from a verified comparison, expiry and review dates.
- Clarifying questions for vague questions; domain guardrail for clinics; personal-data masking; document safety scan.

**For owners**
- Knowledge Health audit, gap-to-answer loop, document comparison, analytics, escalation tickets, data export / retention / wipe.
- Six industry packs (e-commerce, HR, university, hotel, SaaS docs, clinic) with 94 evaluation questions; `run_eval`, `calibrate`, `bench_retrieval`.

**Distribution**
- Streamlit app (Home pain-point finder, Ask, Verify, Knowledge, Health, Insights, Escalations, Embed & API, Settings, Plans).
- Dependency-free REST API with scoped keys, rate limiting, CORS allow-list; Shadow-DOM website widget.
- Feature registry: every live feature names the test that proves it; planned features claim nothing. Everything is free for now.

**Known gaps**: no OCR, single workspace, no SSO/roles, LLM and sentence-transformers paths not exercised in the build environment (see README → Tests and verification status).
