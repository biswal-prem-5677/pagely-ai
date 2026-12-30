"""Public-facing pages: Home (pain-point finder), Ask, Verify, How we verify."""
from __future__ import annotations

import hmac
import json
from datetime import date
from pathlib import Path

import pandas as pd
import streamlit as st

from .. import db, pdf_view, receipts, suggestions, templates
from ..config import settings
from ..rag import Answer, Assistant, escalate
from . import common as ui
from .common import chip, check_row, esc, ribbon

# ============================================================================ dialogs
@st.dialog("Original source", width="large")
def source_dialog(doc_id: str, page: int, quote: str) -> None:
    d = db.get_document(doc_id)
    if not d:
        st.warning("This document is no longer indexed.")
        return
    st.caption(f"{d['filename']} · page {page}" + (f" · version {d['version']}" if d["version"] else "") + (f" · effective {d['effective_date']}" if d["effective_date"] else ""))
    img = pdf_view.render_page(d["file_path"], page, quote)
    if img:
        st.image(img)
    else:
        st.info("A page preview is available for PDF files. The cited passage:")
        st.markdown(f'<div class="pgl-quote">{esc(quote)}</div>', unsafe_allow_html=True)
    p = Path(d["file_path"] or "")
    if p.exists():
        st.download_button("Download original file", p.read_bytes(), file_name=d["filename"], key=f"dl_{doc_id}_{page}_{abs(hash(quote))}")


def render_verification(doc: dict, result: receipts.VerifyResult, key: str) -> None:
    kind, title = {"valid": ("ok", "Receipt verified"), "valid_with_notes": ("warn", "Receipt is authentic – with notes"), "invalid": ("bad", "Receipt could NOT be verified")}[result.verdict]
    st.markdown(ribbon(kind, title), unsafe_allow_html=True)
    st.markdown("".join(check_row(c.status, c.label, c.detail) for c in result.checks), unsafe_allow_html=True)
    p = doc["payload"]
    st.markdown(f"**Question:** {p['question']}")
    st.markdown(f"**Answer** ({p['status']}{', as of ' + p['as_of'] if p.get('as_of') else ''}, evidence level: {p.get('trust_level') or 'n/a'}):")
    st.markdown(p["answer"])
    if p.get("evidence"):
        st.dataframe(pd.DataFrame([{"#": e["sid"], "document": e["filename"], "page": e["page"], "version": e.get("version") or "", "status": e["doc_status"],
                                    "quote": e["quote"], "doc sha256": (e.get("doc_sha256") or "")[:16] + "…"} for e in p["evidence"]]), hide_index=True)
    st.caption(f"Issued {p['issued_at']} · {p['business']} · engine: {p['engine']}")
    c1, c2 = st.columns(2)
    c1.download_button("Download receipt (JSON)", json.dumps(doc, indent=1, ensure_ascii=False), file_name=f"{p['id']}.json", mime="application/json", key=f"dj_{key}")
    c2.download_button("Download printable receipt (HTML)", receipts.receipt_html(doc, result), file_name=f"{p['id']}.html", mime="text/html", key=f"dh_{key}")


@st.dialog("Answer receipt", width="large")
def receipt_dialog(receipt_id: str) -> None:
    doc = receipts.export(receipt_id)
    if not doc:
        st.warning("Receipt not found.")
        return
    st.caption("A receipt proves what this answer was based on: the exact quotes, the document versions (by SHA-256) and the checks that were run. It is signed and chained so that changes are detectable.")
    render_verification(doc, receipts.verify_receipt(doc), f"dlg_{receipt_id}")


# ============================================================================ Ask
def _ribbon_for(ans: Answer) -> str:
    t = ans.trust_level
    if ans.status == "guarded":
        return ribbon("info", "Outside what I can help with")
    if ans.status == "clarify":
        return ribbon("info", "One quick question")
    if ans.status == "refused":
        return ribbon("mute", "Not in the documents", ans.missing_info or "I'd rather say so than guess.")
    if ans.status == "conflict" and ans.conflict:
        return ribbon("warn", "The documents disagree", ans.conflict["explanation"])
    if ans.status == "partial":
        return ribbon("warn", "Partial answer", ans.missing_info)
    if ans.answer_kind == "comparison":
        return ribbon("info", "Version comparison", "Built side by side from two document versions; every line cites its source.")
    if t == "verified":
        return ribbon("ok", "Verified answer", "Every statement is backed by a quote from the documents.")
    if t == "partial":
        return ribbon("warn", "Answer with notes", (ans.trust or {}).get("summary", ""))
    if t == "unverified":
        return ribbon("bad", "Could not fully verify", (ans.trust or {}).get("summary", ""))
    return ribbon("ok", "Answer")


