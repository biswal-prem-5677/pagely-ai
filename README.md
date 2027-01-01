# Pagely AI – answers you can verify

**Give people answers from your own documents – with page-level proof, a signed receipt for every answer, and an honest “I don't know”.**

Pagely AI turns policies, FAQs, handbooks and manuals into an assistant for customers or employees. It is built around one idea: *an answer is only useful if you can check it.* Every answer quotes the exact passage, is machine-verified against the source, knows which **version** of a policy applies (even *on a given date*), and leaves a tamper-evident receipt.

> **Free right now.** Advanced features are labelled **PRO** and are *planned* as paid tiers later – but nothing is locked today. See [docs/FEATURES.md](docs/FEATURES.md) for exactly what is live (each with the test that proves it) and what is only planned.

## Which problem is yours?

Open the app and pick the pain point on **Home** – each pack loads realistic fictional documents, branding, safety rules and an evaluation set, so you can see (and measure) the result in a minute.

| Pack | The pain | What the demo shows |
|---|---|---|
| 🛒 **E-commerce support** | Customers keep asking about returns, refunds, shipping, warranty; policies are scattered and outdated | Old vs new return policy → conflict notice · “What changed?” · answer as of the purchase date · refuses “free delivery to Mars” |
| 🧑‍💼 **HR helpdesk** | Employees can't find leave / reimbursement / onboarding rules | Leave policy v1 vs v2 · answer as of the leave date · internal docs hidden from customers |
| 🎓 **University helpdesk** | Attendance, fees, exams, scholarships – notices get revised | Exam circular v1 vs revised v2 · re-evaluation rules · “hostel?” not in notices → gap logged |
| 🏨 **Hotel & guest services** | Cancellation by package and season, breakfast, transfers | Peak-season rule overrides standard rule · non-refundable package |
| 🧩 **Product documentation** | Install steps and error fixes; docs differ per version | Port 8080 (v4.2) vs 8443 (v4.3) · answer for the version you installed |
| 🩺 **Clinic administration** | Hours, documents, billing, test preparation | Medical advice refused by a deterministic safety rule · fasting instructions answered from the sheet |

Or use **your own documents**: upload PDF, DOCX, TXT, MD or CSV. Your situation isn't listed? [Request a pack](../../issues/new?template=pack_request.yml) or add one yourself ([docs/ADD_A_PACK.md](docs/ADD_A_PACK.md)).

## What's different

| Most document chatbots | Pagely AI | Where |
|---|---|---|
| “Trust me” | Verbatim quotes checked word-for-word; each statement checked against its cited passage; numbers must come from the sources; shown as explicit pass/warn/fail checks – never a hidden score | Ask → *How this was checked* |
| Chat logs | **Signed, hash-chained answer receipts**: quotes + document SHA-256 + checks + engine. Verify in the app, or offline with a script and the public key | Ask → 🧾 · Verify |
| Latest document only | **Time travel**: “I bought it on 15 June 2025” → uses the policy version in force that day | Ask → ⏱ |
| Mixes old and new | Conflicts shown with both sources, newer identified; “**What changed?**” answered from a verified side-by-side comparison | Ask |
| Guesses on vague questions | Asks one short clarifying question with tappable options | Ask |
| Hope the docs are fine | **Knowledge Health**: expired, stale, contradictory, duplicate, unsafe documents – with evidence | Health |
| Unanswered questions disappear | **Gap → answer loop**: write the answer, it becomes a citable source, re-tested instantly | Insights |
| Needs a developer to embed | One `<script>` tag: widget with sources, trust badge, receipt link, feedback, human handoff; REST API with scoped keys | Embed & API |
| Anything uploaded is live at once | **Optional approval step**: uploads and owner answers stay invisible until a second person approves; replacements keep the current version live | Knowledge → Approvals |
| One shared admin password | **Named users, four roles, authenticator-app MFA, lockout and a per-user audit log**; signing key and MFA secrets encrypted at rest with a master key | Users · My account |
| Sends everything to the model | Emails, phones, cards, ID numbers masked before logs, receipts and (by default) the model; export / retention / wipe | Settings |

