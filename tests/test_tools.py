import json
import subprocess
import sys
import unittest

from tests.helpers import ROOT, FakeLLM, KDTestCase, good_answer


class TestCalibrationLogic(unittest.TestCase):
    def test_recommend_picks_highest_threshold_keeping_recall(self):
        from pagely.calibrate import recommend

        rows = [
            {"answerable": True, "gold": [(0.62, 0.1)], "cands": [(0.62, 0.1)]},
            {"answerable": True, "gold": [(0.41, 0.2)], "cands": [(0.41, 0.2), (0.2, 0.1)]},
            {"answerable": True, "gold": [(0.33, 0.1)], "cands": [(0.33, 0.1)]},
            {"answerable": False, "gold": [], "cands": [(0.25, 0.1)]},
            {"answerable": False, "gold": [], "cands": [(0.12, 0.1)]},
            {"answerable": False, "gold": [], "cands": [(0.30, 0.6)]},     # high keyword coverage: never blocked by the gate
        ]
        r = recommend(rows, target_recall=1.0)
        self.assertAlmostEqual(r["recommended"], 0.33, places=2)          # any higher would lose the 0.33 gold passage
        t = {round(x["threshold"], 2): x for x in r["table"]}
        self.assertEqual(t[0.33]["gold_recall"], 1.0)
        self.assertAlmostEqual(t[0.34]["gold_recall"], 2 / 3)
        self.assertAlmostEqual(t[0.33]["blocked_unanswerable"], 2 / 3)    # the 0.25 and 0.12 questions are blocked, the covered one is not
        self.assertIsNone(recommend([{"answerable": True, "gold": [], "cands": []}])["recommended"])

    def test_keyword_coverage_cannot_inflate_the_recommendation(self):
        """A gold passage that only passes via keyword overlap must not let the tool recommend a high dense threshold."""
        from pagely.calibrate import recommend

        rows = [{"answerable": True, "gold": [(0.10, 0.9)], "cands": [(0.10, 0.9)]},   # passes the full gate at any t, but dense is only 0.10
                {"answerable": True, "gold": [(0.55, 0.1)], "cands": [(0.55, 0.1)]}]
        r = recommend(rows, target_recall=1.0)
        self.assertAlmostEqual(r["recommended"], 0.10, places=2)
        t = {round(x["threshold"], 2): x for x in r["table"]}
        self.assertEqual(t[0.9]["gold_recall_full_gate"], 0.5)            # (the second gold passage fails the gate at 0.9)
        self.assertEqual(t[0.5]["gold_recall_full_gate"], 1.0)           # full-gate recall looks perfect at 0.5, which dense-only recall rejects
        self.assertEqual(t[0.5]["gold_recall"], 0.5)


class TestReceiptVerifierScript(KDTestCase):
    docs = ("shipping_policy.pdf",)

    def run_script(self, *args):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "verify_receipt.py"), *args], capture_output=True, text=True, timeout=60)

    def test_offline_verification_and_tamper_detection(self):
        import tempfile
        from pathlib import Path

        from pagely import receipts
        from pagely.rag import Assistant

        a = Assistant(FakeLLM(good_answer))
        docs = [receipts.export(a.ask("How long does standard delivery take?", session_id="v").receipt_id) for _ in range(3)]
        if docs[0]["alg"] != "ed25519":
            self.skipTest("cryptography not installed: Ed25519 offline verification unavailable")
        d = Path(tempfile.mkdtemp())
        single, many, forged = d / "one.json", d / "many.jsonl", d / "forged.json"
        single.write_text(json.dumps(docs[0]))
        many.write_text("\n".join(json.dumps(x) for x in docs))
        bad = json.loads(json.dumps(docs[0]))
        bad["payload"]["answer"] = "Free delivery forever."
        forged.write_text(json.dumps(bad))

        ok = self.run_script(str(single), "--public-key", docs[0]["public_key"])
        self.assertEqual(ok.returncode, 0, ok.stdout + ok.stderr)
        self.assertIn("all checks passed", ok.stdout)
        chain = self.run_script(str(many), "--public-key", docs[0]["public_key"])
        self.assertEqual(chain.returncode, 0, chain.stdout)
        self.assertEqual(chain.stdout.count("chain-link OK"), 3)
        self.assertEqual(self.run_script(str(forged)).returncode, 1)                       # content changed
        self.assertEqual(self.run_script(str(single), "--public-key", "A" * 43 + "=").returncode, 1)   # wrong pinned key


if __name__ == "__main__":
    unittest.main()
