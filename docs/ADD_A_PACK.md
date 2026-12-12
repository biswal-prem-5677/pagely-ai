# Add an industry pack

A pack = realistic documents + branding + (optional) safety rule + an evaluation bank. Everything the UI showcases must be covered by the bank – `tests/test_templates.py` enforces it.

1. **Write the documents** (3–4 short PDFs is plenty). Give each a header: `Policy ID`, `Version`, `Effective date`, optional `Valid until` / `Review by` / `Audience: internal`. Include at least one case worth showing: two versions of one policy, a fact the documents do *not* contain, a multi-document question.
   - Add the content to `scripts/template_packs.py` (see the existing packs) and run `python scripts/make_sample_docs.py` → `templates/<id>/*.pdf`.
2. **Register it** in `pagely/templates.py` (`TEMPLATES`): title, the pain in the visitor's words, outcomes, branding, `suggested` starter questions, `tryit` examples, `audience`, optional `guardrail="medical"`.
3. **Write the bank** `eval/packs/<id>.json`: for each question give `answerable`, `expected_docs`, `evidence_any` (phrases that appear in the gold passage), `answer_contains`, `expect_conflict`, and `expect_as_of` where relevant. Include unanswerable questions (abstention) and, if the pack is internal, one customer-mode access-control question.
4. **Check it**: `python scripts/run_eval.py --pack <id> --check-bank --offline` (validates gold evidence and dates), then `python -m unittest discover -s tests -t .` (loads every pack, checks starter questions are in the bank).
5. **Measure it** with a real model: `python scripts/run_eval.py --pack <id>`; fix documents or prompts until the failures you see make sense.
