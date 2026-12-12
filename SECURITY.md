# Security

**Reporting a vulnerability:** please use GitHub's private reporting (repository → *Security* → *Report a vulnerability*) rather than a public issue. Include steps to reproduce; do not include real customer data or API keys.

**Things worth knowing**
- API keys are stored only as SHA-256 hashes; the secret is shown once. Customer-scope keys cannot read internal documents.
- Receipts are signed with a key generated on first use and stored in `data/pagely.db`. Anyone who can read that file can forge receipts: protect `data/` and back it up.
- Set `ADMIN_PASSWORD` and `ALLOWED_ORIGINS` on any public deployment. The passwords are compared in constant time but there is no lockout or MFA yet.
- Uploaded documents are treated as untrusted data (flagged for prompt-injection text; never executed). The widget renders server text as text.
- Query logs contain what users type after masking emails, phone numbers, cards and ID numbers; masking is pattern-based and not perfect. Use `RETENTION_DAYS`.