> **Honest context.** None of these ideas is new on its own: signed answer receipts exist in open-source libraries, version-aware retrieval is an active research area, and verification workflows exist in knowledge tools. Large vendors are far ahead on channels, integrations, scale and compliance. Pagely AI's bet is the *combination* – evidence-first, self-hosted, free, and ready to run per industry. See **[docs/COMPETITIVE_ANALYSIS.md](docs/COMPETITIVE_ANALYSIS.md)** for a sourced comparison and **[docs/PRODUCTION_READINESS.md](docs/PRODUCTION_READINESS.md)** for what is and isn't production-ready.

## Quick start

```bash
# Python 3.10+
python -m venv .venv && source .venv/bin/activate      # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env            # optional: add GEMINI_API_KEY for synthesised answers
streamlit run app.py            # then pick your problem on Home
```
* **No API key?** Everything still runs in a limited *extractive* mode (quotes from your documents, same citations, refusal, receipts and checks – no synthesis).
* **No model download / no PyTorch?** Set `EMBEDDING_BACKEND=hashing` (keyword-style search; for development and CI, not production quality; no Hindi).
* **Model names change.** `GEMINI_MODEL` defaults to `gemini-3.8-flash` (`gemini-3.5-flash-lite` is the cheaper option; Google no longer opens the 2.5 models to new projects); if answers fall back to extracted passages with “model … not found”, set it to a model your key can use. **Settings → Engine → Test LLM connection** diagnoses key, model and network in one click.
* **Other LLMs:** set `OPENAI_BASE_URL`, `OPENAI_MODEL` (+ key) for any OpenAI-compatible server (Groq, OpenRouter, local Ollama).
* CLI alternatives: `python scripts/seed_demo.py --pack hr --wipe` · `python scripts/seed_demo.py --list`.

### Put it on your website
```bash
python -m pagely.server --port 8787      # or: docker compose up
```
Create a key on the app's **Embed & API** page, then paste before `</body>`:
```html
<script src="https://YOUR-HOST/widget.js" data-key="pgl_…" async></script>
```
```bash
curl -X POST http://localhost:8787/v1/ask -H "Authorization: Bearer pgl_…" -H "Content-Type: application/json" \
     -d '{"question": "What is the return window?", "as_of": "2025-06-15"}'
```
Customer-scope keys can never read internal documents. Set `ALLOWED_ORIGINS` in production.

## How answers are verified (short version)

1. **Retrieve first.** The model only sees passages retrieved from your documents. Nothing relevant → the model is never called.
2. **Quotes must be verbatim.** Checked against the source; paraphrases are corrected or dropped; no verifiable quote → answer withheld.
3. **Claims are checked.** Each statement vs its cited passage; numbers and dates must appear in the sources.
4. **Versions are respected.** Superseded / expired / in-force-on-date handling; conflicts surfaced.
5. **Optional second opinion** (independent verifier) and **strict mode** (withhold anything that fails).
6. **Receipt.** Signed (Ed25519, or HMAC fallback), hash-chained, verifiable offline.

Details, the receipt format and its limits: **[docs/VERIFICATION.md](docs/VERIFICATION.md)**.

## Architecture

```mermaid
flowchart LR
  D[Documents<br/>PDF·DOCX·TXT·CSV<br/>+ owner answers] --> I[Ingest<br/>extract · metadata (version, dates)<br/>safety scan · chunk · embed]
  I --> DB[(SQLite<br/>docs · chunks+vectors · logs · tickets · receipts)]
  Q[Question] --> U[Understand<br/>language · follow-up · date · intent]
  U --> G{Guardrail /<br/>vague?}
  G -- vague --> C[Clarifying question]
  G -- ok --> R[Hybrid retrieval<br/>dense + BM25 → RRF<br/>in-force-on-date · version siblings]
  DB --> R
  R --> F{Relevance gate}
  F -- nothing --> X[Honest refusal]
  F -- ok --> L[LLM: grounded JSON<br/>verbatim quotes only]
  L --> V[Verify quotes · claims · numbers · freshness]
  V --> T[Trust level + signed receipt]
  T --> A[Answer]
  A --> LOG[(Analytics · Health · Gap loop)]
```
SQLite + NumPy instead of a vector DB: no extra service to run, and deleting a document provably deletes its vectors. Measured with `scripts/bench_retrieval.py` on the 1-vCPU build machine (synthetic text, 384-dim vectors): the retrieval core takes ~4 ms per query at 2,000 passages and ~12 ms at 50,000, with the index (77 MB of vectors) rebuilt in ~6 s after any document change – the model call dominates answer time. Beyond roughly 100k passages, swap `pagely/retrieval.py::Index` for Chroma/FAISS/pgvector; run the benchmark on your own hardware first.