def render_answer(ans: Answer, key: str, history_before: list[dict]) -> None:
    ss = st.session_state
    st.markdown(_ribbon_for(ans), unsafe_allow_html=True)
    if ans.as_of_note:
        st.markdown(ribbon("info", "⏱ Time travel", ans.as_of_note), unsafe_allow_html=True)
    st.markdown(ans.text)
    for w in ans.warnings:
        st.caption(f"ℹ️ {w}")

    if ans.status == "clarify" and ans.clarify_options:
        cols = st.columns(min(len(ans.clarify_options), 4))
        for i, o in enumerate(ans.clarify_options):
            if cols[i].button(o, key=f"clar_{key}_{i}"):
                ss.pending_question = f"{ans.question} ({o})"
                st.rerun()

    if ans.citations:
        st.markdown("**Sources**")
        for i, c in enumerate(ans.citations):
            badge = " · ⛔ older version" if c.doc_status == "superseded" else (" · 🟢 current" if ans.conflict and c.doc_status == "current" else "")
            ver = f" · v{c.version}" if c.version else ""
            eff = f" · effective {c.effective_date}" if c.effective_date else ""
            with st.expander(f"[{c.sid}] 📄 {c.filename} · page {c.page}{ver}{eff}{badge}"):
                st.markdown(f'<div class="pgl-quote">{esc(c.quote)}</div>', unsafe_allow_html=True)
                if c.section:
                    st.caption(f"Section: {c.section}")
                if st.button("🔍 View original page", key=f"view_{key}_{i}"):
                    source_dialog(c.doc_id, c.page, c.quote)

    t = ans.trust or {}
    if t.get("checks"):
        with st.expander(f"🛡️ How this was checked · {t.get('level', 'n/a')}"):
            st.markdown("".join(check_row(c["status"], c["label"], c["detail"]) for c in t["checks"]), unsafe_allow_html=True)
            if t.get("claims"):
                st.dataframe(pd.DataFrame([{"statement": c["text"][:140], "sources": ", ".join(c["sids"]) or "-", "support": f"{c['support']:.0%}", "result": c["status"]} for c in t["claims"]]), hide_index=True)
            st.caption(f"engine: {ans.engine} · language: {ans.language} · {ans.latency_ms} ms · search: “{ans.search_query}”")
    if ans.sources:
        with st.expander("🔎 Evidence retrieved"):
            cited = {c.chunk_id for c in ans.citations}
            st.dataframe(pd.DataFrame([{"id": h.sid, "document": h.filename, "page": h.page, "relevance": round(h.relevance, 2), "version": h.version or "", "status": h.doc_status,
                                        "used": "✔" if h.chunk_id in cited else ""} for h in ans.sources]), hide_index=True)

    qid = ans.query_id
    if qid:
        c1, c2, c3, c4 = st.columns([1, 1, 2, 6])
        fb = ss.feedback.get(qid)
        if c1.button("👍", key=f"up_{key}", disabled=fb is not None):
            db.set_feedback(qid, 1)
            ss.feedback[qid] = 1
            st.rerun()
        if c2.button("👎", key=f"down_{key}", disabled=fb is not None):
            db.set_feedback(qid, -1)
            ss.feedback[qid] = -1
            st.rerun()
        if ans.receipt_id and c3.button("🧾 Receipt", key=f"rc_{key}"):
            receipt_dialog(ans.receipt_id)

    if qid and qid in ss.tickets_made:
        st.success(f"Support ticket **{ss.tickets_made[qid]}** created. The team will follow up.")
    elif ans.status in ("refused", "conflict", "guarded") or ans.needs_human or ans.trust_level == "unverified":
        with st.expander("🧑‍💼 Talk to a human"):
            if ans.needs_human_reason:
                st.caption(ans.needs_human_reason)
            with st.form(f"ticket_{key}"):
                name = st.text_input("Your name")
                contact = st.text_input("Email or phone")
                note = st.text_area("Anything we should know?", height=80)
                if st.form_submit_button("Create support ticket"):
                    tid = escalate(ans, history_before, name=name, contact=contact, note=note)
                    ss.tickets_made[qid or key] = tid
                    st.rerun()


