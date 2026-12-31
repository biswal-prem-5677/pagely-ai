"""Evidence assessment: turns "the model said so" into explicit, inspectable checks.

Nothing here is a probability. Each check is a rule that either holds or doesn't, and the UI shows them all.
Levels:  verified (every check passes) · partial (warnings) · unverified (a check failed) · n/a (no answer given).
"""
from __future__ import annotations

import re
from dataclasses import asdict, dataclass, field

from .text_utils import content_terms, norm_ws, numbers_in, split_sentences, tokenize

MARKER = re.compile(r"\[(S\d+)\]")
SUPPORT_OK = 0.6          # share of a claim's content terms that must appear in its cited source passage
IMPLICIT_OK = 0.75        # …for an unmarked claim to count as supported by *some* cited source


@dataclass
class ClaimCheck:
    text: str
    sids: list[str]
    support: float
    status: str          # supported | weak | uncited
    numbers_ok: bool = True
    implicit: bool = False


@dataclass
class TrustCheck:
    id: str
    label: str
    status: str          # pass | warn | fail | info | na
    detail: str = ""


@dataclass
class Trust:
    level: str = "n/a"   # verified | partial | unverified | n/a
    checks: list[TrustCheck] = field(default_factory=list)
    claims: list[ClaimCheck] = field(default_factory=list)
    summary: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def split_claims(answer: str) -> list[str]:
    """Sentences/bullets of the answer that assert something (intro lines, questions and boilerplate are skipped)."""
    out: list[str] = []
    for line in answer.splitlines():
        line = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", line).strip()
        line = line.replace("**", "").replace("__", "")
        if not line or line.endswith(":") or line.endswith("?"):
            continue
        for sent in split_sentences(line):
            if len(content_terms(sent)) < 2 and not re.search(r"\d", sent):
                continue
            if re.search(r"@\w+\.\w+", sent) and re.search(r"\b(contact|email|support|call)\b", sent, re.I):
                continue  # "contact support at …" boilerplate
            out.append(sent)
    return out


def _coverage(claim: str, evidence: str) -> float:
    terms = set(content_terms(claim)) | {n for n in numbers_in(claim)}
    if not terms:
        return 1.0
    ev = set(tokenize(evidence)) | numbers_in(evidence)
    return len(terms & ev) / len(terms)


def analyze_claims(answer: str, question: str, citations, hits) -> list[ClaimCheck]:
    by_sid = {h.sid: h for h in hits}
    cited_text = {c.sid: (by_sid[c.sid].text if c.sid in by_sid else "") + " " + c.quote for c in citations}
    all_cited = " ".join(cited_text.values())
    qnums = numbers_in(question)
    out: list[ClaimCheck] = []
    for claim in split_claims(answer):
        sids = [s for s in MARKER.findall(claim) if s in cited_text]
        body = MARKER.sub("", claim).strip()
        if sids:
            ev = " ".join(cited_text[s] for s in sids)
            sup = _coverage(body, ev)
            nums_ok = numbers_in(body) <= (numbers_in(ev) | qnums)
            status = "supported" if (sup >= SUPPORT_OK and nums_ok) else "weak"
            out.append(ClaimCheck(body, sids, round(sup, 2), status, nums_ok))
        else:
            sup = _coverage(body, all_cited)
            nums_ok = numbers_in(body) <= (numbers_in(all_cited) | qnums)
            if sup >= IMPLICIT_OK and nums_ok:
                out.append(ClaimCheck(body, [], round(sup, 2), "supported", nums_ok, implicit=True))
            else:
                out.append(ClaimCheck(body, [], round(sup, 2), "uncited", nums_ok))
    return out


def llm_entailment_check(llm, answer_text: str, hits) -> tuple[bool | None, list[str]]:
    """Independent second pass: does every claim follow from the sources? (None if it could not run)."""
    if not llm.available or not hits:
        return None, []
    from .rag import build_sources_block

    try:
        r = llm.generate_json(
            "You are a strict fact-checker. Decide whether EVERY factual claim in the ANSWER is supported by the SOURCES. "
            "Ignore style. Return ONLY JSON: {\"supported\": true|false, \"unsupported_claims\": [\"...\"]}",
            f"SOURCES:\n{build_sources_block(hits)}\n\nANSWER:\n{answer_text}",
        )
        return bool(r.get("supported")), [str(x) for x in (r.get("unsupported_claims") or [])][:5]
    except Exception:
        return None, []