## Configuration

Environment variables / `.env` (see `.env.example`); branding, safety, privacy and verification options can also be changed on the **Settings** page.

| Area | Variables |
|---|---|
| LLM | `LLM_PROVIDER`, `GEMINI_API_KEY`, `GEMINI_MODEL`, `OPENAI_BASE_URL`, `OPENAI_MODEL`, `OPENAI_API_KEY` |
| Embeddings / retrieval | `EMBEDDING_BACKEND`, `EMBEDDING_MODEL`, `MIN_DENSE`, `RERANKER` (optional cross-encoder), `TOP_K`, `CHUNK_CHARS` |
| Trust | `VERIFY_WITH_LLM`, `STRICT_VERIFICATION`, `ENTAILMENT_MODEL` + `ENTAILMENT_THRESHOLD` (optional trained check, unmeasured), `RECEIPT_SECRET`, `REVIEW_DAYS` |
| Privacy | `REDACT_LOGS`, `REDACT_LLM`, `RETENTION_DAYS`, `GUARDRAIL` |
| Access | `ADMIN_PASSWORD` (compose requires it; break-glass until the first named user exists), `EMPLOYEE_PASSCODE`, `ALLOWED_ORIGINS`, `PAGELY_MASTER_KEY` (encrypts the signing key and MFA secrets at rest) |
| Abuse / cost | `RATE_LIMIT_PER_MIN` (per client IP), `KEY_RATE_LIMIT_PER_MIN` (per API key), `DAILY_QUESTION_CAP`, `TRUST_PROXY_HOPS`, `LOG_REQUESTS` |
| Approval | `REQUIRE_APPROVAL` (or the Settings toggle), `ALLOW_SELF_APPROVAL` (one-person teams only) |
| Operations | `ESCALATION_WEBHOOK_URL` + `WEBHOOK_SECRET` (signed alert per new escalation, Slack-compatible), `METRICS_TOKEN` (enables Prometheus `GET /metrics`) |
| Storage | `PAGELY_DATA_DIR`, `MAX_UPLOAD_MB` |
| Demo | `AUTO_SEED_SAMPLES=1`, `AUTO_SEED_PACK=ecommerce` |

Write document headers like this and answers can say which version applies, and when it expires:
```
Policy ID: NC-RET
Version: 2.0
Effective date: 1 January 2026
Valid until: 31 December 2026     # hard end – flagged critical in Health once passed
Review by: 30 June 2026           # soft reminder
Audience: customer                # or: internal
```

## Measure it – don't take our word for it

```bash
python scripts/run_eval.py --pack all            # your configured LLM + embeddings → eval/results/report.md
python scripts/run_eval.py --pack hr --no-judge  # skip the LLM faithfulness judge (saves API calls)
python scripts/run_eval.py --pack all --check-bank   # verify the question banks themselves
python scripts/calibrate.py --pack all           # measure the relevance threshold for YOUR embedding model → MIN_DENSE
python scripts/bench_retrieval.py                # index build time and query latency on YOUR hardware
python scripts/verify_receipt.py receipt.json --public-key <key>   # verify a receipt without trusting the app
python scripts/compare_systems.py compare --pack ecommerce pagely.csv other.csv   # head-to-head vs any system, with significance tests (docs/BENCHMARK.md)
```
Six banks (e-commerce 46 questions, HR 10, university 10, hotel 10, SaaS 9, clinic 9): recall/precision, answer correctness, false-refusal and abstention rates, conflict detection (and spurious conflicts), as-of-date detection, citation correctness, evidence-level share, receipt re-verification, LLM-judged faithfulness, latency. Report only what a run printed. To measure with a real model without putting a key anywhere public: add a repository secret `GEMINI_API_KEY`, then **Actions → evaluate with a real model → Run workflow** (free-tier rate limits may cause fallbacks; the report counts them). Everything the UI showcases (starter questions, “try it” examples) is also in a bank – a test enforces it.

## Tests and verification status

