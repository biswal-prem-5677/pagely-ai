"""A long-running process caches the search index. It must never answer from a state that no longer exists (found as a real leak:
after "Wipe workspace" plus one new upload, the old counter repeated and the wiped salary document was quoted)."""
import os
import shutil
import tempfile
import unittest
from pathlib import Path

SECRET = "Salary Bands\n\nThe confidential senior engineer salary band is Rs. 42 lakh."
PARKING = "Parking\n\nVisitor parking is free for two hours."
GIFT = "Gift Wrapping\n\nGift wrapping costs Rs. 49 per parcel."
QUESTION = "What is the senior engineer salary band?"


class TestIndexNeverServesDeletedContent(unittest.TestCase):
    KEYS = ("PAGELY_DATA_DIR", "EMBEDDING_BACKEND", "LLM_PROVIDER")

    def setUp(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        self.tmp = Path(tempfile.mkdtemp(prefix="pglidx_"))
        os.environ.update(PAGELY_DATA_DIR=str(self.tmp / "data"), EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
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

    def upload(self, name, text):
        from pagely import ingest

        p = self.tmp / name
        p.write_text(text, encoding="utf-8")
        return ingest.ingest_file(p)

    def ask(self):
        from pagely.rag import Assistant

        return Assistant().ask(QUESTION, mode="customer", session_id="t").text

    def test_wipe_then_upload_never_brings_back_wiped_documents(self):
        from pagely import dataio

        self.upload("secret.txt", SECRET)
        self.upload("parking.txt", PARKING)
        self.assertIn("42 lakh", self.ask())                      # the index is now cached
        dataio.wipe_workspace()
        self.upload("gift.txt", GIFT)
        self.assertNotIn("42 lakh", self.ask())

    def test_restoring_an_older_backup_drops_newer_documents_from_the_index(self):
        from pagely import backup

        self.upload("parking.txt", PARKING)
        archive = backup.create_backup(self.tmp / "backups")
        self.upload("secret.txt", SECRET)
        self.assertIn("42 lakh", self.ask())                      # cached, including the newer document
        backup.restore_backup(archive, force=True)
        self.assertNotIn("42 lakh", self.ask())

    def test_every_change_gets_a_new_token_even_after_a_wipe(self):
        from pagely import dataio, db

        seen = set()
        for _ in range(3):
            seen.add(db.bump_kb_version())
            dataio.wipe_workspace()
            seen.add(db.kb_version())
        self.assertEqual(len(seen), 6)


if __name__ == "__main__":
    unittest.main()
