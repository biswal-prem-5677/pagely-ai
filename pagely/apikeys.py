"""API keys for the REST API / website widget. Only a SHA-256 hash is stored; the secret is shown once."""
from __future__ import annotations

import hashlib
import secrets
import time

from . import db

SCOPES = ("customer", "employee")


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


def create_key(name: str, scope: str = "customer") -> tuple[str, str]:
    if scope not in SCOPES:
        raise ValueError(f"scope must be one of {SCOPES}")
    secret = "pgl_" + secrets.token_urlsafe(24)
    kid = db.new_id("k")
    with db.connect() as c:
        c.execute("INSERT INTO api_keys(id,name,prefix,key_hash,scope,created_at) VALUES(?,?,?,?,?,?)",
                  (kid, name.strip()[:60] or "key", secret[:9], _hash(secret), scope, time.time()))
    return kid, secret


def verify(secret: str | None) -> dict | None:
    if not secret or not secret.startswith("pgl_"):
        return None
    with db.connect() as c:
        row = c.execute("SELECT * FROM api_keys WHERE key_hash=? AND revoked=0", (_hash(secret),)).fetchone()
        if not row:
            return None
        c.execute("UPDATE api_keys SET last_used=? WHERE id=?", (time.time(), row["id"]))
    return {"id": row["id"], "name": row["name"], "scope": row["scope"]}


def list_keys() -> list[dict]:
    with db.connect() as c:
        return [{k: r[k] for k in ("id", "name", "prefix", "scope", "created_at", "last_used", "revoked")} for r in c.execute("SELECT * FROM api_keys ORDER BY created_at DESC")]


def revoke(key_id: str) -> None:
    with db.connect() as c:
        c.execute("UPDATE api_keys SET revoked=1 WHERE id=?", (key_id,))
