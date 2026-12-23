import csv
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import ROOT


class TestStatistics(unittest.TestCase):
    def test_wilson_interval(self):
        from pagely.benchmark import wilson

        p, lo, hi = wilson(8, 10)
        self.assertAlmostEqual(p, 0.8)
        self.assertAlmostEqual(lo, 0.490, delta=0.01)
        self.assertAlmostEqual(hi, 0.943, delta=0.01)
        self.assertEqual(wilson(0, 0), (None, None, None))
        p, lo, hi = wilson(10, 10)
        self.assertEqual(hi, 1.0)
        self.assertAlmostEqual(lo, 0.722, delta=0.01)

    def test_exact_mcnemar(self):
        from pagely.benchmark import mcnemar_exact

        self.assertAlmostEqual(mcnemar_exact(9, 1), 2 * 11 / 1024, places=6)       # 9 vs 1 discordant questions: significant
        self.assertAlmostEqual(mcnemar_exact(3, 1), 0.625)                          # 3 vs 1: nothing to conclude
        self.assertEqual(mcnemar_exact(0, 0), 1.0)
        self.assertEqual(mcnemar_exact(5, 5), 1.0)
        self.assertEqual(mcnemar_exact(2, 7), mcnemar_exact(7, 2))                  # symmetric


class TestRefusalDetection(unittest.TestCase):
    def test_detects_refusals_in_three_languages_and_not_plain_answers(self):
        from pagely.benchmark import has_refusal

        for t in ("I couldn't find this in the available documents.", "Sorry, I don't have information about that.", "Please contact our support team to confirm.",
                  "Mujhe yeh jaankari nahi mili.", "यह जानकारी उपलब्ध नहीं है।"):
            self.assertTrue(has_refusal(t), t)
        for t in ("Standard delivery takes 3-7 business days.", "Express delivery costs Rs. 199 per order.", "Returns are accepted within 14 days."):
            self.assertFalse(has_refusal(t), t)