```bash
python -m unittest discover -s tests -t . -v     # 130+ tests, offline (no keys, no network)
python scripts/check_names.py                    # static check: names used but never defined
python tests/app_smoke.py                         # every page for every role in the real Streamlit engine
python scripts/loadtest_api.py --key pgl_…       # load-test a running API server
```
**Verified by the offline test suite and local runs:** the unit/integration tests (ingestion, versioning, retrieval and access control, citation/claim/number checks, receipts incl. tamper, chain and concurrency tests, as-of, clarification, guardrail, privacy, output sanitising, health audit, gap loop, export/retention, backup/restore with hostile archives, API auth/scopes/rate limits/headers/proxy handling over real sockets, calibration logic, config files, feature-registry honesty, documentation consistency); the website widget executed under Node with a fake DOM (hostile server text rendered as inert text); every Streamlit page and flow executed against a *stub* of the Streamlit API that enforces Streamlit's structural rules; the evaluation harness across all six packs in offline mode; a **load test of a real server process: 1,200 requests at 4–64 concurrent clients, zero errors, and all 1,200 receipts verified in an intact chain** (load testing found and we fixed a signing-key race and a connection-queue limit).
**Also verified by GitHub CI on every push:** every page for every role, approvals and sign-in with MFA in the real Streamlit engine (with real PyMuPDF); the Docker image builds from the full requirements, both services start healthy as non-root with the real multilingual embedding model inside, and the API answers from the documents.
**Found by that run:** without an AI model, Hindi and Hinglish questions are refused (only words can be matched); connect a model for multilingual use.
**Still not verified:** real answer quality with a live model (run the **evaluate with a real model** workflow), Hindi quality with a model, the visual design and the widget in a real browser, and any independent security review.

## Deployment and operations

* **Docker (recommended):** `docker compose up -d --build` → app on `127.0.0.1:8501`, API + widget on `127.0.0.1:8787`, shared data volume, non-root, health-checked, **refuses to start without `ADMIN_PASSWORD`**. Put a TLS reverse proxy in front.
* Full guide with proxy config, backups (`scripts/backup.py`), upgrades, monitoring, measured capacity and a security checklist: **[docs/DEPLOY.md](docs/DEPLOY.md)**.
* Where data goes and what is stored: **[docs/PRIVACY.md](docs/PRIVACY.md)**.
* **Streamlit Community Cloud (demo only):** see DEPLOY.md – ephemeral storage, no API/widget server, use `requirements-lite.txt`.

## Limitations

* Explains documents only; it cannot know live order or account status (it says so and offers a human).
* No OCR: scanned PDFs without a text layer are rejected with a clear message. PDF tables are flattened to text.
* “Verified” means *supported by the cited text*, not that the document is correct – that is what Health helps with.
* Receipts detect modification and removal inside the log; deleting only the newest receipts is detectable only if someone retained the latest hash (see docs/VERIFICATION.md).
* The in-memory index is rebuilt after any document change (≈6 s at 50,000 passages); incremental updates are not built.
* Named accounts with roles and TOTP MFA – but no SSO/SAML or passkeys; single workspace; SQLite on one node (no high availability) – multi-tenant, roles and SSO are on the roadmap (docs/FEATURES.md), not built.
* Hinglish/Hindi quality depends on the LLM and embedding model; the offline mode is lexical.
* No license file is included yet – choose one before publishing. No compliance certifications; no independent security review.

## Layout

```
app.py                       Streamlit router (Use · Manage · Grow, admin gate)
pagely/                    config · db · ingest · embeddings · retrieval · llm · rag · trust · receipts · privacy · sanitize · health · authoring · auth · vault · benchmark
                             compare · analytics · templates · features · dataio · calibrate · server · apikeys · ratelimit · ui/
pagely/static/             widget.js · widget-demo.html
sample_docs/  templates/     e-commerce documents · five more industry packs (all fictional)
eval/                        test_bank.json (e-commerce) · packs/*.json
scripts/                     run_eval · compare_systems · calibrate · bench_retrieval · loadtest_api · backup · manage_users · verify_receipt · check_names · seed_demo · make_sample_docs · gen_features_doc
tests/                       unit/integration tests · ui_smoke.py (stub Streamlit) · widget_smoke.js (fake DOM)
docs/                        VERIFICATION · DEPLOY · PRIVACY · PRODUCTION_READINESS · COMPETITIVE_ANALYSIS · FEATURES (generated) · ADD_A_PACK · DEMO_SCRIPT · CASE_STUDY
```
