"""REST API + embeddable website widget (standard library only – no framework to install).

    python -m pagely.server --port 8787

Ops:      GET /metrics (only when METRICS_TOKEN is set; Bearer that token)
Public:   GET /health · GET /widget.js · GET /widget-demo · GET /r/<receipt-id>   (printable, verifiable receipt)
API key:  POST /v1/ask · POST /v1/feedback · POST /v1/escalate · GET /v1/config · GET /v1/suggestions · GET /v1/receipts/<id>
          GET /v1/documents (employee-scope keys only)
Send the key as `Authorization: Bearer pgl_…` or `X-API-Key: pgl_…`. Customer-scope keys can never read internal documents,
whatever the request says. Create keys on the app's “Embed & API” page.
"""
from __future__ import annotations

import argparse
import hmac
import ipaddress
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from . import apikeys, db, metrics, receipts, suggestions
from .config import settings
from .ratelimit import limiter
from .rag import Answer, Assistant, escalate

STATIC = Path(__file__).parent / "static"
MAX_BODY = 64 * 1024
MAX_QUESTION = 1000


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    headers: dict = field(default_factory=dict)


def _json(status: int, obj) -> Response:
    return Response(status, json.dumps(obj, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json; charset=utf-8"})


def _err(status: int, message: str, code: str = "error") -> Response:
    return _json(status, {"error": {"code": code, "message": message}})


def public_answer(ans: Answer) -> dict:
    """What an API/widget client may see (no internal passages beyond the cited quotes)."""
    t = ans.trust or {}
    return {
        "status": ans.status, "text": ans.text, "language": ans.language, "query_id": ans.query_id, "receipt_id": ans.receipt_id,
        "as_of": ans.as_of, "as_of_note": ans.as_of_note, "needs_human": ans.needs_human, "needs_human_reason": ans.needs_human_reason,
        "clarify_options": ans.clarify_options, "conflict": ans.conflict, "warnings": ans.warnings, "latency_ms": ans.latency_ms,
        "citations": [{"sid": c.sid, "filename": c.filename, "page": c.page, "quote": c.quote, "version": c.version,
                       "effective_date": c.effective_date, "doc_status": c.doc_status} for c in ans.citations],
        "trust": {"level": t.get("level", "n/a"), "summary": t.get("summary", ""),
                  "checks": [{"id": c["id"], "label": c["label"], "status": c["status"], "detail": c["detail"]} for c in t.get("checks", [])]},
    }


def _origin_header(origin: str | None) -> str | None:
    allowed = settings().allowed_origins.strip()
    if allowed == "*":
        return "*"
    if origin and origin in {o.strip() for o in allowed.split(",") if o.strip()}:
        return origin
    return None


HTML_CSP = {
    "receipt": "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "demo": "default-src 'self'; script-src 'self'; connect-src 'self'; style-src 'unsafe-inline'; img-src 'self' data:; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
}


def _secure(resp: Response, origin: str | None, path: str) -> Response:
    """CORS + defensive headers on every response."""
    o = _origin_header(origin)
    if o:
        resp.headers["Access-Control-Allow-Origin"] = o
        resp.headers["Vary"] = "Origin"
    resp.headers.setdefault("X-Content-Type-Options", "nosniff")
    resp.headers.setdefault("Referrer-Policy", "no-referrer")
    ctype = resp.headers.get("Content-Type", "")
    if ctype.startswith("text/html"):
        resp.headers["Content-Security-Policy"] = HTML_CSP["receipt" if path.startswith("/r/") else "demo"]
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers.setdefault("Cache-Control", "no-store")
    elif ctype.startswith("application/json"):
        resp.headers.setdefault("Cache-Control", "no-store")
    return resp


def resolve_client_ip(headers: dict, peer: str, hops: int) -> str:
    """Client IP for rate limiting. X-Forwarded-For is honoured only for the configured number of trusted proxies
    (the entry added by the nearest trusted proxy is the right-most one a client cannot forge)."""
    if hops <= 0:
        return peer
    xff = {k.lower(): v for k, v in headers.items()}.get("x-forwarded-for", "")
    parts = [p.strip() for p in xff.split(",") if p.strip()]
    if len(parts) < hops:
        return peer
    try:
        return str(ipaddress.ip_address(parts[-hops]))
    except ValueError:
        return peer


def _seconds_to_utc_midnight() -> int:
    return int(86400 - (time.time() % 86400)) + 1


def handle(method: str, raw_path: str, headers: dict, body: bytes = b"", client_ip: str = "") -> Response:
    """Framework-independent request handler (unit-testable without sockets)."""
    h = {k.lower(): v for k, v in headers.items()}
    origin = h.get("origin")
    started = time.perf_counter()
    try:
        resp = _route(method.upper(), raw_path, h, body, client_ip)
    except Exception as e:  # never leak internals
        resp = _err(500, "Internal error.", "internal")
        print("server error:", repr(e))
    metrics.observe(method.upper(), resp.status, time.perf_counter() - started)
    return _secure(resp, origin, urlparse(raw_path).path)


def _route(method: str, raw_path: str, h: dict, body: bytes, ip: str) -> Response:
    url = urlparse(raw_path)
    path = url.path.rstrip("/") or "/"
    if method == "OPTIONS":
        return Response(204, b"", {"Access-Control-Allow-Methods": "GET, POST, OPTIONS", "Access-Control-Allow-Headers": "Authorization, Content-Type, X-API-Key", "Access-Control-Max-Age": "600"})

    # ---------- public
    if method == "GET" and path == "/health":
        if "deep" in parse_qs(url.query):
            checks = {}
            try:
                with db.connect() as c:
                    c.execute("SELECT 1 FROM documents LIMIT 1")
                checks["database"] = True
            except Exception:
                checks["database"] = False
            try:
                receipts.get_signer()
                checks["signing_key"] = True
            except Exception:
                checks["signing_key"] = False
            ok = all(checks.values())
            return _json(200 if ok else 503, {"status": "ok" if ok else "degraded", "checks": checks})
        return _json(200, {"status": "ok"})
    if method == "GET" and path == "/metrics":
        token = settings().metrics_token
        if not token:                                                   # off unless configured: don't advertise it
            return _err(404, "Not found.", "not_found")
        if not limiter.allow(f"metrics:{ip}", 60)[0]:
            return _err(429, "Too many requests.", "rate_limited")
        if not hmac.compare_digest(h.get("authorization", "").encode(), f"Bearer {token}".encode()):
            return _err(401, "Missing or wrong metrics token.", "unauthorized")
        return Response(200, metrics.render().encode(), {"Content-Type": "text/plain; version=0.0.4; charset=utf-8", "Cache-Control": "no-store"})
    if method == "GET" and path == "/widget.js":
        return Response(200, (STATIC / "widget.js").read_bytes(), {"Content-Type": "application/javascript; charset=utf-8", "Cache-Control": "public, max-age=300"})
    if method == "GET" and path == "/widget-demo":
        key = (parse_qs(url.query).get("key") or [""])[0]
        page = (STATIC / "widget-demo.html").read_text(encoding="utf-8").replace("__KEY__", re.sub(r"[^\w\-]", "", key))
        return Response(200, page.encode(), {"Content-Type": "text/html; charset=utf-8"})
    m = re.fullmatch(r"/r/(R-[0-9A-F]{10,32})", path)
    if method == "GET" and m:
        doc = receipts.export(m.group(1))
        if not doc:
            return _err(404, "Receipt not found.", "not_found")
        return Response(200, receipts.receipt_html(doc, receipts.verify_receipt(doc)).encode(), {"Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store"})

    # ---------- authenticated API
    if not path.startswith("/v1/"):
        return _err(404, "Not found.", "not_found")
    auth = h.get("authorization", "")
    secret = auth[7:].strip() if auth.lower().startswith("bearer ") else h.get("x-api-key", "").strip()
    st = settings()
    ip_ok, wait = limiter.allow(f"ip:{ip}", st.rate_limit_per_min)    # per client: one abuser cannot exhaust a shared (public) key
    if not ip_ok:
        r = _err(429, "Too many requests. Please slow down.", "rate_limited")
        r.headers["Retry-After"] = str(int(wait) + 1)
        return r
    key = apikeys.verify(secret)
    if not key:
        return _err(401, "Missing or invalid API key.", "unauthorized")
    key_ok, wait = limiter.allow(f"key:{key['id']}", st.key_rate_limit_per_min)   # per key: all visitors together
    if not key_ok:
        r = _err(429, "This key is receiving too many requests.", "rate_limited")
        r.headers["Retry-After"] = str(int(wait) + 1)
        return r

    if method == "GET" and path == "/v1/config":
        s = settings()
        return _json(200, {"business_name": s.business_name, "assistant_name": s.assistant_name, "welcome_message": s.welcome_message
                           or f"Hi! Ask me anything about {s.business_name}.", "brand_color": s.brand_color, "support_email": s.support_email,
                           "support_hours": s.support_hours, "scope": key["scope"]})
    if method == "GET" and path == "/v1/suggestions":
        auds = ("customer", "both") if key["scope"] == "customer" else ("customer", "internal", "both")
        return _json(200, {"suggestions": suggestions.sample_suggestions(auds, 4)})
    if method == "GET" and path == "/v1/documents":
        if key["scope"] != "employee":
            return _err(403, "This key cannot list documents.", "forbidden")
        return _json(200, {"documents": [{k: d[k] for k in ("id", "filename", "title", "version", "effective_date", "status", "audience", "pages", "chunks")} for d in db.list_documents(ready_only=True)]})
    m = re.fullmatch(r"/v1/receipts/(R-[0-9A-F]{10,32})", path)
    if method == "GET" and m:
        doc = receipts.export(m.group(1))
        if not doc:
            return _err(404, "Receipt not found.", "not_found")
        v = receipts.verify_receipt(doc)
        return _json(200, {"receipt": doc, "verification": {"verdict": v.verdict, "checks": [vars(c) for c in v.checks]}})

    if method == "POST":
        if len(body) > MAX_BODY:
            return _err(413, "Request body too large.", "too_large")
        try:
            data = json.loads(body.decode("utf-8") or "{}")
            assert isinstance(data, dict)
        except Exception:
            return _err(400, "Body must be a JSON object.", "bad_request")

        if path == "/v1/ask":
            q = str(data.get("question", "")).strip()
            if not q:
                return _err(400, "'question' is required.", "bad_request")
            if st.daily_question_cap and db.questions_today() >= st.daily_question_cap:
                r = _err(429, "The daily question limit has been reached. Please try again tomorrow.", "daily_limit")
                r.headers["Retry-After"] = str(_seconds_to_utc_midnight())
                return r
            if len(q) > MAX_QUESTION:
                return _err(400, f"'question' is limited to {MAX_QUESTION} characters.", "bad_request")
            hist = [{"role": "user" if m_.get("role") == "user" else "assistant", "content": str(m_.get("content", ""))[:600]}
                    for m_ in (data.get("history") or [])[-8:] if isinstance(m_, dict)]
            mode = "employee" if (key["scope"] == "employee" and data.get("mode") == "employee") else "customer"
            as_of = data.get("as_of") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(data.get("as_of") or "")) else None
            sid = re.sub(r"[^\w\-]", "", str(data.get("session_id") or ""))[:64] or uuid.uuid4().hex[:12]
            ans = Assistant().ask(q, history=hist, mode=mode, session_id=f"api:{sid}", as_of=as_of)
            return _json(200, {"session_id": sid, "answer": public_answer(ans)})

        if path == "/v1/feedback":
            qid, val = str(data.get("query_id", "")), data.get("value")
            if val not in (1, -1) or not re.fullmatch(r"q[0-9a-f]{10}", qid):
                return _err(400, "'query_id' and 'value' (1 or -1) are required.", "bad_request")
            db.set_feedback(qid, val)
            return _json(200, {"ok": True})

        if path == "/v1/escalate":
            question = str(data.get("question", "")).strip()[:MAX_QUESTION]
            if not question:
                return _err(400, "'question' is required.", "bad_request")
            ans = Answer(status=str(data.get("status") or "refused"), text=str(data.get("answer") or "")[:2000], question=question,
                         query_id=str(data.get("query_id") or "") or None, receipt_id=str(data.get("receipt_id") or "") or None)
            tid = escalate(ans, [], name=str(data.get("name", ""))[:80], contact=str(data.get("contact", ""))[:120], note=str(data.get("note", ""))[:1000])
            return _json(200, {"ticket_id": tid})
    return _err(404, "Not found.", "not_found")


class _Handler(BaseHTTPRequestHandler):
    server_version = "PagelyAPI/1"
    timeout = 20  # seconds: a stalled or slow-loris client cannot hold a thread forever

    def _serve(self, method: str) -> None:
        t0 = time.time()
        st = settings()
        ip = resolve_client_ip(dict(self.headers.items()), self.client_address[0], st.trust_proxy_hops)
        try:
            n = int(self.headers.get("Content-Length") or 0)
        except ValueError:
            n = -1
        if n < 0 or n > MAX_BODY:
            r = _secure(_err(400 if n < 0 else 413, "Invalid or too large request body.", "bad_request" if n < 0 else "too_large"), self.headers.get("Origin"), self.path)
            body = b""
        else:
            body = self.rfile.read(n) if n else b""
            r = handle(method, self.path, dict(self.headers.items()), body, ip)
        if st.log_requests:  # logged BEFORE the response goes out so the line always exists once a client has seen the reply; no headers, query strings, keys or bodies are logged
            print(json.dumps({"t": int(t0), "ip": ip, "method": method, "path": urlparse(self.path).path, "status": r.status, "ms": int((time.time() - t0) * 1000)}), flush=True)
        self.send_response(r.status)
        for k, v in r.headers.items():
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(r.body)))
        self.end_headers()
        self.wfile.write(r.body)

    def do_GET(self):  # noqa: N802
        self._serve("GET")

    def do_POST(self):  # noqa: N802
        self._serve("POST")

    def do_OPTIONS(self):  # noqa: N802
        self._serve("OPTIONS")

    def log_message(self, fmt, *args):  # the stdlib's default log lines include the full request line; we log our own, safer, line
        pass


class _Server(ThreadingHTTPServer):
    request_queue_size = 128   # the default of 5 reset connections under bursts of ~30 simultaneous clients (found by load testing)
    daemon_threads = True


def make_server(host: str = "127.0.0.1", port: int = 8787) -> ThreadingHTTPServer:
    db.init_db()
    return _Server((host, port), _Handler)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description="Pagely AI REST API + website widget")
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=8787)
    a = ap.parse_args()
    srv = make_server(a.host, a.port)
    print(f"Pagely API on http://{a.host}:{a.port}  (widget: /widget.js · demo: /widget-demo?key=<your key>)")
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        pass