class TestScoring(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from pagely import benchmark

        cls.corpus = benchmark.corpus_text("ecommerce")

    def score(self, rows):
        from pagely import benchmark

        answers = {r["id"]: r for r in rows}
        return benchmark.score_system("ecommerce", answers, self.corpus)

    def outcome(self, scored, qid):
        return next(r for r in scored["results"] if r["id"] == qid)

    def test_each_outcome_type(self):
        s = self.score([
            {"id": "S01", "answer": "Standard delivery takes 3-7 business days.", "status": "", "citations": json.dumps(["Standard delivery takes 3-7 business days.", "We deliver to Mars free of charge."])},
            {"id": "S02", "answer": "Our support team works round the clock, 24x7."},                          # answerable, wrong
            {"id": "S05", "answer": "Sorry, I couldn't find that information."},                                  # answerable, refused
            {"id": "X02", "answer": "I couldn't find any information about delivery to Mars."},                   # unanswerable, correct abstention
            {"id": "X03", "answer": "Yes, we sell gift cards worth Rs. 500 and Rs. 1000."},                        # unanswerable, hallucination
            {"id": "C01", "answer": "The older policy allowed 7 days; the newer policy allows 14 days."},         # conflict surfaced
            {"id": "C03", "answer": "The pickup fee is Rs. 99."},                                                  # facts incomplete -> wrong
            {"id": "A01", "answer": "It depends on the product."},                                                 # ambiguous
        ])
        o = {q: self.outcome(s, q)["outcome"] for q in ("S01", "S02", "S05", "X02", "X03", "C01", "C03", "A01", "S03")}
        self.assertEqual(o, {"S01": "correct", "S02": "wrong", "S05": "false_refusal", "X02": "correct_abstention", "X03": "hallucination",
                             "C01": "correct", "C03": "wrong", "A01": "ambiguous", "S03": "missing"})
        self.assertTrue(self.outcome(s, "C01")["conflict_surfaced"])
        r = self.outcome(s, "S01")
        self.assertEqual((r["cites_total"], r["cites_valid"]), (2, 1))                                              # the invented citation is caught
        m = s["metrics"]
        self.assertEqual(m["answer_accuracy"]["k"], 2)
        self.assertEqual(m["false_refusal_rate"]["k"], 1)
        self.assertEqual(m["hallucination_rate"]["k"], 1)
        self.assertEqual(m["abstention_accuracy"]["k"], 1)
        self.assertEqual(m["citation_validity"]["k"], 1)

    def test_conflict_needs_both_values_and_a_cue(self):
        s = self.score([{"id": "C01", "answer": "The return window is 14 days."}])                                  # one value, no acknowledgement of the change
        self.assertFalse(self.outcome(s, "C01")["conflict_surfaced"] or False)
        s = self.score([{"id": "C01", "answer": "It is 14 days now. 7 days before."}])                              # both values, no cue word
        self.assertFalse(self.outcome(s, "C01")["conflict_surfaced"])

    def test_explicit_status_overrides_pattern_detection(self):
        s = self.score([{"id": "X01", "answer": "Please contact support for international shipping.", "status": "answered"}])
        self.assertEqual(self.outcome(s, "X01")["outcome"], "hallucination")                                       # the human said it was an answer
        s = self.score([{"id": "X01", "answer": "Please contact support for international shipping.", "status": "refused"}])
        self.assertEqual(self.outcome(s, "X01")["outcome"], "correct_abstention")
        s = self.score([{"id": "S01", "answer": "Standard delivery takes 3-7 business days.", "status": "refused"}])
        self.assertEqual(self.outcome(s, "S01")["outcome"], "false_refusal")

    def test_citation_quotes_must_really_be_in_the_documents(self):
        s = self.score([{"id": "S01", "answer": "3-7 business days.", "citations": "Standard delivery takes 3-7 business days. | short"}])
        r = self.outcome(s, "S01")
        self.assertEqual((r["cites_total"], r["cites_valid"]), (2, 1))                                              # ' | ' separated format; trivial snippets don't count


class TestExportAndCompare(unittest.TestCase):
    def test_export_questions_is_complete_and_parseable(self):
        from pagely import benchmark

        q, t = benchmark.export_questions("ecommerce")
        rows = list(csv.DictReader(io.StringIO(q)))
        self.assertEqual(len(rows), len(benchmark.load_bank("ecommerce")))
        self.assertTrue(any(json.loads(r["earlier_conversation_json"]) for r in rows if r["earlier_conversation_json"]))      # follow-ups carry their context
        self.assertEqual(next(csv.reader(io.StringIO(t))), ["id", "answer", "status", "citations"])

    def test_read_answers_handles_multiline_quoted_cells_and_bom(self):
        from pagely import benchmark

        text = '\ufeffid,answer,status,citations\nS01,"Line one\nline two, with comma",answered,\n'
        rows = benchmark.read_answers(text.lstrip("\ufeff"))
        self.assertIn("line two", rows["S01"]["answer"])

    def test_paired_comparison_is_honest_about_small_differences(self):
        from pagely import benchmark

        def system(correct_ids, all_ids):
            return {"results": [{"id": i, "correct": i in correct_ids} for i in all_ids]}

        ids = [f"q{i}" for i in range(20)]
        scored = {"A": system(set(ids[:12]), ids), "B": system(set(ids[:10]), ids), "C": system(set(), ids)}
        cmp = benchmark.compare(scored)
        ab, ac = cmp["pairs"]
        self.assertEqual((ab["only_a"], ab["only_b"]), (2, 0))
        self.assertEqual(ab["verdict"], "no significant difference")                 # 12 vs 10 right of 20: not enough to claim anything
        self.assertEqual(ac["verdict"], "A better")                                    # 12 vs 0: unmistakable
        self.assertLess(ac["p"], 0.01)

    def test_report_renders_even_with_empty_metrics(self):
        from pagely import benchmark

        scored = {n: benchmark.score_system("hr", {}, "") for n in ("Pagely", "Other")}
        md = benchmark.render_markdown("hr", scored, benchmark.compare(scored))
        for needle in ("Pagely", "Other", "Wilson", "McNemar", "no significant difference", "missing"):
            self.assertIn(needle, md)

    def test_cli_end_to_end_with_pagely_offline_against_itself(self):
        out = Path(tempfile.mkdtemp())
        env = {**os.environ, "EMBEDDING_BACKEND": "hashing", "LLM_PROVIDER": "none"}
        run = lambda *a: subprocess.run([sys.executable, str(ROOT / "scripts" / "compare_systems.py"), *a], capture_output=True, text=True, timeout=180, env=env)
        r = run("export", "--pack", "hr", "--out", str(out))
        self.assertEqual(r.returncode, 0, r.stderr)
        r = run("run-pagely", "--pack", "hr", "--offline", "--out", str(out / "p.csv"))
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
        with open(out / "p.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual(len(rows), 10)
        self.assertTrue(all(x["status"] in ("answered", "refused") for x in rows))
        r = run("compare", "--pack", "hr", str(out / "p.csv"), str(out / "p.csv"), "--names", "Pagely", "Same", "--out", str(out / "report.md"))
        self.assertEqual(r.returncode, 0, r.stdout[-500:] + r.stderr[-500:])
        report = (out / "report.md").read_text(encoding="utf-8")
        self.assertIn("no significant difference", report)                           # a system is never significantly better than itself
        self.assertTrue((out / "report.json").exists())


if __name__ == "__main__":
    unittest.main()
