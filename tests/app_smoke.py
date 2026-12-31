"""Real-Streamlit smoke test: every page for every role, key interactions, and sign-in with MFA.

The rest of the suite uses a stand-in for Streamlit; this runs the real script engine (streamlit.testing.v1.AppTest), so it
catches layout and API mistakes the stand-in cannot (nested expanders, duplicate widget keys, changed signatures).

    EMBEDDING_BACKEND=hashing LLM_PROVIDER=none python tests/app_smoke.py
"""
import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
os.environ["PAGELY_DATA_DIR"] = tempfile.mkdtemp(prefix="pglapp_")
sys.path.insert(0, str(ROOT))

from streamlit.testing.v1 import AppTest  # noqa: E402
from streamlit.util import calc_hash  # noqa: E402

from pagely import apikeys, auth, authoring, config, db, ingest, templates  # noqa: E402
from pagely.rag import Assistant, escalate  # noqa: E402

PASSWORD = "correct-Horse-9battery"
# url path -> text of the title that only that page shows
PAGES = {"ask": "Ask", "verify": "Verify an answer", "how-we-verify": "How answers are verified", "plans": "Plans", "knowledge": "Knowledge base",
         "health": "Knowledge Health", "insights": "Insights", "escalations": "Escalations", "embed": "Embed", "settings": "Settings",
         "users": "Users and audit log", "account": "My account"}
PUBLIC = {"ask", "verify", "how-we-verify", "plans"}
ALLOWED = {"asha": set(PAGES), "eds": PUBLIC | {"knowledge", "health", "insights", "escalations", "account"}, "vik": PUBLIC | {"health", "insights", "account"}}
problems: list[str] = []


def check(ok: bool, what: str) -> None:
    print(("ok    " if ok else "FAIL  ") + what)
    if not ok:
        problems.append(what)


def run(path: str, who: str | None = None) -> AppTest:
    at = AppTest.from_file(str(ROOT / "app.py"), default_timeout=180)
    at._page_hash = calc_hash(path) if path else ""
    if who:
        at.session_state["user"] = next(u for u in auth.list_users() if u["username"] == who)
    return at.run()


def healthy(at: AppTest, what: str) -> None:
    errors = [e.value[:300] for e in at.exception] + [e.value[:200] for e in at.error]
    check(not errors, f"{what}{'' if not errors else ': ' + ' | '.join(errors)}")


def title(at: AppTest) -> str:
    return at.title[0].value if at.title else ""


# ---------------------------------------------------------------- a workspace with something on every page
db.init_db()
templates.load_template("ecommerce")
auth.ITERATIONS = 1000                                  # fast hashing for the test (the production cost is asserted in test_auth)
for name, role in (("asha", "admin"), ("eds", "editor"), ("vik", "viewer")):
    auth.create_user(name, PASSWORD, role)
auth.enroll_mfa("eds")                                  # a half-finished set-up, so the Users page shows the set-up form
apikeys.create_key("widget", "customer")
assistant = Assistant()
answer = None
for q in ("How long does standard delivery take?", "Do you offer a student discount?", "Do you ship to Japan?", "I received a damaged item, this is terrible"):
    answer = assistant.ask(q, session_id="smoke")
escalate(answer, [], name="Ravi", contact="ravi@example.com")
authoring.publish_answer("Do you gift wrap?", "Yes, gift wrapping costs Rs. 49.")
config.save_settings({"require_approval": True})
tmp = Path(tempfile.mkdtemp())
(tmp / "ret1.txt").write_text("Returns Addendum\nPolicy ID: RA-1\nVersion: 1\nEffective date: 2026-01-01\n\nOpen-box returns within 7 days.")
old = ingest.ingest_file(tmp / "ret1.txt")
(tmp / "ret2.txt").write_text("Returns Addendum\nPolicy ID: RA-1\nVersion: 2\nEffective date: 2026-06-01\n\nOpen-box returns within 14 days.")
held = ingest.ingest_file(tmp / "ret2.txt", replace_doc_id=old, hold_for_approval=True, submitted_by="eds")
authoring.publish_answer("Is there a student discount?", "Students get 10% off.", hold_for_approval=True, submitted_by="eds")

# ---------------------------------------------------------------- every page, every role
for who, allowed in ALLOWED.items():
    at = run("", who)
    healthy(at, f"{who}: home")
    for path, heading in PAGES.items():
        at = run(path, who)
        healthy(at, f"{who}: {path}")
        shown = heading in title(at)
        check(shown if path in allowed else not shown, f"{who}: {path} {'opens' if path in allowed else 'is not available'}")

# ---------------------------------------------------------------- interactions
at = run("ask", "asha")
at.chat_input[0].set_value("How long does standard delivery take?").run()
healthy(at, "ask: a question is answered")
check(any("3-7" in m.value for m in at.markdown), "ask: the answer is on the page")

at = run("knowledge", "asha")
next(b for b in at.button if b.key == f"apdiff_{held}").click().run()
healthy(at, "approvals: show what changes")
at = run("knowledge", "asha")
next(b for b in at.button if b.key == f"apok_{held}").click().run()
healthy(at, "approvals: approve")
check(db.get_document(held)["processing_status"] == "ready", "approvals: the document is live after approval")

at = run("users", "asha")
next(b for b in at.button if b.key == "mfaon_vik").click().run()
healthy(at, "users: start MFA for someone")
check(auth.pending_mfa_secret("vik") is not None, "users: the MFA set-up started")
at = run("account", "asha")
next(b for b in at.button if b.key == "mymfa_on").click().run()
healthy(at, "account: start my own MFA")


# ---------------------------------------------------------------- signed out, and the real sign-in form with MFA
def sign_in(password: str, code: str = "") -> tuple[bool, str]:
    at = run("admin-login")
    fields = {t.label: t for t in at.text_input}
    fields["Username"].set_value("asha")
    fields["Password"].set_value(password)
    fields["Authenticator code (if you have set up MFA)"].set_value(code)
    next(b for b in at.button if b.label == "Sign in").click().run()
    return "user" in at.session_state, " ".join([e.value for e in at.error] + [e.value for e in at.exception])


healthy(run(""), "signed out: home")
check("Settings" not in title(run("settings")), "signed out: settings is not available")
secret = auth.pending_mfa_secret("asha")
check(auth.confirm_mfa("asha", auth.totp(secret)), "sign-in: MFA confirmed")
signed, message = sign_in("wrong-password-1")
check(not signed and "Invalid username, password or code" in message, "sign-in: wrong password is refused with the generic message")
signed, message = sign_in(PASSWORD)
check(not signed and "authenticator app" in message, "sign-in: the MFA code is required")
signed, message = sign_in(PASSWORD, auth.totp(secret, at=time.time() + 30))
check(signed, f"sign-in: password + code works {message}")

print(f"\n{'REAL APP SMOKE: OK' if not problems else f'REAL APP SMOKE: {len(problems)} PROBLEM(S)'}")
sys.exit(1 if problems else 0)
