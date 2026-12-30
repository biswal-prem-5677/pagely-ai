"""Pagely AI – Streamlit entry point.   Run with:  streamlit run app.py"""
from __future__ import annotations

import os

import streamlit as st

from pagely import dataio, db
from pagely.config import settings
from pagely.embeddings import get_embedder
from pagely.llm import get_llm

_S = settings()
st.set_page_config(page_title=f"{_S.assistant_name} · {_S.business_name}", page_icon="📚", layout="wide", initial_sidebar_state="expanded")
db.init_db()

from pagely.ui import common as ui  # noqa: E402  (after set_page_config)
from pagely.ui import pages_grow as grow  # noqa: E402
from pagely.ui import pages_manage as manage  # noqa: E402
from pagely.ui import pages_use as use  # noqa: E402


@st.cache_resource(show_spinner="Loading models…")
def warm_up() -> bool:
    get_embedder()
    get_llm()
    if os.getenv("AUTO_SEED_SAMPLES") == "1" and not db.list_documents():  # handy for ephemeral public demos
        from pagely import templates

        templates.load_template(os.getenv("AUTO_SEED_PACK", "ecommerce"))
    dataio.apply_retention()
    return True


def main() -> None:
    ui.init_state()
    warm_up()
    ui.inject_css()
    s = settings()
    P = st.Page
    pages = {
        "home": P(use.home, title="Home", icon="🏠", default=True),
        "ask": P(use.chat, title="Ask", icon="💬", url_path="ask"),
        "verify": P(use.verify, title="Verify an answer", icon="🧾", url_path="verify"),
        "how": P(use.how, title="How we verify", icon="🛡️", url_path="how-we-verify"),
        "plans": P(grow.plans, title="Plans", icon="💎", url_path="plans"),
        "knowledge": P(manage.knowledge, title="Knowledge", icon="📚", url_path="knowledge"),
        "health": P(manage.health_page, title="Health", icon="🩺", url_path="health"),
        "insights": P(manage.insights, title="Insights", icon="📊", url_path="insights"),
        "tickets": P(manage.tickets, title="Escalations", icon="🎫", url_path="escalations"),
        "embed": P(grow.embed, title="Embed & API", icon="🔌", url_path="embed"),
        "settings": P(grow.settings_page, title="Settings", icon="⚙️", url_path="settings"),
        "users": P(grow.users_page, title="Users", icon="👥", url_path="users"),
        "account": P(grow.account_page, title="My account", icon="👤", url_path="account"),
        "login": P(ui.login_form, title="Admin sign-in", icon="🔒", url_path="admin-login"),
    }
    ui.PAGES.clear()
    ui.PAGES.update(pages)
    nav = {"Use": [pages[k] for k in ("home", "ask", "verify", "how", "plans")]}
    if ui.current_role() is None:
        nav["Admin"] = [pages["login"]]
    else:
        manage_pages = [pages[k] for k, perm in (("knowledge", "documents"), ("health", "health"), ("insights", "insights"), ("tickets", "tickets")) if ui.can(perm)]
        grow_pages = [pages[k] for k, perm in (("embed", "keys"), ("settings", "settings"), ("users", "users")) if ui.can(perm)]
        if manage_pages:
            nav["Manage"] = manage_pages
        if grow_pages:
            nav["Grow"] = grow_pages
        if ui.auth_mode() == "accounts":
            nav["Account"] = [pages["account"]]
    current = st.navigation(nav)

    with st.sidebar:
        eng = ui.engine_summary()
        st.markdown(f"**{ui.esc(s.assistant_name)}**  \n<span class='pgl-muted'>for {ui.esc(s.business_name)}</span>", unsafe_allow_html=True)
        st.markdown(ui.chip(f"LLM: {eng['llm']}", "ok" if eng["llm_on"] else "warn") + ui.chip("semantic search" if eng["semantic"] else "keyword search", "ok" if eng["semantic"] else "warn"), unsafe_allow_html=True)
        if not eng["llm_on"]:
            st.caption("No LLM key: answers are extracted passages.")
        if ui.auth_mode() != "open" and ui.is_staff():
            st.caption(f"Signed in: {ui.actor()} ({ui.current_role()})")
            if st.button("Sign out", key="sidebar_signout"):
                ui.sign_out()
                st.rerun()
    current.run()


main()
