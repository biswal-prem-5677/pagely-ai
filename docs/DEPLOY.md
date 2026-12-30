# Deploying Pagely AI

Two small processes share one SQLite file: the **app** (Streamlit, port 8501) for admins and the chat UI, and the **API** (port 8787) that serves the website widget and REST API. Put a TLS-terminating reverse proxy in front of both.

```
visitors ──HTTPS──▶ reverse proxy (Caddy/nginx) ──▶ 127.0.0.1:8501  app  ┐
                                                  └▶ 127.0.0.1:8787  api  ├─ /data (SQLite + uploaded originals)
                                                                          ┘
```

## 1. Start (Docker)

```bash
git clone https://github.com/biswal-prem-5677/pagely-ai.git && cd pagely-ai
cp .env.example .env
# edit .env: ADMIN_PASSWORD (required – compose refuses to start without it), GEMINI_API_KEY, ALLOWED_ORIGINS=https://yourshop.com,
#            DAILY_QUESTION_CAP (protects your AI bill), optionally EMPLOYEE_PASSCODE
docker compose up -d --build
curl -s http://127.0.0.1:8787/health?deep=1        # {"status": "ok", "checks": {"database": true, "signing_key": true}}
```
The compose file binds both services to `127.0.0.1`, runs them as an unprivileged user with `no-new-privileges` and all capabilities dropped, and defines health checks. *The Docker files could not be built in the environment where they were written (no Docker, no network) – run `docker compose up --build` once and report anything that fails.*

## 2. Reverse proxy with automatic TLS (Caddy)

```
app.example.com {
    reverse_proxy 127.0.0.1:8501
}
api.example.com {
    reverse_proxy 127.0.0.1:8787
    header Strict-Transport-Security "max-age=31536000"
}
```
Streamlit needs WebSocket support (Caddy handles it; with nginx add the `Upgrade`/`Connection` headers). The API container sets `TRUST_PROXY_HOPS=1` so rate limits apply to real client IPs – **only correct when exactly one proxy sits in front and the API port is not reachable directly**. Open only ports 80/443 on the firewall.

## 3. First-run checklist

1. Sign in with the shared `ADMIN_PASSWORD`, then open **Users** and create your own named admin (the shared password stops working once the first user exists – note the new password first). Turn on MFA under **My account**. Create further users with the narrowest role that does the job (`viewer`, `support`, `editor`).
   Then **Settings → Engine → Test LLM connection** and **Test embeddings**.
2. Load a pack or upload documents; run **Health**.
3. **Embed & API → Keys**: create a *customer* key for the website (never put an *employee* key in a web page).
4. Ask a handful of real questions; open one receipt and verify it.
5. Run `python scripts/run_eval.py --pack <your pack>` with your real model before you tell anyone about accuracy.
6. Run `python scripts/calibrate.py` and set `MIN_DENSE` if it recommends something different from the default.

## 4. Backups (do this before you need it)

```bash
# nightly, from cron on the host
0 2 * * *  cd /opt/pagely-ai && docker compose exec -T api python scripts/backup.py create --out /data/backups
```
Copy archives off the machine, **encrypted** – a backup contains the receipt signing key and API-key hashes. Test a restore monthly:
`python scripts/backup.py verify <file>` then, on a scratch machine, `python scripts/backup.py restore <file>`. Restore never overwrites existing data without `--force` and moves old data aside.

## 5. Upgrades
`git pull && docker compose up -d --build`. New database columns are added automatically on start (additive migrations only). Take a backup first.

## 6. Monitoring
* `GET /health` (liveness) and `GET /health?deep=1` (database + signing key; returns 503 when degraded, no data in the response).
* `LOG_REQUESTS=1` (set in compose for the API) prints one JSON line per request – time, client IP, method, path, status, milliseconds – and never headers, query strings, keys or bodies.
* **Verify → Whole audit log** (or `python -c "from pagely import receipts; print(receipts.verify_chain())"`) proves no receipt was altered or removed. Truncating the *newest* receipts is only detectable if you keep a later hash elsewhere – record the latest receipt `hash` in your monitoring now and then.
* Watch Insights for the share of unanswered questions and Health for new findings.
* **Metrics (Prometheus):** set `METRICS_TOKEN` and scrape `GET /metrics` with `Authorization: Bearer <token>`. It reports request counts and latency, questions by outcome, tickets by status, documents and receipts – no question text or names. Without the token the endpoint returns 404.
* **Escalation alerts:** set `ESCALATION_WEBHOOK_URL` (a Slack incoming-webhook URL works). Each new ticket is posted in the background with a 5-second timeout; a failure is logged and never affects the customer. Contact details are left out and PII patterns are masked. With `WEBHOOK_SECRET` set, verify `X-Pagely-Signature` = HMAC-SHA256 of `"<X-Pagely-Timestamp>." + body` and reject requests older than five minutes (`pagely.notify.verify_signature` does both).

## 7. Capacity (measured, with caveats)
On a **1-vCPU** machine with the offline engine (no model call), `scripts/loadtest_api.py` sustained about **80–94 requests/s** across 4–64 concurrent clients with **zero errors**, and all 1,200 resulting receipts verified in an intact chain. Retrieval alone (`scripts/bench_retrieval.py`) took ~4 ms per query at 2,000 passages and ~12 ms at 50,000, with a ~6 s index rebuild after any document change at 50,000.
In production the **model call dominates** (typically seconds), so concurrency is bounded by your model's rate limits: use `DAILY_QUESTION_CAP`, `RATE_LIMIT_PER_MIN` (per client IP) and `KEY_RATE_LIMIT_PER_MIN` (per key). Run the load test against your real configuration before promising capacity. SQLite on one node is the architectural ceiling; there is no high-availability setup.

## 8. Security checklist
- [ ] Strong `ADMIN_PASSWORD` for bootstrap; named users with MFA for everyday use; `EMPLOYEE_PASSCODE` if you use Employee mode. No SSO yet.
- [ ] `PAGELY_MASTER_KEY` set from a secrets manager / Docker secret, **not** stored in `data/`, `.env` in the repo, or backups. Losing it makes encrypted secrets unrecoverable (back it up separately).
- [ ] Know the recovery path: `python scripts/manage_users.py reset-password|mfa-disable <user>` on the server (audited).
- [ ] `ALLOWED_ORIGINS` set to your site(s), not `*`.
- [ ] TLS in front of both services; app and API ports not exposed publicly.
- [ ] `data/` (and backups) readable only by the service user – it contains the signing key.
- [ ] Customer-scope keys only in browsers; rotate (revoke + recreate) keys if a page source leaks one.
- [ ] `RETENTION_DAYS` and personal-data masking settings reviewed against your obligations ([PRIVACY.md](PRIVACY.md)).
- [ ] Dependabot enabled on the GitHub repository (config included); apply updates and re-run the tests.
- [ ] You have read the limits in [PRODUCTION_READINESS.md](PRODUCTION_READINESS.md).

## Streamlit Community Cloud (demo only)
Filesystem is ephemeral (uploads, logs, receipts vanish on restart) and the API/widget server cannot run there. Use `requirements-lite.txt` (copy over `requirements.txt` on a demo branch), `EMBEDDING_BACKEND=hashing`, and secrets `ADMIN_PASSWORD`, `GEMINI_API_KEY`, `AUTO_SEED_SAMPLES="1"`, `AUTO_SEED_PACK`.
