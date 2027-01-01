"""Feature registry behind the Plans page.

Everything below is FREE right now (ENFORCE_TIERS is False – there is no enforcement code path at all yet).
Tiers describe how features are *planned* to be packaged later; prices are not decided here.

Honesty rules (enforced by tests/test_features.py):
  * a feature with status "live" must list at least one automated test that proves it, and the test must exist;
  * a feature with status "planned" must not list tests and is never presented as available.
"""
from __future__ import annotations

from dataclasses import dataclass

ENFORCE_TIERS = False   # flip only when billing exists; until then every live feature is available to everyone

TIERS = {
    "core": ("Core", "Open-source essentials: grounded answers, citations, honest refusal."),
    "pro": ("Pro", "Trust, compliance and growth tools for a business running this in production."),
    "business": ("Business", "Team and channel features."),
    "enterprise": ("Enterprise", "Security, governance and deployment features for large organisations."),
}


@dataclass(frozen=True)
class Feature:
    id: str
    name: str
    summary: str
    tier: str                    # core | pro | business | enterprise
    status: str                  # live | planned
    tests: tuple[str, ...] = ()  # "tests.test_module.TestClass.test_method"
    where: str = ""              # where to find it in the app


def _f(*a, **k) -> Feature:
    return Feature(*a, **k)


