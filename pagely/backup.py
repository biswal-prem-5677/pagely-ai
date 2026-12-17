"""Consistent backups and verified restores.

* create  – a point-in-time snapshot of the database (SQLite's online-backup API, safe while the app is writing)
            plus the uploaded originals, with a manifest of SHA-256 hashes, in one .tar.gz (owner-only permissions).
* verify  – recomputes every hash, rejects unexpected or unsafe archive members, runs SQLite's integrity check.
* restore – verifies first, refuses to overwrite existing data unless forced (the old data is moved aside, never deleted),
            repoints stored file paths to the new location, and re-verifies the receipt chain.

A backup contains the receipt signing key and API-key hashes: store it like a secret (encrypted, access-controlled)."""
from __future__ import annotations

import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import tarfile
import tempfile
import time
from pathlib import Path

from . import db, receipts
from .config import settings

FORMAT = 1
SAFE_UPLOAD = re.compile(r"^uploads/[A-Za-z0-9._\-]{1,200}$")


class BackupError(Exception):
    pass


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def create_backup(out_dir: str | Path) -> Path:
    s = settings()
    if not s.db_path.exists():
        raise BackupError(f"No database at {s.db_path}; nothing to back up.")
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as td:
        snap = Path(td) / "pagely.db"
        src, dst = sqlite3.connect(s.db_path), sqlite3.connect(snap)
        try:
            src.backup(dst)                                    # consistent snapshot even during concurrent writes
        finally:
            src.close()
            dst.close()
        files = {"pagely.db": snap}
        for p in sorted(s.uploads_dir.glob("*")):
            if p.is_file():
                files[f"uploads/{p.name}"] = p
        manifest = {"format": FORMAT, "created": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
                    "files": {n: {"sha256": _sha(p), "bytes": p.stat().st_size} for n, p in files.items()}}
        path = out_dir / f"pagely-backup-{time.strftime('%Y%m%d-%H%M%S')}.tar.gz"
        with tarfile.open(path, "w:gz") as tar:
            for name, p in files.items():
                tar.add(p, arcname=name, filter=lambda ti: _plain(ti))
            raw = json.dumps(manifest, indent=1).encode()
            info = _plain(tarfile.TarInfo("manifest.json"))
            info.size = len(raw)
            tar.addfile(info, io.BytesIO(raw))
    try:
        os.chmod(path, 0o600)
    except OSError:
        pass
    return path


def _plain(ti: tarfile.TarInfo) -> tarfile.TarInfo:
    ti.uid = ti.gid = 0
    ti.uname = ti.gname = ""
    ti.mode = 0o600
    return ti


def _read_members(path: Path, dest: Path) -> dict:
    """Extract only regular files whose names are on the allow-list. Anything else makes the archive invalid."""
    with tarfile.open(path, "r:gz") as tar:
        names = tar.getnames()
        for m in tar.getmembers():
            if not m.isfile() or not (m.name in ("pagely.db", "manifest.json") or SAFE_UPLOAD.match(m.name)):
                raise BackupError(f"Unsafe or unexpected archive member: {m.name!r}")
        if "manifest.json" not in names or "pagely.db" not in names:
            raise BackupError("Archive is missing manifest.json or pagely.db.")
        manifest = json.loads(tar.extractfile("manifest.json").read())
        for m in tar.getmembers():
            if m.name != "manifest.json":
                target = dest / m.name
                target.parent.mkdir(parents=True, exist_ok=True)
                with tar.extractfile(m) as src, open(target, "wb") as out:
                    shutil.copyfileobj(src, out)
    return manifest


def verify_backup(path: str | Path) -> dict:
    path = Path(path)
    problems: list[str] = []
    with tempfile.TemporaryDirectory() as td:
        try:
            manifest = _read_members(path, Path(td))
        except (BackupError, tarfile.TarError, json.JSONDecodeError, OSError, EOFError) as e:
            return {"ok": False, "problems": [str(e)], "files": 0}
        if manifest.get("format") != FORMAT:
            problems.append(f"Unsupported backup format {manifest.get('format')!r}.")
        listed = manifest.get("files", {})
        present = {str(p.relative_to(td)).replace(os.sep, "/") for p in Path(td).rglob("*") if p.is_file() and p.name != "manifest.json"}
        for name in sorted(present - set(listed)):
            problems.append(f"{name} is not listed in the manifest.")
        for name, meta in listed.items():
            f = Path(td) / name
            if not f.exists():
                problems.append(f"{name} is missing.")
            elif _sha(f) != meta.get("sha256"):
                problems.append(f"{name} does not match its recorded hash (corrupted or modified).")
        if not problems:
            try:
                con = sqlite3.connect(Path(td) / "pagely.db")
                result = con.execute("PRAGMA integrity_check").fetchone()[0]
                con.close()
                if result != "ok":
                    problems.append(f"Database integrity check failed: {result}")
            except sqlite3.Error as e:
                problems.append(f"Database cannot be opened: {e}")
    return {"ok": not problems, "problems": problems, "files": len(listed)}


def restore_backup(path: str | Path, force: bool = False) -> dict:
    path = Path(path)
    check = verify_backup(path)
    if not check["ok"]:
        raise BackupError("Backup failed verification: " + "; ".join(check["problems"]))
    s = settings()
    if s.db_path.exists() and not force:
        raise BackupError(f"{s.db_path} already exists. Re-run with force to move it aside and restore.")
    s.data_dir.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    with tempfile.TemporaryDirectory(dir=s.data_dir) as td:
        _read_members(path, Path(td))
        if s.db_path.exists():
            s.db_path.rename(s.db_path.with_name(f"{s.db_path.name}.before-restore-{stamp}"))
            for sidecar in ("-wal", "-shm"):
                side = s.db_path.with_name(s.db_path.name + sidecar)
                if side.exists():
                    side.unlink()
        if s.uploads_dir.exists():
            s.uploads_dir.rename(s.uploads_dir.with_name(f"uploads.before-restore-{stamp}"))
        s.uploads_dir.mkdir(parents=True, exist_ok=True)
        for f in (Path(td) / "uploads").glob("*") if (Path(td) / "uploads").exists() else []:
            shutil.move(str(f), s.uploads_dir / f.name)
        os.replace(Path(td) / "pagely.db", s.db_path)
    db.init_db()                                                # permissions + any newer columns
    with db.connect() as c:                                      # stored absolute paths point at the *old* machine/dir
        for r in c.execute("SELECT id, file_path FROM documents").fetchall():
            if r["file_path"]:
                c.execute("UPDATE documents SET file_path=? WHERE id=?", (str(s.uploads_dir / Path(r["file_path"]).name), r["id"]))
        n_docs = c.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    db.bump_kb_version()
    ok, n, msg = receipts.verify_chain()
    return {"documents": n_docs, "receipts": n, "chain_ok": ok, "chain_message": msg}
