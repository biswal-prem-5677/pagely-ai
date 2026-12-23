"""Answer Receipts – tamper-evident proof of what an answer was based on.

Each answer gets a receipt containing the question, the answer, every cited quote with the SHA-256 of the
document it came from, the document's version/effective date, the checks that were run, and the engine used.
Receipts are hash-chained (each includes the hash of the previous one) and signed:
  * Ed25519 when the `cryptography` package is installed (anyone with the public key can verify offline),
  * otherwise HMAC-SHA256 (verifiable by this deployment).
`verify_receipt` re-checks integrity, signature, chain position and whether the evidence still exists unchanged.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import json
import os
import secrets
import threading
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone

from . import db, vault
from .text_utils import norm_ws

RECEIPT_VERSION = 1
GENESIS = "GENESIS"


def canonical(obj) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(data: str | bytes) -> str:
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


# --------------------------------------------------------------------------- signing
class Signer:
    alg = "hmac-sha256"

    def __init__(self, alg: str, key_material: bytes):
        self.alg, self._key = alg, key_material
        if alg == "ed25519":
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

            self._priv = Ed25519PrivateKey.from_private_bytes(key_material)

    def sign(self, message: str) -> str:
        if self.alg == "ed25519":
            return base64.b64encode(self._priv.sign(message.encode())).decode()
        return hmac.new(self._key, message.encode(), hashlib.sha256).hexdigest()

    def verify(self, message: str, signature: str) -> bool:
        try:
            if self.alg == "ed25519":
                self._priv.public_key().verify(base64.b64decode(signature), message.encode())
                return True
            return hmac.compare_digest(self.sign(message), signature)
        except Exception:
            return False

    @property
    def public_key_b64(self) -> str | None:
        if self.alg != "ed25519":
            return None
        from cryptography.hazmat.primitives import serialization

        raw = self._priv.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw)
        return base64.b64encode(raw).decode()

    @property
    def key_id(self) -> str:
        pub = self.public_key_b64
        return sha256_hex(pub if pub else "hmac:" + sha256_hex(self._key))[:16]


_signer_lock = threading.Lock()


def _stored_key() -> tuple[str | None, str | None]:
    with db.connect() as c:
        rows = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM meta WHERE key IN ('receipt.alg','receipt.key')")}
    return rows.get("receipt.alg"), rows.get("receipt.key")


def _signer_from(alg: str, key_b64: str) -> Signer:
    if alg == "ed25519":
        try:
            import cryptography  # noqa: F401
        except ImportError:
            # never "repair" this by generating a new key: that would orphan every receipt already issued
            raise RuntimeError("Receipts in this workspace are signed with Ed25519, but the 'cryptography' package is not installed.") from None
    return Signer(alg, base64.b64decode(vault.decrypt(key_b64)))


def _encrypt_stored_key_if_needed() -> None:
    """A master key was introduced after the signing key was created: encrypt it in place (atomically)."""
    if not vault.enabled():
        return
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT value FROM meta WHERE key='receipt.key'").fetchone()
        if row and not vault.is_encrypted(row["value"]):
            c.execute("UPDATE meta SET value=? WHERE key='receipt.key'", (vault.encrypt(row["value"]),))


def get_signer() -> Signer:
    """The workspace's signing key, created exactly once.

    Creation is atomic: a lock inside the process, and SQLite's BEGIN IMMEDIATE across processes (the app and the API server
    share one database). Found by load testing: unguarded, simultaneous first requests each generated their own key and the
    last writer won, leaving earlier receipts permanently unverifiable."""
    env = os.getenv("RECEIPT_SECRET")
    if env:
        return Signer("hmac-sha256", env.encode())
    alg, key = _stored_key()                                    # fast path: no write lock on normal traffic
    if alg and key:
        if vault.enabled() and not vault.is_encrypted(key):
            _encrypt_stored_key_if_needed()
        return _signer_from(alg, key)
    with _signer_lock:
        with db.connect() as c:
            c.execute("BEGIN IMMEDIATE")
            rows = {r["key"]: r["value"] for r in c.execute("SELECT key, value FROM meta WHERE key IN ('receipt.alg','receipt.key')")}
            alg, key = rows.get("receipt.alg"), rows.get("receipt.key")
            if not (alg and key):
                try:
                    import cryptography  # noqa: F401

                    alg = "ed25519"
                except ImportError:
                    alg = "hmac-sha256"
                key = vault.encrypt(base64.b64encode(secrets.token_bytes(32)).decode())      # encrypted at rest when a master key is set
                c.execute("INSERT INTO meta(key,value) VALUES('receipt.alg',?) ON CONFLICT(key) DO NOTHING", (alg,))
                c.execute("INSERT INTO meta(key,value) VALUES('receipt.key',?) ON CONFLICT(key) DO NOTHING", (key,))
    return _signer_from(*_stored_key())


# --------------------------------------------------------------------------- issuing
def build_payload(*, receipt_id: str, business: str, question: str, answer: str, status: str, language: str, as_of: str | None,
                  trust: dict | None, engine: dict, citations: list, hits: list, conflict: dict | None) -> dict:
    docs = {d["id"]: d for d in db.list_documents()}
    evidence = []
    for c in citations:
        d = docs.get(c.doc_id, {})
        evidence.append({
            "sid": c.sid, "filename": c.filename, "doc_id": c.doc_id, "doc_sha256": d.get("sha256"), "version": c.version,
            "effective_date": c.effective_date, "doc_status": c.doc_status, "page": c.page, "section": c.section,
            "quote": c.quote, "quote_sha256": sha256_hex(norm_ws(c.quote)),
        })
    cited_ids = {c.doc_id for c in citations}
    searched = [
        {"filename": h.filename, "doc_sha256": docs.get(h.doc_id, {}).get("sha256"), "page": h.page, "relevance": round(h.relevance, 3)}
        for h in hits if h.doc_id not in cited_ids
    ][:5] if not citations else []
    return {
        "v": RECEIPT_VERSION, "id": receipt_id, "issued_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "business": business, "question": question, "answer": answer, "status": status, "language": language, "as_of": as_of,
        "trust_level": (trust or {}).get("level"), "checks": [{"id": c["id"], "status": c["status"], "detail": c["detail"]} for c in (trust or {}).get("checks", [])],
        "engine": engine, "evidence": evidence, "searched_without_evidence": searched, "conflict": conflict,
    }


def issue(payload: dict) -> str:
    """Append a signed, hash-chained receipt. Returns the receipt id."""
    signer = get_signer()
    body = canonical(payload)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        row = c.execute("SELECT hash FROM receipts ORDER BY rowid DESC LIMIT 1").fetchone()
        prev = row["hash"] if row else _anchor()
        h = sha256_hex(prev + body)
        c.execute("INSERT INTO receipts(id,ts,payload,signature,prev_hash,hash) VALUES(?,?,?,?,?,?)",
                  (payload["id"], time.time(), body, signer.sign(h), prev, h))
    return payload["id"]


def _anchor() -> str:
    """Hash the oldest remaining receipt must link to (GENESIS, or the last receipt removed by a retention purge)."""
    return db.get_meta("receipt.anchor") or GENESIS


def new_receipt_id() -> str:
    return "R-" + secrets.token_hex(8).upper()


def export(receipt_id: str) -> dict | None:
    """The portable receipt document (what users download / share)."""
    with db.connect() as c:
        r = c.execute("SELECT * FROM receipts WHERE id=?", (receipt_id,)).fetchone()
    if not r:
        return None
    signer = get_signer()
    return {
        "kind": "pagely-answer-receipt", "payload": json.loads(r["payload"]), "prev_hash": r["prev_hash"], "hash": r["hash"],
        "signature": r["signature"], "alg": signer.alg, "public_key": signer.public_key_b64, "key_id": signer.key_id,
    }


# --------------------------------------------------------------------------- verifying
@dataclass
class VerifyCheck:
    id: str
    label: str
    status: str   # pass | warn | fail
    detail: str = ""


@dataclass
class VerifyResult:
    verdict: str = "invalid"        # valid | valid_with_notes | invalid
    checks: list[VerifyCheck] = field(default_factory=list)


def verify_signature_offline(doc: dict, public_key_b64: str | None = None) -> bool:
    """Signature check that needs no database (used by scripts/verify_receipt.py)."""
    if doc.get("alg") != "ed25519":
        return False
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

    try:
        pub = Ed25519PublicKey.from_public_bytes(base64.b64decode(public_key_b64 or doc.get("public_key") or ""))
        pub.verify(base64.b64decode(doc["signature"]), doc["hash"].encode())
        return True
    except Exception:
        return False


def verify_receipt(doc: dict) -> VerifyResult:
    res = VerifyResult()
    add = lambda i, l, s, d="": res.checks.append(VerifyCheck(i, l, s, d))
    try:
        payload, prev, h, sig = doc["payload"], doc["prev_hash"], doc["hash"], doc["signature"]
    except (KeyError, TypeError):
        add("format", "Receipt format", "fail", "Not a Pagely receipt.")
        return res

    recomputed = sha256_hex(prev + canonical(payload))
    add("integrity", "Content has not been altered", "pass" if recomputed == h else "fail",
        "Receipt hash matches its content." if recomputed == h else "The receipt content does not match its hash – it was modified.")

    signer = get_signer()
    if doc.get("alg") != signer.alg:
        add("signature", "Signed by this deployment", "warn", f"Receipt uses {doc.get('alg')}, this deployment uses {signer.alg}.")
    elif doc.get("alg") == "ed25519" and doc.get("public_key") != signer.public_key_b64:
        add("signature", "Signed by this deployment", "fail", "The receipt was signed with a different key than this deployment's.")
    else:
        ok = signer.verify(h, sig)
        add("signature", "Signed by this deployment", "pass" if ok else "fail",
            f"Valid {signer.alg} signature (key {signer.key_id})." if ok else "Signature check failed.")

    with db.connect() as c:
        row = c.execute("SELECT rowid, hash, prev_hash FROM receipts WHERE id=?", (payload.get("id"),)).fetchone()
        prev_row = c.execute("SELECT hash FROM receipts WHERE rowid < ? ORDER BY rowid DESC LIMIT 1", (row["rowid"],)).fetchone() if row else None
        docs = {d["sha256"]: d for d in db.list_documents() if d.get("sha256")}
        chunks_by_doc: dict[str, str] = {}
        for item in payload.get("evidence", []):
            d = docs.get(item.get("doc_sha256"))
            if d and d["id"] not in chunks_by_doc:
                chunks_by_doc[d["id"]] = " ".join(norm_ws(r["text"]) for r in c.execute("SELECT text FROM chunks WHERE doc_id=?", (d["id"],)).fetchall())
    if not row:
        add("chain", "Present in this deployment's audit log", "warn", "This receipt is not in the log (issued elsewhere or the log was reset).")
    else:
        linked = row["hash"] == h and row["prev_hash"] == prev and (prev_row["hash"] if prev_row else _anchor()) == prev
        add("chain", "Present in this deployment's audit log", "pass" if linked else "fail",
            "Logged and correctly chained to the previous receipt." if linked else "Log entry differs or the chain is broken at this receipt.")

    ev = payload.get("evidence", [])
    if not ev:
        add("evidence", "Evidence still available", "pass", "No quotes were cited (refusal or clarification).")
    else:
        missing, changed, ok = [], [], 0
        for item in ev:
            d = docs.get(item.get("doc_sha256"))
            if not d:
                missing.append(item["filename"])
            elif norm_ws(item["quote"]) in chunks_by_doc.get(d["id"], ""):
                ok += 1
            else:
                changed.append(item["filename"])
        if changed:
            add("evidence", "Evidence still available", "fail", "Quote no longer found in: " + ", ".join(sorted(set(changed))))
        elif missing:
            add("evidence", "Evidence still available", "warn", f"{ok} quote(s) still present; source document replaced or deleted since: " + ", ".join(sorted(set(missing))) + ". The quote text is preserved in the receipt.")
        else:
            add("evidence", "Evidence still available", "pass", f"All {ok} quote(s) are still present, word-for-word, in the exact document versions cited.")

    statuses = {c.status for c in res.checks}
    res.verdict = "invalid" if "fail" in statuses else "valid_with_notes" if "warn" in statuses else "valid"
    return res


def purge_before(ts: float) -> int:
    """Delete receipts older than `ts` without breaking the chain (the last deleted hash becomes the anchor)."""
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        last = c.execute("SELECT rowid, hash FROM receipts WHERE ts < ? ORDER BY rowid DESC LIMIT 1", (ts,)).fetchone()
        if not last:
            return 0
        n = c.execute("DELETE FROM receipts WHERE rowid <= ?", (last["rowid"],)).rowcount
        c.execute("INSERT INTO meta(key,value) VALUES('receipt.anchor',?) ON CONFLICT(key) DO UPDATE SET value=excluded.value", (last["hash"],))
    return n


def verify_chain() -> tuple[bool, int, str]:
    """Walk the whole audit log. Returns (ok, receipts_checked, message)."""
    signer = get_signer()
    prev, n = _anchor(), 0
    with db.connect() as c:
        for r in c.execute("SELECT id, payload, signature, prev_hash, hash FROM receipts ORDER BY rowid"):
            n += 1
            if r["prev_hash"] != prev:
                return False, n, f"Chain broken before {r['id']} (a receipt was removed or reordered)."
            if sha256_hex(r["prev_hash"] + r["payload"]) != r["hash"]:
                return False, n, f"Receipt {r['id']} content was modified."
            if not signer.verify(r["hash"], r["signature"]):
                return False, n, f"Receipt {r['id']} has an invalid signature."
            prev = r["hash"]
    return True, n, f"All {n} receipt(s) verified: unmodified, correctly ordered, correctly signed."


# --------------------------------------------------------------------------- printable HTML
def receipt_html(doc: dict, result: VerifyResult | None = None) -> str:
    p = doc["payload"]
    e = html.escape
    rows = "".join(
        f"<tr><td>{e(i['sid'])}</td><td>{e(i['filename'])}<br><small>v{e(str(i.get('version') or '-'))} · effective {e(str(i.get('effective_date') or '-'))} · page {i['page']}</small></td>"
        f"<td>“{e(i['quote'])}”<br><small>doc sha256 {e((i.get('doc_sha256') or '')[:16])}…</small></td></tr>" for i in p.get("evidence", [])
    ) or "<tr><td colspan=3>No quotes cited.</td></tr>"
    checks = "".join(f"<li><b>{e(c['status'].upper())}</b> {e(c['id'])} – {e(c['detail'])}</li>" for c in p.get("checks", []))
    ver = ""
    if result:
        ver = "<h3>Verification</h3><ul>" + "".join(f"<li><b>{e(c.status.upper())}</b> {e(c.label)} – {e(c.detail)}</li>" for c in result.checks) + f"</ul><p><b>Verdict: {e(result.verdict)}</b></p>"
    return f"""<!doctype html><html><head><meta charset="utf-8"><title>Answer receipt {e(p['id'])}</title>
