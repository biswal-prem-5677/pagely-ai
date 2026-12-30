"""Shared UI foundation: design system (CSS + HTML helpers), session state, admin gate, navigation helpers.

Rule: every dynamic string that goes into raw HTML passes through esc(). Streamlit's own markdown rendering is used
for everything else (it does not execute HTML).
"""
from __future__ import annotations

import hmac
import html
import time
import uuid

import streamlit as st

from .. import auth, db
from ..config import settings
from ..ratelimit import limiter

PAGES: dict = {}   # name -> st.Page, filled in by app.py so pages can switch to each other


def esc(x) -> str:
    return html.escape(str(x if x is not None else ""), quote=True)


def _rgb(hex_color: str) -> tuple[int, int, int]:
    h = hex_color.lstrip("#")
    if len(h) != 6:
        h = "4f46e5"
    try:
        return int(h[0:2], 16), int(h[2:4], 16), int(h[4:6], 16)
    except ValueError:
        return 79, 70, 229


def shade(hex_color: str, factor: float) -> str:
    """factor<0 darkens, >0 lightens (towards white)."""
    r, g, b = _rgb(hex_color)
    t = 0 if factor < 0 else 255
    f = abs(factor)
    return "#%02x%02x%02x" % tuple(int(c + (t - c) * f) for c in (r, g, b))


def on_color(hex_color: str) -> str:
    r, g, b = _rgb(hex_color)
    return "#111827" if (0.299 * r + 0.587 * g + 0.114 * b) > 170 else "#ffffff"


CSS = """
:root{--pgl-a:__A__;--pgl-b:__B__;--pgl-on:__ON__;--pgl-line:rgba(128,128,128,.28);--pgl-soft:rgba(128,128,128,.08)}
div.block-container{padding-top:2.2rem;max-width:1180px}
.pgl-hero{background:linear-gradient(135deg,var(--pgl-a),var(--pgl-b));color:var(--pgl-on);border-radius:20px;padding:2.2rem 2.2rem 2rem;margin-bottom:1.1rem}
.pgl-hero h1{color:var(--pgl-on);font-size:2.1rem;line-height:1.2;margin:0 0 .6rem;padding:0}
.pgl-hero p{font-size:1.08rem;margin:0;opacity:.95;max-width:46rem}
.pgl-eyebrow{font-size:.78rem;letter-spacing:.08em;text-transform:uppercase;font-weight:700;opacity:.85;margin-bottom:.5rem}
.pgl-ribbon{border-radius:10px;padding:.55rem .8rem;margin:.1rem 0 .6rem;border-left:5px solid var(--c);background:var(--bg);line-height:1.4}
.pgl-ribbon b{margin-right:.4rem}.pgl-ribbon span{opacity:.92}
.pgl-ok{--c:#16a34a;--bg:rgba(22,163,74,.12)}.pgl-warn{--c:#d97706;--bg:rgba(217,119,6,.13)}
.pgl-bad{--c:#dc2626;--bg:rgba(220,38,38,.12)}.pgl-info{--c:#2563eb;--bg:rgba(37,99,235,.11)}.pgl-mute{--c:#6b7280;--bg:rgba(107,114,128,.12)}
.pgl-chip{display:inline-block;border:1px solid var(--pgl-line);border-radius:999px;padding:.12rem .6rem;font-size:.78rem;margin:0 .35rem .3rem 0;background:var(--pgl-soft)}
.pgl-chip.pgl-ok,.pgl-chip.pgl-warn,.pgl-chip.pgl-bad,.pgl-chip.pgl-info{border-color:var(--c);background:var(--bg)}
.pgl-pro{border-color:var(--pgl-a);color:var(--pgl-a);font-weight:700}
.pgl-muted{opacity:.72;font-size:.88rem}
.pgl-step{border:1px solid var(--pgl-line);border-radius:14px;padding:1rem;height:100%}
.pgl-step .n{display:inline-flex;width:1.7rem;height:1.7rem;border-radius:50%;background:var(--pgl-a);color:var(--pgl-on);align-items:center;justify-content:center;font-weight:700;margin-bottom:.4rem}
.pgl-check{display:flex;gap:.5rem;align-items:flex-start;margin:.15rem 0}
.pgl-kpi{border:1px solid var(--pgl-line);border-radius:14px;padding:.8rem 1rem}
.pgl-quote{border-left:3px solid var(--pgl-a);padding:.3rem .8rem;margin:.3rem 0;background:var(--pgl-soft);border-radius:0 8px 8px 0}
@media (max-width:640px){.pgl-hero{padding:1.4rem}.pgl-hero h1{font-size:1.5rem}}
"""


