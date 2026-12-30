import sys
import tempfile
import unittest
from pathlib import Path

from tests.helpers import ROOT

sys.path.insert(0, str(ROOT / "scripts"))


class TestNameChecker(unittest.TestCase):
    def test_detects_undefined_names_even_in_branches_no_test_would_reach(self):
        import check_names

        bad = Path(tempfile.mkdtemp()) / "bad.py"
        bad.write_text(
            "import os\n"
            "def f(x):\n"
            "    if x == 'rare-branch':\n"
            "        return os.path.join(x, undefined_helper(x))\n"
            "    return len(x)\n"
            "class C:\n"
            "    def m(self):\n"
            "        return [missing_name for _ in range(3)]\n"
            "y = another_missing + 1\n"
        )
        check_names.ROOT = bad.parent                      # let relative_to() work for the temp file
        found = " ".join(check_names.check_file(bad))
        for name in ("undefined_helper", "missing_name", "another_missing"):
            self.assertIn(f"'{name}'", found)
        for ok in ("'os'", "'len'", "'range'"):
            self.assertNotIn(ok, found)

    def test_detects_a_local_variable_that_shadows_an_import(self):
        """The exact mistake that would have crashed the app on start-up: `manage = [...]` inside main() hides the imported module `manage`."""
        import check_names

        bad = Path(tempfile.mkdtemp()) / "shadow.py"
        bad.write_text("import os\nfrom pkg import manage\n\ndef main():\n    pages = {'k': manage.knowledge}\n    manage = [1, 2]\n    return pages, manage\n\ndef fine(manage):\n    return manage\n\ndef also_fine():\n    other = os.sep\n    return other\n")
        check_names.ROOT = bad.parent
        found = " ".join(check_names.check_file(bad))
        self.assertIn("main() assigns to 'manage'", found)
        self.assertNotIn("fine()", found)                                           # parameters and unrelated locals are not flagged

    def test_repository_has_no_undefined_names(self):
        import importlib

        import check_names

        importlib.reload(check_names)                      # restore ROOT after the previous test changed it
        files = [p for d in ("pagely", "scripts", "tests") for p in (ROOT / d).rglob("*.py")] + [ROOT / "app.py"]
        problems = [m for f in files for m in check_names.check_file(f)]
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
