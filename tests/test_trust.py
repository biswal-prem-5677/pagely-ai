import json
import tempfile
import unittest
from pathlib import Path

from tests.helpers import SAMPLES, FakeLLM, KDTestCase, first_sentence, good_answer, sources_in


def ask(llm, q="How long does standard delivery take?", **kw):
    from pagely.rag import Assistant

    return Assistant(llm).ask(q, session_id="t", **kw)


class TestTrustChecks(KDTestCase):
    docs = ("shipping_policy.pdf", "return_policy_2025.pdf", "return_policy_2026.pdf")

    def test_fully_supported_answer_is_verified(self):
        ans = ask(FakeLLM(good_answer))
        self.assertEqual(ans.status, "answered")
        self.assertEqual(ans.trust_level, "verified")
        self.assertTrue(all(c["status"] in ("pass", "na") for c in ans.trust["checks"]))

    def test_unsupported_extra_claim_downgrades_level(self):
        def scripted(prompt):
            sid, _, text = sources_in(prompt)[0]
            q = first_sentence(text)
            return {"answerable": "full", "citations": [{"source": sid, "quote": q}],
                    "answer": f"{q} [{sid}]\n\nAll orders also receive a complimentary gold-plated pen with free lifetime servicing."}

        ans = ask(FakeLLM(scripted))
        checks = {c["id"]: c for c in ans.trust["checks"]}
        self.assertIn(checks["claims"]["status"], ("warn", "fail"))
        self.assertIn("gold-plated", checks["claims"]["detail"] + json.dumps(ans.trust["claims"]))
        self.assertNotEqual(ans.trust_level, "verified")
        self.assertTrue(any(c["status"] == "uncited" for c in ans.trust["claims"]))

    def test_offline_extractive_answer_passes_claim_check_with_explanation(self):
        from pagely.llm import BaseLLM
        from pagely.rag import Assistant

        ans = Assistant(BaseLLM()).ask("How much does express delivery cost?", log=False)
        claims = [c for c in ans.trust["checks"] if c["id"] == "claims"][0]
        self.assertEqual(claims["status"], "pass")
        self.assertIn("extracted", claims["detail"].lower())

    def test_superseded_source_without_conflict_warns(self):
        def only_old(prompt):
            for sid, fn, text in sources_in(prompt):
                if "2025" in fn:
                    q = [l for l in text.splitlines() if "within 7 days" in l][0].strip()
                    q = q[q.index("Most products"):] if "Most products" in q else q
                    return {"answerable": "full", "answer": f"{q} [{sid}]", "citations": [{"source": sid, "quote": q}]}
            raise AssertionError("2025 policy not retrieved")

        ans = ask(FakeLLM(only_old), "What is the return window?")
        fresh = [c for c in ans.trust["checks"] if c["id"] == "freshness"][0]
        self.assertEqual(fresh["status"], "warn")
        self.assertIn("return_policy_2025.pdf", fresh["detail"])

    def test_independent_verifier_can_fail_and_strict_mode_withholds(self):
        from pagely import config

        class Judge(FakeLLM):
            def generate_json(self, system, prompt):
                if "fact-checker" in system:
                    return {"supported": False, "unsupported_claims": ["delivery is free"]}
                return super().generate_json(system, prompt)

        config.save_settings({"verify_with_llm": True})
        try:
            ans = ask(Judge(good_answer))
            self.assertEqual(ans.trust_level, "unverified")
            self.assertEqual(ans.status, "answered")                       # shown, but flagged
            config.save_settings({"strict_verification": True})
            ans = ask(Judge(good_answer))
            self.assertEqual(ans.status, "refused")                        # strict mode withholds
            self.assertEqual(ans.citations, [])
            self.assertTrue(any("strict verification" in w for w in ans.warnings))
        finally:
            config.save_settings({"verify_with_llm": False, "strict_verification": False})


