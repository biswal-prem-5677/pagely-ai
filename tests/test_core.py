import shutil
import tempfile
import unittest
from pathlib import Path

from tests.helpers import SAMPLES, FakeLLM, KDTestCase


class TestChunking(unittest.TestCase):
    def test_headings_bullets_and_size(self):
        from pagely.ingest import chunk_page

        text = "1. Return window\nMost items can be returned within 14 days of delivery.\n\n2. Conditions\n• Unused item\n• Original box\n"
        ch = chunk_page(text, 900, 150)
        self.assertTrue(ch)
        self.assertIn("14 days", ch[0]["text"])
        long = "Sentence number one is here. " * 120
        parts = chunk_page(long, 400, 50)
        self.assertGreater(len(parts), 3)
        self.assertTrue(all(len(p["text"]) <= 520 for p in parts))

    def test_paragraphs_recovered_without_blank_lines(self):
        """pypdf/PyMuPDF often drop blank lines: paragraph starts and sentence-case headings must still be found."""
        from pagely.ingest import _units

        page = ("Orders\n"
                "How do I track my order? Open My Orders and select the order. A tracking link is also sent by SMS and\n"
                "email after dispatch.\n"
                "Can I cancel my order? You can cancel before dispatch from My Orders.\n"
                "Returns and refunds\n"
                "What is the return window? Most products have a 14 day window.\n")
        units = _units(page)
        heads = [t for t, h in units if h]
        bodies = [t for t, h in units if not h]
        self.assertEqual(heads, ["Orders", "Returns and refunds"])
        self.assertEqual(len(bodies), 3)
        self.assertTrue(bodies[0].endswith("email after dispatch."))  # wrapped line re-joined
        self.assertTrue(bodies[1].startswith("Can I cancel"))

    def test_metadata_and_family(self):
        from pagely.ingest import detect_metadata, parse_date, _norm_family

        m = detect_metadata("x.pdf", ["Return Policy\nPolicy ID: NC-RET\nVersion: 2.0\nEffective date: 1 January 2026\nAudience: internal"])
        self.assertEqual((m["family"], m["version"], m["effective_date"], m["audience"]), ("nc-ret", "2.0", "2026-01-01", "internal"))
        self.assertEqual(parse_date("01/02/2025"), "2025-02-01")
        self.assertEqual(_norm_family("return_policy_2025"), _norm_family("Return-Policy-v2-final"))


