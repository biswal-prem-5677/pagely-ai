import subprocess
import sys
import unittest

from tests.helpers import ROOT


class TestUiSmoke(unittest.TestCase):
    def test_every_page_and_flow_runs_against_stubbed_streamlit(self):
        out = subprocess.run([sys.executable, str(ROOT / "tests" / "ui_smoke.py")], capture_output=True, text=True, timeout=300)
        self.assertEqual(out.returncode, 0, out.stdout[-3000:] + out.stderr[-3000:])
        self.assertIn("UI smoke: OK", out.stdout)


if __name__ == "__main__":
    unittest.main()