class TestAsOfDate(KDTestCase):
    docs = ("return_policy_2025.pdf", "return_policy_2026.pdf", "electronics_policy.pdf")

    def test_extract_as_of(self):
        from pagely.rag import extract_as_of

        self.assertEqual(extract_as_of("I bought it on 20 December 2025, can I return it?"), "2025-12-20")
        self.assertEqual(extract_as_of("ordered on 2025-12-20 what applies"), "2025-12-20")
        self.assertEqual(extract_as_of("I purchased this on Dec 5th, 2025"), "2025-12-05")
        self.assertIsNone(extract_as_of("What is the return window?"))
        self.assertIsNone(extract_as_of("The 2026-01-01 policy is long"))  # a date without a temporal cue

    def test_only_versions_in_force_are_used(self):
        seen = {}

        def spy(prompt):
            seen["prompt"] = prompt
            return good_answer(prompt)

        ans = ask(FakeLLM(spy), "What is the return window?", as_of="2025-06-15")
        self.assertIn("IN FORCE on 2025-06-15", seen["prompt"])
        files = {f for _, f, _ in sources_in(seen["prompt"])}
        self.assertIn("return_policy_2025.pdf", files)
        self.assertNotIn("return_policy_2026.pdf", files)
        self.assertEqual(ans.status, "answered")                            # no conflict: only one version applied
        self.assertIn("return_policy_2026.pdf", ans.as_of_note)             # but the user is told a newer one exists
        fresh = [c for c in ans.trust["checks"] if c["id"] == "freshness"][0]
        self.assertEqual(fresh["status"], "pass")

    def test_date_in_question_is_detected(self):
        seen = {}

        def spy(prompt):
            seen["p"] = prompt
            return good_answer(prompt)

        ans = ask(FakeLLM(spy), "I bought a product on 15 June 2025. What is the return window?")
        self.assertEqual(ans.as_of, "2025-06-15")
        self.assertNotIn("return_policy_2026.pdf", seen["p"])

    def test_no_version_in_force_before_first_effective_date(self):
        llm = FakeLLM(good_answer)
        ans = ask(llm, "What is the return window?", as_of="2024-06-01")
        self.assertEqual(ans.status, "refused")
        self.assertIn("2024-06-01", ans.text)
        self.assertIn("2025-01-01", ans.text)
        self.assertEqual([c for c in llm.calls if "SOURCES" in c[1]], [])


class TestClarification(KDTestCase):
    docs = ("return_policy_2026.pdf", "electronics_policy.pdf", "shipping_policy.pdf")

    def test_vagueness_heuristic(self):
        from pagely.rag import is_vague

        for q in ["Can I return it?", "How long does it take?", "Is it covered?", "What's the fee?"]:
            self.assertTrue(is_vague(q, []), q)
        for q in ["How do I track my order?", "What is the return window?", "Do you ship to Japan?"]:
            self.assertFalse(is_vague(q, []), q)
        self.assertFalse(is_vague("Can I return it?", [{"role": "user", "content": "I bought a laptop"}]))

    def test_vague_question_asks_instead_of_guessing(self):
        llm = FakeLLM(good_answer)
        ans = ask(llm, "Can I return it?")
        self.assertEqual(ans.status, "clarify")
        self.assertTrue(ans.clarify_options)
        self.assertEqual(ans.citations, [])
        self.assertIsNone(ans.receipt_id)                                   # nothing was claimed, so nothing to certify
        self.assertEqual([c for c in llm.calls if "SOURCES" in c[1]], [])

    def test_model_can_request_clarification(self):
        ans = ask(FakeLLM({"needs_clarification": True, "clarifying_question": "Which product are you returning?",
                           "options": ["Laptop", "Phone", "Accessory", "Other", "Extra option dropped"]}),
                  "How do I send back the thing I ordered last week for the office")
        self.assertEqual(ans.status, "clarify")
        self.assertEqual(ans.text, "Which product are you returning?")
        self.assertEqual(ans.clarify_options, ["Laptop", "Phone", "Accessory", "Other"])


