import re
import unittest

from tests.helpers import ROOT

DOCS = [ROOT / "README.md", ROOT / "SECURITY.md", ROOT / "CHANGELOG.md", *sorted((ROOT / "docs").glob("*.md"))]
RUNTIME_ONLY = {"eval/results/report.md", "eval/results/results.json"}          # produced by running scripts, not in the repo
TOP = ("pagely/", "scripts/", "docs/", "tests/", "eval/", "templates/", "sample_docs/", ".github/", ".streamlit/")
ROOT_FILES = {"README.md", "CHANGELOG.md", "SECURITY.md", "Dockerfile", "docker-compose.yml", "requirements.txt", "requirements-lite.txt", "app.py", ".env.example"}


def code_files():
    return [*sorted((ROOT / "pagely").rglob("*.py")), ROOT / "app.py", *sorted((ROOT / "scripts").glob("*.py"))]


class TestDocsMatchCode(unittest.TestCase):
    def env_in_code(self):
        rx = re.compile(r'(?:getenv|environ\.get|_int|_float|_bool)\(\s*"([A-Z][A-Z0-9_]+)"')
        found = set()
        for f in code_files():
            found |= set(rx.findall(f.read_text(encoding="utf-8")))
        return found

    def env_in_example(self):
        txt = (ROOT / ".env.example").read_text(encoding="utf-8")
        return set(re.findall(r"^\s*#?\s*([A-Z][A-Z0-9_]+)=", txt, re.M))

    # Read by command-line tools only, and deliberately NOT offered in .env.example: a password must never be written into a config file.
    CLI_ONLY = {"PAGELY_NEW_PASSWORD"}

    def test_every_setting_the_code_reads_is_documented(self):
        missing = self.env_in_code() - self.env_in_example() - self.CLI_ONLY
        self.assertEqual(missing, set(), f"settings read by the code but missing from .env.example: {sorted(missing)}")

    def test_every_documented_setting_is_actually_used(self):
        unused = self.env_in_example() - self.env_in_code()
        self.assertEqual(unused, set(), f".env.example documents settings nothing reads: {sorted(unused)}")

    def test_relative_links_resolve(self):
        bad = []
        for f in DOCS:
            for target in re.findall(r"\[[^\]]*\]\(([^)\s]+)\)", f.read_text(encoding="utf-8")):
                if target.startswith(("http://", "https://", "mailto:", "#")) or target.startswith("../../"):   # ../../issues/... is GitHub-relative
                    continue
                path = (f.parent / target.split("#")[0]).resolve()
                if not path.exists():
                    bad.append(f"{f.relative_to(ROOT)} -> {target}")
        self.assertEqual(bad, [], "broken relative links")

    def test_file_paths_mentioned_in_docs_exist(self):
        rx = re.compile(r"`((?:[\w.\-]+/)*[\w.\-]+\.(?:py|md|json|yml|yaml|toml|js|html|txt))(?:::[\w.]+)?`")
        bad = []
        for f in DOCS:
            for path in set(rx.findall(f.read_text(encoding="utf-8"))):
                if path in RUNTIME_ONLY or not (path.startswith(TOP) or path in ROOT_FILES):
                    continue
                if not (ROOT / path).exists():
                    bad.append(f"{f.relative_to(ROOT)} mentions {path}")
        self.assertEqual(bad, [], "docs mention files that do not exist")

    def test_every_script_is_documented(self):
        text = " ".join(f.read_text(encoding="utf-8") for f in DOCS)
        for s in sorted((ROOT / "scripts").glob("*.py")):
            if s.name in ("template_packs.py",):          # data module used by make_sample_docs.py
                continue
            self.assertIn(s.name, text, f"scripts/{s.name} is not mentioned in any documentation")

    def test_readme_test_count_claim_is_true(self):
        m = re.search(r"(\d+)\+ tests", (ROOT / "README.md").read_text(encoding="utf-8"))
        self.assertTrue(m, "README should state a test count")
        suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
        self.assertGreaterEqual(suite.countTestCases(), int(m.group(1)))

    def test_readme_lists_every_pack_and_every_pack_has_docs(self):
        from pagely import templates

        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for t in templates.TEMPLATES.values():
            self.assertIn(t.title.split(" ")[0], readme, f"README does not mention the {t.title} pack")
            self.assertTrue(t.doc_files(), t.id)


if __name__ == "__main__":
    unittest.main()
