# Production readiness – an honest assessment

**Verdict.** Ready for a **pilot, an internal deployment, or a low-to-medium-risk public deployment** *if* you complete the checklist in [DEPLOY.md](DEPLOY.md). **Not yet ready** for high-stakes domains (medical, legal, financial decisions), very large public traffic, multi-tenant hosting, or organisations that require SSO, certifications or an SLA.

| Area | Status | Evidence | Gaps / what you must do |
|---|---|---|---|
| **Answer correctness** | ⚠️ Partial | 170+ automated tests; six evaluation banks (94 questions) with gold evidence; every LLM path tested with scripted models | **No measurement with a real model yet** – run `scripts/run_eval.py` on your documents and publish only that. Default checks are lexical; the optional trained check (`ENTAILMENT_MODEL`) is unmeasured. |
| **Hallucination controls** | ✅ Good for the design | Model never called without relevant passages; quotes verified verbatim; unverifiable answers withheld; strict mode; optional second-pass verifier | Subtle misreadings can pass the lexical checks; use strict mode plus the verifier and/or a measured NLI model for sensitive content. |
| **Prompt-injection / output safety** | ✅ Good | Documents flagged; model told sources are data; model output stripped of images, HTML and ungrounded URLs (tests with hostile output); widget renders text only | No guarantee against every injection; documents are trusted content (admin-provided). |
| **Authentication / access** | ✅ Good for small teams | Named users, four roles with per-page permissions, TOTP MFA (checked against RFC 6238 vectors), persistent lockout, audit log, last-admin protection, hashed API keys with scopes; customer keys cannot read internal docs (all tested) | No SSO/SAML or passkeys; MFA is optional per user; the four-eyes approval rule needs named accounts; no independent review. |
| **Abuse / cost protection** | ✅ Good | Per-IP and per-key rate limits; daily question cap; request timeouts; body limits (all tested; load-tested) | Limits are in memory per process (reset on restart; not shared between processes). |
| **Data protection** | ⚠️ Partial | Personal-data masking; retention; export/wipe; owner-only file permissions; no telemetry ([PRIVACY.md](PRIVACY.md)) | Masking is pattern-based. Signing key and MFA secrets are encrypted at rest **only if you set `PAGELY_MASTER_KEY`** (and keep it out of `data/` and backups). |
| **Integrity / audit** | ✅ Good | Signed, hash-chained receipts; tamper, deletion, concurrency and restore tests; offline verifier | Tail truncation of the log is only detectable if you keep a later hash. |
| **Reliability** | ⚠️ Partial | WAL SQLite; additive migrations; verified backups/restore (hostile archives rejected); LLM outage falls back to extracted passages | Single node, no HA/failover; index rebuilds after any document change (≈6 s at 50k passages). |
| **Performance** | ✅ Adequate for small/medium use | 1,200 requests at 4–64 concurrency, 0 errors, 80–94 req/s on 1 vCPU (offline engine); retrieval 4–12 ms | Real-model latency dominates; **load-test your real setup**. |
| **Concurrency bugs** | ✅ Found and fixed | Load testing exposed a signing-key race and a connection-queue limit; both fixed with regression tests | Only the paths exercised were tested. |
| **Observability** | ⚠️ Basic | `/health`, `/health?deep=1`, opt-in JSON request logs, in-app analytics, Health audit, Prometheus `/metrics`, signed escalation alerts | No tracing; no dashboards or alert rules shipped. |
| **Operations / CI** | ✅ Good | GitHub CI runs the tests, every page in the real Streamlit engine, and builds the Docker image and queries it with the real embedding model; Dependabot; non-root container, compose health checks | No release/versioning process; no long-running hosted deployment yet. |
| **Documentation** | ✅ Good | README, VERIFICATION, DEPLOY, PRIVACY, ADD_A_PACK, FEATURES (generated); automated checks for broken links, undocumented settings and missing files | No end-user training material; no API reference beyond README/Embed page. |
| **Compliance / legal** | ❌ Not covered | – | No certifications (SOC 2, ISO 27001/42001), DPA, or license chosen. Self-hosting means these are your responsibility. |
| **Independent security review** | ❌ None | Own audit only (below) | Commission a penetration test before exposing it to the public internet at scale. |

## What the self-audit looked at (and changed)
Output rendering (markdown/HTML exfiltration → **fixed**), authentication (throttling **added**), API abuse (per-client/per-key limits, daily cap, body/timeouts **added**), headers (CSP on HTML pages **added**), proxy trust (explicit hop count **added**), file permissions (**owner-only**), SQL (parameterised everywhere), uploads (size limit, sanitised names), secrets in the repo and history (**none found**), telemetry (**off**), containers (**non-root**, no extra privileges), backups (**verified, hostile-archive-safe**), concurrency (**two real bugs found by load testing, fixed**), CI config (**a syntax error found and fixed**).

## Before you call it "production" for your organisation
1. Measure with your model and documents (`run_eval`), and keep the report.
2. Load-test your real configuration.
3. Pen-test or at least review the deployment (proxy, firewall, secrets).
4. Decide the license, privacy notice, data-processing terms and who is on call.
5. Rehearse restore.
