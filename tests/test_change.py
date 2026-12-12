import unittest

from tests.helpers import FakeLLM, KDTestCase


class TestChangeQuestions(KDTestCase):
    docs = ("return_policy_2025.pdf", "return_policy_2026.pdf", "shipping_policy.pdf")

    def ask(self, q, llm=None):
        from pagely.llm import BaseLLM
        from pagely.rag import Assistant

        return Assistant(llm or BaseLLM()).ask(q, session_id="c")

    def test_intent_detection(self):
        from pagely.rag import CHANGE_RE

        for q in ["Has the return policy changed? What are the major differences?", "What changed between the previous and current refund policy?",
                  "What's new in version 4.3?", "What are the differences between the old and new policy?", "Have the rules changed since last year?"]:
            self.assertTrue(CHANGE_RE.search(q), q)
        for q in ["How do I change my delivery address?", "Can I change my order?", "What is the return window?", "Do you ship to Mars?"]:
            self.assertFalse(CHANGE_RE.search(q), q)

    def test_answered_from_comparison_with_evidence_from_both_versions(self):
        ans = self.ask("Has the return policy changed? What are the major differences?")
        self.assertEqual(ans.status, "answered", ans.text)
        files = {c.filename for c in ans.citations}
        self.assertEqual(files, {"return_policy_2025.pdf", "return_policy_2026.pdf"})
        self.assertIn("14 days", ans.text)
        self.assertIn("7 days", ans.text)
        self.assertIn("Rs. 99", ans.text)
        self.assertEqual(ans.trust_level, "verified", ans.trust["checks"])
        self.assertTrue(ans.receipt_id)                                 # the comparison is certified like any other answer
        old = [c for c in ans.citations if c.filename == "return_policy_2025.pdf"][0]
        self.assertIn(old.doc_status, ("superseded",))

    def test_works_with_an_llm_configured_too(self):
        # the comparison engine falls back to text diffing when the model's JSON is unusable; the answer is still verified
        ans = self.ask("What changed between the previous and current return policy?", FakeLLM({"changes": []}))
        self.assertEqual(ans.status, "answered")
        self.assertGreaterEqual(len(ans.citations), 2)

    def test_falls_through_when_no_versions_exist(self):
        from pagely import db, ingest

        ingest.delete_document([d for d in db.list_documents() if d["filename"] == "return_policy_2025.pdf"][0]["id"])
        try:
            ans = self.ask("Has the shipping policy changed?")
            self.assertNotIn("changed between", ans.text)               # no version pair -> normal pipeline (no invented history)
        finally:
            from tests.helpers import SAMPLES

            ingest.ingest_file(SAMPLES / "return_policy_2025.pdf")


if __name__ == "__main__":
    unittest.main()
