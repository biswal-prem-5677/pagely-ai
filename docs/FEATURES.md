# Features and plans

_Generated from `pagely/features.py` by `scripts/gen_features_doc.py` – do not edit by hand._

**Everything marked Live is free today.** Tiers describe how features are *planned* to be packaged later; prices are not decided and nothing is locked (`ENFORCE_TIERS = False`). Every live feature lists the automated tests that prove it (`tests/test_features.py` fails if a listed test does not exist). Planned features make no claims and are not available.

**36 live · 11 planned**

## Core

_Open-source essentials: grounded answers, citations, honest refusal._

| Feature | What it does | Status | Where | Verified by |
|---|---|---|---|---|
| **Answers with page-level citations** | Every answer quotes the exact passage, document, page and version; the viewer highlights it in the original PDF. | Live · free now | Ask | `test_core.TestAssistantWithFakeLLM.test_verified_answer` |
| **Honest refusal** | If the documents are silent the assistant says so instead of guessing; unverifiable answers are withheld. | Live · free now | Ask | `test_core.TestAssistantWithFakeLLM.test_fabricated_citation_withholds_answer`<br>`test_core.TestAssistantWithFakeLLM.test_llm_not_called_when_nothing_relevant` |
| **Document management** | Upload PDF, DOCX, TXT, MD, CSV; replace, delete (vectors really disappear), audience control. | Live · free now | Knowledge | `test_core.TestIngestLifecycle.test_delete_removes_everything`<br>`test_core.TestIngestLifecycle.test_replace_document` |
| **English, Hindi and Hinglish** | Ask in any of the three when an AI model is connected (without one, only English words can be matched); answers stay grounded in the original documents. | Live · free now | Ask | `test_core.TestAssistantWithFakeLLM.test_language_and_intents`<br>`test_core.TestNonEnglishWithoutAModel.test_refusal_tells_non_english_users_to_try_english` |
| **Human escalation tickets** | One click turns an unanswered or sensitive question into a ticket with summary and transcript. | Live · free now | Ask · Escalations | `test_core.TestAnalyticsTicketsSuggestions.test_logging_analytics_and_tickets` |
| **Question analytics** | Top questions, unanswered questions, document usage, latency, feedback. | Live · free now | Insights | `test_core.TestAnalyticsTicketsSuggestions.test_logging_analytics_and_tickets` |
| **Industry solution packs** | E-commerce, HR, university, hotel, SaaS docs and clinic admin: documents, branding, safety rules and evaluation questions in one click. | Live · free now | Home · Knowledge | `test_templates.TestTemplates.test_every_pack_loads_and_applies_its_settings` |
| **Safe model output** | Anything the model writes is stripped of images, HTML and links that are not in your documents, so a poisoned document cannot make answers leak data through a rendered image or link. | Live · free now | Ask · API | `test_safety.TestSanitize.test_images_are_removed_everywhere`<br>`test_safety.TestPipelineNeutralisesModelOutput.test_poisoned_answer_cannot_render_images_links_or_html` |
| **Cost and abuse controls** | Per-visitor and per-key rate limits, an optional daily question cap that protects the AI bill, and throttled admin and passcode sign-in. | Live · free now | Settings · API | `test_server.TestApi.test_key_wide_cap_protects_the_bill_when_many_visitors_share_a_key`<br>`test_server.TestApi.test_daily_question_cap`<br>`test_server.TestApi.test_guessing_keys_is_throttled_before_it_reaches_the_auth_check`<br>`test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit` |
| **Verified backup and restore** | Consistent snapshots (even mid-write), hash-checked archives that reject hostile contents, restore that never overwrites silently and re-verifies the receipt chain. | Live · free now | scripts/backup.py | `test_backup.TestBackupRestore.test_create_and_verify`<br>`test_backup.TestBackupRestore.test_corruption_and_hostile_archives_are_rejected`<br>`test_backup.TestBackupRestore.test_restore_into_a_fresh_directory_keeps_everything_working`<br>`test_backup.TestBackupRestore.test_snapshot_is_consistent_while_writing` |