class TestIngestLifecycle(KDTestCase):
    docs = ("return_policy_2025.pdf", "return_policy_2026.pdf", "refund_policy.pdf")

    def test_versions_and_status(self):
        from pagely import db

        by = {d["filename"]: d for d in db.list_documents() if d["filename"].startswith(("return_policy", "refund_policy"))}
        self.assertEqual(by["return_policy_2025.pdf"]["status"], "superseded")
        self.assertEqual(by["return_policy_2026.pdf"]["status"], "current")
        self.assertEqual(by["return_policy_2026.pdf"]["effective_date"], "2026-01-01")
        self.assertTrue(all(d["processing_status"] == "ready" and d["chunks"] > 0 for d in by.values()))

    def test_duplicate_rejected(self):
        from pagely import ingest

        with self.assertRaises(ingest.DuplicateDocument):
            ingest.ingest_file(SAMPLES / "refund_policy.pdf")

    def test_delete_removes_everything(self):
        from pagely import db, ingest, retrieval

        did = ingest.ingest_file(SAMPLES / "shipping_policy.pdf")
        path = Path(db.get_document(did)["file_path"])
        self.assertTrue(path.exists())
        res = retrieval.retrieve(["How long does standard delivery take?"])
        self.assertIn("shipping_policy.pdf", {h.filename for h in res.hits})
        self.assertTrue(ingest.delete_document(did))
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT COUNT(*) FROM chunks WHERE doc_id=?", (did,)).fetchone()[0], 0)
            self.assertEqual(c.execute("SELECT COUNT(*) FROM suggestions WHERE doc_id=?", (did,)).fetchone()[0], 0)
        self.assertFalse(path.exists())
        res = retrieval.retrieve(["How long does standard delivery take?"])
        self.assertNotIn("shipping_policy.pdf", {h.filename for h in res.hits})

    def test_replace_document(self):
        from pagely import db, ingest

        tmp = Path(tempfile.mkdtemp())
        newf = tmp / "refund_policy_v2.txt"
        newf.write_text("Refund Policy\nPolicy ID: NC-REF\nVersion: 2.0\nEffective date: 1 March 2026\n\n1. Refund time\nRefunds are issued within 2 business days.\n")
        old = db.get_document(self.ids["refund_policy.pdf"])
        new_id = ingest.ingest_file(newf, replace_doc_id=old["id"])
        self.assertIsNone(db.get_document(old["id"]))
        self.assertEqual(db.get_document(new_id)["replaced_from"], old["id"])
        self.assertEqual(db.get_document(new_id)["family"], "nc-ref")
        shutil.rmtree(tmp)
        self.ids["refund_policy.pdf"] = new_id

    def test_failed_ingest_is_visible(self):
        from pagely import db, ingest

        bad = Path(tempfile.mkdtemp()) / "empty.txt"
        bad.write_text("   \n  ")
        with self.assertRaises(ingest.IngestError):
            ingest.ingest_file(bad)
        self.assertTrue(any(d["filename"] == "empty.txt" and d["processing_status"] == "failed" for d in db.list_documents()))


class TestRetrievalAndAccess(KDTestCase):
    docs = ("shipping_policy.pdf", "payment_faq.pdf", "employee_handbook.pdf", "return_policy_2025.pdf", "return_policy_2026.pdf")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from pagely import db

        db.update_document(cls.ids["employee_handbook.pdf"], audience="internal")
        db.bump_kb_version()

    def test_relevant_hit_and_citation_metadata(self):
        from pagely import retrieval

        res = retrieval.retrieve(["How much does express delivery cost?"])
        self.assertTrue(res.passed)
        top = res.hits[0]
        self.assertEqual(top.filename, "shipping_policy.pdf")
        self.assertGreaterEqual(top.page, 1)
        self.assertTrue(top.sid.startswith("S"))

    def test_internal_docs_hidden_from_customers(self):
        from pagely import retrieval

        q = ["How many casual leave days do employees get?"]
        cust = retrieval.retrieve(q, retrieval.CUSTOMER_AUDIENCES)
        self.assertNotIn("employee_handbook.pdf", {h.filename for h in cust.hits})
        emp = retrieval.retrieve(q, retrieval.EMPLOYEE_AUDIENCES)
        self.assertEqual(emp.hits[0].filename, "employee_handbook.pdf")

    def test_siblings_surface_together(self):
        from pagely import retrieval

        res = retrieval.retrieve(["What is the return window?"])
        files = {h.filename for h in res.hits}
        self.assertTrue({"return_policy_2025.pdf", "return_policy_2026.pdf"} <= files)

    def test_gate_blocks_unrelated(self):
        from pagely import retrieval

        res = retrieval.retrieve(["quantum chromodynamics lagrangian"])
        self.assertFalse(res.passed)


