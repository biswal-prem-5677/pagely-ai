"""Admin pages: Knowledge, Health, Insights, Escalations."""
from __future__ import annotations

import json
import re
import tempfile
from pathlib import Path

import pandas as pd
import streamlit as st

from .. import analytics, approvals, authoring, compare, db, health, ingest, suggestions, templates
from ..config import settings
from ..embeddings import get_embedder
from . import common as ui
from .common import chip, check_row, esc, fmt_ts, pro_badge, ribbon

STATUS_ICON = {"pending_approval": "⏳", "ready": "✅", "failed": "❌", "embedding": "⏳", "extracting": "⏳", "queued": "⏳"}
VERSION_LABEL = {"current": "🟢 current", "superseded": "⛔ superseded", "undated": "⚪ undated"}
EXTS = ["pdf", "docx", "txt", "md", "csv"]


def _ingest_uploads(files, audience: str, replace_id: str | None = None) -> None:
    with st.status("Processing documents…", expanded=True) as status:
        for f in files:
            with tempfile.NamedTemporaryFile(delete=False, suffix=Path(f.name).suffix) as tmp:
                tmp.write(f.getbuffer())
            try:
                hold = settings().require_approval
                ingest.ingest_file(tmp.name, filename=f.name, audience=audience, replace_doc_id=replace_id, progress=lambda m, n=f.name: st.write(f"**{n}** – {m}"),
                                   hold_for_approval=hold, submitted_by=ui.actor())
                ui.audit("document.replace" if replace_id else "document.add", f"{f.name} ({audience}){' – awaiting approval' if hold else ''}")
                st.write(f"⏳ {f.name}: waiting for approval – nobody can see it yet" if hold else f"✅ {f.name} indexed")
            except ingest.DuplicateDocument as e:
                st.write(f"⚠️ {f.name}: {e}")
            except ingest.IngestError as e:
                st.write(f"❌ {f.name}: {e}")
            finally:
                Path(tmp.name).unlink(missing_ok=True)
        status.update(label="Done", state="complete")


def _faq_parts(doc: dict) -> tuple[str, str]:
    try:
        text = Path(doc["file_path"]).read_text(encoding="utf-8")
    except OSError:
        return doc["title"] or "", ""
    m = re.search(r"^Q:\s*(.*?)\nA:\s*(.*?)(?:\n\n|\Z)", text, re.S | re.M)
    return (m.group(1).strip(), m.group(2).strip()) if m else (doc["title"] or "", "")