def inject_css() -> None:
    s = settings()
    css = CSS.replace("__A__", s.brand_color if s.brand_color.startswith("#") else "#4f46e5").replace("__B__", shade(s.brand_color, -0.45)).replace("__ON__", on_color(s.brand_color))
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)


# ------------------------------------------------------------------ HTML helpers
def ribbon(kind: str, title: str, body: str = "") -> str:
    return f'<div class="pgl-ribbon pgl-{esc(kind)}"><b>{esc(title)}</b><span>{esc(body)}</span></div>'


def chip(text: str, kind: str = "") -> str:
    return f'<span class="pgl-chip pgl-{esc(kind)}">{esc(text)}</span>' if kind else f'<span class="pgl-chip">{esc(text)}</span>'


def hero(eyebrow: str, title: str, subtitle: str) -> str:
    return f'<div class="pgl-hero"><div class="pgl-eyebrow">{esc(eyebrow)}</div><h1>{esc(title)}</h1><p>{esc(subtitle)}</p></div>'


def pro_badge() -> str:
    return chip("PRO · free during launch", "")\
        .replace('class="pgl-chip"', 'class="pgl-chip pgl-pro"')


def check_row(status: str, label: str, detail: str = "") -> str:
    icon = {"pass": "✅", "warn": "⚠️", "fail": "❌", "info": "ℹ️", "na": "➖"}.get(status, "•")
    d = f' <span class="pgl-muted">– {esc(detail)}</span>' if detail else ""
    return f'<div class="pgl-check"><span>{icon}</span><span><b>{esc(label)}</b>{d}</span></div>'


# ------------------------------------------------------------------ state + auth
def init_state() -> None:
    ss = st.session_state
    ss.setdefault("session_id", uuid.uuid4().hex[:10])
    ss.setdefault("messages", [])
    ss.setdefault("mode", settings().default_mode if settings().default_mode in ("customer", "employee") else "customer")
    ss.setdefault("admin_ok", False)
    ss.setdefault("employee_ok", False)
    ss.setdefault("pending_question", None)
    ss.setdefault("feedback", {})
    ss.setdefault("tickets_made", {})
    ss.setdefault("uploader_n", 0)
    ss.setdefault("health_report", None)


def auth_mode() -> str:
    """open: no sign-in (local development) · legacy: one shared ADMIN_PASSWORD, no named users · accounts: named users with roles"""
    if auth.has_users():
        return "accounts"
    return "legacy" if settings().admin_password else "open"


def current_user() -> dict | None:
    return st.session_state.get("user")


def current_role() -> str | None:
    mode = auth_mode()
    if mode == "open":
        return "admin"
    if mode == "accounts":
        u = current_user()
        return u["role"] if u else None
    return "admin" if st.session_state.get("admin_ok") else None      # legacy: only the sign-in flag counts


def can(perm: str) -> bool:
    return auth.can(current_role(), perm)


def can_publish_live() -> bool:
    """With approval on, only approvers may change what readers see at once (delete or re-target live documents, load packs)."""
    return can("approve") or not settings().require_approval


def is_staff() -> bool:
    return current_role() is not None


def is_admin() -> bool:
    return current_role() == "admin"


def actor() -> str:
    u = current_user()
    return u["username"] if u else ("legacy-admin" if st.session_state.get("admin_ok") else "open-mode")


def audit(action: str, detail: str = "") -> None:
    """Record a sensitive action against the signed-in user (never pass secrets in `detail`)."""
    auth.audit(actor(), current_role(), action, detail)


def sign_out() -> None:
    if is_staff() and auth_mode() != "open":
        audit("logout")
    for k in ("user", "admin_ok", "health_report", "export_blob", "new_key"):
        st.session_state.pop(k, None)


