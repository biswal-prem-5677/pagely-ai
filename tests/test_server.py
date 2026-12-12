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

    # ---- rate limit + CORS
    def test_rate_limit(self):
        from pagely import apikeys

        os.environ["RATE_LIMIT_PER_MIN"] = "3"
        try:
            _, secret = apikeys.create_key("limited", "customer")
            codes = [self.call("GET", "/v1/config", secret)[0].status for _ in range(5)]
            self.assertEqual(codes, [200, 200, 200, 429, 429])
            r, d = self.call("GET", "/v1/config", secret)
            self.assertEqual(d["error"]["code"], "rate_limited")
            self.assertIn("Retry-After", r.headers)
            self.assertEqual(self.call("GET", "/v1/config", self.emp)[0].status, 200)   # other keys unaffected
        finally:
            del os.environ["RATE_LIMIT_PER_MIN"]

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


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class TestWidgetScript(unittest.TestCase):
    def test_widget_runs_and_renders_hostile_text_as_text(self):
        out = subprocess.run(["node", str(ROOT / "tests" / "widget_smoke.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("widget smoke test OK", out.stdout)


if __name__ == "__main__":
    unittest.main()
