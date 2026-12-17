"""Back up and restore a Pagely AI workspace.

    python scripts/backup.py create [--out backups/]     # consistent snapshot: database + uploaded originals + hash manifest
    python scripts/backup.py verify backups/pagely-backup-….tar.gz
    python scripts/backup.py restore backups/pagely-backup-….tar.gz [--force]

Run it from cron/systemd for scheduled backups. The archive contains the receipt signing key and API-key hashes: treat it as a secret.
Restore moves existing data aside (never deletes it) and re-verifies the receipt chain."""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagely import backup  # noqa: E402

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create"); c.add_argument("--out", default="backups")
    v = sub.add_parser("verify"); v.add_argument("file")
    r = sub.add_parser("restore"); r.add_argument("file"); r.add_argument("--force", action="store_true")
    a = ap.parse_args()
    try:
        if a.cmd == "create":
            p = backup.create_backup(a.out)
            res = backup.verify_backup(p)
            print(f"Created {p} ({p.stat().st_size // 1024} KB, {res['files']} files) – verification: {'OK' if res['ok'] else res['problems']}")
            sys.exit(0 if res["ok"] else 1)
        if a.cmd == "verify":
            res = backup.verify_backup(a.file)
            print("OK" if res["ok"] else "FAILED: " + "; ".join(res["problems"]), f"({res['files']} files)")
            sys.exit(0 if res["ok"] else 1)
        out = backup.restore_backup(a.file, force=a.force)
        print(f"Restored {out['documents']} documents; receipt chain: {out['chain_message']}")
        sys.exit(0 if out["chain_ok"] else 1)
    except backup.BackupError as e:
        print("ERROR:", e)
        sys.exit(2)
