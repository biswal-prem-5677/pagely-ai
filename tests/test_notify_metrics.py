import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class Receiver:
    """A local webhook receiver that records requests; `mode` changes how it answers."""

    def __init__(self, mode="ok"):
        self.requests, self.mode = [], mode
        outer = self

        class H(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                outer.requests.append((dict(self.headers), body))
                if outer.mode == "slow":
                    time.sleep(1.5)
                code = {"ok": 200, "slow": 200, "error": 500, "redirect": 302}[outer.mode]
                self.send_response(code)
                if code == 302:
                    self.send_header("Location", outer.redirect_to)
                self.send_header("Content-Length", "0")
                self.end_headers()

            def log_message(self, *a):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}/hook"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class Base(unittest.TestCase):
    KEYS = ("PAGELY_DATA_DIR", "ESCALATION_WEBHOOK_URL", "WEBHOOK_SECRET", "METRICS_TOKEN", "EMBEDDING_BACKEND", "LLM_PROVIDER")

    def setUp(self):
        self.old = {k: os.environ.get(k) for k in self.KEYS}
        self.tmp = tempfile.mkdtemp(prefix="pglops_")
        os.environ.update(PAGELY_DATA_DIR=self.tmp, EMBEDDING_BACKEND="hashing", LLM_PROVIDER="none")
        for k in ("ESCALATION_WEBHOOK_URL", "WEBHOOK_SECRET", "METRICS_TOKEN"):
            os.environ.pop(k, None)
        from pagely import config, db, metrics

        config.invalidate_settings_cache()
        db.init_db()
        metrics.reset()

    def tearDown(self):
        from pagely import config, notify

        notify.flush()
        shutil.rmtree(self.tmp, ignore_errors=True)
        for k, v in self.old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        config.invalidate_settings_cache()

    def configure(self, **env):
        from pagely import config

        os.environ.update(env)
        config.invalidate_settings_cache()

    def escalate(self, question="My parcel never arrived, I want a refund. Call 9876543210 or ravi@example.com"):
        from pagely.rag import Assistant, escalate

        ans = Assistant().ask(question, mode="customer", session_id="t")
        return escalate(ans, [], name="Ravi Kumar", contact="ravi@example.com", note="phone 9876543210")


class TestWebhook(Base):
    def test_signed_alert_without_contact_details(self):
        from pagely import notify

        r = Receiver()
        self.addCleanup(r.close)
        self.configure(ESCALATION_WEBHOOK_URL=r.url, WEBHOOK_SECRET="s3cret")
        tid = self.escalate()
        notify.flush()
        self.assertEqual(len(r.requests), 1)
        headers, body = r.requests[0]
        p = json.loads(body)
        self.assertEqual((p["type"], p["ticket_id"], p["priority"]), ("escalation.created", tid, "high"))       # a complaint is high priority
        self.assertIn(tid, p["text"])                                                                              # what Slack shows
        text = body.decode()
        for private in ("Ravi Kumar", "ravi@example.com", "9876543210"):
            self.assertNotIn(private, text)
        self.assertTrue(notify.verify_signature("s3cret", headers["X-Pagely-Timestamp"], body, headers["X-Pagely-Signature"]))
        self.assertFalse(notify.verify_signature("wrong", headers["X-Pagely-Timestamp"], body, headers["X-Pagely-Signature"]))
        self.assertFalse(notify.verify_signature("s3cret", headers["X-Pagely-Timestamp"], body + b"x", headers["X-Pagely-Signature"]))
        self.assertFalse(notify.verify_signature("s3cret", headers["X-Pagely-Timestamp"], body, headers["X-Pagely-Signature"], now=time.time() + 3600))   # replay

    def test_a_slow_or_broken_receiver_never_delays_or_breaks_escalation(self):
        from pagely import db, notify

        slow = Receiver("slow")
        self.addCleanup(slow.close)
        self.configure(ESCALATION_WEBHOOK_URL=slow.url)
        t = time.perf_counter()
        self.escalate()
        self.assertLess(time.perf_counter() - t, 1.0)                                                              # receiver sleeps 1.5 s
        notify.flush()
        for mode_url in ("error", "unreachable"):
            if mode_url == "error":
                bad = Receiver("error")
                self.addCleanup(bad.close)
                url = bad.url
            else:
                url = "http://127.0.0.1:1/nothing-listens"
            self.configure(ESCALATION_WEBHOOK_URL=url)
            with self.assertLogs("pagely.notify", "WARNING") as logs:
                tid = self.escalate()
                notify.flush()
            self.assertTrue(tid.startswith("T-"))
            self.assertNotIn(url, " ".join(logs.output))                                                           # webhook URLs are secrets
        self.assertEqual(len(db.list_tickets()), 3)

    def test_redirects_are_not_followed_and_non_http_urls_are_refused(self):
        from pagely import notify

        target, redirector = Receiver(), Receiver("redirect")
        self.addCleanup(target.close)
        self.addCleanup(redirector.close)
        redirector.redirect_to = target.url
        with self.assertLogs("pagely.notify", "WARNING"):
            self.assertFalse(notify.deliver(redirector.url, {"a": 1}))
        self.assertEqual(target.requests, [])                                                                      # nothing was forwarded
        with self.assertLogs("pagely.notify", "WARNING"):
            self.assertFalse(notify.deliver("file:///etc/passwd", {"a": 1}))

    def test_nothing_is_sent_when_not_configured(self):
        from pagely import notify

        self.assertIsNone(notify.new_ticket("T-1", "normal", "s", "x"))


class TestMetrics(Base):
    def call(self, path, token=None):
        from pagely import server

        headers = {"Authorization": f"Bearer {token}"} if token else {}
        return server.handle("GET", path, headers, b"", "10.1.1.1")

    def test_disabled_unless_configured_and_protected_by_token(self):
        self.assertEqual(self.call("/metrics").status, 404)
        self.configure(METRICS_TOKEN="scrape-me")
        self.assertEqual(self.call("/metrics").status, 401)
        self.assertEqual(self.call("/metrics", "wrong").status, 401)
        r = self.call("/metrics", "scrape-me")
        self.assertEqual(r.status, 200)
        self.assertTrue(r.headers["Content-Type"].startswith("text/plain"))

    def test_counts_reflect_real_activity_without_leaking_content(self):
        self.configure(METRICS_TOKEN="scrape-me")
        self.escalate("Where is my secret order 12345?")
        self.call("/health")
        text = self.call("/metrics", "scrape-me").body.decode()
        self.assertIn('pagely_tickets{status="open"} 1', text)
        self.assertIn('pagely_questions_stored{status="refused"} 1', text)                                        # empty knowledge base: refused
        self.assertIn('pagely_http_requests_total{method="GET",status="200"}', text)
        self.assertIn('pagely_http_request_seconds_bucket{le="+Inf"}', text)
        self.assertNotIn("secret order", text)
        self.assertNotIn("scrape-me", text)
        buckets = [int(line.rsplit(" ", 1)[1]) for line in text.splitlines() if line.startswith("pagely_http_request_seconds_bucket")]
        self.assertEqual(buckets, sorted(buckets))                                                               # histogram buckets are cumulative


if __name__ == "__main__":
    unittest.main()
