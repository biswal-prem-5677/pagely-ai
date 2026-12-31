# Verification: what each claim rests on

This page separates **mechanisms** (what the code does), **evidence** (the test or script that checks it) and **limits** (what it does not prove).
Run everything yourself: `python -m unittest discover -s tests -t . -v` and `python scripts/run_eval.py --pack all`.

## 1. Answer integrity

| Claim | Mechanism | Evidence |
|---|---|---|
| The model never answers from nothing | Relevance gate before generation; if no passage passes, the model is not called | `test_llm_not_called_when_nothing_relevant` |
| Cited quotes really exist | Each quote is matched against the retrieved chunk (whitespace/quote-normalised); near-misses are replaced by the exact source sentence; the rest are dropped | `test_verified_answer`, `test_paraphrased_quote_is_repaired_or_dropped` |
| A fabricated citation cannot reach the user | An answer left with no verifiable citation becomes a refusal | `test_fabricated_citation_withholds_answer` |
| Every statement is checked | Each sentence vs its cited passage (≥60 % of its content terms, numbers present); uncited/weak statements lower the evidence level and are listed | `test_unsupported_extra_claim_downgrades_level` |
| Numbers come from the documents | Figures in the answer must appear in the sources or the question | `test_unsupported_number_warning_and_marker_cleanup` |
| A refusal cannot smuggle in facts | A model-written refusal containing unsupported figures is replaced by a fixed message | `test_refusal_with_invented_figures_is_replaced` |
| Strict mode withholds failing answers | Optional independent verifier + strict flag | `test_independent_verifier_can_fail_and_strict_mode_withholds` |

**Limits.** The claim check is lexical (term overlap + numbers); it catches unsupported additions and wrong figures, not subtle misreadings. That is why the optional second-pass verifier exists and why the evidence level is labelled *verified / partial / unverified*, never a probability.

**Optional trained check.** With `ENTAILMENT_MODEL` set (a natural-language-inference cross-encoder), every sentence of a model-written English answer must be supported by a cited passage with a score of at least `ENTAILMENT_THRESHOLD`; otherwise the check fails (and strict mode withholds the answer). It reports *not checked* for other languages or if the model cannot run. Its accuracy is whatever your model's is – measure it before trusting it.

## 2. Versions and time

| Claim | Mechanism | Evidence |
|---|---|---|
| Old/new versions are never mixed up | Documents get a family (Policy ID or filename), version and effective date; all versions of a family are retrieved together; the model must present both and name the newer | `test_siblings_surface_together`, `test_conflict_requires_two_documents` |
| Answers as of a date | Retrieval is restricted to the version in force on that date; later versions are mentioned, not used | `test_only_versions_in_force_are_used`, `test_no_version_in_force_before_first_effective_date` |
| Dates in questions are found | “bought it on 15 June 2025” → ISO date (cue word required) | `test_extract_as_of` (and every bank checks its as-of examples) |
| “What changed?” is answered from a verified comparison | Intent detection → comparison of the two newest versions; quotes verified; figures-changed first | `test_answered_from_comparison_with_evidence_from_both_versions` |

**Limits.** Ordering needs `Version:` / `Effective date:` lines (or filename hints). Without them a family is `undated` and the model is told it cannot order the versions.

## 3. Receipts

A receipt is JSON: `{payload, prev_hash, hash, signature, alg, public_key, key_id}`.

```
payload   = {id, issued_at, question, answer, status, as_of, trust_level, checks[], engine,
             evidence[{sid, filename, doc_sha256, version, effective_date, page, quote, quote_sha256}], …}
hash      = sha256_hex( prev_hash + canonical_json(payload) )        # canonical = sorted keys, no spaces
signature = Ed25519(hash)   (or HMAC-SHA256(secret, hash) when `cryptography` is unavailable / RECEIPT_SECRET is set)
```
| Claim | Evidence |
|---|---|
| Content changes are detected | `test_tampering_is_detected` |
| Removing or editing a receipt inside the log is detected | `test_chain_detects_modification_and_deletion` |
| Evidence is re-checked against the exact document version (by hash); replaced/deleted sources are reported, with the quote preserved | `test_evidence_state_after_document_changes` |
| Anyone can verify offline with only the public key | `test_offline_verification_and_tamper_detection` (scripts/verify_receipt.py) |
| Retention purges keep the chain valid | `test_retention_keeps_chain_verifiable_and_wipe_clears` |
| Personal data is not in receipts | `test_masked_in_prompt_logs_and_receipt_but_not_in_ui_copy` |

**What a receipt proves:** *this deployment produced this answer from these exact quotes of these exact document versions, and ran these checks.*
**What it does not prove:** that the documents are true; that the model reasoned correctly beyond the checks; or that the newest receipts were not deleted – truncating the *tail* of the log is only detectable if someone kept a later hash (publish or store the latest `hash` periodically). With HMAC signatures only the issuing deployment can verify; with Ed25519, pin the public key (`--public-key`) – a key inside a receipt is self-asserted. Whoever holds the private key could forge receipts: protect `data/` and the key.

## 4. Safety and privacy

| Claim | Evidence |
|---|---|
| Emails, phones, cards (Luhn), PAN/Aadhaar-style ids are masked in logs, receipts and (default) model input; amounts, dates and ranges are untouched | `test_masks_personal_data`, `test_leaves_business_numbers_alone` |
| Prompt-injection text and sensitive identifiers in documents are flagged | `test_injection_and_sensitive_ids_are_flagged` |
| Medical advice is refused deterministically in the clinic pack (and the model is also told) | `test_medical_guardrail`, `test_clinic_pack_blocks_medical_advice_end_to_end` |
| Customer-scope keys and Customer mode can never see internal documents | `test_scopes_protect_internal_documents`, `test_internal_docs_hidden_from_customers` |
| The widget renders server text as text (no HTML injection) | `tests/widget_smoke.js` via `test_widget_runs_and_renders_hostile_text_as_text`; no `innerHTML` assignment in the script |
| UI pages escape document-derived text before any raw HTML | `tests/ui_smoke.py` (hostile document seeded; asserts it never reaches `unsafe_allow_html` unescaped) |
| Exports contain no secrets | `test_export_has_no_secrets` |

## 5. Knowledge quality

| Claim | Evidence |
|---|---|
| Health finds expired, overdue, stale, contradictory, duplicate, unsafe documents, with evidence | `test_findings_and_status`, `test_contradiction_has_evidence_from_both_documents`, `test_near_duplicates_detected` |
| Unanswered questions can be fixed by an owner-written, citable answer and re-tested | `test_full_loop` |

**Limits.** Contradiction findings are *candidates* (similar sentences with different figures). Review them; they are not verdicts.

## 6. Measuring quality on your documents

* `scripts/run_eval.py --pack all` – recall/precision, correctness, abstention, conflict detection, citation correctness, receipt re-verification, faithfulness (LLM judge), latency.
* `scripts/calibrate.py` – measures the relevance threshold from *dense* similarity only (keyword overlap can't inflate it), so paraphrased and Hindi questions aren't blocked.
* Offline runs (hashing embeddings, extractive answers) are **smoke tests of the plumbing**, not quality numbers.

## 7. Claims we deliberately do not make

No accuracy percentage is hard-coded anywhere. We do not claim the product is unique, certified, or compliant with any regulation. “Verified” always means *supported by the cited text*.
