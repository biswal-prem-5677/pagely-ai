import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
SAMPLES = ROOT / "sample_docs"


class FakeLLM:
    """Scriptable LLM: `answer` is the JSON returned for the answering prompt."""

    available = True
    name = "fake"

    def __init__(self, answer=None):
        self.answer = answer or {}
        self.calls = []

    def generate_json(self, system, prompt):
        self.calls.append((system, prompt))
        if system.startswith("You prepare a user message"):
            return {"language": "English", "intent": "question", "search_query": prompt.split("USER MESSAGE:\n")[-1].strip(), "sub_queries": []}
        if "FAQ-style questions" in system:
            return {"questions": ["What is the return window?", "How do refunds work?"]}
        return self.answer(prompt) if callable(self.answer) else self.answer


class KDTestCase(unittest.TestCase):
    docs: tuple[str, ...] = ()

    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.mkdtemp(prefix="pgltest_")
        os.environ.update(PAGELY_DATA_DIR=cls.tmp, EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
        from pagely import db, embeddings, llm, retrieval

        embeddings.reset_embedder_cache()
        llm.reset_llm_cache()
        retrieval.invalidate_cache()
        db.init_db()
        from pagely import ingest

        cls.ids = {}
        for name in cls.docs:
            cls.ids[name] = ingest.ingest_file(SAMPLES / name, audience="customer")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp, ignore_errors=True)


def sources_in(prompt):
    """Parse the SOURCES block of an answering prompt -> list of (sid, filename, text)."""
    import re

    return [(m[0], m[1], m[2]) for m in re.findall(r"\[(S\d+)\] file=(\S+) .*?\"\"\"\n(.*?)\n\"\"\"", prompt, re.S)]


def first_sentence(text):
    import re

    for line in text.splitlines():
        line = re.sub(r"^[\u2022\-\s]+", "", line).strip()
        if len(line) > 30 and not re.match(r"^(policy id|version|effective date|audience)", line, re.I):
            return re.split(r"(?<=[.!?])\s", line)[0]
    return text.strip().splitlines()[0]


def good_answer(prompt):
    """A well-formed, fully verifiable scripted answer built from the first retrieved source."""
    sid, _, text = sources_in(prompt)[0]
    q = first_sentence(text)
    return {"answerable": "full", "answer": f"{q} [{sid}]", "citations": [{"source": sid, "quote": q}]}


def conflict_answer(prompt):
    """Scripted answer that cites the standard-return-window sentence from every retrieved version of the return policy."""
    import re

    quotes = {}
    for sid, fname, text in sources_in(prompt):
        if "return_policy" in fname:
            m = re.search(r"Most products can be returned within (\d+) days of delivery\.", text)
            if m:
                quotes[fname] = (sid, m.group(0))
    cites = [{"source": s, "quote": q} for s, q in quotes.values()]
    return {"answerable": "full", "answer": " ".join(f"{q} [{s}]" for s, q in quotes.values()), "citations": cites,
            "conflict": {"detected": True, "explanation": "The two versions give different return windows.", "sources": [s for s, _ in quotes.values()],
                         "newer_source": max(quotes.values(), key=lambda v: v[1])[0] if quotes else None}}
