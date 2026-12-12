import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from tests.helpers import SAMPLES, FakeLLM


class ApiError(Exception):
    def __init__(self, code, msg=""):
        super().__init__(msg or f"{code} error")
        self.code = code


class TestLlmErrors(unittest.TestCase):
    def test_permanent_vs_transient(self):
        from pagely.llm import is_permanent

        for code in (400, 401, 403, 404):
            self.assertTrue(is_permanent(ApiError(code)), code)
        for code in (429, 500, 503):
            self.assertFalse(is_permanent(ApiError(code)), code)
        self.assertTrue(is_permanent(Exception("API key not valid. Please pass a valid API key.")))
        self.assertTrue(is_permanent(Exception("models/gemini-x is NOT_FOUND")))
        self.assertFalse(is_permanent(Exception("connection reset by peer")))

    def test_messages_tell_the_user_what_to_fix(self):
        from pagely.llm import friendly_error

        m = friendly_error(ApiError(404, "NOT_FOUND"), "Gemini", "gemini-old", "GEMINI_API_KEY", "GEMINI_MODEL")
        self.assertIn("gemini-old", m)
        self.assertIn("GEMINI_MODEL", m)
        self.assertIn("GEMINI_API_KEY", friendly_error(ApiError(401), "Gemini", "m", "GEMINI_API_KEY", "GEMINI_MODEL"))
        self.assertIn("quota", friendly_error(ApiError(429), "Gemini", "m", "K", "M").lower())

    def _llm(self):
        from pagely.llm import OpenAICompatLLM

        return OpenAICompatLLM("http://llm.test/v1", "key", "my-model")

    def test_permanent_error_fails_fast_without_retrying(self):
        import requests

        calls = []

        def post(*a, **k):
            calls.append(1)
            r = requests.Response()
            r.status_code = 404
            return r

        from pagely.llm import LLMError

        with mock.patch("requests.post", post), mock.patch("time.sleep") as sleep:
            with self.assertRaises(LLMError) as cm:
                self._llm().generate_json("sys", "prompt")
        self.assertEqual(len(calls), 1)                     # no pointless retries
        sleep.assert_not_called()
        self.assertIn("my-model", str(cm.exception))
        self.assertIn("OPENAI_MODEL", str(cm.exception))

    def test_transient_errors_are_retried_then_succeed(self):
        import requests

        seq = [500, 503, 200]
        calls = []

        def post(*a, **k):
            code = seq[len(calls)]
            calls.append(code)
            r = requests.Response()
            r.status_code = code
            if code == 200:
                r._content = b'{"choices":[{"message":{"content":"{\\"ok\\": true}"}}]}'
            return r

        with mock.patch("requests.post", post), mock.patch("time.sleep"):
            out = self._llm().generate_json("sys", "prompt")
        self.assertEqual(out, {"ok": True})
        self.assertEqual(calls, [500, 503, 200])

    def test_connection_test_never_raises(self):
        from pagely.llm import BaseLLM, LLMError, test_connection

        self.assertFalse(test_connection(BaseLLM())["ok"])
        ok = test_connection(FakeLLM({"ok": True}))
        self.assertTrue(ok["ok"])
        self.assertIsNotNone(ok["latency_ms"])

        class Broken(FakeLLM):
            def generate_json(self, system, prompt):
                raise LLMError("Gemini: model 'x' was not found – set GEMINI_MODEL")

        bad = test_connection(Broken())
        self.assertFalse(bad["ok"])
        self.assertIn("GEMINI_MODEL", bad["message"])


class FakePage:
    def __init__(self, text):
        self.text, self.searched, self.highlighted = text, [], []

    def get_text(self, mode, sort=False):
        return self.text

    def search_for(self, s):
        self.searched.append(s)
        return ["RECT"] if "delivery" in s.lower() else []

    def add_highlight_annot(self, rect):
        self.highlighted.append(rect)

    def get_pixmap(self, matrix=None):
        return types.SimpleNamespace(tobytes=lambda fmt: b"\x89PNG-fake")


class FakeDoc:
    def __init__(self):
        self.pages = [FakePage("Page one text"), FakePage("Page two text")]

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def __iter__(self):
        return iter(self.pages)

    def __len__(self):
        return len(self.pages)

    def __getitem__(self, i):
        return self.pages[i]


class TestPdfEngines(unittest.TestCase):
    pdf = SAMPLES / "shipping_policy.pdf"

    def _fake_pymupdf(self):
        doc = FakeDoc()
        mod = types.ModuleType("pymupdf")
        mod.open = lambda p: doc
        mod.Matrix = lambda a, b: (a, b)
        return mod, doc

    def test_unrelated_fitz_package_is_not_mistaken_for_pymupdf(self):
        from pagely import ingest
        from pagely.pdf_view import fitz_module

        impostor = types.ModuleType("fitz")                # the unrelated PyPI package has no .open
        with mock.patch.dict(sys.modules, {"pymupdf": None, "fitz": impostor}):
            self.assertIsNone(fitz_module())
            pages = ingest._pdf_pages(self.pdf)            # falls back to pypdf
        self.assertTrue(any("Standard delivery" in p for p in pages))

    def test_pymupdf_path_is_used_when_present(self):
        from pagely import ingest
        from pagely.pdf_view import render_page

        mod, doc = self._fake_pymupdf()
        with mock.patch.dict(sys.modules, {"pymupdf": mod}):
            self.assertEqual(ingest._pdf_pages(self.pdf), ["Page one text", "Page two text"])
            png = render_page(str(self.pdf), 2, "Standard delivery takes 3-7 business days.")
        self.assertEqual(png, b"\x89PNG-fake")
        self.assertTrue(doc.pages[1].highlighted)           # the cited sentence was highlighted on page 2
        self.assertFalse(doc.pages[0].highlighted)

    def test_render_falls_back_when_pymupdf_fails(self):
        from pagely.pdf_view import render_page

        mod = types.ModuleType("pymupdf")
        mod.open = lambda p: (_ for _ in ()).throw(RuntimeError("corrupt"))
        with mock.patch.dict(sys.modules, {"pymupdf": mod}):
            png = render_page(str(self.pdf), 1, "x")
        self.assertTrue(png is None or png[:4] == b"\x89PNG")   # pdfium fallback (or None if unavailable) – never an exception


if __name__ == "__main__":
    unittest.main()