# ============================================================================ Knowledge
def knowledge() -> None:
    if not ui.gate("documents"):
        return
    st.title("📚 Knowledge base")
    s = settings()
    if ui.auth_mode() == "open":
        st.markdown(ribbon("warn", "Sign-in is off (open mode).", "Anyone who can reach this app can manage it. Set ADMIN_PASSWORD, or create named users on the Users page, before exposing it."), unsafe_allow_html=True)
    elif ui.auth_mode() == "legacy":
        st.markdown(ribbon("info", "Shared-password mode.", "Create named users with roles and MFA on the Users page; the shared password stops working once the first user exists."), unsafe_allow_html=True)
    docs = db.list_documents()
    ready = [d for d in docs if d["processing_status"] == "ready"]
    m = st.columns(5)
    m[0].metric("Documents", len(docs))
    m[1].metric("Ready", len(ready))
    m[2].metric("Pages", sum(d["pages"] or 0 for d in ready))
    m[3].metric("Passages", sum(d["chunks"] or 0 for d in ready))
    m[4].metric("Owner answers", sum(1 for d in ready if d["kind"] == "faq"))

    queue = approvals.pending()
    labels = ["📄 Documents", "➕ Add files", "✍️ Write an answer", "🔁 Compare versions", "⚙️ Packs & maintenance"]
    if queue or s.require_approval:
        labels.append(f"✅ Approvals ({len(queue)})")
    tabs = st.tabs(labels)
    t_docs, t_add, t_write, t_cmp, t_more = tabs[:5]

    with t_docs:
        if not docs:
            st.markdown(ribbon("info", "Nothing indexed yet.", "Add files, write an answer, or load an industry pack from Home."), unsafe_allow_html=True)
        f1, f2 = st.columns([3, 1])
        needle = f1.text_input("Filter by name", placeholder="e.g. return policy", label_visibility="collapsed").lower().strip()
        aud_f = f2.selectbox("Audience", ["all", "customer", "internal", "both"], label_visibility="collapsed")
        for d in docs:
            if needle and needle not in (d["filename"] + " " + (d["title"] or "")).lower():
                continue
            if aud_f != "all" and d["audience"] != aud_f:
                continue
            flags = json.loads(d["flags"] or "[]")
            kind = "✍️ " if d["kind"] == "faq" else ""
            with st.expander(f"{STATUS_ICON.get(d['processing_status'], '❔')} {kind}{d['filename']} · {VERSION_LABEL.get(d['status'], d['status'])} · {d['audience']} · {d['pages'] or 0}p · {d['chunks'] or 0} passages{' · ⚠️' if flags else ''}"):
                st.caption(f"Title: {d['title'] or '-'} · family: {d['family'] or '-'} · version: {d['version'] or '-'} · effective: {d['effective_date'] or '-'} · "
                           f"valid until: {d['expiry_date'] or '-'} · review by: {d['review_by'] or '-'} · uploaded: {fmt_ts(d['uploaded_at'])}")
                if d["error"]:
                    st.error(d["error"])
                for fl in flags:
                    st.markdown(ribbon("bad" if fl["severity"] == "critical" else "warn", fl["code"].replace("_", " "), fl["detail"]), unsafe_allow_html=True)
                with db.connect() as c:
                    qs = [r["question"] for r in c.execute("SELECT question FROM suggestions WHERE doc_id=?", (d["id"],)).fetchall()]
                if qs:
                    st.markdown("**Suggested questions:** " + " · ".join(esc(q) for q in qs), unsafe_allow_html=True)
                a1, a2, a3 = st.columns([1, 2, 1])
                locked = d["processing_status"] == "ready" and not ui.can_publish_live()
                new_aud = a1.selectbox("Audience", ["customer", "internal", "both"], index=["customer", "internal", "both"].index(d["audience"]), key=f"aud_{d['id']}", disabled=locked)
                if locked:
                    st.caption("Approval is on: only an approver can delete this live document or change who sees it. You can still upload a replacement for approval.")
                if new_aud != d["audience"] and not locked:
                    ui.audit("document.audience", f"{d['filename']}: {d['audience']} -> {new_aud}")
                    db.update_document(d["id"], audience=new_aud)
                    db.bump_kb_version()
                    st.rerun()
                if d["kind"] != "faq":
                    rep = a2.file_uploader("Replace with a newer file", type=EXTS, key=f"rep_{d['id']}")
                    if rep and a2.button("Replace document", key=f"repb_{d['id']}"):
                        _ingest_uploads([rep], d["audience"], replace_id=d["id"])
                        st.rerun()
                confirm = a3.checkbox("Confirm delete", key=f"cd_{d['id']}")
                if a3.button("🗑 Delete", key=f"del_{d['id']}", disabled=not confirm or locked) and not locked:
                    ui.audit("document.delete", d["filename"])
                    ingest.delete_document(d["id"])
                    st.rerun()

    with t_add:
        files = st.file_uploader("PDF, DOCX, TXT, MD or CSV (FAQ sheets with question/answer columns)", type=EXTS, accept_multiple_files=True, key=f"uploader_{st.session_state.uploader_n}")
        audience = st.selectbox("Who may see these documents?", ["customer", "internal", "both"], help="'internal' documents are only searchable in Employee mode. A document can also declare 'Audience: internal' in its header.")
        st.markdown(ribbon("info", "Tip", "Put Policy ID, Version, Effective date, Valid until and Review by lines at the top of a policy. Versions are then ordered automatically and expiry is tracked."), unsafe_allow_html=True)
        if st.button("Index files", disabled=not files, type="primary"):
            _ingest_uploads(files, audience)
            st.session_state.uploader_n += 1
            st.rerun()

    with t_write:
        st.markdown("Write an answer yourself – it is stored as its own citable document with author and date, so the assistant can quote it. " + "")
        st.markdown(pro_badge(), unsafe_allow_html=True)
        if not ui.can("faq"):
            st.caption("Your role can view owner answers but not write them.")
        with st.form("faq_new", clear_on_submit=True):
            q = st.text_input("Question people ask")
            a = st.text_area("Your answer (facts only – this becomes a source)", height=120)
            c1, c2 = st.columns(2)
            aud = c1.selectbox("Audience", ["customer", "internal", "both"], key="faq_aud")
            author = c2.text_input("Approved by", value="Owner")
            if st.form_submit_button("Publish answer", type="primary"):
                try:
                    if not ui.can("faq"):
                        raise ingest.IngestError("Your role cannot publish owner answers.")
                    out = authoring.publish_answer(q, a, author=author, audience=aud, hold_for_approval=s.require_approval, submitted_by=ui.actor())
                    ui.audit("faq.publish", q[:120])
                    st.success("Submitted for approval." if out["pending"] else "Published. The assistant can now cite it.")
                except ingest.IngestError as e:
                    st.error(str(e))
        entries = authoring.faq_entries()
        st.subheader(f"Owner answers ({len(entries)})")
        for d in entries:
            q0, a0 = _faq_parts(d)
            waiting = d["processing_status"] == "pending_approval"
            with st.expander(f"✍️ {q0}{' · ⏳ waiting for approval' if waiting else ''}"):
                with st.form(f"faq_edit_{d['id']}"):
                    nq = st.text_input("Question", value=q0)
                    na = st.text_area("Answer", value=a0, height=100)
                    if st.form_submit_button("Save changes"):
                        try:
                            if not ui.can("faq"):
                                raise ingest.IngestError("Your role cannot edit owner answers.")
                            ingest.ingest_faq(nq, na, audience=d["audience"], replace_doc_id=d["id"], hold_for_approval=s.require_approval, submitted_by=ui.actor())
                            ui.audit("faq.edit", nq[:120])
                            st.rerun()
                        except ingest.IngestError as e:
                            st.error(str(e))
                if ui.can("faq") and (waiting or ui.can_publish_live()) and st.button("🗑 Delete this answer", key=f"faqdel_{d['id']}"):
                    ui.audit("faq.delete", q0[:120])
                    ingest.delete_document(d["id"])
                    st.rerun()

    with t_cmp:
        groups = compare.version_groups()
        st.markdown(pro_badge(), unsafe_allow_html=True)
        if len(ready) < 2:
            st.caption("Upload at least two documents to compare them.")
        else:
            options = {f"{d['filename']} (v{d['version'] or '?'}, {d['effective_date'] or 'undated'})": d["id"] for d in ready}
            labels = list(options)
            default = [f"{d['filename']} (v{d['version'] or '?'}, {d['effective_date'] or 'undated'})" for d in groups[0][-2:]] if groups else labels[:2]
            c1, c2 = st.columns(2)
            a = c1.selectbox("Document A", labels, index=labels.index(default[0]))
            b = c2.selectbox("Document B", labels, index=labels.index(default[-1]) if len(default) > 1 else min(1, len(labels) - 1))
            if st.button("Compare", type="primary") and options[a] != options[b]:
                with st.spinner("Comparing…"):
                    r = compare.compare_documents(options[a], options[b])
                st.markdown(f"**{r['old']['filename']}** (effective {r['old']['effective_date'] or 'unknown'}) → **{r['new']['filename']}** (effective {r['new']['effective_date'] or 'unknown'})")
                if r["engine"] != "offline" and r["summary"]:
                    st.info(r["summary"])
                _change_table(r)
                st.caption(f"Engine: {r['engine']}. Quotes are verified against the documents. People can also just ask “What changed?” in the chat.")

    with t_more:
        emb = get_embedder()
        st.caption(f"Active embedding model: `{emb.name}`. Vectors are re-computed automatically if you change the model.")
        c1, c2 = st.columns(2)
        if c1.button("Re-embed all documents"):
            with st.spinner("Re-embedding…"):
                n = ingest.reindex_all()
            st.success(f"Re-embedded {n} passages.")
        if c2.button("Regenerate suggested questions"):
            for d in ready:
                suggestions.generate_for_document(d["id"])
            st.success("Done.")
        st.markdown("**Industry packs** – add a pack's documents (and apply its branding and safety rules):")
        if not ui.can_publish_live():
            st.caption("Loading a pack changes answers immediately, so while approval is on it needs an approver.")
        for t in (templates.TEMPLATES.values() if ui.can_publish_live() else []):
            if st.button(f"{t.icon} Load “{t.title}”", key=f"kpack_{t.id}"):
                with st.status(f"Loading {t.title}…", expanded=True) as stt:
                    ui.audit("pack.load", t.id)
                    templates.load_template(t.id, progress=st.write)
                    stt.update(label="Ready", state="complete")
                st.rerun()

    if len(tabs) > 5:
        with tabs[5]:
            _approvals_tab(queue)


