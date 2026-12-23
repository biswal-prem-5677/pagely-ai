import os
import shutil
import tempfile
import unittest


class TestVault(unittest.TestCase):
    def setUp(self):
        self.old = {k: os.environ.get(k) for k in ("PAGELY_DATA_DIR", "PAGELY_MASTER_KEY", "RECEIPT_SECRET")}
        self.tmp = tempfile.mkdtemp(prefix="pglvault_")
        os.environ["PAGELY_DATA_DIR"] = self.tmp
        os.environ.pop("PAGELY_MASTER_KEY", None)
        os.environ.pop("RECEIPT_SECRET", None)
        from pagely import config, db

        config.invalidate_settings_cache()
        db.init_db()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        from pagely import config

        config.invalidate_settings_cache()

    def stored(self):
        from pagely import db

        return db.get_meta("receipt.key")

    def test_roundtrip_and_plaintext_passthrough(self):
        from pagely import vault

        self.assertEqual(vault.encrypt("abc"), "abc")                         # no master key: unchanged
        self.assertEqual(vault.decrypt("abc"), "abc")
        os.environ["PAGELY_MASTER_KEY"] = "correct horse battery staple"
        token = vault.encrypt("secret-value")
        self.assertTrue(token.startswith("enc1:") and "secret-value" not in token)
        self.assertEqual(vault.decrypt(token), "secret-value")
        self.assertNotEqual(vault.encrypt("secret-value"), token)             # fresh nonce every time
        os.environ["PAGELY_MASTER_KEY"] = "another key"
        with self.assertRaises(vault.VaultError):
            vault.decrypt(token)                                               # wrong key: loud, not silent garbage
        os.environ.pop("PAGELY_MASTER_KEY")
        with self.assertRaises(vault.VaultError):
            vault.decrypt(token)                                               # encrypted data but no key configured

    def test_new_signing_key_is_encrypted_at_rest_and_still_signs(self):
        from pagely import receipts

        os.environ["PAGELY_MASTER_KEY"] = "master-1"
        signer = receipts.get_signer()
        raw = self.stored()
        self.assertTrue(raw.startswith("enc1:"))
        sig = signer.sign("hello")
        self.assertTrue(receipts.get_signer().verify("hello", sig))            # decrypted again on the next call, same key
        self.assertEqual(receipts.get_signer().key_id, signer.key_id)

    def test_existing_plaintext_key_is_migrated_in_place_without_changing_the_key(self):
        from pagely import receipts

        before = receipts.get_signer()                                         # created without a master key
        self.assertFalse(self.stored().startswith("enc1:"))
        sig = before.sign("payload")
        os.environ["PAGELY_MASTER_KEY"] = "master-2"
        after = receipts.get_signer()                                          # first use with a master key encrypts it
        self.assertTrue(self.stored().startswith("enc1:"))
        self.assertEqual(after.key_id, before.key_id)                          # same key: every old receipt still verifies
        self.assertTrue(after.verify("payload", sig))

    def test_wrong_or_missing_master_key_fails_loudly_and_never_regenerates_the_key(self):
        from pagely import receipts, vault

        os.environ["PAGELY_MASTER_KEY"] = "master-3"
        receipts.get_signer()
        stored = self.stored()
        os.environ["PAGELY_MASTER_KEY"] = "wrong"
        with self.assertRaises(vault.VaultError):
            receipts.get_signer()
        os.environ.pop("PAGELY_MASTER_KEY")
        with self.assertRaises(vault.VaultError):
            receipts.get_signer()
        self.assertEqual(self.stored(), stored)                                # the stored key was neither replaced nor corrupted
        os.environ["PAGELY_MASTER_KEY"] = "master-3"
        self.assertTrue(receipts.get_signer())                                 # and the right key still works


if __name__ == "__main__":
    unittest.main()
