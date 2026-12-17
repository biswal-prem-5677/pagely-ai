import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
import unittest
from pathlib import Path

from tests.helpers import ROOT, FakeLLM, KDTestCase, good_answer


class TestBackupRestore(KDTestCase):
    docs = ("shipping_policy.pdf", "payment_faq.pdf")

    def _make(self):
        from pagely import backup
        from pagely.rag import Assistant

        a = Assistant(FakeLLM(good_answer)).ask("How long does standard delivery take?", session_id="b")
        return a.receipt_id, backup.create_backup(Path(tempfile.mkdtemp()))

    def test_create_and_verify(self):
        from pagely import backup

        _, path = self._make()
        self.assertEqual(oct(path.stat().st_mode & 0o777) if os.name == "posix" else "0o600", "0o600")
        res = backup.verify_backup(path)
        self.assertTrue(res["ok"], res)
        with tarfile.open(path) as t:
            names = t.getnames()
        self.assertIn("manifest.json", names)
        self.assertIn("pagely.db", names)
        self.assertTrue(any(n.startswith("uploads/") for n in names))

    def test_corruption_and_hostile_archives_are_rejected(self):
        from pagely import backup

        _, path = self._make()
        d = Path(tempfile.mkdtemp())
        # 1) a modified member
        bad = d / "tampered.tar.gz"
        with tarfile.open(path) as src, tarfile.open(bad, "w:gz") as dst:
            for m in src.getmembers():
                data = src.extractfile(m).read()
                if m.name.startswith("uploads/"):
                    data += b"tampered"
                    m.size = len(data)
                dst.addfile(m, io.BytesIO(data))
        res = backup.verify_backup(bad)
        self.assertFalse(res["ok"])
        self.assertTrue(any("hash" in p for p in res["problems"]))
        # 2) path traversal / absolute / symlink members
        for name in ("../evil.txt", "/etc/passwd", "uploads/../../x"):
            evil = d / "evil.tar.gz"
            with tarfile.open(evil, "w:gz") as t:
                for n, data in (("manifest.json", b"{}"), ("pagely.db", b"x"), (name, b"boom")):
                    ti = tarfile.TarInfo(n)
                    ti.size = len(data)
                    t.addfile(ti, io.BytesIO(data))
            self.assertFalse(backup.verify_backup(evil)["ok"], name)
            with self.assertRaises(backup.BackupError):
                backup.restore_backup(evil, force=True)
        self.assertFalse(backup.verify_backup(d / "missing.tar.gz")["ok"])
        (d / "garbage.tar.gz").write_bytes(b"not an archive")
        self.assertFalse(backup.verify_backup(d / "garbage.tar.gz")["ok"])

    def test_restore_into_a_fresh_directory_keeps_everything_working(self):
        from pagely import backup, config, db, receipts, retrieval
        from pagely.rag import Assistant

        rid, path = self._make()
        old = os.environ["PAGELY_DATA_DIR"]
        new = tempfile.mkdtemp()
        os.environ["PAGELY_DATA_DIR"] = new
        config.invalidate_settings_cache()
        retrieval.invalidate_cache()
        try:
            out = backup.restore_backup(path)
            self.assertEqual(out["documents"], 2)
            self.assertTrue(out["chain_ok"], out)
            docs = db.list_documents()
            for d in docs:                                           # stored paths were repointed to the new location
                self.assertTrue(str(d["file_path"]).startswith(new) and Path(d["file_path"]).exists(), d["file_path"])
            self.assertEqual(receipts.verify_receipt(receipts.export(rid)).verdict, "valid")     # same signing key came along
            ans = Assistant(FakeLLM(good_answer)).ask("How long does standard delivery take?", session_id="r2")
            self.assertEqual(ans.status, "answered")
            self.assertTrue(receipts.verify_chain()[0])
            with self.assertRaises(backup.BackupError):               # never overwrites silently
                backup.restore_backup(path)
            out = backup.restore_backup(path, force=True)             # forced: old data is moved aside, not deleted
            self.assertTrue(list(Path(new).glob("pagely.db.before-restore-*")))
            self.assertTrue(list(Path(new).glob("uploads.before-restore-*")))
        finally:
            os.environ["PAGELY_DATA_DIR"] = old
            config.invalidate_settings_cache()
            retrieval.invalidate_cache()
            shutil.rmtree(new, ignore_errors=True)

    def test_snapshot_is_consistent_while_writing(self):
        import threading

        from pagely import backup, db

        stop = threading.Event()

        def writer():
            i = 0
            while not stop.is_set():
                db.log_query(session_id="w", mode="customer", question=f"q{i}", status="answered")
                i += 1

        t = threading.Thread(target=writer, daemon=True)
        t.start()
        try:
            time.sleep(0.05)
            paths = [backup.create_backup(Path(tempfile.mkdtemp())) for _ in range(3)]
        finally:
            stop.set()
            t.join(5)
        for p in paths:
            self.assertTrue(backup.verify_backup(p)["ok"], p)         # integrity_check passes on every snapshot taken mid-write

    def test_cli(self):
        _, path = self._make()
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / "scripts" / "backup.py"), *a], capture_output=True, text=True, timeout=60,
                                        env={**os.environ})
        ok = run("verify", str(path))
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertEqual(run("verify", str(path) + ".nope").returncode, 1)
        self.assertEqual(run("restore", str(path)).returncode, 2)      # existing data and no --force


if __name__ == "__main__":
    unittest.main()