def gate(perm: str) -> bool:
    """Show the page only to a signed-in user whose role has `perm`; otherwise show sign-in or an explanation."""
    role = current_role()
    if role is None:
        login_form()
        return False
    if not auth.can(role, perm):
        u = current_user() or {}
        st.title("🚫 Not available for your role")
        st.markdown(ribbon("warn", f"Signed in as {u.get('username', 'user')} ({role}).", f"This page needs the “{perm}” permission. Ask an admin if you need it."), unsafe_allow_html=True)
        return False
    return True


def attempt_ok(kind: str) -> bool:
    """Throttle password guessing: 5 tries/min per session and 30/min across all sessions."""
    sid = st.session_state.get("session_id")
    mine, _ = limiter.allow(f"{kind}:{sid}", 5)
    anyone, _ = limiter.allow(f"{kind}:all", 30)
    if not (mine and anyone):
        st.error("Too many attempts. Please wait a minute and try again.")
        return False
    return True


def login_form() -> None:
    s = settings()
    st.title("🔒 Sign in")
    st.caption("Management pages are protected. Visitors can still use Ask, Verify and Plans.")
    if auth_mode() == "accounts":
        with st.form("login"):
            username = st.text_input("Username")
            pwd = st.text_input("Password", type="password")
            code = st.text_input("Authenticator code (if you have set up MFA)", max_chars=7, help="6 digits from your authenticator app")
            if st.form_submit_button("Sign in", type="primary") and attempt_ok("login"):
                res = auth.authenticate(username, pwd, code, ip="app")
                if res.ok:
                    st.session_state["user"] = res.user
                    st.rerun()
                else:
                    st.error(res.message)
    else:  # legacy: the single shared ADMIN_PASSWORD (works only until the first named user exists)
        with st.form("admin_login"):
            pwd = st.text_input("Admin password", type="password")
            if st.form_submit_button("Unlock", type="primary") and attempt_ok("admin"):
                if hmac.compare_digest(pwd.encode(), s.admin_password.encode()):
                    st.session_state.admin_ok = True
                    auth.audit("legacy-admin", "admin", "login", "shared password")
                    st.rerun()
                else:
                    auth.audit("legacy-admin", None, "login.failed", "wrong shared password")
                    st.error("Incorrect password.")


def rate_ok() -> bool:
    s = settings()
    ok, wait = limiter.allow(f"ui:{st.session_state.get('session_id')}", s.rate_limit_per_min)
    if not ok:
        st.warning(f"You're asking quickly – please wait about {int(wait) + 1} seconds.")
        return False
    if s.daily_question_cap and db.questions_today() >= s.daily_question_cap:
        st.warning("The daily question limit has been reached. Please try again tomorrow or contact support.")
        return False
    return True


def go(name: str) -> None:
    page = PAGES.get(name)
    if page is not None:
        st.switch_page(page)


def fmt_ts(ts: float | None) -> str:
    return time.strftime("%d %b %Y %H:%M", time.localtime(ts)) if ts else "-"


def engine_summary() -> dict:
    from ..embeddings import get_embedder
    from ..llm import get_llm

    llm, emb = get_llm(), get_embedder()
    return {"llm": llm.name if llm.available else "offline", "embedder": emb.name, "llm_on": llm.available, "semantic": not emb.name.startswith("hashing")}


def onboarding_state() -> list[tuple[str, bool, str]]:
    """(label, done, hint) for the admin quick-start checklist."""
    from .. import apikeys

    s = settings()
    docs = [d for d in db.list_documents() if d["processing_status"] == "ready"]
    with db.connect() as c:
        asked = c.execute("SELECT COUNT(*) FROM queries").fetchone()[0]
    eng = engine_summary()
    return [
        ("Add your documents", bool(docs), "Knowledge → Add, or load an industry pack from Home"),
        ("Set your branding", s.business_name != "NexaCart" or bool(s.industry), "Settings → Branding"),
        ("Connect an LLM key (synthesised answers)", eng["llm_on"], "Set GEMINI_API_KEY in .env"),
        ("Use semantic embeddings", eng["semantic"], "Install sentence-transformers"),
        ("Ask a test question", asked > 0, "Open Ask"),
        ("Run the Knowledge Health check", st.session_state.get("health_report") is not None, "Open Health"),
        ("Create a website widget key", bool(apikeys.list_keys()), "Embed & API"),
    ]
