"""Data portability and retention: export everything, purge old logs, wipe the workspace."""
from __future__ import annotations

import csv
import io
import json
import shutil
import time
import zipfile
from pathlib import Path

from . import db, receipts
from .config import OVERRIDABLE, settings


def _rows_to_csv(rows: list[dict]) -> str:
    if not rows:
        return ""
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=list(rows[0].keys()))
    w.writeheader()
    w.writerows(rows)
    return buf.getvalue()


def export_zip() -> bytes:
    """Everything the workspace holds, in open formats. Contains no passwords or API secrets."""
    s = settings()
    mem = io.BytesIO()
    docs = db.list_documents()
    with zipfile.ZipFile(mem, "w", zipfile.ZIP_DEFLATED) as z:
        for d in docs:
            p = Path(d["file_path"] or "")
            if p.exists():
                z.write(p, f"documents/{d['filename']}")
        z.writestr("documents.json", json.dumps([{k: v for k, v in d.items() if k != "file_path"} for d in docs], indent=1, default=str))
        with db.connect() as c:
            z.writestr("queries.csv", _rows_to_csv([dict(r) for r in c.execute("SELECT * FROM queries ORDER BY ts")]))
            z.writestr("tickets.csv", _rows_to_csv([dict(r) for r in c.execute("SELECT * FROM tickets ORDER BY created_at")]))
            z.writestr("users.csv", _rows_to_csv([{"username": r["username"], "role": r["role"], "mfa_enabled": bool(r["totp_confirmed"]), "disabled": bool(r["disabled"]),
                                                    "created_at": r["created_at"], "last_login": r["last_login"]} for r in c.execute("SELECT * FROM users ORDER BY username")]))
            z.writestr("audit_log.csv", _rows_to_csv([dict(r) for r in c.execute("SELECT * FROM audit_log ORDER BY id")]))
            z.writestr("receipts.jsonl", "\n".join(json.dumps(receipts.export(r["id"]), ensure_ascii=False) for r in c.execute("SELECT id FROM receipts ORDER BY rowid").fetchall()))
        z.writestr("settings.json", json.dumps({k: getattr(s, k) for k in OVERRIDABLE}, indent=1))
        z.writestr("README.txt", "Pagely AI export. documents/ holds the original files; receipts.jsonl holds signed answer receipts "
                                 "(verify with scripts/verify_receipt.py); no passwords or API keys are included.\n")
    return mem.getvalue()


def purge_older_than(days: int) -> dict:
    """Delete query logs and answer receipts older than `days` (receipts keep their chain intact)."""
    cutoff = time.time() - days * 86400
    with db.connect() as c:
        n_q = c.execute("DELETE FROM queries WHERE ts < ?", (cutoff,)).rowcount
    return {"queries": n_q, "receipts": receipts.purge_before(cutoff)}


def apply_retention() -> dict | None:
    days = settings().retention_days
    return purge_older_than(days) if days and days > 0 else None


def wipe_workspace(keep_settings: bool = True) -> None:
    """Delete documents, chunks, logs, tickets and receipts (settings and API keys are kept unless asked)."""
    s = settings()
    with db.connect() as c:
        for t in ("chunks", "suggestions", "documents", "queries", "tickets", "receipts"):
            c.execute(f"DELETE FROM {t}")
        c.execute("DELETE FROM meta WHERE key IN ('receipt.anchor','kb_version','embedder')")
        if not keep_settings:
            c.execute("DELETE FROM meta WHERE key LIKE 'cfg.%'")
            c.execute("DELETE FROM api_keys")
    if s.uploads_dir.exists():
        shutil.rmtree(s.uploads_dir, ignore_errors=True)
    s.uploads_dir.mkdir(parents=True, exist_ok=True)
    db.bump_kb_version()