def chat() -> None:
    s, ss = settings(), st.session_state
    st.title(f"💬 Ask {s.business_name}")
    pending_mode = ss.pop("pending_mode", None)
    if pending_mode:
        ss["mode_radio"] = pending_mode
    if "mode_radio" not in ss:
        ss["mode_radio"] = "Employee" if s.default_mode == "employee" else "Customer"
    c1, c2, c3 = st.columns([2, 2, 3])
    with c1:
        mode_label = st.radio("I am a…", ["Customer", "Employee"], horizontal=True, key="mode_radio")
    mode = mode_label.lower()
    if mode == "employee" and s.employee_passcode and not ss.employee_ok:
        with c2:
            code = st.text_input("Employee passcode", type="password")
            if code and code != ss.get("_last_passcode_try"):          # count each distinct guess once, not every rerun
                ss["_last_passcode_try"] = code
                if ui.attempt_ok("employee") and hmac.compare_digest(code.encode(), s.employee_passcode.encode()):
                    ss.employee_ok = True
                    st.rerun()
        st.info("Enter the employee passcode to search internal documents.")
        mode = "customer"
    if mode != ss.mode:
        ss.mode, ss.messages = mode, []
        st.rerun()
    with c3:
        with st.popover("⏱ Time travel"):
            use_date = st.checkbox("Answer as of a specific date", key="asof_on")
            d = st.date_input("Date", value=date.today(), key="asof_date")
            st.caption("Uses the document versions that were in force on that date – e.g. your purchase, booking or joining date. You can also just write the date in your question.")
        as_of = d.isoformat() if use_date else None
        if as_of:
            st.markdown(chip(f"⏱ as of {as_of}", "info"), unsafe_allow_html=True)

    allowed = ("customer", "both") if mode == "customer" else ("customer", "internal", "both")
    docs = db.list_documents(audiences=allowed, ready_only=True)
    if not docs:
        st.markdown(ribbon("info", "No documents yet", "Load an industry pack on Home, or add your own documents."), unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        if b1.button("🏠 Choose an industry pack", type="primary"):
            ui.go("home")
        if ui.can("documents") and b2.button("📚 Add my documents"):
            ui.go("knowledge")
        return

    if not ss.messages:
        st.markdown(f"**{s.welcome_message or 'Ask anything about our documents.'}**")
        st.caption("Answers come only from the documents and always show their sources. If they don't cover something, I'll say so.")
        t = templates.TEMPLATES.get(s.industry)
        sugg = list(t.suggested) if t and t.id == s.industry else suggestions.sample_suggestions(allowed, 6)
        if sugg:
            cols = st.columns(2)
            for i, q in enumerate(sugg[:6]):
                if cols[i % 2].button(q, key=f"sugg_{i}"):
                    ss.pending_question = q
                    st.rerun()

    history: list[dict] = []
    for i, m in enumerate(ss.messages):
        with st.chat_message(m["role"]):
            if m["role"] == "user":
                st.markdown(m["content"])
            else:
                render_answer(m["answer"], str(i), list(history))
        history.append({"role": m["role"], "content": m["content"]})

    prompt = st.chat_input(f"Ask {s.business_name} anything…")
    q = ss.pending_question or prompt
    ss.pending_question = None
    if q and ui.rate_ok():
        with st.status("Working on it…", expanded=True) as status:
            ans = Assistant().ask(q, history=history[-8:], mode=mode, session_id=ss.session_id, as_of=as_of, progress=lambda m: st.write(m))
            status.update(label="Done", state="complete", expanded=False)
        ss.messages.append({"role": "user", "content": q})
        ss.messages.append({"role": "assistant", "content": ans.text, "answer": ans})
        st.rerun()

    st.caption("Please don't type personal details – emails, phone numbers and card numbers are masked before processing.")
    if ss.messages and st.button("Clear conversation"):
        ss.messages = []
        st.rerun()


# ============================================================================ Verify
def verify() -> None:
    st.title("🧾 Verify an answer")
    st.markdown("Every answer comes with a **receipt**: the exact quotes, the document versions it relied on (by SHA-256), the checks that were run, a signature and a link to the previous receipt. "
                "Paste a receipt ID or upload a receipt file to re-check it now.")
    signer = receipts.get_signer()
    st.markdown(chip(f"signature: {signer.alg}") + chip(f"key id: {signer.key_id}"), unsafe_allow_html=True)
    t1, t2, t3 = st.tabs(["By receipt ID", "Upload a receipt file", "Whole audit log"])
    with t1:
        rid = st.text_input("Receipt ID", placeholder="R-0123456789ABCDEF").strip()
        if rid:
            doc = receipts.export(rid)
            if doc:
                render_verification(doc, receipts.verify_receipt(doc), "byid")
            else:
                st.error("No receipt with that ID in this deployment.")
    with t2:
        up = st.file_uploader("Receipt file (.json)", type=["json"], key="rcpt_up")
        if up is not None:
            try:
                doc = json.loads(up.getvalue().decode("utf-8"))
                render_verification(doc, receipts.verify_receipt(doc), "byfile")
            except Exception:
                st.error("That file is not a valid receipt.")
    with t3:
        st.caption("Walks every receipt: recomputes each hash, checks each signature and that none were removed or reordered.")
        if st.button("Verify the whole log", type="primary"):
            ok, n, msg = receipts.verify_chain()
            st.markdown(ribbon("ok" if ok else "bad", "Audit log intact" if ok else "Audit log problem", msg), unsafe_allow_html=True)
    with st.expander("Verify without trusting this app"):
        st.markdown("Download a receipt and run `python scripts/verify_receipt.py receipt.json --public-key <key>`. The rule is simple: "
                    "`hash = sha256(previous_hash + canonical_json(payload))` and `signature = Ed25519(hash)`.")
        if signer.public_key_b64:
            st.code(signer.public_key_b64)


# ============================================================================ How we verify
def how() -> None:
    st.title("🛡️ How answers are verified")
    st.markdown("Most chatbots ask you to trust the model. Pagely AI shows its working, and every claim below is covered by an automated test (see **Plans**).")
    rows = [
        ("1", "Search first, then speak", "The model only sees passages retrieved from your documents. If nothing relevant is found, the model is never called – so it can't make something up."),
        ("2", "Quotes must be verbatim", "Each citation includes an exact quote. The quote is checked word-for-word against the source; paraphrases are corrected or removed, and an answer with no verifiable quote is withheld."),
        ("3", "Every statement is checked", "Each sentence of the answer is compared with the passage it cites. Numbers and dates must appear in the sources. Weak or uncited statements lower the evidence level."),
        ("4", "Versions are respected", "Older versions are marked superseded; if versions disagree, both are shown and the newer one is identified. Documents past their valid-until date are flagged."),
        ("5", "Optional second opinion", "Turn on an independent second-pass check; in strict mode, answers that fail it are withheld."),
        ("6", "A signed receipt for every answer", "The question, answer, quotes, document hashes, checks and engine are signed and chained. Alter or delete one and verification fails."),
    ]
    for n, h, b in rows:
        st.markdown(f'<div class="pgl-step"><span class="n">{n}</span> <b>{esc(h)}</b><div class="pgl-muted">{esc(b)}</div></div><div style="height:.5rem"></div>', unsafe_allow_html=True)
    st.subheader("What this does not claim")
    st.markdown("- It cannot know facts that aren't in your documents, such as a customer's live order status.\n"
                "- “Verified” means the answer is supported by the cited text, not that your documents are correct – that is what **Health** helps with.\n"
                "- Scanned PDFs without a text layer can't be read (no OCR).\n"
                "- Accuracy numbers are only ever the output of `scripts/run_eval.py` on your documents.")


# ============================================================================ Home
def _checklist() -> None:
    items = ui.onboarding_state()
    done = sum(1 for _, ok, _ in items if ok)
    if done == len(items):
        return
    with st.container(border=True):
        st.markdown(f"**Quick start · {done}/{len(items)} done**")
        st.progress(done / len(items))
        st.markdown("".join(check_row("pass" if ok else "na", label, "" if ok else hint) for label, ok, hint in items), unsafe_allow_html=True)


def home() -> None:
    s = settings()
    st.markdown(ui.hero("Document-grounded answers you can verify", "Stop answering the same questions. Give people answers they can check.",
                        "Pagely AI answers only from your documents – with page-level proof, a signed receipt for every answer, and an honest “I don't know”."), unsafe_allow_html=True)
    b1, b2, b3 = st.columns([1, 1, 3])
    if b1.button("💬 Ask the assistant", type="primary"):
        ui.go("ask")
    if b2.button("🛡️ How it's verified"):
        ui.go("how")
    st.markdown(chip("Free during launch", "ok") + chip("English · हिन्दी · Hinglish") + chip("Works without an API key (limited mode)"), unsafe_allow_html=True)

    if ui.is_staff():
        _checklist()

    st.subheader("What is slowing your team down?")
    st.caption("Pick the problem that sounds like yours. Each pack comes with realistic documents, safety rules and an evaluation set, so you can see – and measure – the result in a minute.")
    has_docs = bool([d for d in db.list_documents() if d["processing_status"] == "ready"])
    replace = False
    if has_docs and ui.can("data"):
        replace = st.checkbox("Replace my current knowledge base when I load a pack (deletes documents, logs and tickets)", value=False, key="replace_kb")
    cols = st.columns(2)
    for i, t in enumerate(templates.TEMPLATES.values()):
        with cols[i % 2]:
            with st.container(border=True):
                st.markdown(f"### {t.icon} {t.title}")
                st.markdown(f"**{t.pain}**")
                st.caption(t.who)
                st.markdown("\n".join(f"- {o}" for o in t.outcomes))
                with st.expander("Questions to try"):
                    for q, why in t.tryit:
                        st.markdown(f"**{q}**  \n<span class='pgl-muted'>{esc(why)}</span>", unsafe_allow_html=True)
                if s.industry == t.id and has_docs:
                    if st.button("Open this assistant →", key=f"open_{t.id}", type="primary"):
                        ui.go("ask")
                elif ui.can("documents") and ui.can_publish_live():
                    if st.button("Load this pack and try it →", key=f"pack_{t.id}", type="primary"):
                        with st.status(f"Loading {t.title}…", expanded=True) as status:
                            ui.audit("pack.load", f"{t.id}{' (replace)' if replace else ''}")
                            templates.load_template(t.id, wipe=replace, progress=st.write)
                            status.update(label="Ready", state="complete")
                        st.session_state.messages = []
                        st.session_state.mode = t.default_mode
                        st.session_state.pending_mode = "Employee" if t.default_mode == "employee" else "Customer"  # applied by Ask before its radio exists
                        ui.go("ask")
                else:
                    st.caption("The administrator can load this pack.")

    with st.container(border=True):
        st.markdown("### 📚 I have my own documents")
        st.markdown("Upload your policies, FAQs and manuals (PDF, DOCX, TXT, CSV). Add `Policy ID`, `Version`, `Effective date` and `Review by` lines to a document's header and answers can say which version applies – and warn when it expires.")
        if ui.can("documents"):
            if st.button("Add my documents →", key="own_docs"):
                ui.go("knowledge")
        else:
            st.caption("Sign in as the administrator to add documents.")

    st.subheader("How it works")
    c = st.columns(3)
    for col, (n, h, b) in zip(c, [("1", "Add documents", "Upload files or load a pack. Versions, dates and safety flags are detected automatically."),
                                  ("2", "People ask", "On your site, in the app or by API. English, Hindi and Hinglish; vague questions get a clarifying question."),
                                  ("3", "You stay in control", "See what's unanswered, fix gaps with owner-approved answers, audit every answer with a receipt.")]):
        col.markdown(f'<div class="pgl-step"><span class="n">{n}</span> <b>{esc(h)}</b><div class="pgl-muted">{esc(b)}</div></div>', unsafe_allow_html=True)

    st.subheader("Why you can trust the answers")
    c = st.columns(4)
    for col, (h, b) in zip(c, [("Verbatim quotes", "Checked word-for-word against the source."), ("Honest refusal", "Silent documents → “not in the documents”."),
                               ("Version-aware", "Old vs new policies are never mixed up."), ("Signed receipts", "Tamper-evident proof for every answer.")]):
        col.markdown(f'<div class="pgl-step"><b>{esc(h)}</b><div class="pgl-muted">{esc(b)}</div></div>', unsafe_allow_html=True)
    st.markdown(ribbon("info", "Everything is free right now.", "Advanced features are labelled PRO and are planned as paid later – see Plans for exactly what exists today and what is only planned."), unsafe_allow_html=True)
    if st.button("See what's included →", key="to_plans"):
        ui.go("plans")
