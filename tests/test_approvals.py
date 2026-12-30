import os
import shutil
import tempfile
import unittest
from pathlib import Path

GOOD = "correct-Horse-9battery"
V1 = "Return Policy\nPolicy ID: RET-9\nVersion: 1\nEffective date: 2026-01-01\n\nReturns are accepted within 7 days of delivery."
V2 = "Return Policy\nPolicy ID: RET-9\nVersion: 2\nEffective date: 2026-06-01\n\nReturns are accepted within 14 days of delivery."
GIFT = "Gift Wrapping\n\nGift wrapping costs Rs. 49 per parcel and is available for prepaid orders."


class Base(unittest.TestCase):
    KEYS = ("PAGELY_DATA_DIR", "EMBEDDING_BACKEND", "LLM_PROVIDER", "ALLOW_SELF_APPROVAL")

    def setUp(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        self.tmp = tempfile.mkdtemp(prefix="pglappr_")
        os.environ.update(PAGELY_DATA_DIR=self.tmp, EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
        os.environ.pop("ALLOW_SELF_APPROVAL", None)
        from pagely import auth, config, db

        config.invalidate_settings_cache()
        db.init_db()
        self.auth, self.db = auth, db
        self._iters, auth.ITERATIONS = auth.ITERATIONS, 1000

    def tearDown(self):
        self.auth.ITERATIONS = self._iters
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        from pagely import config

        config.invalidate_settings_cache()

    def upload(self, text, name, **kw):
        from pagely import ingest

        p = Path(self.tmp) / name
        p.write_text(text, encoding="utf-8")
        return ingest.ingest_file(p, **kw)

    def ask(self, q):
        from pagely.rag import Assistant

        return Assistant().ask(q, mode="customer", session_id="t")


class TestHeldContentIsInvisible(Base):
    def test_a_pending_document_cannot_be_answered_from_until_approved(self):
        from pagely import approvals, suggestions

        doc = self.upload(GIFT, "gift.txt", hold_for_approval=True, submitted_by="eds")
        self.assertEqual(self.ask("How much does gift wrapping cost?").status, "refused")
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM suggestions").fetchone()[0], 0)      # no suggested questions either
        self.assertEqual([d["id"] for d in approvals.pending()], [doc])
        approvals.approve(doc, "open-mode", "admin", "open")
        a = self.ask("How much does gift wrapping cost?")
        self.assertIn("49", a.text)
        self.assertEqual(approvals.pending(), [])
        self.assertEqual(self.db.get_document(doc)["approved_by"], "open-mode")

    def test_a_pending_replacement_keeps_the_current_version_live(self):
        from pagely import approvals

        old = self.upload(V1, "returns_v1.txt")
        new = self.upload(V2, "returns_v2.txt", replace_doc_id=old, hold_for_approval=True, submitted_by="eds")
        self.assertIsNotNone(self.db.get_document(old))                                            # not deleted yet
        before = self.ask("How many days do I have to return?")
        self.assertIn("7 days", before.text)
        self.assertNotIn("14 days", before.text)
        approvals.approve(new, "open-mode", "admin", "open")
        self.assertIsNone(self.db.get_document(old))
        after = self.ask("How many days do I have to return?")
        self.assertIn("14 days", after.text)
        self.assertEqual(self.db.get_document(new)["status"], "current")

    def test_the_same_pending_file_cannot_be_queued_twice(self):
        from pagely import ingest

        self.upload(GIFT, "gift.txt", hold_for_approval=True)
        with self.assertRaises(ingest.DuplicateDocument):
            self.upload(GIFT, "gift2.txt", hold_for_approval=True)


class TestWhoMayApprove(Base):
    def setUp(self):
        super().setUp()
        for name, role in (("asha", "admin"), ("ravi", "admin"), ("eds", "editor")):
            self.auth.create_user(name, GOOD, role)

    def test_four_eyes_and_roles(self):
        from pagely import approvals

        by_editor = self.upload(GIFT, "gift.txt", hold_for_approval=True, submitted_by="eds")
        with self.assertRaisesRegex(approvals.ApprovalError, "approver"):
            approvals.approve(by_editor, "eds", "editor", "accounts")                              # editors cannot approve
        by_admin = self.upload(V1, "r.txt", hold_for_approval=True, submitted_by="asha")
        with self.assertRaisesRegex(approvals.ApprovalError, "four-eyes"):
            approvals.approve(by_admin, "asha", "admin", "accounts")                               # not your own
        approvals.approve(by_admin, "ravi", "admin", "accounts")                                    # a second admin can
        approvals.approve(by_editor, "asha", "admin", "accounts")

    def test_one_person_override(self):
        from pagely import approvals, config

        doc = self.upload(GIFT, "gift.txt", hold_for_approval=True, submitted_by="asha")
        os.environ["ALLOW_SELF_APPROVAL"] = "1"
        config.invalidate_settings_cache()
        approvals.approve(doc, "asha", "admin", "accounts")
        self.assertEqual(self.db.get_document(doc)["processing_status"], "ready")

    def test_approving_twice_is_refused(self):
        from pagely import approvals

        doc = self.upload(GIFT, "gift.txt", hold_for_approval=True, submitted_by="eds")
        approvals.approve(doc, "asha", "admin", "accounts")
        with self.assertRaisesRegex(approvals.ApprovalError, "no longer waiting"):
            approvals.approve(doc, "ravi", "admin", "accounts")

    def test_reject_or_withdraw_removes_only_the_pending_item(self):
        from pagely import approvals

        old = self.upload(V1, "returns_v1.txt")
        new = self.upload(V2, "returns_v2.txt", replace_doc_id=old, hold_for_approval=True, submitted_by="eds")
        path = Path(self.db.get_document(new)["file_path"])
        with self.assertRaises(approvals.ApprovalError):
            approvals.reject(new, "someone-else", "support")                                        # neither approver nor submitter
        approvals.reject(new, "asha", "admin", "14 days is not agreed yet")
        self.assertIsNone(self.db.get_document(new))
        self.assertFalse(path.exists())
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (new,)).fetchone()[0], 0)
        self.assertIn("7 days", self.ask("How many days do I have to return?").text)
        mine = self.upload(GIFT, "gift.txt", hold_for_approval=True, submitted_by="eds")
        approvals.reject(mine, "eds", "editor")                                                      # the submitter may withdraw
        actions = {a["action"]: a["detail"] for a in self.auth.list_audit()}
        self.assertIn("14 days is not agreed yet", actions["approval.rejected"])
        self.assertIn("approval.withdrawn", actions)


class TestOwnerAnswers(Base):
    def test_a_gap_stays_open_until_its_answer_is_approved(self):
        from pagely import approvals, authoring

        q = self.ask("Do you offer a student discount?")
        self.assertEqual(q.status, "refused")
        out = authoring.publish_answer("Do you offer a student discount?", "Yes, students get 10% off with a valid ID.", query_ids=[q.query_id],
                                       hold_for_approval=True, submitted_by="eds")
        self.assertTrue(out["pending"])
        with self.db.connect() as c:
            self.assertIsNone(c.execute("SELECT resolved_by FROM queries WHERE id=?", (q.query_id,)).fetchone()[0])
        self.assertEqual(self.ask("Do you offer a student discount?").status, "refused")
        approvals.approve(out["doc_id"], "open-mode", "admin", "open")
        with self.db.connect() as c:
            self.assertEqual(c.execute("SELECT resolved_by FROM queries WHERE id=?", (q.query_id,)).fetchone()[0], out["doc_id"])
        self.assertIn("10%", self.ask("Do you offer a student discount?").text)


if __name__ == "__main__":
    unittest.main()
