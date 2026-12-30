"""Named user accounts: roles, PBKDF2 passwords, authenticator-app MFA (TOTP, RFC 6238), persistent lockout and an audit log.

Modes
  * open      – no ADMIN_PASSWORD and no users: local development, everyone is an admin (the UI says so).
  * legacy    – ADMIN_PASSWORD set, no users yet: one shared password. It is a break-glass login that stops working the moment
                the first named user exists (so MFA can never be bypassed with the shared password).
  * accounts  – at least one user: username + password (+ code if MFA is enabled) and role-based permissions.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
import secrets
import struct
import time
import uuid
from dataclasses import dataclass
from urllib.parse import quote

from . import db, vault

ITERATIONS = 600_000            # OWASP guidance for PBKDF2-HMAC-SHA256
ROLES = ("admin", "editor", "support", "viewer")
PERMS: dict[str, set[str]] = {
    "admin": {"documents", "faq", "compare", "health", "insights", "tickets", "keys", "settings", "data", "users", "audit", "approve"},
    "editor": {"documents", "faq", "compare", "health", "insights", "tickets"},
    "support": {"tickets", "insights"},
    "viewer": {"insights", "health"},
}
ROLE_HELP = {"admin": "everything, including users, keys, settings and data", "editor": "documents, owner answers, health, insights, tickets",
             "support": "escalation tickets and insights", "viewer": "read-only insights and health"}
MAX_FAILURES, LOCK_SECONDS = 5, 15 * 60
GENERIC = "Invalid username, password or code."
_COMMON = {"password", "password123", "123456789", "1234567890", "qwertyuiop", "letmein123", "admin12345", "welcome123", "iloveyou123", "pagely12345"}


class AuthError(Exception):
    pass


def can(role: str | None, perm: str) -> bool:
    return bool(role) and perm in PERMS.get(role, set())


# ------------------------------------------------------------------ passwords
def _b64(b: bytes) -> str:
    return base64.b64encode(b).decode()


def hash_password(pw: str, iterations: int | None = None) -> str:
    it, salt = iterations or ITERATIONS, secrets.token_bytes(16)
    return f"pbkdf2_sha256${it}${_b64(salt)}${_b64(hashlib.pbkdf2_hmac('sha256', pw.encode(), salt, it))}"


def verify_password(pw: str, stored: str) -> bool:
    try:
        _, it, salt, dk = stored.split("$")
        calc = hashlib.pbkdf2_hmac("sha256", pw.encode(), base64.b64decode(salt), int(it))
        return hmac.compare_digest(calc, base64.b64decode(dk))
    except (ValueError, TypeError):
        return False


def needs_rehash(stored: str) -> bool:
    try:
        return int(stored.split("$")[1]) < ITERATIONS
    except (IndexError, ValueError):
        return True


def validate_password(pw: str, username: str = "") -> str | None:
    if len(pw) < 10:
        return "Use at least 10 characters."
    if username and username.lower() in pw.lower():
        return "The password must not contain the username."
    if pw.lower() in _COMMON or len(set(pw)) < 5:
        return "That password is too easy to guess."
    return None


# ------------------------------------------------------------------ TOTP (RFC 6238, HMAC-SHA1, 30 s, 6 digits)
def new_totp_secret() -> str:
    return base64.b32encode(secrets.token_bytes(20)).decode().rstrip("=")


def _hotp(secret_b32: str, counter: int, digits: int = 6) -> str:
    key = base64.b32decode(secret_b32 + "=" * (-len(secret_b32) % 8), casefold=True)
    mac = hmac.new(key, struct.pack(">Q", counter), hashlib.sha1).digest()
    off = mac[-1] & 0x0F
    return str((struct.unpack(">I", mac[off:off + 4])[0] & 0x7FFFFFFF) % 10**digits).zfill(digits)


def totp(secret_b32: str, at: float | None = None, digits: int = 6) -> str:
    return _hotp(secret_b32, int((time.time() if at is None else at) // 30), digits)


def verify_totp(secret_b32: str, code: str, at: float | None = None, window: int = 1, last_step: int = 0) -> int | None:
    """The matching 30-second step, or None. Codes from a step already used (replay) are refused."""
    code = re.sub(r"\s", "", code or "")
    if not (code.isdigit() and len(code) == 6):
        return None
    now_step = int((time.time() if at is None else at) // 30)
    for step in range(now_step - window, now_step + window + 1):
        if step > last_step and hmac.compare_digest(_hotp(secret_b32, step), code):
            return step
    return None


def provisioning_uri(username: str, secret: str, issuer: str) -> str:
    return f"otpauth://totp/{quote(issuer)}:{quote(username)}?secret={secret}&issuer={quote(issuer)}&algorithm=SHA1&digits=6&period=30"


# ------------------------------------------------------------------ audit log
def audit(actor: str, role: str | None, action: str, detail: str = "", ip: str = "") -> None:
    with db.connect() as c:
        c.execute("INSERT INTO audit_log(ts,actor,role,action,detail,ip) VALUES(?,?,?,?,?,?)", (time.time(), actor, role, action, (detail or "")[:500], ip))


def list_audit(limit: int = 200, actor: str | None = None) -> list[dict]:
    with db.connect() as c:
        if actor:
            rows = c.execute("SELECT * FROM audit_log WHERE actor=? ORDER BY id DESC LIMIT ?", (actor, limit)).fetchall()
        else:
            rows = c.execute("SELECT * FROM audit_log ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


# ------------------------------------------------------------------ users
def _norm(u: str) -> str:
    return (u or "").strip().lower()


def _row(username: str):
    with db.connect() as c:
        return c.execute("SELECT * FROM users WHERE username=?", (_norm(username),)).fetchone()


def _public(r) -> dict:
    return {"username": r["username"], "role": r["role"], "mfa": bool(r["totp_confirmed"]), "mfa_pending": bool(r["totp_secret"]) and not r["totp_confirmed"],
            "disabled": bool(r["disabled"]), "last_login": r["last_login"], "created_at": r["created_at"], "locked": (r["locked_until"] or 0) > time.time()}


def has_users() -> bool:
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM users").fetchone()[0] > 0


def list_users() -> list[dict]:
    with db.connect() as c:
        return [_public(r) for r in c.execute("SELECT * FROM users ORDER BY username").fetchall()]


def _active_admins() -> int:
    with db.connect() as c:
        return c.execute("SELECT COUNT(*) FROM users WHERE role='admin' AND disabled=0").fetchone()[0]


def _guard_last_admin(username: str) -> None:
    r = _row(username)
    if r and r["role"] == "admin" and not r["disabled"] and _active_admins() <= 1:
        raise AuthError("At least one active admin account must remain.")


def create_user(username: str, password: str, role: str, actor: str = "system") -> dict:
    u = _norm(username)
    if not re.fullmatch(r"[a-z0-9][a-z0-9._-]{2,39}", u):
        raise AuthError("Username: 3-40 characters, letters, digits, dot, dash or underscore.")
    if role not in ROLES:
        raise AuthError(f"Role must be one of: {', '.join(ROLES)}.")
    err = validate_password(password, u)
    if err:
        raise AuthError(err)
    if _row(u):
        raise AuthError("That username is taken.")
    with db.connect() as c:
        c.execute("INSERT INTO users(id,username,role,pw_hash,created_at) VALUES(?,?,?,?,?)", (uuid.uuid4().hex[:10], u, role, hash_password(password), time.time()))
    audit(actor, None, "user.create", f"{u} as {role}")
    return _public(_row(u))


def _need(username: str):
    r = _row(username)
    if not r:
        raise AuthError("No such user.")
    return r


def set_role(username: str, role: str, actor: str = "system") -> None:
    if role not in ROLES:
        raise AuthError(f"Role must be one of: {', '.join(ROLES)}.")
    r = _need(username)
    if r["role"] == "admin" and role != "admin":
        _guard_last_admin(username)
    with db.connect() as c:
        c.execute("UPDATE users SET role=? WHERE username=?", (role, r["username"]))
    audit(actor, None, "user.role", f"{r['username']}: {r['role']} -> {role}")


def set_disabled(username: str, disabled: bool, actor: str = "system") -> None:
    r = _need(username)
    if disabled:
        _guard_last_admin(username)
    with db.connect() as c:
        c.execute("UPDATE users SET disabled=?, failed_attempts=0, locked_until=0 WHERE username=?", (int(disabled), r["username"]))
    audit(actor, None, "user.disable" if disabled else "user.enable", r["username"])


def delete_user(username: str, actor: str = "system") -> None:
    r = _need(username)
    _guard_last_admin(username)
    with db.connect() as c:
        c.execute("DELETE FROM users WHERE username=?", (r["username"],))
    audit(actor, None, "user.delete", r["username"])


def reset_password(username: str, new_password: str, actor: str = "system") -> None:
    r = _need(username)
    err = validate_password(new_password, r["username"])
    if err:
        raise AuthError(err)
    with db.connect() as c:
        c.execute("UPDATE users SET pw_hash=?, failed_attempts=0, locked_until=0 WHERE username=?", (hash_password(new_password), r["username"]))
    audit(actor, None, "user.password_reset", r["username"])


def verify_user_password(username: str, password: str) -> bool:
    r = _row(username)
    return bool(r) and verify_password(password, r["pw_hash"])


def change_password(username: str, old: str, new: str) -> None:
    r = _need(username)
    if not verify_password(old, r["pw_hash"]):
        audit(r["username"], r["role"], "password.change_failed", "wrong current password")
        raise AuthError("The current password is incorrect.")
    err = validate_password(new, r["username"])
    if err:
        raise AuthError(err)
    if verify_password(new, r["pw_hash"]):
        raise AuthError("Choose a password you haven't used just now.")
    with db.connect() as c:
        c.execute("UPDATE users SET pw_hash=? WHERE username=?", (hash_password(new), r["username"]))
    audit(r["username"], r["role"], "password.change")


def enroll_mfa(username: str, actor: str = "system") -> str:
    """Create a fresh (unconfirmed) authenticator secret. MFA is enforced only once the user confirms a code."""
    r = _need(username)
    secret = new_totp_secret()
    with db.connect() as c:
        c.execute("UPDATE users SET totp_secret=?, totp_confirmed=0, last_totp_step=0 WHERE username=?", (vault.encrypt(secret), r["username"]))
    audit(actor, None, "mfa.enroll", r["username"])
    return secret


def pending_mfa_secret(username: str) -> str | None:
    """The secret of an enrollment that has not been confirmed yet (so the setup screen survives a page reload)."""
    r = _row(username)
    if r and r["totp_secret"] and not r["totp_confirmed"]:
        return vault.decrypt(r["totp_secret"])
    return None


def confirm_mfa(username: str, code: str, actor: str = "system") -> bool:
    r = _need(username)
    if not r["totp_secret"]:
        raise AuthError("Start MFA enrollment first.")
    step = verify_totp(vault.decrypt(r["totp_secret"]), code)
    if step is None:
        audit(actor, None, "mfa.confirm_failed", r["username"])
        return False
    with db.connect() as c:
        c.execute("UPDATE users SET totp_confirmed=1, last_totp_step=? WHERE username=?", (step, r["username"]))
    audit(actor, None, "mfa.enabled", r["username"])
    return True


def disable_mfa(username: str, actor: str = "system") -> None:
    r = _need(username)
    with db.connect() as c:
        c.execute("UPDATE users SET totp_secret=NULL, totp_confirmed=0, last_totp_step=0 WHERE username=?", (r["username"],))
    audit(actor, None, "mfa.disabled", r["username"])


def mfa_setup_info(username: str, secret: str, issuer: str) -> dict:
    return {"secret": secret, "uri": provisioning_uri(_norm(username), secret, issuer)}


# ------------------------------------------------------------------ sign-in
@dataclass
class AuthResult:
    ok: bool
    user: dict | None = None
    needs_mfa: bool = False
    message: str = ""


_DUMMY = None


def _equalise_timing(password: str) -> None:
    global _DUMMY
    if _DUMMY is None:
        _DUMMY = hash_password("not-a-real-password")
    verify_password(password, _DUMMY)            # an unknown user costs the same time as a wrong password


def _fail(r, now: float, ip: str, why: str) -> None:
    n = (r["failed_attempts"] or 0) + 1
    locked = now + LOCK_SECONDS if n >= MAX_FAILURES else 0
    with db.connect() as c:
        c.execute("UPDATE users SET failed_attempts=?, locked_until=? WHERE username=?", (0 if locked else n, locked, r["username"]))
    audit(r["username"], r["role"], "login.failed", why + (" – account locked" if locked else ""), ip)


def authenticate(username: str, password: str, code: str | None = None, ip: str = "", now: float | None = None) -> AuthResult:
    now = time.time() if now is None else now
    r = _row(username)
    if r is None or r["disabled"]:
        _equalise_timing(password)
        audit(_norm(username)[:40] or "?", None, "login.failed", "unknown or disabled account", ip)
        return AuthResult(False, message=GENERIC)
    if (r["locked_until"] or 0) > now:
        audit(r["username"], r["role"], "login.blocked", "account locked", ip)
        return AuthResult(False, message="This account is temporarily locked after repeated failures. Try later, or ask an admin to reset it.")
    if not verify_password(password, r["pw_hash"]):
        _fail(r, now, ip, "wrong password")
        return AuthResult(False, message=GENERIC)
    step = None
    if r["totp_confirmed"]:
        if not (code or "").strip():
            return AuthResult(False, needs_mfa=True, message="Enter the 6-digit code from your authenticator app.")
        try:
            secret = vault.decrypt(r["totp_secret"])
        except vault.VaultError as e:                      # misconfigured master key: say so, don't pretend the code was wrong
            audit(r["username"], r["role"], "login.error", "MFA secret cannot be decrypted", ip)
            return AuthResult(False, message=f"Server configuration problem: {e}")
        step = verify_totp(secret, code, at=now, last_step=r["last_totp_step"] or 0)
        if step is None:
            _fail(r, now, ip, "wrong or reused code")
            return AuthResult(False, message=GENERIC)
    with db.connect() as c:
        c.execute("UPDATE users SET failed_attempts=0, locked_until=0, last_login=?, last_totp_step=COALESCE(?, last_totp_step) WHERE username=?", (now, step, r["username"]))
        if needs_rehash(r["pw_hash"]):
            c.execute("UPDATE users SET pw_hash=? WHERE username=?", (hash_password(password), r["username"]))
    audit(r["username"], r["role"], "login", "with MFA" if step else "", ip)
    return AuthResult(True, user=_public(_row(r["username"])))
