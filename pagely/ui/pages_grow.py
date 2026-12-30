"""Growth & configuration pages: Embed & API, Settings, Plans."""
from __future__ import annotations

import os
import time

import pandas as pd
import streamlit as st

from .. import apikeys, auth, config, dataio, features, llm as llm_mod, receipts
from ..config import settings
from ..embeddings import get_embedder
from . import common as ui
from .common import chip, esc, fmt_ts, pro_badge, ribbon


# ============================================================================ Embed & API
def embed() -> None:
    if not ui.gate("keys"):
        return
    st.title("🔌 Embed & API")
    s = settings()
    st.markdown(pro_badge(), unsafe_allow_html=True)
    st.markdown("Put the assistant on your website with one line, or call it from your own software. Customer keys can never see internal documents.")
    t1, t2, t3, t4 = st.tabs(["1 · Run the API", "2 · Keys", "3 · Add to your site", "4 · API reference"])

    with t1:
        st.markdown("The widget and API are served by a small standalone server that shares this app's database:")
        st.code("python -m pagely.server --host 0.0.0.0 --port 8787\n# or:  docker compose up", language="bash")
        st.markdown("It must be reachable by your visitors' browsers (put it behind HTTPS). Streamlit Community Cloud can't host it – use Docker on any small server.")
        origins = s.allowed_origins
        if origins.strip() == "*":
            st.markdown(ribbon("warn", "ALLOWED_ORIGINS is “*”", "Fine for testing. In production set ALLOWED_ORIGINS=https://yourshop.com so only your site can call the API from a browser."), unsafe_allow_html=True)
        else:
            st.markdown(ribbon("ok", "Browser access is restricted", origins), unsafe_allow_html=True)
        st.caption(f"Rate limit: {s.rate_limit_per_min} requests per minute per key (RATE_LIMIT_PER_MIN).")

    with t2:
        with st.form("newkey", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Key name", placeholder="Website widget")
            scope = c2.selectbox("Scope", ["customer", "employee"], help="customer: public documents only. employee: also internal documents – keep it server-side, never put it in a web page.")
            if st.form_submit_button("Create key", type="primary"):
                _, secret = apikeys.create_key(name or "key", scope)
                ui.audit("apikey.create", f"{(name or 'key')[:60]} ({scope})")
                st.session_state["new_key"] = secret
        if st.session_state.get("new_key"):
            st.markdown(ribbon("warn", "Copy this key now.", "It is shown once and only its hash is stored."), unsafe_allow_html=True)
            st.code(st.session_state["new_key"])
            if st.button("I've copied it"):
                st.session_state["new_key"] = None
                st.rerun()
        keys = apikeys.list_keys()
        st.subheader(f"Keys ({len(keys)})")
        for k in keys:
            c = st.columns([3, 2, 3, 2])
            c[0].markdown(f"**{esc(k['name'])}** `{k['prefix']}…`" + (" · revoked" if k["revoked"] else ""))
            c[1].markdown(chip(k["scope"], "info" if k["scope"] == "customer" else "warn"), unsafe_allow_html=True)
            c[2].caption(f"created {fmt_ts(k['created_at'])} · last used {fmt_ts(k['last_used'])}")
            if not k["revoked"] and c[3].button("Revoke", key=f"rev_{k['id']}"):
                ui.audit("apikey.revoke", k["name"])
                apikeys.revoke(k["id"])
                st.rerun()

    with t3:
        host = st.text_input("Where your API server is reachable", value=os.getenv("PUBLIC_API_URL", "http://localhost:8787")).rstrip("/")
        key = st.text_input("Your customer key (not stored)", placeholder="pgl_…")
        c1, c2, c3 = st.columns(3)
        color = c1.color_picker("Colour", value=s.brand_color)
        pos = c2.radio("Position", ["right", "left"], horizontal=True)
        auto = c3.toggle("Open automatically", value=False)
        title = st.text_input("Title (optional)", placeholder=s.assistant_name)
        attrs = [f'src="{esc(host)}/widget.js"', f'data-key="{esc(key or "pgl_YOUR_KEY")}"']
        if color.lower() != s.brand_color.lower():
            attrs.append(f'data-color="{esc(color)}"')
        if pos == "left":
            attrs.append('data-position="left"')
        if title:
            attrs.append(f'data-title="{esc(title)}"')
        if auto:
            attrs.append('data-open="true"')
        snippet = "<script " + " ".join(attrs) + " async></script>"
        st.markdown("Paste this before `</body>` on any page:")
        st.code(snippet, language="html")
        if key:
            st.markdown(f"[Open a live demo page]({host}/widget-demo?key={key}) – works once the API server is running.")
        st.caption("The widget is isolated in a Shadow DOM, renders all server text as plain text (no HTML injection), and shows the trust badge, sources, receipt link, feedback and human handoff.")

    with t4:
        st.code('curl -X POST http://localhost:8787/v1/ask \\\n  -H "Authorization: Bearer pgl_YOUR_KEY" -H "Content-Type: application/json" \\\n'
                '  -d \'{"question": "What is the return window?", "as_of": "2025-06-15"}\'', language="bash")
        st.dataframe(pd.DataFrame([
            ("POST", "/v1/ask", "question, history?, session_id?, as_of?, mode? (employee keys only)", "answer with citations, trust checks, receipt id"),
            ("POST", "/v1/feedback", "query_id, value (1 or -1)", "ok"),
            ("POST", "/v1/escalate", "question, name?, contact?, note?, query_id?", "ticket id"),
            ("GET", "/v1/config", "–", "branding for the widget"),
            ("GET", "/v1/suggestions", "–", "starter questions"),
            ("GET", "/v1/receipts/<id>", "–", "receipt + verification"),
            ("GET", "/v1/documents", "–", "document list (employee keys)"),
            ("GET", "/r/<id>", "–", "public, printable receipt page"),
        ], columns=["Method", "Path", "Body", "Returns"]), hide_index=True)


# ============================================================================ Settings
def settings_page() -> None:
    if not ui.gate("settings"):
        return
    st.title("⚙️ Settings")
    s = settings()
    t1, t2, t3, t4, t5 = st.tabs(["🎨 Branding", "🔐 Safety & privacy", "🛡️ Verification", "💾 Data", "🧠 Engine"])

    with t1:
        with st.form("brand"):
            name = st.text_input("Business name", value=s.business_name)
            aname = st.text_input("Assistant name", value=s.assistant_name)
            welcome = st.text_area("Welcome message", value=s.welcome_message, height=80, placeholder=f"Hi! Ask me anything about {s.business_name}.")
            c1, c2 = st.columns(2)
            email = c1.text_input("Support email", value=s.support_email)
            hours = c2.text_input("Support hours", value=s.support_hours)
            c3, c4 = st.columns(2)
            color = c3.color_picker("Brand colour", value=s.brand_color if s.brand_color.startswith("#") else "#4f46e5")
            mode = c4.radio("Default audience", ["customer", "employee"], index=0 if s.default_mode == "customer" else 1, horizontal=True)
            if st.form_submit_button("Save branding", type="primary"):
                ui.audit("settings.update", "branding")
                config.save_settings({"business_name": name, "assistant_name": aname, "welcome_message": welcome, "support_email": email, "support_hours": hours, "brand_color": color, "default_mode": mode})
                st.success("Saved.")
                st.rerun()

    with t2:
        with st.form("safety"):
            g = st.selectbox("Domain safety rule", ["none", "medical – administrative help only, refuse medical advice"], index=1 if s.guardrail == "medical" else 0)
            rl = st.toggle("Mask personal data in logs and receipts", value=s.redact_logs)
            rm = st.toggle("Mask personal data before it reaches the AI model", value=s.redact_llm)
            ret = st.number_input("Delete query logs and receipts older than (days, 0 = keep)", min_value=0, value=int(s.retention_days), step=30)
            cap = st.number_input("Daily question limit across all visitors (0 = unlimited) – protects your AI bill", min_value=0, value=int(s.daily_question_cap), step=50)
            appr = st.toggle("Require approval before new documents and owner answers go live", value=s.require_approval,
                             help="They wait for an admin other than the submitter. Deleting or re-targeting live documents then needs an approver too.")
            st.caption("Masks emails, phone numbers, card numbers and ID numbers. Receipt retention keeps the receipt chain verifiable.")
            if st.form_submit_button("Save", type="primary"):
                ui.audit("settings.update", "safety and privacy")
                config.save_settings({"guardrail": "medical" if g.startswith("medical") else "", "redact_logs": rl, "redact_llm": rm, "retention_days": int(ret), "daily_question_cap": int(cap), "require_approval": appr})
                st.success("Saved.")
                st.rerun()

    with t3:
        with st.form("verify"):
            v2 = st.toggle("Independent second-pass check on every answer (one extra model call)", value=s.verify_with_llm, disabled=not ui.engine_summary()["llm_on"])
            strict = st.toggle("Strict mode: withhold answers that fail an evidence check", value=s.strict_verification)
            rd = st.number_input("Flag documents not reviewed for (days)", min_value=1, value=max(1, int(s.review_days)), step=30)
            if st.form_submit_button("Save", type="primary"):
                ui.audit("settings.update", "verification")
                config.save_settings({"verify_with_llm": v2, "strict_verification": strict, "review_days": int(rd)})
                st.success("Saved.")
                st.rerun()
        st.caption("Strict mode trades some answers for certainty: anything that cannot be verified is replaced by an honest refusal and a way to reach a human.")

    with t4:
        if not ui.can("data"):
            st.caption("Export, retention and wipe need the “data” permission (admins).")
            ok, n, msg = receipts.verify_chain()
            st.caption(f"Receipt log: {msg}")
        else:
            st.markdown("**Export everything** – documents, logs, tickets, signed receipts, users and audit log (no passwords, hashes or keys).")
            if st.button("Prepare export"):
                ui.audit("data.export")
                st.session_state["export_blob"] = dataio.export_zip()
            if st.session_state.get("export_blob"):
                st.download_button("Download pagely-export.zip", st.session_state["export_blob"], file_name="pagely-export.zip", mime="application/zip")
            st.divider()
            days = st.number_input("Delete logs and receipts older than (days)", min_value=1, value=90)
            if st.button("Delete old logs now"):
                ui.audit("data.purge", f"older than {int(days)} days")
                st.success(f"Deleted: {dataio.purge_older_than(int(days))}")
            ok, n, msg = receipts.verify_chain()
            st.caption(f"Receipt log: {msg}")
            st.divider()
            st.markdown("**Danger zone**")
            confirm = st.text_input("Type DELETE to wipe documents, logs, tickets and receipts")
            if st.button("Wipe workspace", disabled=confirm != "DELETE"):
                ui.audit("data.wipe")
                dataio.wipe_workspace()
                st.session_state.messages = []
                st.success("Workspace wiped.")
                st.rerun()

    with t5:
        eng = ui.engine_summary()
        signer = receipts.get_signer()
        st.markdown(chip(f"LLM: {eng['llm']}", "ok" if eng["llm_on"] else "warn") + chip(f"Embeddings: {eng['embedder']}", "ok" if eng["semantic"] else "warn")
                    + chip(f"Receipts: {signer.alg}"), unsafe_allow_html=True)
        if not eng["llm_on"]:
            st.markdown(ribbon("warn", "No LLM key.", "Answers are extracted passages. Set GEMINI_API_KEY (or OPENAI_BASE_URL + OPENAI_MODEL) in .env for synthesised answers."), unsafe_allow_html=True)
        if not eng["semantic"]:
            st.markdown(ribbon("warn", "Lexical embeddings.", "Install sentence-transformers for semantic and Hindi search."), unsafe_allow_html=True)
        b1, b2 = st.columns(2)
        if b1.button("Test LLM connection"):
            with st.spinner("Contacting the model…"):
                r = llm_mod.test_connection(llm_mod.get_llm())
            detail = r["message"] + (f" · {r['model']} · {r['latency_ms']} ms" if r["ok"] else "")
            st.markdown(ribbon("ok" if r["ok"] else "bad", "LLM reachable" if r["ok"] else "LLM problem", detail), unsafe_allow_html=True)
        if b2.button("Test embeddings"):
            with st.spinner("Encoding a test sentence…"):
                emb, t0 = get_embedder(), time.time()
                dims = emb.encode(["connection test"]).shape[1]
            st.markdown(ribbon("ok", "Embeddings working", f"{emb.name} · {dims} dimensions · {int((time.time() - t0) * 1000)} ms"), unsafe_allow_html=True)
        st.caption(f"Relevance threshold: {s.min_dense or 'embedder default'} · reranker: {s.reranker or 'off'} · top-k: {s.top_k}. Measure the threshold with `python scripts/calibrate.py` and set MIN_DENSE in .env. These engine settings come from the environment, not this page.")


# ============================================================================ Plans
def plans() -> None:
    st.title("💎 Plans & what's included")
    st.markdown(ribbon("ok", "Everything that is live today is free.", "Tiers show how features are planned to be packaged later. Prices are not decided, and nothing is locked."), unsafe_allow_html=True)
    live = [f for f in features.FEATURES if f.status == "live"]
    planned = [f for f in features.FEATURES if f.status == "planned"]
    c = st.columns(3)
    c[0].metric("Live features", len(live))
    c[1].metric("Planned (not available yet)", len(planned))
    c[2].metric("Backed by an automated test", sum(1 for f in live if f.tests))
    st.caption("Every live feature below names the automated tests that prove it. Planned features make no claims and are not available.")
    for tier, (title, desc) in features.TIERS.items():
        items = features.by_tier()[tier]
        if not items:
            continue
        st.subheader(f"{title}")
        st.caption(desc + (" · free now" if any(f.status == 'live' for f in items) else ""))
        for f in items:
            with st.container(border=True):
                head = f"**{f.name}**  " + (chip("Live · free now", "ok") if f.status == "live" else chip("Planned · not available yet", "warn"))
                if f.tier != "core":
                    head += chip(f"{title} tier (planned)")
                st.markdown(head, unsafe_allow_html=True)
                st.markdown(f.summary)
                if f.where:
                    st.caption(f"Where: {f.where}")
                if f.tests:
                    with st.expander(f"Verified by {len(f.tests)} test(s)"):
                        for t in f.tests:
                            st.code(t, language="text")
    st.subheader("Questions")
    with st.expander("Is anything locked today?"):
        st.write("No. The tier labels are informational: feature gating is switched off in the code (`ENFORCE_TIERS = False`) and there is no billing.")
    with st.expander("Why are some features marked “planned”?"):
        st.write("Because they don't exist yet. This page is generated from the same registry that the tests check, so it can't list a live feature without a test for it.")


# ============================================================================ Users + audit log
def _mfa_setup(username: str, secret: str, key: str, actor_name: str) -> None:
    info = auth.mfa_setup_info(username, secret, settings().assistant_name)
    st.markdown("Add this key to an authenticator app (Google or Microsoft Authenticator, Aegis, 1Password…), then enter the 6-digit code to confirm:")
    st.code(info["secret"])
    st.caption("Or open this link on the phone that has the app:")
    st.code(info["uri"])
    with st.form(f"mfaconf_{key}", clear_on_submit=True):
        code = st.text_input("6-digit code", max_chars=7)
        if st.form_submit_button("Confirm and turn MFA on", type="primary"):
            if auth.confirm_mfa(username, code, actor=actor_name):
                st.rerun()
            st.error("That code didn't match. Check the phone's clock and try the next code.")


def users_page() -> None:
    if not ui.gate("users"):
        return
    st.title("👥 Users and audit log")
    me, mode = ui.actor(), ui.auth_mode()
    if mode == "open":
        st.markdown(ribbon("warn", "Sign-in is off (open mode).", "Create the first admin below to switch on sign-in with roles and MFA. From then on everyone must sign in."), unsafe_allow_html=True)
    elif mode == "legacy":
        st.markdown(ribbon("info", "Shared-password mode.", "Creating the first named admin switches to accounts: the shared password stops working at that moment, so note the new password first."), unsafe_allow_html=True)
    t_users, t_audit = st.tabs(["Users", "Audit log"])
    with t_users:
        st.caption(" · ".join(f"{r}: {auth.ROLE_HELP[r]}" for r in auth.ROLES))
        with st.form("new_user", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Username")
            role = c2.selectbox("Role", list(auth.ROLES))
            pw = st.text_input("Initial password (at least 10 characters)", type="password")
            if st.form_submit_button("Create user", type="primary"):
                try:
                    u = auth.create_user(name, pw, role, actor=me)
                    st.success(f"Created {u['username']} ({role}). Ask them to turn on MFA under My account.")
                except auth.AuthError as e:
                    st.error(str(e))
        for u in auth.list_users():
            n = u["username"]
            flags = (" · MFA on" if u["mfa"] else " · MFA off") + (" · locked" if u["locked"] else "") + (" · disabled" if u["disabled"] else "")
            with st.expander(f"{'⚪' if u['disabled'] else '🟢'} {n} · {u['role']}{flags}"):
                st.caption(f"last sign-in: {fmt_ts(u['last_login'])}")
                new_role = st.selectbox("Role", list(auth.ROLES), index=list(auth.ROLES).index(u["role"]), key=f"role_{n}")
                if new_role != u["role"] and st.button("Change role", key=f"chrole_{n}"):
                    try:
                        auth.set_role(n, new_role, actor=me)
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
                with st.form(f"pw_{n}", clear_on_submit=True):
                    npw = st.text_input("New password", type="password")
                    if st.form_submit_button("Reset password"):
                        try:
                            auth.reset_password(n, npw, actor=me)
                            st.success("Password reset and any lock cleared.")
                        except auth.AuthError as e:
                            st.error(str(e))
                pending = auth.pending_mfa_secret(n)
                if u["mfa"]:
                    if st.button("Turn MFA off for this user", key=f"mfaoff_{n}"):
                        auth.disable_mfa(n, actor=me)
                        st.rerun()
                elif pending:
                    _mfa_setup(n, pending, f"u_{n}", me)
                elif st.button("Set up MFA", key=f"mfaon_{n}"):
                    auth.enroll_mfa(n, actor=me)
                    st.rerun()
                d1, d2 = st.columns(2)
                if d1.button("Enable account" if u["disabled"] else "Disable account", key=f"udis_{n}"):
                    try:
                        auth.set_disabled(n, not u["disabled"], actor=me)
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
                sure = d2.checkbox("Confirm delete", key=f"cdel_u_{n}")
                if d2.button("Delete user", key=f"udel_{n}", disabled=not sure):
                    try:
                        auth.delete_user(n, actor=me)
                        st.rerun()
                    except auth.AuthError as e:
                        st.error(str(e))
    with t_audit:
        rows = auth.list_audit(500)
        who = st.selectbox("Who", ["all"] + sorted({r["actor"] for r in rows}))
        rows = [r for r in rows if who in ("all", r["actor"])]
        df = pd.DataFrame([{"time": fmt_ts(r["ts"]), "who": r["actor"], "role": r["role"] or "", "action": r["action"], "detail": r["detail"], "ip": r["ip"]} for r in rows])
        st.dataframe(df, hide_index=True)
        st.download_button("Download audit log (CSV)", df.to_csv(index=False), "audit_log.csv", "text/csv")
        st.caption("Sign-ins, failed sign-ins, user and role changes, document, answer, settings, key and data actions. Secrets are never recorded.")


# ============================================================================ My account
def account_page() -> None:
    u = ui.current_user()
    if ui.auth_mode() != "accounts" or not u:
        if ui.current_role() is None:
            ui.login_form()
            return
        st.title("👤 My account")
        st.markdown(ribbon("info", "Named accounts are not enabled.", "An admin can create users on the Users page; each person then manages their own password and MFA here."), unsafe_allow_html=True)
        return
    name = u["username"]
    me = next((x for x in auth.list_users() if x["username"] == name), None)
    if me is None:                                   # the account was deleted while this session was open
        ui.sign_out()
        st.rerun()
    st.title("👤 My account")
    st.markdown(f"Signed in as **{name}** · role **{me['role']}**")
    t_pw, t_mfa = st.tabs(["Password", "Two-step sign-in (MFA)"])
    with t_pw:
        with st.form("chpw", clear_on_submit=True):
            old = st.text_input("Current password", type="password")
            new = st.text_input("New password (at least 10 characters)", type="password")
            again = st.text_input("New password again", type="password")
            if st.form_submit_button("Change password", type="primary"):
                if new != again:
                    st.error("The two new passwords differ.")
                else:
                    try:
                        auth.change_password(name, old, new)
                        st.success("Password changed.")
                    except auth.AuthError as e:
                        st.error(str(e))
    with t_mfa:
        pending = auth.pending_mfa_secret(name)
        if me["mfa"]:
            st.markdown(ribbon("ok", "MFA is on.", "You need a code from your authenticator app to sign in."), unsafe_allow_html=True)
            with st.form("mfaoff"):
                pw = st.text_input("Current password", type="password")
                if st.form_submit_button("Turn MFA off"):
                    if auth.verify_user_password(name, pw):
                        auth.disable_mfa(name, actor=name)
                        st.rerun()
                    st.error("That password is not correct.")
        elif pending:
            _mfa_setup(name, pending, "me", name)
        else:
            st.markdown(ribbon("warn", "MFA is off.", "Turn it on so a stolen password alone cannot sign in as you."), unsafe_allow_html=True)
            if st.button("Set up an authenticator app", key="mymfa_on", type="primary"):
                auth.enroll_mfa(name, actor=name)
                st.rerun()
    if st.button("Sign out", key="signout_btn"):
        ui.sign_out()
        st.rerun()
