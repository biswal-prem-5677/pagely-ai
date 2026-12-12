"""Embedding backends.

* SentenceTransformerEmbedder – default; multilingual so Hindi (Devanagari) queries match English policies.
* HashingEmbedder             – dependency-free fallback (hashed word + char n-grams). Keeps the app
                                 working offline / in CI; quality is lexical, not semantic.
"""
from __future__ import annotations

import logging
import zlib
from functools import lru_cache

import numpy as np

from .config import settings
from .text_utils import tokenize

log = logging.getLogger("pagely.embeddings")


class HashingEmbedder:
    name = "hashing-v1"
    min_dense = 0.12  # relevance gate for cosine similarity
    dim = 1024

    def encode(self, texts: list[str]) -> np.ndarray:
        out = np.zeros((len(texts), self.dim), dtype=np.float32)
        for i, t in enumerate(texts):
            toks = tokenize(t)
            feats: dict[int, float] = {}

            def add(f: str, w: float) -> None:
                h = zlib.crc32(f.encode("utf-8"))
                idx = h % self.dim
                sign = 1.0 if (h >> 16) & 1 else -1.0
                feats[idx] = feats.get(idx, 0.0) + sign * w

            for tk in toks:
                add("w:" + tk, 1.0)
                if len(tk) > 4:
                    for j in range(len(tk) - 2):
                        add("c:" + tk[j : j + 3], 0.25)
            for a, b in zip(toks, toks[1:]):
                add("b:" + a + "_" + b, 0.6)
            for k, v in feats.items():
                out[i, k] = v
        norms = np.linalg.norm(out, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return out / norms


class SentenceTransformerEmbedder:
    min_dense = 0.28

    def __init__(self, model_name: str):
        from sentence_transformers import SentenceTransformer  # heavy import, lazy

        self.model = SentenceTransformer(model_name)
        self.name = f"st:{model_name}"

    def encode(self, texts: list[str]) -> np.ndarray:
        v = self.model.encode(texts, batch_size=32, normalize_embeddings=True, show_progress_bar=False)
        return np.asarray(v, dtype=np.float32)


@lru_cache(maxsize=1)
def get_embedder():
    s = settings()
    if s.embedding_backend in ("auto", "sentence-transformers", "st"):
        try:
            return SentenceTransformerEmbedder(s.embedding_model)
        except Exception as e:  # missing package, no network for first download, ...
            if s.embedding_backend != "auto":
                raise
            log.warning("Falling back to hashing embedder (%s). Install sentence-transformers for semantic search.", e)
    return HashingEmbedder()


def reset_embedder_cache() -> None:
    get_embedder.cache_clear()
