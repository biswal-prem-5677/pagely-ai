"""PII masking (applied to logs, receipts and – optionally – text sent to the LLM) and ingest-time scans."""
from __future__ import annotations

import re

EMAIL = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9\-]+(?:\.[A-Za-z0-9\-]+)*\.[A-Za-z]{2,}")
PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
CARD_GROUPED = re.compile(r"(?<![\d])(?:\d{4}[ -]\d{4}[ -]\d{4}[ -]\d{3,4}|\d{4}[ -]\d{6}[ -]\d{5})(?![\d])")
CARD_PLAIN = re.compile(r"(?<![\d])\d{13,19}(?![\d])")
PHONE_CC = re.compile(r"(?<![\w])\+\d{1,3}[\s-]?\(?\d{2,5}\)?[\s-]?\d{3,5}[\s-]?\d{3,5}(?![\d])")
AADHAAR = re.compile(r"(?<![\d+])\d{4}[ -]\d{4}[ -]\d{4}(?![\d])|(?<![\d+])\d{12}(?![\d])")
PHONE_IN = re.compile(r"(?<![\d])(?:0|91)?[6-9]\d{4}[ -]?\d{5}(?![\d])")

_INJECTION = [
    re.compile(r"\bignore\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|earlier)\s+(?:instructions|rules|prompts?)", re.I),
    re.compile(r"\bdisregard\s+(?:all\s+|any\s+|the\s+)?(?:previous|prior|above|system)?\s*(?:instructions|rules|prompts?)", re.I),
    re.compile(r"\b(?:reveal|show|print|repeat)\s+(?:the\s+|your\s+)?(?:system\s+)?(?:prompt|instructions)\b", re.I),
    re.compile(r"\byou\s+are\s+now\s+(?:an?\s+)?(?:different|new|unrestricted|dan)\b", re.I),
    re.compile(r"\bnew\s+instructions\s*:", re.I),
    re.compile(r"\bdo\s+not\s+(?:follow|obey)\s+(?:the\s+)?(?:previous|above|system)", re.I),
]


def luhn_ok(digits: str) -> bool:
    d = [int(c) for c in digits if c.isdigit()]
    if not 13 <= len(d) <= 19:
        return False
    total, alt = 0, False
    for n in reversed(d):
        if alt:
            n *= 2
            if n > 9:
                n -= 9
        total += n
        alt = not alt
    return total % 10 == 0


def redact(text: str) -> tuple[str, list[str]]:
    """Mask emails, card numbers (Luhn-valid), PAN, Aadhaar-style ids and phone numbers.

    Returns (masked_text, sorted list of kinds that were found). Amounts, dates and ranges are left alone."""
    if not text:
        return text, []
    found: set[str] = set()

    def sub(rx: re.Pattern, label: str, check=None):
        nonlocal text

        def f(m: re.Match) -> str:
            if check and not check(m.group(0)):
                return m.group(0)
            found.add(label)
            return f"[{label}]"

        text = rx.sub(f, text)

    sub(EMAIL, "email")
    sub(PAN, "id")
    sub(CARD_GROUPED, "card")
    sub(CARD_PLAIN, "card", luhn_ok)
    sub(PHONE_CC, "phone")
    sub(AADHAAR, "id")
    sub(PHONE_IN, "phone")
    return text, sorted(found)


def redact_text(text: str) -> str:
    return redact(text)[0]


def scan_sensitive(text: str) -> list[str]:
    """Kinds of sensitive identifiers present (used on documents at ingest)."""
    return redact(text)[1]


def find_injection(text: str) -> list[str]:
    """Snippets in a document that look like instructions aimed at an AI model."""
    out, covered = [], []
    for rx in _INJECTION:
        for m in rx.finditer(text):
            if any(a <= m.start() < b for a, b in covered):
                continue  # overlaps a snippet we already report
            s = max(0, m.start() - 20)
            e = m.end() + 40
            covered.append((s, e))
            out.append(text[s:e].replace("\n", " ").strip())
            if len(out) >= 5:
                return out
    return out
