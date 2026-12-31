# Competitive analysis (December 2026)

**Short verdict: Pagely AI is not "better than all" – and it would be misleading to say so.** It is a focused, self-hosted, evidence-first document Q&A system. It is *ahead* of generic RAG chatbots on verification-by-design and version handling, roughly *level* with specialist tools on a few ideas, and *far behind* the large platforms on channels, integrations, scale, security features and compliance.

*Method and limits:* public web pages found by search in December 2026; vendor pages are marketing; **no hands-on testing of any competitor**; products and prices change – verify before quoting. Product names belong to their owners; no affiliation.

## 1. What the market already treats as table stakes
- **Citations / grounding** – so common that vendor roundups describe a "hard focus" on them; a source-cited answer is no longer a differentiator.
- **Helpdesk integration, multiple channels, escalation to humans, analytics with "content gap" suggestions** – standard in the support-agent platforms (e.g. Intercom's Fin).
- **Outcome-based pricing** at the top end: Fin advertises $0.99 per outcome ([fin.ai/pricing](https://fin.ai/pricing?facet1=crm)).

## 2. Where each of Pagely's strengths already exists elsewhere
| Pagely feature | Already offered by (per public sources) | Honest comparison |
|---|---|---|
| **Learned hallucination score** | Vectara launched a *Factual Consistency Score* powered by its Hughes Hallucination Evaluation Model ([press release](https://www.businesswire.com/news/home/20240326712242/en), [docs](https://docs.vectara.com/docs/rest-api/evaluate-factual-consistency)); the HHEM model is also published openly on Hugging Face | **Pagely is behind.** Its default checks are lexical (term overlap + numbers) with an optional LLM second pass. An optional trained NLI check exists (`ENTAILMENT_MODEL`), but it is English-only and **unmeasured** – no calibrated score like Vectara's. |
| **Knowledge verification workflow** (owners, expiry, trust signals) | Guru: every card has an owner and an expiration date, verification status is shown in search and in AI answers, stale content is flagged, and AI agents can verify or unverify content ([how verification works](https://help.getguru.com/articles/7315299671-how-content-is-verified-in-guru), [overview](https://help.getguru.com/docs/what-is-verifcation)) | **Pagely is partly behind.** It has `Valid until` / `Review by` headers, a Health audit, roles and a four-eyes approval step before content goes live – but no per-document owners, periodic re-verification or reminders. |
| **Signed, tamper-evident answer receipts** | Open-source libraries and write-ups exist, e.g. [answerproof](https://pypi.org/project/answerproof/) ([source](https://github.com/royalpinto007/answerproof)) and a [how-to on building tamper-evident RAG receipts](https://hackernoon.com/building-tamper-evident-receipts-for-rag-answers-and-their-sources); other libraries add Merkle proofs or external timestamp anchoring | **Not unique.** Pagely ships the idea inside a complete product (per-answer receipt, in-app verification, offline verifier, public receipt page), but several libraries are *technically stronger* (e.g. anchoring the chain head externally defeats the tail-truncation limit documented in docs/VERIFICATION.md). |
| **Version-aware / as-of-date answers** | An active research area: e.g. [VersionRAG](https://arxiv.org/html/2510.08109) and other temporal-RAG work | **Idea not unique, and Pagely implements the simple form** (filter to the version in force on a date; compare two versions). Research systems go further (version graphs, change tracking). |
| **Citations, refusal, multilingual, analytics, escalation, widget/API** | Essentially all commercial support-agent and chatbot-builder products | **Parity at best.** Pagely's widget and API are small and dependency-free; the large platforms have far more channels (voice, messaging apps) and integrations. |

## 3. Where Pagely is genuinely differentiated (the combination, not any single feature)
1. **Evidence-first by design, in one self-hosted package:** verbatim-quote verification, claim- and number-level checks shown as explicit pass/warn/fail, strict mode, signed receipts, as-of answers, "what changed?" answers from verified comparisons, Health audit, owner-answer gap loop.
2. **Ready-made industry packs with their own evaluation banks** (e-commerce, HR, university, hotel, SaaS docs, clinic) so a visitor with that pain can see – and re-measure – the result in minutes.
3. **Claims you can test yourself:** `scripts/compare_systems.py` scores any system's answers to the same questions with the same deterministic rules and an exact paired significance test (docs/BENCHMARK.md), so "better than X" is something you can demonstrate or disprove.
3b. **Claims tied to tests:** every live feature in the registry names an automated test; planned features claim nothing; docs are checked against the code.
4. **Free and self-hosted:** your documents stay on your machine; you can use a local model; no per-resolution fee; no telemetry.
5. **Candid limits** (docs/PRODUCTION_READINESS.md) – unusual in this market, and useful to buyers.

## 4. Where Pagely is behind (be upfront about this)
- **Scale and reliability:** single node, SQLite, no high availability. Measured on 1 vCPU with the offline engine: ~80–94 requests/s with zero errors up to 64 concurrent clients – adequate for small/medium use, not a replacement for a hosted platform's infrastructure.
- **Channels and integrations:** website widget, REST API, a signed Slack-compatible escalation alert and Prometheus metrics. Customers cannot chat over WhatsApp, Slack, Teams or voice; no helpdesk (Zendesk/Freshdesk/Salesforce) integrations; no auto-syncing connectors.
- **Security and governance:** named users, four roles, TOTP MFA and a per-user audit log exist, but there is no SSO/SAML or passkeys; no independent pen test; no SOC 2 / ISO certifications.
- **Document handling:** no OCR for scanned PDFs; tables are flattened; no incremental indexing.
- **Quality evidence:** answer quality has **not** been measured with a real model yet; the default verification is lexical, and the optional trained check has not been measured.
- **Product maturity:** no customer base, support, SLA, or track record; the UI has not been seen in a real browser by its author.
- **Packaged AI features:** no voice, no autonomous multi-step actions, no order-system integration.

## 5. Who should choose what
| You need… | Look at |
|---|---|
| Turnkey omnichannel support automation at scale, with helpdesk integrations and outcome-based pricing | Intercom Fin, Zendesk, Salesforce, HubSpot and similar |
| Enterprise knowledge governance with verification owners and workflows | Guru and similar knowledge-management tools |
| A scoring API for hallucination detection inside your own RAG stack | Vectara (and open hallucination-evaluation models) |
| A broad open-source RAG platform with connectors and a larger community | General open-source platforms such as RAGFlow, Onyx, Dify, AnythingLLM (not compared feature-by-feature here) |
| **A small team that needs a self-hosted, evidence-first assistant for a policy-heavy domain (returns, HR, student rules, hotel terms, clinic admin), wants proof behind every answer, and wants to start free** | **Pagely AI** |

## 6. What would make Pagely stronger (roadmap, not promises)
1. Measure with a real model on all six banks and publish the report.
2. Measure the optional trained check (and calibrate its threshold) on real models and real questions; evaluate an HHEM-class model.
3. External anchoring of the receipt chain head (removes the tail-truncation limit) and optional Merkle inclusion proofs.
4. Verification owners, review reminders and notifications.
5. OCR, connectors (Drive/Notion/website), helpdesk integrations, channels.
6. SSO/roles/MFA, metrics endpoint, independent security review, a license decision.

## 7. Sources
- Fin pricing: https://fin.ai/pricing?facet1=crm · https://www.intercom.com/help/en/articles/8205718-fin-ai-agent-resolutions-and-pricing
- Vectara factual consistency: https://www.businesswire.com/news/home/20240326712242/en · https://docs.vectara.com/docs/rest-api/evaluate-factual-consistency
- Guru verification: https://help.getguru.com/articles/7315299671-how-content-is-verified-in-guru · https://help.getguru.com/docs/what-is-verifcation · https://www.getguru.com/features/ai-suggest-expert
- Tamper-evident receipts: https://pypi.org/project/answerproof/ · https://github.com/royalpinto007/answerproof · https://hackernoon.com/building-tamper-evident-receipts-for-rag-answers-and-their-sources
- Version-aware RAG: https://arxiv.org/html/2510.08109