def assess(*, status: str, text: str, question: str, citations, hits, conflict: dict | None, verification: dict,
           as_of: str | None = None, as_of_note: str = "", offline: bool = False, verifier: tuple[bool | None, list[str]] | None = None,
           comparison: bool = False, entailment: tuple[str, str] | None = None) -> Trust:
    if status not in ("answered", "partial", "conflict"):
        return Trust(level="n/a", summary="No answer was given, so there is nothing to verify.")

    checks: list[TrustCheck] = []
    stats = verification or {}
    dropped = stats.get("dropped", 0)
    repaired = stats.get("repaired", 0)
    n_cites = len(citations)
    detail = f"{n_cites} quote(s) found word-for-word in the source documents"
    if repaired:
        detail += f"; {repaired} corrected to the exact source sentence"
    if dropped:
        checks.append(TrustCheck("quotes", "Quotes exist in the documents", "warn", detail + f"; {dropped} unverifiable citation(s) were removed"))
    else:
        checks.append(TrustCheck("quotes", "Quotes exist in the documents", "pass", detail))

    claims = analyze_claims(text, question, citations, hits)
    if offline:
        checks.append(TrustCheck("claims", "Every statement is backed by a source", "pass", "Answer consists of extracted source passages (no generated text)."))
    elif not claims:
        checks.append(TrustCheck("claims", "Every statement is backed by a source", "na", "No checkable statements found."))
    else:
        sup = sum(1 for c in claims if c.status == "supported")
        weak = [c for c in claims if c.status == "weak"]
        unc = [c for c in claims if c.status == "uncited"]
        implicit = sum(1 for c in claims if c.implicit)
        d = f"{sup} of {len(claims)} statement(s) supported by the cited passage"
        if implicit:
            d += f" ({implicit} without an explicit marker)"
        if not weak and not unc:
            checks.append(TrustCheck("claims", "Every statement is backed by a source", "pass", d))
        elif sup / len(claims) >= 0.5:
            names = "; ".join(f"“{c.text[:70]}…”" for c in (weak + unc)[:2])
            checks.append(TrustCheck("claims", "Every statement is backed by a source", "warn", d + f". Needs a look: {names}"))
        else:
            checks.append(TrustCheck("claims", "Every statement is backed by a source", "fail", d))

    allowed = numbers_in(question)
    for h in hits:
        allowed |= numbers_in(h.text)
    bad = sorted(n for n in numbers_in(MARKER.sub("", text)) if n not in allowed)
    checks.append(TrustCheck("numbers", "Figures and dates come from the documents", "warn" if bad else "pass",
                             ("Not found in sources (possibly calculated): " + ", ".join(bad)) if bad else "Every number in the answer appears in the sources."))

    cited_docs = {c.doc_id: c for c in citations}
    superseded = [c for c in cited_docs.values() if c.doc_status == "superseded"]
    expired = [h for h in hits if getattr(h, "expired", False) and h.doc_id in cited_docs]
    if comparison:
        checks.append(TrustCheck("freshness", "Sources are the versions in force", "pass", "This answer compares versions, so the older version is cited on purpose and labelled as such."))
    elif as_of:
        checks.append(TrustCheck("freshness", "Sources are the versions in force", "pass", as_of_note or f"Sources are the versions in force on {as_of}."))
    elif superseded and not conflict:
        checks.append(TrustCheck("freshness", "Sources are the versions in force", "warn", "Answer cites an older version: " + ", ".join(sorted({c.filename for c in superseded}))))
    elif expired:
        checks.append(TrustCheck("freshness", "Sources are the versions in force", "warn", "A cited document is past its validity date: " + ", ".join(sorted({h.filename for h in expired}))))
    else:
        checks.append(TrustCheck("freshness", "Sources are the versions in force", "pass", "Cited documents are the current versions." if cited_docs else ""))

    if conflict:
        checks.append(TrustCheck("conflict", "Documents agree with each other", "warn", conflict.get("explanation", "The documents disagree; both rules are shown.")))
    else:
        checks.append(TrustCheck("conflict", "Documents agree with each other", "pass", "No disagreement between cited documents."))

    if verifier is not None:
        ok, issues = verifier
        if ok is None:
            checks.append(TrustCheck("verifier", "Independent second-pass check", "na", "The verifier could not run."))
        elif ok:
            checks.append(TrustCheck("verifier", "Independent second-pass check", "pass", "A second model pass found every claim supported."))
        else:
            checks.append(TrustCheck("verifier", "Independent second-pass check", "fail", "Flagged: " + "; ".join(issues) if issues else "A second model pass flagged unsupported content."))

    if entailment is not None:
        checks.append(TrustCheck("entailment", "Answer follows from the cited passages (trained model)", entailment[0], entailment[1]))

    statuses = {c.status for c in checks}
    level = "unverified" if "fail" in statuses else "partial" if "warn" in statuses else "verified"
    summary = {
        "verified": "All evidence checks passed.",
        "partial": "Evidence checks passed with notes – read the warnings before relying on this answer.",
        "unverified": "An evidence check failed – confirm with support before relying on this answer.",
    }[level]
    return Trust(level=level, checks=checks, claims=claims, summary=summary)