def _change_table(r: dict) -> None:
    if not r["changes"]:
        st.success("No differences found.")
        return
    st.dataframe(pd.DataFrame([{
        "Item": c.get("item", ""), "Previous": c.get("old", ""), "Current": c.get("new", ""), "Type": c.get("change_type", ""),
        "Changed figures": ", ".join(c.get("numbers_changed", [])),
        "Previous ref": f"{r['old']['filename']} p.{c['old_page']}" if c.get("old_page") else "", "Current ref": f"{r['new']['filename']} p.{c['new_page']}" if c.get("new_page") else "",
    } for c in r["changes"]]), hide_index=True)


def _approvals_tab(queue: list[dict]) -> None:
    st.markdown("Items here are **invisible to everyone asking questions** until approved. A replacement leaves the current version live until then.")
    if not queue:
        st.success("Nothing is waiting for approval.")
        return
    me, role, mode = ui.actor(), ui.current_role(), ui.auth_mode()
    for d in queue:
        old = db.get_document(d["replaced_from"]) if d["replaced_from"] else None
        with st.expander(f"⏳ {d['filename']} · from {d['submitted_by'] or 'unknown'}" + (f" · replaces {old['filename']}" if old else "")):
            st.caption(f"version: {d['version'] or '-'} · effective: {d['effective_date'] or '-'} · valid until: {d['expiry_date'] or '-'} · audience: {d['audience']} · {d['pages'] or 0}p")
            for fl in json.loads(d["flags"] or "[]"):
                st.markdown(ribbon("bad" if fl["severity"] == "critical" else "warn", fl["code"].replace("_", " "), fl["detail"]), unsafe_allow_html=True)
            st.text_area("What it says", compare.doc_text(d["id"])[:2000], height=180, disabled=True, key=f"prev_{d['id']}")
            if old and st.button("Show what changes", key=f"apdiff_{d['id']}"):
                _change_table(compare.compare_documents(old["id"], d["id"]))
            why = approvals.blocked_reason(d, me, role, mode)
            if why:
                st.caption(why)
            reason = st.text_input("Reason (recorded if you reject)", key=f"aprsn_{d['id']}")
            c1, c2 = st.columns(2)
            if c1.button("✅ Approve and publish", key=f"apok_{d['id']}", type="primary", disabled=bool(why)) and not why:
                try:
                    approvals.approve(d["id"], me, role, mode)
                    st.rerun()
                except approvals.ApprovalError as e:
                    st.error(str(e))
            may_reject = ui.can("approve") or d["submitted_by"] == me
            if c2.button("✖ Reject or withdraw", key=f"apno_{d['id']}", disabled=not may_reject) and may_reject:
                try:
                    approvals.reject(d["id"], me, role, reason)
                    st.rerun()
                except approvals.ApprovalError as e:
                    st.error(str(e))