class TestAssistantWithFakeLLM(KDTestCase):
    docs = ("shipping_policy.pdf", "return_policy_2025.pdf", "return_policy_2026.pdf")

    def _ask(self, answer, q="How long does standard delivery take?", **kw):
        from pagely.rag import Assistant

        llm = FakeLLM(answer)
        return Assistant(llm).ask(q, log=False, **kw), llm

    def test_verified_answer(self):
        ans, llm = self._ask({
            "answerable": "full", "answer": "Standard delivery takes 3-7 business days [S1].",
            "citations": [{"source": "S1", "quote": "Standard delivery takes 3-7 business days."}],
        })
        self.assertEqual(ans.status, "answered")
        self.assertEqual(ans.citations[0].filename, "shipping_policy.pdf")
        self.assertEqual(ans.verification["verified_exact"], 1)
        self.assertEqual(ans.warnings, [])

    def test_paraphrased_quote_is_repaired_or_dropped(self):
        ans, _ = self._ask({
            "answerable": "full", "answer": "Takes 3-7 business days [S1].",
            "citations": [{"source": "S1", "quote": "Standard delivery usually takes 3-7 business days"}],
        })
        self.assertEqual(ans.status, "answered")
        self.assertTrue(ans.citations[0].repaired)
        self.assertIn("Standard delivery takes 3-7 business days", ans.citations[0].quote)

    def test_fabricated_citation_withholds_answer(self):
        ans, _ = self._ask({
            "answerable": "full", "answer": "Delivery to Mars is free [S1].",
            "citations": [{"source": "S1", "quote": "We deliver to Mars free of charge on all orders."}],
        })
        self.assertEqual(ans.status, "refused")
        self.assertEqual(ans.citations, [])
        self.assertTrue(any("could be verified" in w for w in ans.warnings))

    def test_model_refusal(self):
        ans, _ = self._ask({"answerable": "none", "answer": "I couldn't find that in the documents.", "citations": []}, q="Do you deliver to Mars by shipping?")
        self.assertEqual(ans.status, "refused")

    def test_unsupported_number_warning_and_marker_cleanup(self):
        ans, _ = self._ask({
            "answerable": "full", "answer": "Delivery takes 3-7 business days [S1] and costs 4999 [S9].",
            "citations": [{"source": "S1", "quote": "Standard delivery takes 3-7 business days."}],
        })
        checks = {c["id"]: c for c in ans.trust["checks"]}
        self.assertEqual(checks["numbers"]["status"], "warn")
        self.assertIn("4999", checks["numbers"]["detail"])
        self.assertNotEqual(ans.trust["level"], "verified")
        self.assertNotIn("[S9]", ans.text)

    def test_conflict_requires_two_documents(self):
        two = {
            "answerable": "full", "answer": "Older policy says 7 days [S1]; the newer one says 14 days [S2].",
            "citations": [],
            "conflict": {"detected": True, "explanation": "Versions differ.", "sources": ["S1", "S2"], "newer_source": "S2"},
        }

        def build(prompt):
            import re

            quotes = {}
            for sid, fname, text in re.findall(r"\[(S\d+)\] file=(\S+) .*?\"\"\"\n(.*?)\n\"\"\"", prompt, re.S):
                if "return_policy" in fname:
                    m = re.search(r"Most products can be returned within (\d+) days of delivery\.", text)
                    if m:
                        quotes[fname] = (sid, m.group(0))
            two["citations"] = [{"source": s, "quote": q} for s, q in quotes.values()]
            two["answer"] = " ".join(f"[{s}]" for s, _ in quotes.values())
            return two

        ans, llm = self._ask(build, q="What is the return window?")
        self.assertEqual(ans.status, "conflict")
        self.assertEqual({c.filename for c in ans.citations}, {"return_policy_2025.pdf", "return_policy_2026.pdf"})
        self.assertIn("SUPERSEDED", llm.calls[-1][1])
        self.assertIn("CURRENT", llm.calls[-1][1])

    def test_llm_not_called_when_nothing_relevant(self):
        ans, llm = self._ask({"answerable": "full"}, q="quantum chromodynamics lagrangian")
        self.assertEqual(ans.status, "refused")
        self.assertEqual([c for c in llm.calls if "SOURCES" in c[1]], [])

    def test_llm_failure_degrades_to_extractive(self):
        from pagely.rag import Assistant

        class Boom(FakeLLM):
            def generate_json(self, system, prompt):
                if "SOURCES" in prompt:
                    raise RuntimeError("quota")
                return super().generate_json(system, prompt)

        ans = Assistant(Boom()).ask("How much does standard delivery take?", log=False)
        self.assertTrue(ans.citations)
        self.assertTrue(any("LLM unavailable" in w for w in ans.warnings))

    def test_smalltalk_and_followup_condensing(self):
        from pagely.rag import Assistant, heuristic_understand

        self.assertEqual(Assistant(FakeLLM()).ask("hello", log=False).status, "smalltalk")
        u = heuristic_understand("What about electronics?", [{"role": "user", "content": "What is your return policy?"}])
        self.assertIn("return policy", u["search_query"].lower())

    def test_language_and_intents(self):
        from pagely.text_utils import detect_language
        from pagely.rag import COMPLAINT_RE, LIVE_DATA_RE

        self.assertEqual(detect_language("Bhai, agar product damaged aaya toh refund milega?"), "Hinglish")
        self.assertEqual(detect_language("डिलीवरी में कितने दिन लगते हैं?"), "Hindi")
        self.assertEqual(detect_language("How long is delivery?"), "English")
        self.assertTrue(COMPLAINT_RE.search("This is a scam, I will go to consumer court"))
        self.assertTrue(LIVE_DATA_RE.search("where is my order?"))
        for complaint in ("My parcel never arrived, I want a refund.", "My product arrived damaged", "I received a broken item", "I was charged twice!",
                          "Order not delivered yet", "Mera order abhi tak nahi aaya", "My order is not delivered yet"):
            self.assertTrue(COMPLAINT_RE.search(complaint), complaint)
        for policy_question in ("What is the refund policy?", "Can I return an item that arrived damaged?", "What happens if my order never arrives?",
                                "Will I be charged twice if the payment fails?", "How do I report a damaged product?", "Order kab tak aayega?"):
            self.assertFalse(COMPLAINT_RE.search(policy_question), policy_question)


