import json
import os
import re
import shutil
import subprocess
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from tests.helpers import ROOT, SAMPLES, KDTestCase


class TestApi(KDTestCase):
    docs = ("shipping_policy.pdf", "employee_handbook.pdf", "return_policy_2026.pdf")

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        from pagely import apikeys

        cls.cust_id, cls.cust = apikeys.create_key("website", "customer")
        cls.emp_id, cls.emp = apikeys.create_key("staff bot", "employee")

    def setUp(self):
        from pagely.ratelimit import limiter

        limiter.reset()                                    # every test starts with full rate-limit buckets

    def call(self, method, path, key=None, body=None, headers=None, raw=None, ip="1.2.3.4"):
        from pagely.server import handle

        h = dict(headers or {})
        if key:
            h["Authorization"] = f"Bearer {key}"
        payload = raw if raw is not None else (json.dumps(body).encode() if body is not None else b"")
        r = handle(method, path, h, payload, ip)
        try:
            data = json.loads(r.body) if r.headers.get("Content-Type", "").startswith("application/json") else r.body
        except ValueError:
            data = r.body
        return r, data

    # ---- public + static
    def test_public_endpoints(self):
        r, d = self.call("GET", "/health")
        self.assertEqual((r.status, d), (200, {"status": "ok"}))
        self.assertEqual(r.headers["X-Content-Type-Options"], "nosniff")
        r, js = self.call("GET", "/widget.js")
        self.assertTrue(r.headers["Content-Type"].startswith("application/javascript"))
        code = js.decode()
        for banned in (r"\.innerHTML\s*=", r"insertAdjacentHTML", r"outerHTML", r"document\.write", r"\beval\("):
            self.assertIsNone(re.search(banned, code), banned)
        r, page = self.call("GET", "/widget-demo?key=pgl_abc%3Cscript%3E")
        self.assertIn(b'data-key="pgl_abcscript"', page)             # key is sanitised before being placed in HTML
        self.assertNotIn(b"<script>alert", page)

    # ---- auth
    def test_authentication(self):
        for key in (None, "pgl_wrong", "not-a-key"):
            r, d = self.call("POST", "/v1/ask", key, {"question": "hello there"})
            self.assertEqual(r.status, 401, key)
            self.assertEqual(d["error"]["code"], "unauthorized")
        r, _ = self.call("POST", "/v1/ask", None, {"question": "x"}, headers={"X-API-Key": self.cust})   # alternate header
        self.assertEqual(r.status, 200)

    def test_revoked_key_stops_working(self):
        from pagely import apikeys

        kid, secret = apikeys.create_key("temp", "customer")
        self.assertEqual(self.call("GET", "/v1/config", secret)[0].status, 200)
        apikeys.revoke(kid)
        self.assertEqual(self.call("GET", "/v1/config", secret)[0].status, 401)

    def test_only_hash_is_stored(self):
        from pagely import db

        with db.connect() as c:
            dump = json.dumps([dict(r) for r in c.execute("SELECT * FROM api_keys")])
        self.assertNotIn(self.cust, dump)
        self.assertNotIn(self.emp, dump)
        self.assertIn(self.cust[:9], dump)

    # ---- asking
    def test_ask_returns_verified_structured_answer(self):
        r, d = self.call("POST", "/v1/ask", self.cust, {"question": "How long does standard delivery take?", "session_id": "web-1"})
        self.assertEqual(r.status, 200)
        a = d["answer"]
        self.assertEqual(a["status"], "answered")
        self.assertEqual(a["citations"][0]["filename"], "shipping_policy.pdf")
        self.assertIn(a["trust"]["level"], ("verified", "partial"))
        self.assertTrue(a["receipt_id"].startswith("R-"))
        self.assertEqual(d["session_id"], "web-1")
        self.assertNotIn("sources", a)                                  # internal passages are not exposed

    def test_scopes_protect_internal_documents(self):
        q = {"question": "How many casual leave days do employees get?", "mode": "employee"}
        _, d = self.call("POST", "/v1/ask", self.cust, q)               # customer key asking for employee mode
        self.assertEqual(d["answer"]["status"], "refused")
        self.assertEqual(d["answer"]["citations"], [])
        _, d = self.call("POST", "/v1/ask", self.emp, q)
        self.assertEqual(d["answer"]["status"], "answered")
        self.assertEqual(d["answer"]["citations"][0]["filename"], "employee_handbook.pdf")
        self.assertEqual(self.call("GET", "/v1/documents", self.cust)[0].status, 403)
        r, d = self.call("GET", "/v1/documents", self.emp)
        self.assertEqual(r.status, 200)
        self.assertIn("employee_handbook.pdf", {x["filename"] for x in d["documents"]})

    def test_as_of_parameter(self):
        _, d = self.call("POST", "/v1/ask", self.cust, {"question": "What is the return window?", "as_of": "2024-01-01"})
        self.assertEqual(d["answer"]["as_of"], "2024-01-01")
        self.assertEqual(d["answer"]["status"], "refused")              # nothing was in force yet
        _, d = self.call("POST", "/v1/ask", self.cust, {"question": "What is the return window?", "as_of": "not-a-date"})
        self.assertIsNone(d["answer"]["as_of"])                         # malformed dates are ignored, never trusted

    def test_validation(self):
        self.assertEqual(self.call("POST", "/v1/ask", self.cust, {"question": "  "})[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask", self.cust, {"question": "x" * 1001})[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask", self.cust, raw=b"{not json")[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask", self.cust, raw=b"[1,2]")[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/ask", self.cust, raw=b"{" + b" " * 70000 + b"}")[0].status, 413)
        self.assertEqual(self.call("GET", "/v1/nope", self.cust)[0].status, 404)
        self.assertEqual(self.call("GET", "/etc/passwd")[0].status, 404)

    # ---- feedback, escalation, receipts
    def test_feedback_escalation_and_receipts(self):
        from pagely import db

        _, d = self.call("POST", "/v1/ask", self.cust, {"question": "How long does standard delivery take?"})
        a = d["answer"]
        self.assertEqual(self.call("POST", "/v1/feedback", self.cust, {"query_id": a["query_id"], "value": 1})[1], {"ok": True})
        with db.connect() as c:
            self.assertEqual(c.execute("SELECT feedback FROM queries WHERE id=?", (a["query_id"],)).fetchone()[0], 1)
        self.assertEqual(self.call("POST", "/v1/feedback", self.cust, {"query_id": "bad", "value": 1})[0].status, 400)
        self.assertEqual(self.call("POST", "/v1/feedback", self.cust, {"query_id": a["query_id"], "value": 5})[0].status, 400)

        r, t = self.call("POST", "/v1/escalate", self.cust, {"question": "My parcel is late", "name": "Asha", "contact": "asha@example.com", "query_id": a["query_id"]})
        self.assertTrue(t["ticket_id"].startswith("T-"))
        self.assertTrue(any(x["id"] == t["ticket_id"] and x["name"] == "Asha" for x in db.list_tickets()))

        r, rec = self.call("GET", f"/v1/receipts/{a['receipt_id']}", self.cust)
        self.assertEqual(rec["verification"]["verdict"], "valid")
        r, html = self.call("GET", f"/r/{a['receipt_id']}")                # public, printable receipt
        self.assertEqual(r.status, 200)
        self.assertIn(a["receipt_id"].encode(), html)
        self.assertEqual(self.call("GET", "/r/R-0000000000000000")[0].status, 404)
        self.assertEqual(self.call("GET", "/r/../../etc/passwd")[0].status, 404)

    # ---- rate limits, daily cap, headers, proxy handling
    def test_rate_limit_is_per_client_so_one_abuser_cannot_burn_a_shared_key(self):
        os.environ["RATE_LIMIT_PER_MIN"] = "3"
        try:
            codes = [self.call("GET", "/v1/config", self.cust, ip="10.0.0.1")[0].status for _ in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
            r, d = self.call("GET", "/v1/config", self.cust, ip="10.0.0.1")
            self.assertEqual(d["error"]["code"], "rate_limited")
            self.assertIn("Retry-After", r.headers)
            self.assertEqual(self.call("GET", "/v1/config", self.cust, ip="10.0.0.2")[0].status, 200)   # same key, other visitor: unaffected
        finally:
            del os.environ["RATE_LIMIT_PER_MIN"]

    def test_key_wide_cap_protects_the_bill_when_many_visitors_share_a_key(self):
        os.environ.update(RATE_LIMIT_PER_MIN="100", KEY_RATE_LIMIT_PER_MIN="3")
        try:
            codes = [self.call("GET", "/v1/config", self.cust, ip=f"10.1.0.{i}")[0].status for i in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
            self.assertEqual(self.call("GET", "/v1/config", self.emp, ip="10.1.0.9")[0].status, 200)    # another key has its own budget
        finally:
            del os.environ["RATE_LIMIT_PER_MIN"], os.environ["KEY_RATE_LIMIT_PER_MIN"]

    def test_guessing_keys_is_throttled_before_it_reaches_the_auth_check(self):
        os.environ["RATE_LIMIT_PER_MIN"] = "3"
        try:
            codes = [self.call("GET", "/v1/config", f"pgl_guess{i}", ip="10.2.0.1")[0].status for i in range(5)]
            self.assertEqual(codes, [401, 401, 401, 429, 429])
        finally:
            del os.environ["RATE_LIMIT_PER_MIN"]

    def test_daily_question_cap(self):
        from pagely import db

        os.environ["DAILY_QUESTION_CAP"] = str(db.questions_today() + 1)
        try:
            ok, _ = self.call("POST", "/v1/ask", self.cust, {"question": "How long does standard delivery take?"})
            self.assertEqual(ok.status, 200)
            r, d = self.call("POST", "/v1/ask", self.cust, {"question": "How long does standard delivery take?"})
            self.assertEqual((r.status, d["error"]["code"]), (429, "daily_limit"))
            self.assertGreater(int(r.headers["Retry-After"]), 0)
            self.assertEqual(self.call("GET", "/v1/config", self.cust)[0].status, 200)       # only questions are capped
        finally:
            del os.environ["DAILY_QUESTION_CAP"]

    def test_security_headers_and_csp(self):
        r, d = self.call("POST", "/v1/ask", self.cust, {"question": "How long does standard delivery take?"})
        for h, v in (("X-Content-Type-Options", "nosniff"), ("Referrer-Policy", "no-referrer"), ("Cache-Control", "no-store")):
            self.assertEqual(r.headers[h], v)
        rid = d["answer"]["receipt_id"]
        r, _ = self.call("GET", f"/r/{rid}")
        self.assertIn("default-src 'none'", r.headers["Content-Security-Policy"])        # a receipt page can run no script at all
        self.assertEqual(r.headers["X-Frame-Options"], "DENY")
        r, _ = self.call("GET", "/widget-demo?key=x")
        self.assertIn("script-src 'self'", r.headers["Content-Security-Policy"])
        self.assertIn("frame-ancestors 'none'", r.headers["Content-Security-Policy"])

    def test_deep_health_reports_components_without_leaking_data(self):
        r, d = self.call("GET", "/health?deep=1")
        self.assertEqual((r.status, d["status"]), (200, "ok"))
        self.assertEqual(d["checks"], {"database": True, "signing_key": True})
        self.assertEqual(set(d), {"status", "checks"})                                   # no document counts or names

    def test_proxy_headers_are_trusted_only_as_configured(self):
        from pagely.server import resolve_client_ip

        h = {"X-Forwarded-For": "9.9.9.9, 1.2.3.4"}
        self.assertEqual(resolve_client_ip(h, "10.0.0.5", 0), "10.0.0.5")                # default: ignore a header anyone can forge
        self.assertEqual(resolve_client_ip(h, "10.0.0.5", 1), "1.2.3.4")                 # one proxy: the entry that proxy appended
        self.assertEqual(resolve_client_ip(h, "10.0.0.5", 2), "9.9.9.9")
        self.assertEqual(resolve_client_ip({"X-Forwarded-For": "6.6.6.6"}, "10.0.0.5", 2), "10.0.0.5")   # fewer entries than proxies: don't trust
        self.assertEqual(resolve_client_ip({"X-Forwarded-For": "not-an-ip"}, "10.0.0.5", 1), "10.0.0.5")

    def test_cors(self):
        r, _ = self.call("GET", "/health", headers={"Origin": "https://shop.example"})
        self.assertEqual(r.headers["Access-Control-Allow-Origin"], "*")
        os.environ["ALLOWED_ORIGINS"] = "https://shop.example, https://www.shop.example"
        try:
            r, _ = self.call("GET", "/health", headers={"Origin": "https://shop.example"})
            self.assertEqual(r.headers["Access-Control-Allow-Origin"], "https://shop.example")
            r, _ = self.call("GET", "/health", headers={"Origin": "https://evil.example"})
            self.assertNotIn("Access-Control-Allow-Origin", r.headers)
            r, _ = self.call("OPTIONS", "/v1/ask", headers={"Origin": "https://shop.example"})
            self.assertEqual(r.status, 204)
            self.assertIn("Authorization", r.headers["Access-Control-Allow-Headers"])
        finally:
            del os.environ["ALLOWED_ORIGINS"]

    # ---- real sockets
    def test_http_round_trip(self):
        from pagely.server import make_server

        srv = make_server("127.0.0.1", 0)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()
        try:
            req = urllib.request.Request(f"http://127.0.0.1:{port}/v1/ask", data=json.dumps({"question": "How much does express delivery cost?"}).encode(),
                                         headers={"Content-Type": "application/json", "Authorization": f"Bearer {self.cust}"})
            with urllib.request.urlopen(req, timeout=10) as resp:
                body = json.loads(resp.read())
            self.assertEqual(body["answer"]["status"], "answered")
            with self.assertRaises(urllib.error.HTTPError) as cm:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/v1/config", timeout=10)
            self.assertEqual(cm.exception.code, 401)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/widget.js", timeout=10) as resp:
                self.assertIn(b"Pagely AI website widget", resp.read())
        finally:
            srv.shutdown()
            srv.server_close()


class TestSocketHardening(KDTestCase):
    docs = ("shipping_policy.pdf",)

    def _server(self):
        from pagely.server import make_server

        srv = make_server("127.0.0.1", 0)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    def _raw(self, port, headers):
        import http.client

        c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
        c.putrequest("POST", "/v1/ask")
        for k, v in headers.items():
            c.putheader(k, v)
        c.endheaders()
        r = c.getresponse()
        return r.status, r.read()

    def test_bad_content_length_is_rejected_cleanly(self):
        srv = self._server()
        try:
            port = srv.server_address[1]
            for value, expected in (("abc", 400), ("-5", 400), (str(10 * 1024 * 1024), 413)):
                status, body = self._raw(port, {"Content-Length": value, "Authorization": "Bearer pgl_x"})
                self.assertEqual(status, expected, value)
                self.assertIn(b"error", body)
        finally:
            srv.shutdown(); srv.server_close()

    def test_handler_has_a_read_timeout_and_logs_without_secrets(self):
        import contextlib
        import io

        from pagely import apikeys
        from pagely.server import _Handler

        self.assertEqual(_Handler.timeout, 20)
        _, key = apikeys.create_key("log-test", "customer")
        os.environ["LOG_REQUESTS"] = "1"
        srv = self._server()
        buf = io.StringIO()
        try:
            with contextlib.redirect_stdout(buf):
                req = urllib.request.Request(f"http://127.0.0.1:{srv.server_address[1]}/v1/config?secret=zzz", headers={"Authorization": f"Bearer {key}"})
                urllib.request.urlopen(req, timeout=10).read()
        finally:
            del os.environ["LOG_REQUESTS"]
            srv.shutdown(); srv.server_close()
        line = json.loads(buf.getvalue().strip().splitlines()[-1])
        self.assertEqual((line["method"], line["path"], line["status"]), ("GET", "/v1/config", 200))
        for leaked in (key, "zzz", "Authorization", "Bearer"):
            self.assertNotIn(leaked, buf.getvalue())


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestWidgetScript(unittest.TestCase):
    def test_widget_runs_and_renders_hostile_text_as_text(self):
        out = subprocess.run(["node", str(ROOT / "tests" / "widget_smoke.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("widget smoke test OK", out.stdout)


if __name__ == "__main__":
    unittest.main()