# ============================================================================ Health
def health_page() -> None:
    if not ui.gate("health"):
        return
    st.title("🩺 Knowledge Health")
    st.markdown(pro_badge(), unsafe_allow_html=True)
    st.caption("Finds problems in your documents before customers do. Every finding names the document and shows the evidence.")
    ss = st.session_state
    if ss.health_report is None or st.button("Re-run health check"):
        with st.spinner("Auditing documents…"):
            ss.health_report = health.audit()
    rep = ss.health_report
    kind, label = {"healthy": ("ok", "Healthy"), "needs_attention": ("warn", "Needs attention"), "at_risk": ("bad", "At risk")}[rep.status]
    cnt = rep.counts()
    st.markdown(ribbon(kind, label, f"{cnt['critical']} critical · {cnt['warning']} warnings · {cnt['info']} notes · checked {rep.checked_on}"), unsafe_allow_html=True)
    st.caption(f"{rep.stats['documents']} documents · {rep.stats['versioned_families']} with multiple versions · {rep.stats['pages']} pages · {rep.stats['faq_entries']} owner answers")
    sev = st.radio("Show", ["All", "Critical", "Warnings", "Notes"], horizontal=True)
    want = {"All": None, "Critical": "critical", "Warnings": "warning", "Notes": "info"}[sev]
    shown = [i for i in rep.issues if want in (None, i.severity)]
    if not shown:
        st.success("Nothing to show here.")
    icon = {"critical": "🔴", "warning": "🟠", "info": "🔵"}
    for n, i in enumerate(shown):
        with st.expander(f"{icon[i.severity]} {i.title}" + (f" · {i.doc}" if i.doc else "")):
            st.markdown(i.detail)
            if i.action:
                st.markdown(f"**What to do:** {i.action}")
            for e in i.evidence:
                st.markdown(f'<div class="pgl-quote"><b>{esc(e["filename"])}</b>{" p." + str(e["page"]) if e.get("page") else ""}<br>{esc(e["quote"])}</div>', unsafe_allow_html=True)
            if i.code in ("knowledge_gap",):
                if st.button("Go to Insights →", key=f"hgap_{n}"):
                    ui.go("insights")
    with st.expander("How this is computed"):
        for sev_name, rule in health.RULES:
            st.markdown(f"**{sev_name.title()}** – {rule}")
        st.caption("Status: any critical → At risk; otherwise any warning → Needs attention; otherwise Healthy. Contradictions are candidates found by comparing similar sentences that carry different numbers – a prompt to review, not a verdict.")