<style>body{{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:2rem auto;padding:0 1rem;color:#1f2937}}
table{{border-collapse:collapse;width:100%}}td,th{{border:1px solid #d1d5db;padding:6px 8px;vertical-align:top}}small{{color:#6b7280}}
code{{background:#f3f4f6;padding:1px 4px;border-radius:4px;word-break:break-all}}h1{{margin-bottom:0}}</style></head><body>
<h1>Answer receipt</h1><p><small>{e(p['business'])} · {e(p['issued_at'])} · {e(p['id'])}</small></p>
<h3>Question</h3><p>{e(p['question'])}</p><h3>Answer ({e(p['status'])}{', as of ' + e(p['as_of']) if p.get('as_of') else ''})</h3><p style="white-space:pre-wrap">{e(p['answer'])}</p>
<h3>Evidence</h3><table><tr><th>#</th><th>Document</th><th>Quote</th></tr>{rows}</table>
<h3>Checks at answer time (trust level: {e(str(p.get('trust_level')))})</h3><ul>{checks}</ul>{ver}
<h3>Integrity</h3><p>Engine: <code>{e(str(p.get('engine')))}</code><br>Hash: <code>{e(doc['hash'])}</code><br>Previous: <code>{e(doc['prev_hash'])}</code><br>
Signature ({e(doc['alg'])}, key {e(doc['key_id'])}): <code>{e(doc['signature'])}</code></p>
<p><small>Verify with the app's Verify page or <code>python scripts/verify_receipt.py receipt.json</code>.</small></p></body></html>"""
