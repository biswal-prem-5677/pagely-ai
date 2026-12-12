import importlib
import unittest


class TestFeatureRegistry(unittest.TestCase):
    def test_ids_unique_and_tiers_valid(self):
        from pagely import features

        ids = [f.id for f in features.FEATURES]
        self.assertEqual(len(ids), len(set(ids)))
        for f in features.FEATURES:
            self.assertIn(f.tier, features.TIERS)
            self.assertIn(f.status, ("live", "planned"))

    def test_live_features_name_tests_that_exist(self):
        from pagely import features

        for f in features.FEATURES:
            if f.status != "live":
                continue
            self.assertTrue(f.tests, f"{f.id}: a live feature must name at least one test")
            for ref in f.tests:
                mod, cls, meth = ref.rsplit(".", 2)
                try:
                    m = importlib.import_module(mod)
                except Exception as e:
                    self.fail(f"{f.id}: cannot import {mod}: {e}")
                self.assertTrue(hasattr(getattr(m, cls, None), meth), f"{f.id}: test {ref} does not exist")

    def test_planned_features_make_no_claims(self):
        from pagely import features

        planned = [f for f in features.FEATURES if f.status == "planned"]
        self.assertTrue(planned)
        for f in planned:
            self.assertEqual(f.tests, (), f.id)
            self.assertFalse(features.is_enabled(f.id), f"{f.id} is planned and must not be reported as enabled")

    def test_everything_live_is_free_now(self):
        from pagely import features

        self.assertFalse(features.ENFORCE_TIERS)
        for f in features.FEATURES:
            if f.status == "live":
                self.assertTrue(features.is_enabled(f.id, "free"), f.id)
        # the gating hook works for the day billing exists
        features.ENFORCE_TIERS = True
        try:
            self.assertTrue(features.is_enabled("citations", "free"))
            self.assertFalse(features.is_enabled("receipts", "free"))
            self.assertTrue(features.is_enabled("receipts", "pro"))
        finally:
            features.ENFORCE_TIERS = False


if __name__ == "__main__":
    unittest.main()
