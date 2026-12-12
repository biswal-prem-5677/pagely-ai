# Changelog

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