## Pro

_Trust, compliance and growth tools for a business running this in production._

| Feature | What it does | Status | Where | Verified by |
|---|---|---|---|---|
| **Claim-level evidence checks** | Each statement is checked against its cited passage; numbers must come from the sources. Shown as explicit pass/warn/fail checks, never a hidden score. | Live · free now | Ask | `test_trust.TestTrustChecks.test_fully_supported_answer_is_verified`<br>`test_trust.TestTrustChecks.test_unsupported_extra_claim_downgrades_level` |
| **Strict verification mode** | Optionally withhold any answer that fails an evidence check or an independent second-pass verifier. | Live · free now | Settings | `test_trust.TestTrustChecks.test_independent_verifier_can_fail_and_strict_mode_withholds` |
| **Signed, tamper-evident answer receipts** | Every answer gets a hash-chained, signed receipt with the document hashes and quotes it relied on. | Live · free now | Ask · Verify | `test_trust.TestReceipts.test_issue_export_verify`<br>`test_trust.TestReceipts.test_tampering_is_detected`<br>`test_trust.TestReceipts.test_chain_detects_modification_and_deletion`<br>`test_concurrency.TestFirstUseRace.test_simultaneous_first_use_yields_one_signing_key`<br>`test_concurrency.TestFirstUseRace.test_receipts_issued_concurrently_all_verify_and_chain_cleanly` |
| **Offline receipt verification** | Anyone can verify a receipt with the public key and a 100-line script – no need to trust the server. | Live · free now | scripts/verify_receipt.py | `test_tools.TestReceiptVerifierScript.test_offline_verification_and_tamper_detection` |
| **Time-travel answers (as of a date)** | Answers using the document versions in force on a date, e.g. the date of purchase, booking or joining. | Live · free now | Ask | `test_trust.TestAsOfDate.test_only_versions_in_force_are_used`<br>`test_trust.TestAsOfDate.test_date_in_question_is_detected` |
| **Version conflict detection** | When old and new versions disagree, both are shown and the newer one identified – never silently picked. | Live · free now | Ask | `test_core.TestRetrievalAndAccess.test_siblings_surface_together`<br>`test_core.TestAssistantWithFakeLLM.test_conflict_requires_two_documents` |
| **“What changed?” answers** | Questions about changes are answered from a verified side-by-side comparison with quotes from both versions. | Live · free now | Ask · Knowledge | `test_change.TestChangeQuestions.test_answered_from_comparison_with_evidence_from_both_versions` |
| **Clarifying questions** | Vague questions (“Can I return it?”) get a short question with tappable options instead of a guess. | Live · free now | Ask | `test_trust.TestClarification.test_vague_question_asks_instead_of_guessing` |
| **Knowledge Health audit** | Finds expired, stale, contradictory, duplicate or unsafe documents and recurring gaps – with the evidence for each finding. | Live · free now | Health | `test_ops.TestHealthAudit.test_findings_and_status`<br>`test_ops.TestHealthAudit.test_contradiction_has_evidence_from_both_documents` |
| **Gap-to-answer loop** | Turn unanswered questions into owner-approved, citable answers and re-test them on the spot. | Live · free now | Insights | `test_ops.TestGapToAnswerLoop.test_full_loop` |
| **Personal-data shield** | Emails, phones, cards and ID numbers are masked before logs, receipts and (by default) the model. | Live · free now | Settings | `test_privacy.TestPrivacyInPipeline.test_masked_in_prompt_logs_and_receipt_but_not_in_ui_copy`<br>`test_privacy.TestRedaction.test_masks_personal_data` |
| **Domain guardrails** | Built-in safety rule for clinics: administrative help only, medical advice is refused deterministically. | Live · free now | Settings | `test_trust.TestGuardrail.test_medical_guardrail` |
| **Document safety scan** | Flags prompt-injection text and sensitive identifiers inside uploaded documents. | Live · free now | Knowledge · Health | `test_privacy.TestIngestFlags.test_injection_and_sensitive_ids_are_flagged` |
| **Website chat widget** | One script tag adds a chat bubble with citations, trust badge, receipt link, feedback and human handoff. | Live · free now | Embed & API | `test_server.TestWidgetScript.test_widget_runs_and_renders_hostile_text_as_text` |
| **REST API with keys and scopes** | Hashed API keys, customer/employee scopes, per-client and per-key rate limits, CORS allow-list, security headers and a strict CSP on receipt pages, trusted-proxy handling, request timeouts. | Live · free now | Embed & API | `test_server.TestApi.test_scopes_protect_internal_documents`<br>`test_server.TestApi.test_rate_limit_is_per_client_so_one_abuser_cannot_burn_a_shared_key`<br>`test_server.TestApi.test_cors`<br>`test_server.TestApi.test_security_headers_and_csp`<br>`test_server.TestApi.test_proxy_headers_are_trusted_only_as_configured`<br>`test_server.TestSocketHardening.test_bad_content_length_is_rejected_cleanly` |
| **Data export and retention** | Download everything in open formats; auto-purge old logs without breaking the receipt chain; wipe on demand. | Live · free now | Settings | `test_ops.TestDataPortability.test_export_has_no_secrets`<br>`test_ops.TestDataPortability.test_retention_keeps_chain_verifiable_and_wipe_clears` |
| **Retrieval calibration** | Measures the relevance threshold from your own questions instead of guessing it. | Live · free now | scripts/calibrate.py | `test_tools.TestCalibrationLogic.test_recommend_picks_highest_threshold_keeping_recall`<br>`test_tools.TestCalibrationLogic.test_keyword_coverage_cannot_inflate_the_recommendation` |
| **Evaluation harness with industry banks** | Re-measure recall, abstention, conflict detection, citation correctness and receipt integrity on your documents. | Live · free now | scripts/run_eval.py | `test_templates.TestTemplates.test_banks_validate_against_documents` |
| **Encrypted secrets at rest** | With PAGELY_MASTER_KEY set, the receipt signing key and MFA secrets are encrypted in the database; existing keys are migrated in place and a wrong key fails loudly instead of regenerating anything. | Live · free now | Deployment | `test_vault.TestVault.test_new_signing_key_is_encrypted_at_rest_and_still_signs`<br>`test_vault.TestVault.test_existing_plaintext_key_is_migrated_in_place_without_changing_the_key`<br>`test_vault.TestVault.test_wrong_or_missing_master_key_fails_loudly_and_never_regenerates_the_key` |
| **Escalation alerts (Slack-compatible)** | Each new ticket is posted to your webhook in the background – signed, without the requester's contact details, never delaying or breaking the chat. | Live · free now | Deployment | `test_notify_metrics.TestWebhook.test_signed_alert_without_contact_details`<br>`test_notify_metrics.TestWebhook.test_a_slow_or_broken_receiver_never_delays_or_breaks_escalation`<br>`test_notify_metrics.TestWebhook.test_redirects_are_not_followed_and_non_http_urls_are_refused` |
| **Prometheus metrics** | Request counts and latency, questions by outcome, tickets, documents and receipts at GET /metrics, protected by a token. | Live · free now | API | `test_notify_metrics.TestMetrics.test_disabled_unless_configured_and_protected_by_token`<br>`test_notify_metrics.TestMetrics.test_counts_reflect_real_activity_without_leaking_content` |
| **Trained factual-consistency check (optional)** | A local NLI model must support every sentence of an English answer or it is flagged. Off by default; accuracy depends on the model you choose and is not measured by this project. | Live · free now | Settings via environment | `test_entailment.TestCheck.test_each_sentence_needs_support_from_some_passage`<br>`test_entailment.TestModelAdapter.test_picks_the_entailment_class_of_a_three_label_model`<br>`test_entailment.TestWiring.test_a_supported_answer_passes_and_an_unsupported_one_is_flagged_or_withheld` |
| **Head-to-head benchmark** | Score any system's answers to the same questions with the same deterministic rules, with confidence intervals and a paired significance test – so “better than X” can be shown, or disproved. | Live · free now | scripts/compare_systems.py | `test_benchmark.TestScoring.test_each_outcome_type`<br>`test_benchmark.TestExportAndCompare.test_paired_comparison_is_honest_about_small_differences`<br>`test_benchmark.TestExportAndCompare.test_cli_end_to_end_with_pagely_offline_against_itself` |

