# Privacy and data flow

Pagely AI is self-hosted software: **you** are the controller of whatever you put in it. This page says exactly where data goes so you can write an accurate notice for your users. It is not legal advice.

## What is stored (in `data/`)
| Data | Where | Notes |
|---|---|---|
| Uploaded documents (originals) and their text passages + vectors | `data/uploads/`, SQLite | Deleted for good when you delete the document (file, passages, vectors, suggestions). |
| Questions, answers, outcome, rating | `queries` table | Personal data masked first by default (`REDACT_LOGS`). Deleted by `RETENTION_DAYS`, the Settings page, or wipe. |
| Answer receipts | `receipts` table / downloads | Contain the (masked) question, answer, quotes and document hashes. Kept in a signed chain; retention purges keep it verifiable. |
| Escalation tickets | `tickets` table | Contain what the visitor typed into the "talk to a human" form (name, contact, note) – **not** masked, because staff need it. |
| Staff accounts | `users` table | Username, role, a salted PBKDF2 password hash and (if MFA is on) the authenticator secret – encrypted at rest when `PAGELY_MASTER_KEY` is set. |
| Audit log | `audit_log` table | Who did what and when (sign-ins, user/role changes, document, setting, key and data actions) with the client address for sign-ins. Never passwords or secrets. Included in the export; not covered by `RETENTION_DAYS`. |
| API keys | `api_keys` table | Only a SHA-256 hash; the secret is shown once. |
| Signing key for receipts | `meta` table | Private key at rest in the database file (owner-only permissions). Protect the file and every backup. |

## What leaves your server
| To whom | What | When | Control |
|---|---|---|---|
| **Your LLM provider** (Gemini or any OpenAI-compatible server) | The visitor's question (masked by default), the last few messages (masked), and the retrieved document passages | Every answer, and the second-pass verifier if enabled | `LLM_PROVIDER`; `REDACT_LLM`; use a local model (e.g. Ollama) to keep everything on your machine. The provider's retention/training terms apply – check them. |
| **Your webhook URL** (only if `ESCALATION_WEBHOOK_URL` is set) | Ticket id, priority, the question and a short summary, with e-mail addresses, phone and card numbers masked and the requester's name and contact left out (names typed inside free text can remain) | Each new escalation | `ESCALATION_WEBHOOK_URL`; point it only at a service you trust |
| Hugging Face | Nothing about your users; the embedding model is *downloaded* on first run | First start | Bake the model into the image (Dockerfile does) or use `EMBEDDING_BACKEND=hashing`. |
| Streamlit (the UI framework) | Usage statistics are **disabled** in `.streamlit/config.toml` (`gatherUsageStats = false`) | – | – |
| Pagely | **Nothing.** There is no telemetry, analytics or phone-home in this code. | – | – |

Embeddings are computed locally; documents are never sent anywhere except as the retrieved passages in the model prompt.

## Personal-data masking
Emails, phone numbers, card numbers (Luhn-valid), PAN-style and Aadhaar-style identifiers are replaced by `[email]`, `[phone]`, `[card]`, `[id]` before logging, receipts and (by default) the model prompt. It is pattern-based: it will miss names, addresses and free-text identifiers, and it can over-mask a long number. Tell users not to type personal details (the chat shows this notice).

## Rights and housekeeping
* **Export** everything in open formats (Settings → Data). **Delete** old logs (retention), delete one document, or **wipe** the workspace.
* **Documents you upload may contain personal data** (the Health page flags identifier-like values). Remove it at the source.
* **Children, health, financial or other sensitive data:** the clinic pack refuses medical advice but does not make the system a medical device or a compliant health-data processor. Get advice before using it with regulated data.
* **Your notice should say:** questions are processed by an automated assistant that answers from the organisation's documents; which provider processes them; how long logs are kept; how to reach a human; how to request deletion.
