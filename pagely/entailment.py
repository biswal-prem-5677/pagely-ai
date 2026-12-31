"""Optional trained factual-consistency check. OFF unless ENTAILMENT_MODEL is set (needs `sentence-transformers`).

A natural-language-inference (or single-score hallucination) cross-encoder judges whether the cited passages support each
sentence of the answer. It adds to the deterministic checks and never replaces them. Its quality depends entirely on the model
you choose and has NOT been measured by this repository's tests (they use stand-in models). Measure it with your own question
bank (docs/BENCHMARK.md) before relying on it. Most NLI models are English-only, so other languages are marked "not checked".
Custom model code is never executed (`trust_remote_code` stays off)."""
from __future__ import annotations

import logging
import math
from functools import lru_cache
from typing import Callable

from .trust import MARKER, split_claims

log = logging.getLogger("pagely.entailment")
Scorer = Callable[[list[tuple[str, str]]], list[float]]      # [(premise, sentence)] -> support probability in [0, 1]


class ScorerUnavailable(Exception):
    pass


@lru_cache(maxsize=2)
def load_scorer(model_name: str) -> Scorer:
    try:
        from sentence_transformers import CrossEncoder
    except ImportError as e:
        raise ScorerUnavailable("sentence-transformers is not installed") from e
    model = CrossEncoder(model_name)
    config = getattr(model, "config", None) or getattr(getattr(model, "model", None), "config", None)
    labels = getattr(config, "id2label", None) or {}
    entail = next((int(i) for i, n in labels.items() if str(n).lower().startswith("entail")), None)

    def score(pairs: list[tuple[str, str]]) -> list[float]:
        probs = []
        for row in model.predict(pairs):
            vals = [float(v) for v in row] if hasattr(row, "__len__") else [float(row)]
            if len(vals) == 1:                                   # a single consistency score (already a probability, or a logit)
                v = vals[0]
                probs.append(v if 0.0 <= v <= 1.0 else 1 / (1 + math.exp(-v)))
            else:
                if entail is None:
                    raise ScorerUnavailable("the model has no 'entailment' label")
                top = max(vals)
                exps = [math.exp(v - top) for v in vals]
                probs.append(exps[entail] / sum(exps))
        return probs

    return score


def check(text: str, premises: list[str], language: str, model_name: str, threshold: float, scorer: Scorer | None = None) -> tuple[str, str]:
    """(status, detail) with status 'pass', 'fail' or 'na' (not checked)."""
    if language != "English":
        return "na", "Not checked: the trained model is only used for English answers."
    sentences = [s for s in split_claims(MARKER.sub("", text or "")) if len(s) >= 12]
    premises = list(dict.fromkeys(p.strip() for p in premises if p and p.strip()))[:6]
    if not sentences or not premises:
        return "na", "Not checked: nothing to compare."
    try:
        score = scorer or load_scorer(model_name)
        probs = score([(p, s) for s in sentences for p in premises])
    except Exception as e:  # a missing or broken model must never break answering
        log.warning("Trained factual-consistency check could not run: %s", e)
        return "na", "Not checked: the trained model could not run."
    n = len(premises)
    weak = [s for i, s in enumerate(sentences) if max(probs[i * n:(i + 1) * n]) < threshold]
    if weak:
        return "fail", "The model could not derive from the cited passages: " + "; ".join(f"“{w[:80]}”" for w in weak[:2])
    return "pass", f"All {len(sentences)} sentence(s) are supported by a cited passage (model score ≥ {threshold:g})."
