"""Tokenisation, light stemming, sentence splitting and number helpers (no heavy deps)."""
from __future__ import annotations

import re

STOPWORDS = set(
    """a an the is are was were be been being am do does did done have has had having i you he she it we they
me my your our their this that these those of to in on at by for with from as and or but if then so than too
very can could should would will shall may might must not no yes what which who whom whose when where why how
there here about into over under again also any each few more most other some such only own same just please
tell know want need get got give let us us s t its""".split()
)
# Romanised Hindi (Hinglish) function words – dropped from lexical matching.
HINGLISH_STOP = set(
    """kya hai hain hoga hogi hota toh agar ka ki ke ko se mein mujhe mera meri mere nahi nahin bhai aaya aayi aaye
mil milega milegi kitne kitna kitni kab kaise kyun kyu aur wala wali liye lie karna karni kar sakta sakti
sakte""".split()
)
# Unambiguous Hinglish markers used for language detection.
HINGLISH_MARKERS = HINGLISH_STOP - {"ka", "ki", "ke", "ko", "se", "kar", "aur"}

_TOKEN_RE = re.compile(r"[\w\u0900-\u097F\u20B9]+", re.UNICODE)
_SENT_SPLIT = re.compile(r"(?<=[.!])\s+(?=[A-Z0-9\u20B9\"“(•\-])|\n+")  # "?" does not split: keeps FAQ question+answer together
_NUM_RE = re.compile(r"\d[\d,]*(?:\.\d+)?")


def stem(w: str) -> str:
    if len(w) <= 3 or not w.isascii():
        return w
    if w.endswith("ies") and len(w) > 4:
        w = w[:-3] + "y"
    elif w.endswith("ing") and len(w) > 5:
        w = w[:-3]
        if len(w) > 2 and w[-1] == w[-2]:
            w = w[:-1]
    elif w.endswith("ed") and len(w) > 4:
        w = w[:-2]
        if len(w) > 2 and w[-1] == w[-2]:
            w = w[:-1]
    elif w.endswith("s") and not w.endswith("ss") and len(w) > 3:
        w = w[:-1]
    if len(w) > 4 and w.endswith("e"):
        w = w[:-1]
    return w


def tokenize(text: str, keep_stop: bool = False) -> list[str]:
    toks = _TOKEN_RE.findall(text.lower())
    if keep_stop:
        return [stem(t) for t in toks]
    return [stem(t) for t in toks if t not in STOPWORDS and t not in HINGLISH_STOP]


def content_terms(text: str) -> list[str]:
    seen, out = set(), []
    for t in tokenize(text):
        if t not in seen and not t.isdigit():
            seen.add(t)
            out.append(t)
    return out


_ABBR = re.compile(r"\b(Rs|No|Mr|Mrs|Ms|Dr|vs|approx|e\.g|i\.e|etc)\.\s+", re.I)


def split_sentences(text: str) -> list[str]:
    protected = _ABBR.sub(lambda m: m.group(1) + ".\u0001", text)  # don't split after "Rs. 999"
    parts = [p.replace("\u0001", " ").strip(" \t\u2022-") for p in _SENT_SPLIT.split(protected) if p and p.strip()]
    return [p for p in parts if p]


def _norm_num(n: str) -> str:
    n = n.replace(",", "")
    if "." not in n:
        n = n.lstrip("0") or "0"  # '01' == '1' so "1 January 2026" matches "2026-01-01"
    return n


def numbers_in(text: str) -> set[str]:
    return {_norm_num(n) for n in _NUM_RE.findall(text)}


def norm_ws(text: str) -> str:
    t = text.replace("\u2019", "'").replace("\u2018", "'").replace("\u201c", '"').replace("\u201d", '"')
    t = t.replace("\u2013", "-").replace("\u2014", "-").replace("\u00a0", " ")
    return re.sub(r"\s+", " ", t).strip().lower()


def detect_language(text: str) -> str:
    if re.search(r"[\u0900-\u097F]", text):
        return "Hindi"
    toks = _TOKEN_RE.findall(text.lower())
    if sum(1 for t in toks if t in HINGLISH_MARKERS) >= 2:
        return "Hinglish"
    return "English"