class TestFaqAndRefusalSafety(KDTestCase):
    docs = ("shipping_policy.pdf",)

    def test_faq_rows_are_separate_chunks(self):
        from pagely.ingest import chunk_page

        ch = chunk_page("Q: Do you gift wrap?\nA: Yes, for free.\n\nQ: Can I pay by cheque?\nA: No.", 900, 150)
        self.assertEqual(len(ch), 2)
        self.assertTrue(ch[0]["text"].startswith("Q: Do you gift wrap?"))

    def _ask(self, answer):
        from pagely.rag import Assistant

        llm = FakeLLM(answer)
        return Assistant(llm).ask("How long does standard delivery take to Mars?", log=False), llm

    def test_refusal_with_invented_figures_is_replaced(self):
        ans, llm = self._ask({"answerable": "none", "answer": "Delivery to Mars costs 9999 and takes 77 days.", "citations": []})
        self.assertTrue([c for c in llm.calls if "SOURCES" in c[1]], "LLM path was not reached")
        self.assertEqual(ans.status, "refused")
        self.assertNotIn("9999", ans.text)
        self.assertIn("couldn't find", ans.text)

    def test_clean_model_refusal_is_kept(self):
        ans, _ = self._ask({"answerable": "none", "answer": "That is not covered in the available documents. Please contact support.", "citations": []})
        self.assertEqual(ans.status, "refused")
        self.assertIn("not covered", ans.text)

    def test_prompt_contains_grounding_rules(self):
        _, llm = self._ask({"answerable": "none", "answer": "", "citations": []})
        system = [c[0] for c in llm.calls if "SOURCES" in c[1]][0]
        for needle in ("VERBATIM", "SUPERSEDED", "never mention", "conflict"):
            self.assertIn(needle.lower(), system.lower())


