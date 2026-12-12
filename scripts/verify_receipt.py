"""Verify Pagely answer receipts without trusting the app.

    python scripts/verify_receipt.py receipt.json                    # one receipt
    python scripts/verify_receipt.py receipts.jsonl                  # an export: also checks the chain
    python scripts/verify_receipt.py receipt.json --public-key BASE64   # pin the deployment's public key (recommended)

Checks, for each receipt: (1) the hash recomputes from its content and the previous hash, (2) the Ed25519 signature
verifies against the public key, (3) for a .jsonl export, each receipt links to the one before it.
HMAC-signed receipts can only be verified by the deployment that issued them (use the app's Verify page).
The algorithm is deliberately simple:  hash = sha256(prev_hash + canonical_json(payload)),  signature = sign(hash).
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pagely import receipts  # noqa: E402


def load(path: str) -> list[dict]:
    text = Path(path).read_text(encoding="utf-8").strip()
    try:
        obj = json.loads(text)
        return [obj] if isinstance(obj, dict) else obj
    except json.JSONDecodeError:
        return [json.loads(line) for line in text.splitlines() if line.strip()]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("file")
    ap.add_argument("--public-key", help="base64 Ed25519 public key to pin (otherwise the key inside the receipt is used – self-asserted)")
    a = ap.parse_args()
    docs = load(a.file)
    bad, prev = 0, None
    for i, d in enumerate(docs):
        p = d.get("payload", {})
        rid = p.get("id", f"#{i}")
        recomputed = receipts.sha256_hex(d["prev_hash"] + receipts.canonical(p))
        ok_hash = recomputed == d["hash"]
        if d.get("alg") == "ed25519":
            ok_sig = receipts.verify_signature_offline(d, a.public_key)
            sig_note = "pinned key" if a.public_key else "key from the receipt itself – pin it with --public-key for real assurance"
        else:
            ok_sig, sig_note = None, f"{d.get('alg')} cannot be verified offline"
        ok_link = True if prev is None or len(docs) == 1 else d["prev_hash"] == prev
        prev = d["hash"]
        flag = lambda v: "n/a" if v is None else ("OK " if v else "FAIL")
        print(f"{rid}: content-hash {flag(ok_hash)} | signature {flag(ok_sig)} ({sig_note}) | chain-link {flag(ok_link)} | trust={p.get('trust_level')} status={p.get('status')}")
        bad += (not ok_hash) + (ok_sig is False) + (not ok_link)
    print("\nRESULT:", "all checks passed" if not bad else f"{bad} check(s) FAILED")
    sys.exit(1 if bad else 0)
