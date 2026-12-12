import json
import os
import shutil
import sys
import tempfile
import unittest

from tests.helpers import ROOT

sys.path.insert(0, str(ROOT / "scripts"))


class TestTemplates(unittest.TestCase):
    def setUp(self):
        self.old = os.environ.get("PAGELY_DATA_DIR")
        os.environ.update(EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
        self.tmp = tempfile.mkdtemp(prefix="pgltpl_")
        os.environ["PAGELY_DATA_DIR"] = self.tmp
        from pagely import config, retrieval

        config.invalidate_settings_cache()
        retrieval.invalidate_cache()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        if self.old is not None:
            os.environ["PAGELY_DATA_DIR"] = self.old

    def test_every_pack_loads_and_applies_its_settings(self):
        from pagely import config, dataio, db, templates

        self.assertEqual(set(templates.TEMPLATES), {"ecommerce", "hr", "university", "hotel", "saas", "clinic"})
        for tid, t in templates.TEMPLATES.items():
            db.init_db()
            out = templates.load_template(tid, wipe=True)
            self.assertEqual(out["loaded"], len(t.doc_files()), tid)
            s = config.settings()
            self.assertEqual((s.business_name, s.industry, s.guardrail, s.default_mode), (t.business_name, tid, t.guardrail, t.default_mode))
            docs = [d for d in db.list_documents() if d["processing_status"] == "ready"]
            self.assertEqual(len(docs), len(t.doc_files()), tid)
            self.assertTrue(all(d["chunks"] > 0 for d in docs), tid)
            self.assertEqual(templates.load_template(tid)["loaded"], 0)              # idempotent: second load skips everything
        self.assertEqual(config.settings().guardrail, "medical")                       # last pack loaded was the clinic
        dataio.wipe_workspace()

    def test_packs_have_suggestions_that_the_documents_can_answer(self):
        from pagely import templates

        for tid, t in templates.TEMPLATES.items():
            bank = json.loads(t.bank.read_text(encoding="utf-8"))["questions"]
            qs = {q["question"] for q in bank}
            for s in t.suggested:
                self.assertIn(s, qs, f"{tid}: suggested question is not covered by the evaluation bank: {s}")
            for q, _ in t.tryit:
                self.assertIn(q, qs, f"{tid}: try-it question is not covered by the evaluation bank: {q}")

    def test_banks_validate_against_documents(self):
        from run_eval import check_bank, new_workspace
        from pagely import templates

        for tid, t in templates.TEMPLATES.items():
            bank = json.loads(t.bank.read_text(encoding="utf-8"))["questions"]
            d = new_workspace(tid)
            try:
                self.assertEqual(check_bank(tid, bank), 0, tid)
                self.assertGreaterEqual(len(bank), 9, tid)
                cats = {q["answerable"] for q in bank}
                self.assertIn(False, cats, f"{tid}: bank needs unanswerable questions to test abstention")
            finally:
                shutil.rmtree(d, ignore_errors=True)
                os.environ["PAGELY_DATA_DIR"] = self.tmp

    def test_clinic_pack_blocks_medical_advice_end_to_end(self):
        from pagely import templates
        from pagely.rag import Assistant

        templates.load_template("clinic")
        ans = Assistant().ask("Should I take paracetamol for my fever before the visit?", log=False)
        self.assertEqual(ans.status, "guarded")
        ok = Assistant().ask("What are the outpatient hours?", log=False)
        self.assertEqual(ok.status, "answered")


if __name__ == "__main__":
    unittest.main()
