import os
import shutil
import tempfile
import threading
import unittest


class TestFirstUseRace(unittest.TestCase):
    """Found by load-testing: concurrent first requests each generated their own signing key, so early receipts became unverifiable."""

    def setUp(self):
        self.old = os.environ.get("PAGELY_DATA_DIR")
        self.tmp = tempfile.mkdtemp(prefix="pglrace_")
        os.environ["PAGELY_DATA_DIR"] = self.tmp
        os.environ.pop("RECEIPT_SECRET", None)
        from pagely import config, db

        config.invalidate_settings_cache()
        db.init_db()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        if self.old is None:
            os.environ.pop("PAGELY_DATA_DIR", None)
        else:
            os.environ["PAGELY_DATA_DIR"] = self.old
        from pagely import config

        config.invalidate_settings_cache()

    def test_simultaneous_first_use_yields_one_signing_key(self):
        from pagely import receipts

        n, barrier, ids, errors = 24, threading.Barrier(24), [], []

        def go():
            try:
                barrier.wait()
                ids.append(receipts.get_signer().key_id)
            except Exception as e:  # pragma: no cover
                errors.append(e)

        threads = [threading.Thread(target=go) for _ in range(n)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        self.assertEqual(len(set(ids)), 1, f"{len(set(ids))} different signing keys were created")
        self.assertEqual(receipts.get_signer().key_id, ids[0])                    # and it is the one that was persisted

    def test_receipts_issued_concurrently_all_verify_and_chain_cleanly(self):
        from pagely import receipts

        n, barrier, errors = 20, threading.Barrier(20), []

        def go(i):
            try:
                barrier.wait()
                payload = {"id": receipts.new_receipt_id(), "question": f"q{i}", "answer": "a", "evidence": [], "checks": [], "status": "refused",
                           "business": "t", "issued_at": "now", "engine": {}, "as_of": None, "trust_level": "n/a", "searched_without_evidence": [], "conflict": None, "language": "English"}
                receipts.issue(payload)
            except Exception as e:  # pragma: no cover
                errors.append(e)

        threads = [threading.Thread(target=go, args=(i,)) for i in range(n)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(errors, [])
        ok, count, msg = receipts.verify_chain()
        self.assertTrue(ok, msg)
        self.assertEqual(count, n)


if __name__ == "__main__":
    unittest.main()