FEATURES: tuple[Feature, ...] = (
    # ------------------------------------------------------------------ core
    _f("citations", "Answers with page-level citations", "Every answer quotes the exact passage, document, page and version; the viewer highlights it in the original PDF.", "core", "live",
       ("tests.test_core.TestAssistantWithFakeLLM.test_verified_answer",), "Ask"),
    _f("refusal", "Honest refusal", "If the documents are silent the assistant says so instead of guessing; unverifiable answers are withheld.", "core", "live",
       ("tests.test_core.TestAssistantWithFakeLLM.test_fabricated_citation_withholds_answer", "tests.test_core.TestAssistantWithFakeLLM.test_llm_not_called_when_nothing_relevant"), "Ask"),
    _f("documents", "Document management", "Upload PDF, DOCX, TXT, MD, CSV; replace, delete (vectors really disappear), audience control.", "core", "live",
       ("tests.test_core.TestIngestLifecycle.test_delete_removes_everything", "tests.test_core.TestIngestLifecycle.test_replace_document"), "Knowledge"),
    _f("multilingual", "English, Hindi and Hinglish", "Ask in any of the three when an AI model is connected (without one, only English words can be matched); answers stay grounded in the original documents.", "core", "live",
       ("tests.test_core.TestAssistantWithFakeLLM.test_language_and_intents", "tests.test_core.TestNonEnglishWithoutAModel.test_refusal_tells_non_english_users_to_try_english"), "Ask"),
    _f("escalation", "Human escalation tickets", "One click turns an unanswered or sensitive question into a ticket with summary and transcript.", "core", "live",
       ("tests.test_core.TestAnalyticsTicketsSuggestions.test_logging_analytics_and_tickets",), "Ask · Escalations"),
    _f("analytics", "Question analytics", "Top questions, unanswered questions, document usage, latency, feedback.", "core", "live",
       ("tests.test_core.TestAnalyticsTicketsSuggestions.test_logging_analytics_and_tickets",), "Insights"),
    _f("packs", "Industry solution packs", "E-commerce, HR, university, hotel, SaaS docs and clinic admin: documents, branding, safety rules and evaluation questions in one click.", "core", "live",
       ("tests.test_templates.TestTemplates.test_every_pack_loads_and_applies_its_settings",), "Home · Knowledge"),
    _f("sanitising", "Safe model output", "Anything the model writes is stripped of images, HTML and links that are not in your documents, so a poisoned document cannot make answers leak data through a rendered image or link.", "core", "live",
       ("tests.test_safety.TestSanitize.test_images_are_removed_everywhere", "tests.test_safety.TestPipelineNeutralisesModelOutput.test_poisoned_answer_cannot_render_images_links_or_html"), "Ask · API"),
    _f("cost_controls", "Cost and abuse controls", "Per-visitor and per-key rate limits, an optional daily question cap that protects the AI bill, and throttled admin and passcode sign-in.", "core", "live",
       ("tests.test_server.TestApi.test_key_wide_cap_protects_the_bill_when_many_visitors_share_a_key", "tests.test_server.TestApi.test_daily_question_cap",
        "tests.test_server.TestApi.test_guessing_keys_is_throttled_before_it_reaches_the_auth_check", "tests.test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit"), "Settings · API"),
    _f("backup", "Verified backup and restore", "Consistent snapshots (even mid-write), hash-checked archives that reject hostile contents, restore that never overwrites silently and re-verifies the receipt chain.", "core", "live",
       ("tests.test_backup.TestBackupRestore.test_create_and_verify", "tests.test_backup.TestBackupRestore.test_corruption_and_hostile_archives_are_rejected",
        "tests.test_backup.TestBackupRestore.test_restore_into_a_fresh_directory_keeps_everything_working", "tests.test_backup.TestBackupRestore.test_snapshot_is_consistent_while_writing"), "scripts/backup.py"),
    # ------------------------------------------------------------------ pro (live)
    _f("trust", "Claim-level evidence checks", "Each statement is checked against its cited passage; numbers must come from the sources. Shown as explicit pass/warn/fail checks, never a hidden score.", "pro", "live",
       ("tests.test_trust.TestTrustChecks.test_fully_supported_answer_is_verified", "tests.test_trust.TestTrustChecks.test_unsupported_extra_claim_downgrades_level"), "Ask"),
    _f("strict", "Strict verification mode", "Optionally withhold any answer that fails an evidence check or an independent second-pass verifier.", "pro", "live",
       ("tests.test_trust.TestTrustChecks.test_independent_verifier_can_fail_and_strict_mode_withholds",), "Settings"),
    _f("receipts", "Signed, tamper-evident answer receipts", "Every answer gets a hash-chained, signed receipt with the document hashes and quotes it relied on.", "pro", "live",
       ("tests.test_trust.TestReceipts.test_issue_export_verify", "tests.test_trust.TestReceipts.test_tampering_is_detected", "tests.test_trust.TestReceipts.test_chain_detects_modification_and_deletion",
        "tests.test_concurrency.TestFirstUseRace.test_simultaneous_first_use_yields_one_signing_key", "tests.test_concurrency.TestFirstUseRace.test_receipts_issued_concurrently_all_verify_and_chain_cleanly"), "Ask · Verify"),
    _f("offline_verify", "Offline receipt verification", "Anyone can verify a receipt with the public key and a 100-line script – no need to trust the server.", "pro", "live",
       ("tests.test_tools.TestReceiptVerifierScript.test_offline_verification_and_tamper_detection",), "scripts/verify_receipt.py"),
    _f("as_of", "Time-travel answers (as of a date)", "Answers using the document versions in force on a date, e.g. the date of purchase, booking or joining.", "pro", "live",
       ("tests.test_trust.TestAsOfDate.test_only_versions_in_force_are_used", "tests.test_trust.TestAsOfDate.test_date_in_question_is_detected"), "Ask"),
    _f("conflicts", "Version conflict detection", "When old and new versions disagree, both are shown and the newer one identified – never silently picked.", "pro", "live",
       ("tests.test_core.TestRetrievalAndAccess.test_siblings_surface_together", "tests.test_core.TestAssistantWithFakeLLM.test_conflict_requires_two_documents"), "Ask"),
    _f("what_changed", "“What changed?” answers", "Questions about changes are answered from a verified side-by-side comparison with quotes from both versions.", "pro", "live",
       ("tests.test_change.TestChangeQuestions.test_answered_from_comparison_with_evidence_from_both_versions",), "Ask · Knowledge"),
    _f("clarify", "Clarifying questions", "Vague questions (“Can I return it?”) get a short question with tappable options instead of a guess.", "pro", "live",
       ("tests.test_trust.TestClarification.test_vague_question_asks_instead_of_guessing",), "Ask"),
    _f("health", "Knowledge Health audit", "Finds expired, stale, contradictory, duplicate or unsafe documents and recurring gaps – with the evidence for each finding.", "pro", "live",
       ("tests.test_ops.TestHealthAudit.test_findings_and_status", "tests.test_ops.TestHealthAudit.test_contradiction_has_evidence_from_both_documents"), "Health"),
    _f("gap_loop", "Gap-to-answer loop", "Turn unanswered questions into owner-approved, citable answers and re-test them on the spot.", "pro", "live",
       ("tests.test_ops.TestGapToAnswerLoop.test_full_loop",), "Insights"),
    _f("pii", "Personal-data shield", "Emails, phones, cards and ID numbers are masked before logs, receipts and (by default) the model.", "pro", "live",
       ("tests.test_privacy.TestPrivacyInPipeline.test_masked_in_prompt_logs_and_receipt_but_not_in_ui_copy", "tests.test_privacy.TestRedaction.test_masks_personal_data"), "Settings"),
    _f("guardrails", "Domain guardrails", "Built-in safety rule for clinics: administrative help only, medical advice is refused deterministically.", "pro", "live",
       ("tests.test_trust.TestGuardrail.test_medical_guardrail",), "Settings"),
    _f("injection_scan", "Document safety scan", "Flags prompt-injection text and sensitive identifiers inside uploaded documents.", "pro", "live",
       ("tests.test_privacy.TestIngestFlags.test_injection_and_sensitive_ids_are_flagged",), "Knowledge · Health"),
    _f("widget", "Website chat widget", "One script tag adds a chat bubble with citations, trust badge, receipt link, feedback and human handoff.", "pro", "live",
       ("tests.test_server.TestWidgetScript.test_widget_runs_and_renders_hostile_text_as_text",), "Embed & API"),
    _f("api", "REST API with keys and scopes", "Hashed API keys, customer/employee scopes, per-client and per-key rate limits, CORS allow-list, security headers and a strict CSP on receipt pages, trusted-proxy handling, request timeouts.", "pro", "live",
       ("tests.test_server.TestApi.test_scopes_protect_internal_documents", "tests.test_server.TestApi.test_rate_limit_is_per_client_so_one_abuser_cannot_burn_a_shared_key",
        "tests.test_server.TestApi.test_cors", "tests.test_server.TestApi.test_security_headers_and_csp", "tests.test_server.TestApi.test_proxy_headers_are_trusted_only_as_configured",
        "tests.test_server.TestSocketHardening.test_bad_content_length_is_rejected_cleanly"), "Embed & API"),
    _f("portability", "Data export and retention", "Download everything in open formats; auto-purge old logs without breaking the receipt chain; wipe on demand.", "pro", "live",
       ("tests.test_ops.TestDataPortability.test_export_has_no_secrets", "tests.test_ops.TestDataPortability.test_retention_keeps_chain_verifiable_and_wipe_clears"), "Settings"),
    _f("calibration", "Retrieval calibration", "Measures the relevance threshold from your own questions instead of guessing it.", "pro", "live",
       ("tests.test_tools.TestCalibrationLogic.test_recommend_picks_highest_threshold_keeping_recall", "tests.test_tools.TestCalibrationLogic.test_keyword_coverage_cannot_inflate_the_recommendation"), "scripts/calibrate.py"),
    _f("evaluation", "Evaluation harness with industry banks", "Re-measure recall, abstention, conflict detection, citation correctness and receipt integrity on your documents.", "pro", "live",
       ("tests.test_templates.TestTemplates.test_banks_validate_against_documents",), "scripts/run_eval.py"),
    _f("accounts", "Named users, roles and MFA", "Four roles (admin, editor, support, viewer) with per-page permissions, authenticator-app MFA checked against the RFC 6238 test vectors, lockout, self-service password and MFA, and a command-line recovery tool.", "business", "live",
       ("tests.test_auth.TestTotp.test_rfc6238_published_vectors", "tests.test_auth.TestSignIn.test_mfa_enrolment_and_login", "tests.test_auth.TestSignIn.test_lockout_after_repeated_failures_and_recovery",
        "tests.test_auth.TestUsersAndRoles.test_permissions_by_role", "tests.test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit",
        "tests.test_manage_users_cli.TestManageUsersCli.test_recovery_workflow"), "Users · My account"),
    _f("audit_log", "Per-user audit log", "Every sign-in, failed sign-in, user or role change, and document, answer, setting, key and data action is recorded against the person who did it – never with secrets – and can be downloaded.", "business", "live",
       ("tests.test_auth.TestAuditLog.test_records_who_did_what_and_never_secrets",), "Users → Audit log"),
    _f("vault", "Encrypted secrets at rest", "With PAGELY_MASTER_KEY set, the receipt signing key and MFA secrets are encrypted in the database; existing keys are migrated in place and a wrong key fails loudly instead of regenerating anything.", "pro", "live",
       ("tests.test_vault.TestVault.test_new_signing_key_is_encrypted_at_rest_and_still_signs", "tests.test_vault.TestVault.test_existing_plaintext_key_is_migrated_in_place_without_changing_the_key",
        "tests.test_vault.TestVault.test_wrong_or_missing_master_key_fails_loudly_and_never_regenerates_the_key"), "Deployment"),
    _f("alerts", "Escalation alerts (Slack-compatible)", "Each new ticket is posted to your webhook in the background – signed, without the requester's contact details, never delaying or breaking the chat.", "pro", "live",
       ("tests.test_notify_metrics.TestWebhook.test_signed_alert_without_contact_details", "tests.test_notify_metrics.TestWebhook.test_a_slow_or_broken_receiver_never_delays_or_breaks_escalation",
        "tests.test_notify_metrics.TestWebhook.test_redirects_are_not_followed_and_non_http_urls_are_refused"), "Deployment"),
    _f("metrics", "Prometheus metrics", "Request counts and latency, questions by outcome, tickets, documents and receipts at GET /metrics, protected by a token.", "pro", "live",
       ("tests.test_notify_metrics.TestMetrics.test_disabled_unless_configured_and_protected_by_token", "tests.test_notify_metrics.TestMetrics.test_counts_reflect_real_activity_without_leaking_content"), "API"),
    _f("approvals", "Approval workflow", "With approval on, uploads and owner answers stay invisible until someone other than the submitter approves them; a replacement keeps the current version live; reviewers see what changes.", "business", "live",
       ("tests.test_approvals.TestHeldContentIsInvisible.test_a_pending_document_cannot_be_answered_from_until_approved", "tests.test_approvals.TestHeldContentIsInvisible.test_a_pending_replacement_keeps_the_current_version_live",
        "tests.test_approvals.TestWhoMayApprove.test_four_eyes_and_roles", "tests.test_approvals.TestOwnerAnswers.test_a_gap_stays_open_until_its_answer_is_approved",
        "tests.test_ui_smoke.TestUiSmoke.test_every_page_and_flow_runs_against_stubbed_streamlit"), "Knowledge → Approvals"),
    _f("entailment", "Trained factual-consistency check (optional)", "A local NLI model must support every sentence of an English answer or it is flagged. Off by default; accuracy depends on the model you choose and is not measured by this project.", "pro", "live",
       ("tests.test_entailment.TestCheck.test_each_sentence_needs_support_from_some_passage", "tests.test_entailment.TestModelAdapter.test_picks_the_entailment_class_of_a_three_label_model",
        "tests.test_entailment.TestWiring.test_a_supported_answer_passes_and_an_unsupported_one_is_flagged_or_withheld"), "Settings via environment"),
    _f("benchmark", "Head-to-head benchmark", "Score any system's answers to the same questions with the same deterministic rules, with confidence intervals and a paired significance test – so “better than X” can be shown, or disproved.", "pro", "live",
       ("tests.test_benchmark.TestScoring.test_each_outcome_type", "tests.test_benchmark.TestExportAndCompare.test_paired_comparison_is_honest_about_small_differences",
        "tests.test_benchmark.TestExportAndCompare.test_cli_end_to_end_with_pagely_offline_against_itself"), "scripts/compare_systems.py"),
    # ------------------------------------------------------------------ planned (NOT available yet)
    _f("workspaces", "Multiple workspaces", "Separate knowledge bases, branding and keys per brand, client or department.", "business", "planned"),
    _f("connectors", "Auto-sync connectors", "Keep documents in sync with Google Drive, Notion, SharePoint or a website crawl.", "business", "planned"),
    _f("channels", "WhatsApp, Slack and Teams channels", "Answer where customers and staff already are.", "business", "planned"),
    _f("helpdesk", "Helpdesk integrations", "Create tickets in Zendesk, Freshdesk or Jira Service Management.", "business", "planned"),
    _f("reports", "Scheduled health and insight reports", "Weekly email of gaps, stale documents and unanswered questions.", "business", "planned"),
    _f("whitelabel", "White-label and custom domain", "Remove Pagely branding; serve the widget and receipts from your domain.", "business", "planned"),
    _f("ocr", "OCR for scanned documents", "Read scanned PDFs and images, including tables.", "business", "planned"),
    _f("incremental", "Incremental indexing for very large knowledge bases", "Update the search index without a full rebuild, and move to a vector database beyond ~100k passages.", "business", "planned"),
    _f("sso", "SSO / SAML and SCIM", "Single sign-on and automatic user provisioning.", "enterprise", "planned"),
    _f("siem", "Audit-log streaming", "Stream receipts and admin actions to a SIEM.", "enterprise", "planned"),
    _f("residency", "Private deployment and data residency", "Dedicated or on-prem deployment with a private model.", "enterprise", "planned"),
)

BY_ID = {f.id: f for f in FEATURES}


def is_enabled(feature_id: str, plan: str = "free") -> bool:
    """Everything live is enabled for everyone while ENFORCE_TIERS is False."""
    f = BY_ID[feature_id]
    if f.status != "live":
        return False
    return True if not ENFORCE_TIERS else TIER_RANK[f.tier] <= TIER_RANK.get(plan, 0)


TIER_RANK = {"core": 0, "pro": 1, "business": 2, "enterprise": 3, "free": 0}


def by_tier() -> dict[str, list[Feature]]:
    out: dict[str, list[Feature]] = {t: [] for t in TIERS}
    for f in FEATURES:
        out[f.tier].append(f)
    return out