## Business

_Team and channel features._

| Feature | What it does | Status | Where | Verified by |
|---|---|---|---|---|
| **Named users, roles and MFA** | Four roles (admin, editor, support, viewer) with per-page permissions, authenticator-app MFA checked against the RFC 6238 test vectors, lockout, self-service password and MFA, and a command-line recovery tool. | Live · free now | Users · My account | `test_auth.TestTotp.test_rfc6238_published_vectors`<br>`test_auth.TestSignIn.test_mfa_enrolment_and_login`<br>`test_auth.TestSignIn.test_lockout_after_repeated_failures_and_recovery`<br>`test_auth.TestUsersAndRoles.test_permissions_by_role`<br>`test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit`<br>`test_manage_users_cli.TestManageUsersCli.test_recovery_workflow` |
| **Per-user audit log** | Every sign-in, failed sign-in, user or role change, and document, answer, setting, key and data action is recorded against the person who did it – never with secrets – and can be downloaded. | Live · free now | Users → Audit log | `test_auth.TestAuditLog.test_records_who_did_what_and_never_secrets` |
| **Approval workflow** | With approval on, uploads and owner answers stay invisible until someone other than the submitter approves them; a replacement keeps the current version live; reviewers see what changes. | Live · free now | Knowledge → Approvals | `test_approvals.TestHeldContentIsInvisible.test_a_pending_document_cannot_be_answered_from_until_approved`<br>`test_approvals.TestHeldContentIsInvisible.test_a_pending_replacement_keeps_the_current_version_live`<br>`test_approvals.TestWhoMayApprove.test_four_eyes_and_roles`<br>`test_approvals.TestOwnerAnswers.test_a_gap_stays_open_until_its_answer_is_approved`<br>`test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit` |
| **Multiple workspaces** | Separate knowledge bases, branding and keys per brand, client or department. | Planned · not available | – | – |
| **Auto-sync connectors** | Keep documents in sync with Google Drive, Notion, SharePoint or a website crawl. | Planned · not available | – | – |
| **WhatsApp, Slack and Teams channels** | Answer where customers and staff already are. | Planned · not available | – | – |
| **Helpdesk integrations** | Create tickets in Zendesk, Freshdesk or Jira Service Management. | Planned · not available | – | – |
| **Scheduled health and insight reports** | Weekly email of gaps, stale documents and unanswered questions. | Planned · not available | – | – |
| **White-label and custom domain** | Remove Pagely branding; serve the widget and receipts from your domain. | Planned · not available | – | – |
| **OCR for scanned documents** | Read scanned PDFs and images, including tables. | Planned · not available | – | – |
| **Incremental indexing for very large knowledge bases** | Update the search index without a full rebuild, and move to a vector database beyond ~100k passages. | Planned · not available | – | – |

## Enterprise

_Security, governance and deployment features for large organisations._

| Feature | What it does | Status | Where | Verified by |
|---|---|---|---|---|
| **SSO / SAML and SCIM** | Single sign-on and automatic user provisioning. | Planned · not available | – | – |
| **Audit-log streaming** | Stream receipts and admin actions to a SIEM. | Planned · not available | – | – |
| **Private deployment and data residency** | Dedicated or on-prem deployment with a private model. | Planned · not available | – | – |