# ============================================================================ Insights
def insights() -> None:
    if not ui.gate("insights"):
        return
    st.title("📊 Insights")
    ss = st.session_state
    ss.setdefault("fix_results", [])
    period = st.radio("Period", ["Last 7 days", "Last 30 days", "All time"], horizontal=True, index=2)
    days = {"Last 7 days": 7, "Last 30 days": 30, "All time": None}[period]
    s = analytics.summary(days)
    if s["empty"]:
        st.markdown(ribbon("info", "No questions yet.", "Ask something on the Ask page and come back."), unsafe_allow_html=True)
        return
    k = st.columns(6)
    k[0].metric("Questions", s["total"])
    k[1].metric("Conversations", s["conversations"])
    k[2].metric("Answered with evidence", s["answered"], f"{s['answer_rate']:.0%}")
    k[3].metric("Rated verified", f"{s['verified_rate']:.0%}" if s["verified_rate"] is not None else "-")
    k[4].metric("Unanswered gaps", s["refused"], f"{s['resolved_gaps']} fixed", delta_color="off")
    k[5].metric("Escalated", s["escalated"], f"{s['open_tickets']} open", delta_color="off")

    st.subheader("Knowledge gaps")
    st.markdown(pro_badge() + chip("write the answer → it becomes a citable source"), unsafe_allow_html=True)
    gaps = authoring.unresolved_gaps(10)
    if not gaps:
        st.success("Every question asked so far was covered by the documents (or has been fixed).")
    for n, g in enumerate(gaps):
        with st.expander(f"❓ “{g['example']}” · asked {g['count']}×"):
            if not ui.can("faq"):
                st.caption("Your role can see this gap but not publish an answer.")
                continue
            with st.form(f"gap_{n}"):
                ans = st.text_area("Your answer (facts only – this becomes a source)", height=100, key=f"gapans_{n}")
                c1, c2 = st.columns(2)
                aud = c1.selectbox("Audience", ["customer", "internal", "both"], key=f"gapaud_{n}")
                author = c2.text_input("Approved by", value="Owner", key=f"gapby_{n}")
                if st.form_submit_button("Publish and re-test", type="primary"):
                    try:
                        out = authoring.publish_answer(g["example"], ans, author=author, audience=aud, query_ids=g["ids"],
                                                       hold_for_approval=settings().require_approval, submitted_by=ui.actor())
                        ui.audit("faq.publish", f"gap: {g['example'][:100]}")
                        if out["pending"]:
                            st.success("Submitted for approval – this gap closes when the answer goes live.")
                        else:
                            fixed = authoring.verify_fix(g["example"])
                            ss.fix_results.insert(0, {"q": g["example"], "status": fixed.status, "cites": [c.filename for c in fixed.citations], "text": fixed.text})
                            st.rerun()
                    except ingest.IngestError as e:
                        st.error(str(e))
    if ss.fix_results:
        st.markdown("**Recently fixed (re-tested just now)**")
        for r in ss.fix_results[:5]:
            ok = r["status"] in ("answered", "partial", "conflict") and any(c.startswith("faq-") for c in r["cites"])
            st.markdown(ribbon("ok" if ok else "warn", ("Now answered: " if ok else "Check this one: ") + r["q"], ", ".join(r["cites"]) or r["status"]), unsafe_allow_html=True)

    left, right = st.columns(2)
    with left:
        st.subheader("Top questions")
        st.dataframe(s["top_questions"][["example", "count", "last_status"]].rename(columns={"example": "Question", "count": "Asked", "last_status": "Last outcome"}), hide_index=True)
        st.subheader("Document usage")
        if len(s["doc_usage"]):
            st.bar_chart(s["doc_usage"].set_index("document"))
        else:
            st.caption("No citations yet.")
    with right:
        st.subheader("Outcome mix")
        st.bar_chart(pd.Series(s["status_counts"], name="questions"))
        m = st.columns(3)
        m[0].metric("Latency p50", f"{s['latency_p50']:.0f} ms" if s["latency_p50"] is not None else "-")
        m[1].metric("Latency p95", f"{s['latency_p95']:.0f} ms" if s["latency_p95"] is not None else "-")
        m[2].metric("Feedback 👍/👎", f"{s['thumbs_up']}/{s['thumbs_down']}")
        st.caption(f"Clarifying questions asked: {s['clarified']} · safety-guard refusals: {s['guarded']} · conflicts flagged: {s['conflicts']}")
    st.subheader("Questions per day")
    st.line_chart(s["daily"].set_index("date"))
    st.download_button("Download query log (CSV)", analytics.load_queries(days).drop(columns=["key"], errors="ignore").to_csv(index=False), "query_log.csv", "text/csv")