class TestAnalyticsTicketsSuggestions(KDTestCase):
    docs = ("shipping_policy.pdf", "payment_faq.pdf")

    def test_logging_analytics_and_tickets(self):
        from pagely import analytics, db
        from pagely.rag import Assistant, escalate

        a = Assistant(FakeLLM())
        for q in ["Do you ship to Japan?", "Is shipping to Japan possible?", "Do you offer gift wrapping?"]:
            res = a.ask(q, session_id="s1", log=True)
        refused = a.ask("quantum chromodynamics lagrangian", session_id="s2")
        self.assertEqual(refused.status, "refused")
        a.ask("hello", session_id="s3")  # smalltalk excluded
        tid = escalate(refused, [], name="Asha", contact="asha@example.com")
        self.assertTrue(tid.startswith("T-"))
        t = db.list_tickets()[0]
        self.assertIn("quantum", t["summary"])
        db.update_ticket(tid, "resolved", "done")
        self.assertEqual(db.list_tickets("resolved")[0]["id"], tid)
        s = analytics.summary()
        self.assertFalse(s["empty"])
        self.assertEqual(s["conversations"], 2)
        self.assertGreaterEqual(s["refused"], 1)
        self.assertEqual(s["escalated"], 1)
        db.set_feedback(refused.query_id, -1)
        self.assertEqual(analytics.summary()["thumbs_down"], 1)

    def test_suggestions_are_generated(self):
        from pagely import suggestions

        qs = suggestions.sample_suggestions(("customer", "both"), 6, seed=1)
        self.assertTrue(len(qs) >= 3)
        self.assertTrue(all(q.endswith("?") or q.startswith("Tell me") for q in qs))


class TestCompare(KDTestCase):
    docs = ("return_policy_2025.pdf", "return_policy_2026.pdf")

    def test_offline_compare_orders_by_date_and_finds_changes(self):
        from pagely.compare import compare_documents, version_groups

        self.assertEqual(len(version_groups()), 1)
        r = compare_documents(self.ids["return_policy_2026.pdf"], self.ids["return_policy_2025.pdf"])
        self.assertEqual(r["old"]["filename"], "return_policy_2025.pdf")
        joined = " ".join(f"{c['old']} {c['new']}" for c in r["changes"])
        self.assertIn("14 days", joined)
        self.assertIn("Rs. 99", joined)
        self.assertTrue(any("14" in c["numbers_changed"] for c in r["changes"]))


class TestNonEnglishWithoutAModel(KDTestCase):
    """Found with the real embedding model in CI: without an AI model, Hindi/Hinglish questions are refused because only words
    are matched. The refusal must say so instead of implying the documents don't contain the answer."""
    docs = ("shipping_policy.pdf",)

    def test_refusal_tells_non_english_users_to_try_english(self):
        from pagely.rag import Assistant

        hi = Assistant().ask("डिलीवरी में कितने दिन लगते हैं?", session_id="h")
        self.assertEqual(hi.status, "refused")
        self.assertIn("अंग्रेज़ी में भी", hi.text)
        mix = Assistant().ask("Standard delivery mein kitne din lagte hain?", session_id="h2")
        self.assertEqual(mix.status, "refused")
        self.assertIn("English mein bhi", mix.text)
        en = Assistant().ask("Do you ship to Japan?", session_id="e")
        self.assertEqual(en.status, "refused")
        self.assertNotIn("English", en.text)

    def test_with_a_model_connected_there_is_no_such_hint(self):
        from pagely.rag import Assistant

        class HindiModel(FakeLLM):
            def generate_json(self, system, prompt):
                out = super().generate_json(system, prompt)
                if system.startswith("You prepare a user message"):
                    out["language"] = "Hindi"
                return out

        ans = Assistant(HindiModel({"answerable": "none", "answer": "", "citations": [], "conflict": {"detected": False}})).ask("डिलीवरी शुल्क?", session_id="m")
        self.assertEqual(ans.status, "refused")
        self.assertNotIn("अंग्रेज़ी में भी", ans.text)


if __name__ == "__main__":
    unittest.main()
