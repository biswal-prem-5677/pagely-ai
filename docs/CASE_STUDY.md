# Case study: Pagely AI – answers you can verify

**Problem.** Support, HR and student-services teams repeat documented answers all day. Generic chatbots erode trust: they answer confidently when documents are silent, mix old and new policy versions, and leave no proof of what an answer was based on.

**Solution.** A document-grounded assistant for customers or employees (English, Hindi, Hinglish) that:
- quotes the exact passage (checked word-for-word) and highlights it in the original PDF;
- checks every statement and figure against its source and shows the checks, not a hidden score;
- knows document versions – flags conflicts, answers *as of a date*, and explains “what changed”;
- refuses honestly, asks clarifying questions, and hands tricky cases to a human;
- issues a signed, hash-chained **receipt** for every answer, verifiable offline;
- gives owners a Knowledge Health audit and a gap-to-answer loop;
- embeds on any site with one script tag (REST API, scoped keys, rate limiting).

**Implementation.** Python · Streamlit · SQLite · hybrid retrieval (dense + BM25, reciprocal-rank fusion, in-force-on-date filtering, version-sibling expansion) · Gemini or any OpenAI-compatible model · deterministic quote/claim/number verification · Ed25519 receipts · dependency-free API and Shadow-DOM widget.

**Evidence.** Automated tests for every claim (see docs/VERIFICATION.md), six industry evaluation banks, and a calibration tool. Paste your measured results below – only numbers from `python scripts/run_eval.py --pack all`, with the model and embeddings it printed.

| Pack | Recall@K | Correctness | Abstention | Conflict detection | Citation correctness | Receipts re-verify |
|---|---|---|---|---|---|---|
| E-commerce | | | | | | |
| HR | | | | | | |
| University | | | | | | |
| Hotel | | | | | | |
| SaaS docs | | | | | | |
| Clinic | | | | | | |

**Boundaries.** Explains documents; cannot know live order data. No OCR. “Verified” means supported by the cited text. Evaluated on synthetic documents.
