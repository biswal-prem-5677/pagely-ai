"""SQLite persistence: documents, chunks (+embeddings), query log, tickets, suggestions."""
from __future__ import annotations

import contextlib
import json
import os
import sqlite3
import time
import uuid
from typing import Any, Iterator

from .config import settings

SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS documents (
    id TEXT PRIMARY KEY,
    filename TEXT NOT NULL,
    title TEXT,
    family TEXT,
    version TEXT,
    effective_date TEXT,
    status TEXT DEFAULT 'current',          -- current | superseded | undated
    audience TEXT DEFAULT 'customer',       -- customer | internal | both
    pages INTEGER DEFAULT 0,
    chunks INTEGER DEFAULT 0,
    file_path TEXT,
    sha256 TEXT,
    processing_status TEXT DEFAULT 'queued',-- queued | extracting | embedding | pending_approval | ready | failed
    error TEXT,
    replaced_from TEXT,
    uploaded_at REAL,
    expiry_date TEXT,                       -- 'Valid until' / 'Expires' (hard end of validity)
    review_by TEXT,                         -- 'Review by' / 'Next review' (soft reminder)
    kind TEXT DEFAULT 'file',               -- file | faq (owner-written answer)
    flags TEXT                              -- json list of ingest-time warnings
);
CREATE TABLE IF NOT EXISTS chunks (
    id TEXT PRIMARY KEY,
    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    idx INTEGER,
    page INTEGER,
    section TEXT,
    text TEXT NOT NULL,
    embedding BLOB
);
CREATE INDEX IF NOT EXISTS idx_chunks_doc ON chunks(doc_id);
CREATE TABLE IF NOT EXISTS suggestions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    doc_id TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    question TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS queries (
    id TEXT PRIMARY KEY,
    ts REAL,
    session_id TEXT,
    mode TEXT,
    question TEXT,
    search_query TEXT,
    language TEXT,
    status TEXT,                -- answered | partial | refused | conflict | smalltalk
    answer TEXT,
    top_docs TEXT,              -- json list of filenames retrieved
    cited_docs TEXT,            -- json list of filenames cited
    top_relevance REAL,
    latency_ms INTEGER,
    feedback INTEGER,           -- 1 up, -1 down
    ticket_id TEXT,
    warnings TEXT,
    receipt_id TEXT,
    as_of TEXT,
    resolved_by TEXT,
    trust_level TEXT
);
CREATE TABLE IF NOT EXISTS receipts (
    id TEXT PRIMARY KEY,
    ts REAL,
    payload TEXT NOT NULL,        -- canonical JSON of the receipt body
    signature TEXT,
    prev_hash TEXT,
    hash TEXT
);
CREATE TABLE IF NOT EXISTS api_keys (
    id TEXT PRIMARY KEY,
    name TEXT,
    prefix TEXT,
    key_hash TEXT,
    scope TEXT DEFAULT 'customer',   -- customer | employee
    created_at REAL,
    last_used REAL,
    revoked INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY,
    username TEXT UNIQUE NOT NULL,
    role TEXT NOT NULL,                  -- admin | editor | support | viewer
    pw_hash TEXT NOT NULL,               -- pbkdf2_sha256$iterations$salt$hash
    totp_secret TEXT,                    -- base32, encrypted at rest when PAGELY_MASTER_KEY is set
    totp_confirmed INTEGER DEFAULT 0,
    last_totp_step INTEGER DEFAULT 0,    -- replay protection
    failed_attempts INTEGER DEFAULT 0,
    locked_until REAL DEFAULT 0,
    disabled INTEGER DEFAULT 0,
    created_at REAL,
    last_login REAL
);
CREATE TABLE IF NOT EXISTS audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    ts REAL,
    actor TEXT,
    role TEXT,
    action TEXT,
    detail TEXT,
    ip TEXT
);
CREATE TABLE IF NOT EXISTS tickets (
    id TEXT PRIMARY KEY,
    created_at REAL,
    status TEXT DEFAULT 'open',      -- open | in_progress | resolved
    priority TEXT DEFAULT 'normal',
    name TEXT,
    contact TEXT,
    subject TEXT,
    summary TEXT,
    transcript TEXT,
    query_id TEXT,
    resolution_note TEXT,
    resolved_at REAL
);
"""


@contextlib.contextmanager
def connect() -> Iterator[sqlite3.Connection]:
    s = settings()
    s.data_dir.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(s.db_path, timeout=30)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    try:
        conn.execute("PRAGMA journal_mode=WAL")
    except sqlite3.DatabaseError:  # pragma: no cover
        pass
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


_MIGRATIONS = {
    "documents": [("expiry_date", "TEXT"), ("review_by", "TEXT"), ("kind", "TEXT DEFAULT 'file'"), ("flags", "TEXT"),
                  ("submitted_by", "TEXT"), ("approved_by", "TEXT"), ("approved_at", "REAL"), ("gap_ids", "TEXT")],
    "queries": [("receipt_id", "TEXT"), ("as_of", "TEXT"), ("resolved_by", "TEXT"), ("trust_level", "TEXT")],
}


def init_db() -> None:
    """Create tables and add any columns introduced after a database was first created."""
    st = settings()
    st.uploads_dir.mkdir(parents=True, exist_ok=True)
    with connect() as c:
        c.executescript(SCHEMA)
    for path, mode in ((st.db_path, 0o600), (st.uploads_dir, 0o700), (st.data_dir, 0o700)):  # the DB holds the receipt signing key
        try:
            os.chmod(path, mode)
        except OSError:  # Windows / unusual filesystems: best effort
            pass
    with connect() as c:
        for table, cols in _MIGRATIONS.items():
            have = {r["name"] for r in c.execute(f"PRAGMA table_info({table})").fetchall()}
            for name, decl in cols:
                if name not in have:
                    c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def questions_today() -> int:
    """Questions asked since 00:00 UTC (for the daily cap that protects the LLM bill)."""
    start = time.time() - (time.time() % 86400)
    with connect() as c:
        return c.execute("SELECT COUNT(*) FROM queries WHERE ts >= ? AND status != 'smalltalk'", (start,)).fetchone()[0]


def new_id(prefix: str = "") -> str:
    return prefix + uuid.uuid4().hex[:10]


# ---------------- meta ----------------
def get_meta(key: str, default: str | None = None) -> str | None:
    with connect() as c:
        r = c.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
    return r["value"] if r else default


def set_meta(key: str, value: str) -> None:
    with connect() as c:
        c.execute("INSERT INTO meta(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, value))


def bump_kb_version() -> str:
    """A new, unique token for every change to the knowledge base; the search index is cached against it.

    Deliberately not a counter: wiping or restoring a workspace would repeat old numbers, and a long-running process that had
    cached that number would go on answering from deleted documents."""
    v = uuid.uuid4().hex
    set_meta("kb_version", v)
    return v


def kb_version() -> str:
    return get_meta("kb_version", "") or ""


# ---------------- documents ----------------
def list_documents(audiences: tuple[str, ...] | None = None, ready_only: bool = False) -> list[dict[str, Any]]:
    q = "SELECT * FROM documents"
    cond, args = [], []
    if ready_only:
        cond.append("processing_status='ready'")
    if audiences:
        cond.append("audience IN (%s)" % ",".join("?" * len(audiences)))
        args += list(audiences)
    if cond:
        q += " WHERE " + " AND ".join(cond)
    q += " ORDER BY uploaded_at DESC"
    with connect() as c:
        return [dict(r) for r in c.execute(q, args).fetchall()]


def get_document(doc_id: str) -> dict[str, Any] | None:
    with connect() as c:
        r = c.execute("SELECT * FROM documents WHERE id=?", (doc_id,)).fetchone()
    return dict(r) if r else None


def update_document(doc_id: str, **fields: Any) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k}=?" for k in fields)
    with connect() as c:
        c.execute(f"UPDATE documents SET {cols} WHERE id=?", (*fields.values(), doc_id))


# ---------------- tickets ----------------
def create_ticket(name: str, contact: str, subject: str, summary: str, transcript: list[dict], query_id: str | None, priority: str = "normal") -> str:
    tid = "T-" + uuid.uuid4().hex[:6].upper()
    with connect() as c:
        c.execute(
            "INSERT INTO tickets(id,created_at,status,priority,name,contact,subject,summary,transcript,query_id) VALUES(?,?,?,?,?,?,?,?,?,?)",
            (tid, time.time(), "open", priority, name, contact, subject, summary, json.dumps(transcript, ensure_ascii=False), query_id),
        )
        if query_id:
            c.execute("UPDATE queries SET ticket_id=? WHERE id=?", (tid, query_id))
    return tid


def list_tickets(status: str | None = None) -> list[dict[str, Any]]:
    with connect() as c:
        if status:
            rows = c.execute("SELECT * FROM tickets WHERE status=? ORDER BY created_at DESC", (status,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM tickets ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def update_ticket(tid: str, status: str, note: str = "") -> None:
    with connect() as c:
        c.execute(
            "UPDATE tickets SET status=?, resolution_note=?, resolved_at=? WHERE id=?",
            (status, note, time.time() if status == "resolved" else None, tid),
        )


# ---------------- queries ----------------
def log_query(**f: Any) -> str:
    qid = new_id("q")
    row = {
        "id": qid,
        "ts": time.time(),
        "session_id": f.get("session_id"),
        "mode": f.get("mode"),
        "question": f.get("question"),
        "search_query": f.get("search_query"),
        "language": f.get("language"),
        "status": f.get("status"),
        "answer": f.get("answer"),
        "top_docs": json.dumps(f.get("top_docs", [])),
        "cited_docs": json.dumps(f.get("cited_docs", [])),
        "top_relevance": f.get("top_relevance"),
        "latency_ms": f.get("latency_ms"),
        "warnings": json.dumps(f.get("warnings", [])),
        "receipt_id": f.get("receipt_id"),
        "as_of": f.get("as_of"),
        "trust_level": f.get("trust_level"),
    }
    with connect() as c:
        c.execute(
            f"INSERT INTO queries({','.join(row)}) VALUES({','.join('?' * len(row))})",
            tuple(row.values()),
        )
    return qid


def set_feedback(query_id: str, value: int) -> None:
    with connect() as c:
        c.execute("UPDATE queries SET feedback=? WHERE id=?", (value, query_id))
