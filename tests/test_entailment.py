"""The optional trained check, tested with stand-in models (model quality itself is NOT measured here)."""
import os
import sys
import types
import unittest

from tests.helpers import FakeLLM, KDTestCase, good_answer

PREMISE = ["Standard delivery takes 3-7 business days."]


def fake_scorer(value):
    return lambda pairs: [value for _ in pairs]


class TestCheck(unittest.TestCase):
    def run_check(self, scorer, language="English", premises=PREMISE, text="Standard delivery takes 3-7 business days [S1]."):
        from pagely.entailment import check

        return check(text, premises, language, "m", 0.5, scorer=scorer)

    def test_pass_fail_and_not_checked(self):
        self.assertEqual(self.run_check(fake_scorer(0.9))[0], "pass")
        status, detail = self.run_check(fake_scorer(0.1))
        self.assertEqual(status, "fail")
        self.assertIn("Standard delivery", detail)
        self.assertEqual(self.run_check(fake_scorer(0.9), language="Hindi")[0], "na")
        self.assertEqual(self.run_check(fake_scorer(0.9), premises=[])[0], "na")

        def broken(pairs):
            raise RuntimeError("out of memory")

        with self.assertLogs("pagely.entailment", "WARNING"):
            self.assertEqual(self.run_check(broken)[0], "na")                        # never breaks answering, never claims a pass

    def test_each_sentence_needs_support_from_some_passage(self):
        def only_delivery(pairs):
            return [0.9 if ("delivery" in s and "delivery" in p.lower()) else 0.0 for p, s in pairs]

        text = "Standard delivery takes 3-7 business days [S1]. We also offer free gold plating on every order [S1]."
        status, detail = self.run_check(only_delivery, text=text, premises=["Returns are free.", "Standard delivery takes 3-7 business days."])
        self.assertEqual(status, "fail")
        self.assertIn("gold plating", detail)
        self.assertNotIn("Standard delivery takes", detail)


class TestModelAdapter(unittest.TestCase):
    """The adapter around sentence-transformers' CrossEncoder, with a fake module standing in for it."""

    def install(self, outputs, labels):
        from pagely import entailment

        class FakeCE:
            def __init__(self, name):
                self.config = types.SimpleNamespace(id2label=labels)

            def predict(self, pairs):
                return [outputs] * len(pairs)

        old = sys.modules.get("sentence_transformers")
        sys.modules["sentence_transformers"] = types.SimpleNamespace(CrossEncoder=FakeCE)
        entailment.load_scorer.cache_clear()
        self.addCleanup(lambda: (sys.modules.__setitem__("sentence_transformers", old) if old else sys.modules.pop("sentence_transformers", None),
                                 entailment.load_scorer.cache_clear()))
        return entailment

    def test_picks_the_entailment_class_of_a_three_label_model(self):
        e = self.install([-4.0, 6.0, -4.0], {0: "contradiction", 1: "entailment", 2: "neutral"})
        self.assertGreater(e.load_scorer("x")([("p", "s")])[0], 0.99)
        e = self.install([6.0, -4.0, -4.0], {0: "contradiction", 1: "entailment", 2: "neutral"})
        self.assertLess(e.load_scorer("x")([("p", "s")])[0], 0.01)

    def test_single_score_models_and_models_without_an_entailment_label(self):
        e = self.install(2.0, {})
        self.assertAlmostEqual(e.load_scorer("x")([("p", "s")])[0], 1 / (1 + 2.718281828 ** -2.0), places=5)     # logit -> probability
        e = self.install(0.8, {})
        self.assertAlmostEqual(e.load_scorer("x")([("p", "s")])[0], 0.8)                                            # already a probability
        e = self.install([1.0, 2.0], {0: "no", 1: "yes"})
        with self.assertLogs("pagely.entailment", "WARNING"):
            self.assertEqual(e.check("Delivery is free today.", ["p"], "English", "x", 0.5)[0], "na")               # unknown labels: don't guess


class TestWiring(KDTestCase):
    docs = ("shipping_policy.pdf",)

    def ask(self, score, strict=False):
        from pagely import config, entailment
        from pagely.rag import Assistant

        old = entailment.load_scorer
        entailment.load_scorer = lambda name: fake_scorer(score)
        os.environ.update(ENTAILMENT_MODEL="fake-nli", STRICT_VERIFICATION="true" if strict else "false")
        config.invalidate_settings_cache()
        self.addCleanup(lambda: (os.environ.pop("ENTAILMENT_MODEL", None), os.environ.pop("STRICT_VERIFICATION", None),
                                 config.invalidate_settings_cache(), setattr(entailment, "load_scorer", old)))
        return Assistant(FakeLLM(good_answer)).ask("How long does standard delivery take?", session_id="e")

    def check_of(self, ans):
        return next((c for c in ans.trust["checks"] if c["id"] == "entailment"), None)

    def test_a_supported_answer_passes_and_an_unsupported_one_is_flagged_or_withheld(self):
        good = self.ask(0.99)
        self.assertEqual(self.check_of(good)["status"], "pass")
        bad = self.ask(0.01)
        self.assertEqual((self.check_of(bad)["status"], bad.trust["level"]), ("fail", "unverified"))
        withheld = self.ask(0.01, strict=True)
        self.assertEqual(withheld.status, "refused")                                    # strict mode honours the trained check

    def test_off_by_default(self):
        from pagely.rag import Assistant

        ans = Assistant(FakeLLM(good_answer)).ask("How long does standard delivery take?", session_id="e2")
        self.assertIsNone(self.check_of(ans))


if __name__ == "__main__":
    unittest.main()