# ============================================================================ Escalations
def tickets() -> None:
    if not ui.gate("tickets"):
        return
    st.title("🎫 Escalations")
    flt = st.selectbox("Show", ["all", "open", "in_progress", "resolved"])
    rows = db.list_tickets(None if flt == "all" else flt)
    if not rows:
        st.markdown(ribbon("info", "No tickets."), unsafe_allow_html=True)
        return
    for t in rows:
        icon = {"open": "🔴", "in_progress": "🟠", "resolved": "🟢"}.get(t["status"], "")
        with st.expander(f"{icon} {t['id']} · {t['subject']} · {fmt_ts(t['created_at'])}" + (" · ⚠️ high" if t["priority"] == "high" else "")):
            st.caption(f"From: {t['name'] or 'anonymous'} · Contact: {t['contact'] or '-'}")
            st.text(t["summary"])
            if st.toggle("Show transcript", key=f"tt_{t['id']}"):   # (an expander here would be nested – Streamlit forbids that)
                for m in json.loads(t["transcript"] or "[]"):
                    st.markdown(f"**{m['role'].title()}:** {m['content']}")
            status = st.selectbox("Status", ["open", "in_progress", "resolved"], index=["open", "in_progress", "resolved"].index(t["status"]), key=f"ts_{t['id']}")
            note = st.text_area("Resolution note", value=t["resolution_note"] or "", key=f"tn_{t['id']}", height=70)
            if st.button("Save", key=f"tb_{t['id']}"):
                ui.audit("ticket.update", f"{t['id']} -> {status}")
                db.update_ticket(t["id"], status, note)
                st.rerun()
