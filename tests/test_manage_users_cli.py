import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from tests.helpers import ROOT

GOOD = "correct-Horse-9battery"


class TestManageUsersCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="pglcli_")
        self.env = {**os.environ, "PAGELY_DATA_DIR": self.tmp, "PAGELY_NEW_PASSWORD": GOOD, "EMBEDDING_BACKEND": "hashing", "LLM_PROVIDER": "none"}

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args, env=None):
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "manage_users.py"), *args], capture_output=True, text=True, timeout=120, env=env or self.env)

    def test_recovery_workflow(self):
        r = self.run_cli("create", "asha", "--role", "admin")
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertIn("asha", self.run_cli("list").stdout)
        weak = self.run_cli("create", "ravi", "--role", "editor", env={**self.env, "PAGELY_NEW_PASSWORD": "short"})
        self.assertEqual(weak.returncode, 2)                                               # policy enforced here too
        self.assertIn("at least 10", weak.stdout)
        self.assertEqual(self.run_cli("create", "ravi", "--role", "editor").returncode, 0)
        # lost phone: enrol, confirm, then remove the factor from the server side
        out = self.run_cli("mfa-enroll", "ravi").stdout
        secret = re.search(r"Key: (\S+)", out).group(1)
        self.assertIn("otpauth://totp/", out)
        sys.path.insert(0, str(ROOT))
        from pagely import auth

        ok = self.run_cli("mfa-enroll", "ravi", "--code", auth.totp(secret))
        self.assertEqual(ok.returncode, 0, ok.stdout)
        self.assertIn("MFA on", self.run_cli("list").stdout)
        self.assertEqual(self.run_cli("mfa-enroll", "ravi", "--code", "000000").returncode, 2)
        self.assertEqual(self.run_cli("mfa-disable", "ravi").returncode, 0)
        self.assertEqual(self.run_cli("reset-password", "ravi", env={**self.env, "PAGELY_NEW_PASSWORD": GOOD + "2"}).returncode, 0)
        # the last admin cannot be demoted, even from the command line
        last = self.run_cli("set-role", "asha", "viewer")
        self.assertEqual(last.returncode, 2)
        self.assertIn("At least one active admin", last.stdout)
        audit = self.run_cli("audit").stdout
        for expected in ("cli:", "user.create", "mfa.enabled", "mfa.disabled", "user.password_reset"):
            self.assertIn(expected, audit)
        self.assertNotIn(GOOD, audit)
        self.assertNotIn(secret, audit)


if __name__ == "__main__":
    unittest.main()
