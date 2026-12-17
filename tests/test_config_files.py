import glob
import importlib.util
import re
import unittest

from tests.helpers import ROOT


@unittest.skipUnless(importlib.util.find_spec("yaml"), "PyYAML not installed")
class TestConfigFiles(unittest.TestCase):
    """A syntax error in CI or compose files fails silently until you push; check them here."""

    def load(self, path):
        import yaml

        return yaml.safe_load((ROOT / path).read_text(encoding="utf-8"))

    def test_every_yaml_file_parses(self):
        files = ["docker-compose.yml", *[str(p.relative_to(ROOT)) for p in (ROOT / ".github").rglob("*.yml")]]
        self.assertGreaterEqual(len(files), 6)
        for f in files:
            self.assertIsInstance(self.load(f), dict, f)

    def test_ci_runs_the_gates(self):
        wf = self.load(".github/workflows/ci.yml")
        text = " ".join(str(s.get("run", "")) for s in wf["jobs"]["test"]["steps"])
        for gate in ("unittest discover", "check_names.py", "--check-bank", "gen_features_doc.py --check"):
            self.assertIn(gate, text)

    def test_compose_is_safe_by_default(self):
        c = self.load("docker-compose.yml")
        raw = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
        self.assertIn("${ADMIN_PASSWORD:?", raw)                                   # refuses to start without an admin password
        for name, svc in c["services"].items():
            self.assertIn("no-new-privileges:true", svc["security_opt"], name)
            self.assertEqual(svc["cap_drop"], ["ALL"], name)
            self.assertTrue(all(p.startswith("127.0.0.1:") for p in svc["ports"]), f"{name} must bind to localhost behind a reverse proxy")
            self.assertIn("healthcheck", svc, name)
        self.assertEqual(c["services"]["api"]["environment"]["TRUST_PROXY_HOPS"], "1")

    def test_dockerfile_runs_unprivileged_and_preloads_as_that_user(self):
        lines = [l.strip() for l in (ROOT / "Dockerfile").read_text(encoding="utf-8").splitlines()]
        users = [i for i, l in enumerate(lines) if l.startswith("USER ")]
        self.assertTrue(users and lines[users[-1]] != "USER root")
        preload = next(i for i, l in enumerate(lines) if "SentenceTransformer" in l)
        self.assertGreater(preload, users[0], "model must be preloaded as the app user, not root")
        self.assertLess(next(i for i, l in enumerate(lines) if l.startswith("VOLUME")), len(lines))
        self.assertGreater(next(i for i, l in enumerate(lines) if l.startswith("VOLUME")), next(i for i, l in enumerate(lines) if "chown" in l))

    def test_streamlit_telemetry_is_off(self):
        text = (ROOT / ".streamlit" / "config.toml").read_text(encoding="utf-8")
        self.assertRegex(text, r"gatherUsageStats\s*=\s*false")
        self.assertRegex(text, r"enableXsrfProtection\s*=\s*true")

    def test_dependabot_covers_all_ecosystems(self):
        eco = {u["package-ecosystem"] for u in self.load(".github/dependabot.yml")["updates"]}
        self.assertEqual(eco, {"pip", "github-actions", "docker"})


class TestPrivateFiles(unittest.TestCase):
    def test_database_and_data_dir_are_owner_only(self):
        import os
        import stat
        import tempfile

        d = tempfile.mkdtemp()
        previous = os.environ.get("PAGELY_DATA_DIR")
        os.environ["PAGELY_DATA_DIR"] = d
        try:
            from pagely import config, db

            config.invalidate_settings_cache()
            db.init_db()
            if os.name != "posix":
                self.skipTest("POSIX permissions only")
            for p in (config.settings().db_path, config.settings().data_dir, config.settings().uploads_dir):
                self.assertEqual(stat.S_IMODE(os.stat(p).st_mode) & 0o077, 0, f"{p} must not be group/world accessible")
        finally:
            if previous is None:
                os.environ.pop("PAGELY_DATA_DIR", None)
            else:
                os.environ["PAGELY_DATA_DIR"] = previous
            config.invalidate_settings_cache()


if __name__ == "__main__":
    unittest.main()