class TestGuardrail(KDTestCase):
    docs = ("shipping_policy.pdf",)

    def test_medical_guardrail(self):
        from pagely import config

        config.save_settings({"guardrail": "medical"})
        try:
            llm = FakeLLM(good_answer)
            for q in ["Should I take paracetamol for my fever?", "I have chest pain, what should I do?", "What dosage of ibuprofen is safe?"]:
                ans = ask(llm, q)
                self.assertEqual(ans.status, "guarded", q)
                self.assertTrue(ans.needs_human)
                self.assertIn("medical advice", ans.text.lower())
            ok = ask(llm, "Do I need to bring my previous prescriptions to the appointment for standard delivery?")
            self.assertNotEqual(ok.status, "guarded")                       # administrative question passes
            sent = [c[0] for c in llm.calls if "SOURCES" in c[1]]
            self.assertTrue(sent and "DOMAIN SAFETY" in sent[0])           # second layer: the model is told the rule too
        finally:
            config.save_settings({"guardrail": ""})


class TestReceipts(KDTestCase):
    docs = ("shipping_policy.pdf", "payment_faq.pdf")

    def _answer(self):
        return ask(FakeLLM(good_answer), "How long does standard delivery take?")

    def test_issue_export_verify(self):
        from pagely import receipts

        ans = self._answer()
        self.assertTrue(ans.receipt_id.startswith("R-"))
        doc = receipts.export(ans.receipt_id)
        ev = doc["payload"]["evidence"][0]
        self.assertEqual(ev["filename"], "shipping_policy.pdf")
        self.assertEqual(len(ev["doc_sha256"]), 64)
        self.assertEqual(doc["payload"]["trust_level"], "verified")
        res = receipts.verify_receipt(doc)
        self.assertEqual(res.verdict, "valid", [(c.id, c.status, c.detail) for c in res.checks])
        self.assertEqual({c.id for c in res.checks}, {"integrity", "signature", "chain", "evidence"})

    def test_tampering_is_detected(self):
        from pagely import receipts

        doc = receipts.export(self._answer().receipt_id)
        forged = json.loads(json.dumps(doc))
        forged["payload"]["answer"] = "Delivery is free and takes 1 day."
        res = receipts.verify_receipt(forged)
        self.assertEqual(res.verdict, "invalid")
        self.assertEqual({c.id: c.status for c in res.checks}["integrity"], "fail")
        forged2 = json.loads(json.dumps(doc))
        forged2["signature"] = "AAAA" + forged2["signature"][4:]
        self.assertEqual({c.id: c.status for c in receipts.verify_receipt(forged2).checks}["signature"], "fail")
        self.assertEqual(receipts.verify_receipt({"nope": 1}).verdict, "invalid")

    def test_chain_detects_modification_and_deletion(self):
        from pagely import db, receipts

        ids = [self._answer().receipt_id for _ in range(3)]
        ok, n, msg = receipts.verify_chain()
        self.assertTrue(ok, msg)
        with db.connect() as c:
            original = c.execute("SELECT payload FROM receipts WHERE id=?", (ids[1],)).fetchone()["payload"]
            c.execute("UPDATE receipts SET payload=? WHERE id=?", (original.replace("shipping", "shippinG"), ids[1]))
        ok, _, msg = receipts.verify_chain()
        self.assertFalse(ok)
        self.assertIn(ids[1], msg)
        with db.connect() as c:
            c.execute("UPDATE receipts SET payload=? WHERE id=?", (original, ids[1]))
        self.assertTrue(receipts.verify_chain()[0])
        with db.connect() as c:                                             # silently dropping a receipt breaks the chain
            c.execute("DELETE FROM receipts WHERE id=?", (ids[1],))
        ok, _, msg = receipts.verify_chain()
        self.assertFalse(ok)
        self.assertIn("removed", msg)

    def test_evidence_state_after_document_changes(self):
        """Uses its own throwaway document so other tests keep their fixtures."""
        from pagely import db, ingest, receipts

        tmp = Path(tempfile.mkdtemp())
        f1 = tmp / "courier_rules.txt"
        f1.write_text("Courier Rules\nPolicy ID: NC-COU\nVersion: 1.0\nEffective date: 1 June 2025\n\n1. Pickup window\n"
                      "Parcels are collected between 10 AM and 4 PM on weekdays.\n")
        did = ingest.ingest_file(f1)

        def from_courier(prompt):
            sid, _, text = [x for x in sources_in(prompt) if x[1].startswith("courier_rules")][0]
            q = "Parcels are collected between 10 AM and 4 PM on weekdays."
            return {"answerable": "full", "answer": f"{q} [{sid}]", "citations": [{"source": sid, "quote": q}]}

        ans = ask(FakeLLM(from_courier), "When are parcels collected by the courier on weekdays?")
        self.assertEqual(ans.status, "answered", ans.text)
        doc = receipts.export(ans.receipt_id)
        self.assertEqual(receipts.verify_receipt(doc).verdict, "valid")

        f2 = tmp / "courier_rules_v2.txt"
        f2.write_text("Courier Rules\nPolicy ID: NC-COU\nVersion: 2.0\nEffective date: 1 July 2026\n\n1. Pickup window\n"
                      "Parcels are collected between 9 AM and 1 PM on weekdays.\n")
        ingest.ingest_file(f2, replace_doc_id=did)
        res = receipts.verify_receipt(doc)
        status = {c.id: c.status for c in res.checks}
        self.assertEqual(status["integrity"], "pass")
        self.assertEqual(status["evidence"], "warn")                        # source replaced – but the quote is preserved in the receipt
        self.assertEqual(res.verdict, "valid_with_notes")
        self.assertIn("10 AM and 4 PM", json.dumps(doc["payload"]))

    def test_refusal_receipt_records_what_was_searched(self):
        from pagely import receipts

        ans = ask(FakeLLM({"answerable": "none", "answer": "Not covered in the documents.", "citations": []}), "How long does standard delivery take to Mars?")
        self.assertEqual(ans.status, "refused")
        doc = receipts.export(ans.receipt_id)
        self.assertEqual(doc["payload"]["evidence"], [])
        self.assertTrue(doc["payload"]["searched_without_evidence"])
        self.assertEqual(receipts.verify_receipt(doc).verdict, "valid")

    def test_html_receipt_is_escaped_and_self_contained(self):
        from pagely import receipts

        doc = receipts.export(self._answer().receipt_id)
        doc["payload"]["question"] = "<script>alert(1)</script>"
        page = receipts.receipt_html(doc, receipts.verify_receipt(doc))
        self.assertNotIn("<script>alert(1)</script>", page)
        self.assertIn("&lt;script&gt;", page)
        self.assertIn(doc["payload"]["id"], page)

    def test_signing_algorithms(self):
        import os

        from pagely import receipts

        signer = receipts.get_signer()
        sig = signer.sign("abc")
        self.assertTrue(signer.verify("abc", sig))
        self.assertFalse(signer.verify("abd", sig))
        if signer.alg == "ed25519":                                         # third parties can verify with just the public key
            doc = receipts.export(self._answer().receipt_id)
            self.assertTrue(receipts.verify_signature_offline(doc))
            doc["hash"] = "0" * 64
            self.assertFalse(receipts.verify_signature_offline(doc))
        os.environ["RECEIPT_SECRET"] = "unit-test-secret"
        try:
            h = receipts.get_signer()
            self.assertEqual(h.alg, "hmac-sha256")
            self.assertTrue(h.verify("x", h.sign("x")))
        finally:
            del os.environ["RECEIPT_SECRET"]


if __name__ == "__main__":
    unittest.main()
