"""Outbound alert for every new escalation: a signed, Slack-compatible webhook that can never slow down or break a customer's chat.

Privacy: the requester's name and contact are NOT sent, and e-mail addresses, phone and card numbers in the text are masked.
The person on call opens the ticket in the app for the details. Set ESCALATION_WEBHOOK_URL (a Slack "incoming webhook" URL works)
and, for your own receivers, WEBHOOK_SECRET so they can verify the request really came from here."""
from __future__ import annotations

import hashlib
import hmac
import json
import logging
import threading
import time
import urllib.request
from urllib.parse import urlparse

from . import privacy
from .config import settings

log = logging.getLogger("pagely.notify")
_threads: set[threading.Thread] = set()


def build_payload(ticket_id: str, priority: str, subject: str, summary: str) -> dict:
    subject, summary = privacy.redact_text(subject or ""), privacy.redact_text(summary or "")[:1500]
    return {"type": "escalation.created", "ticket_id": ticket_id, "priority": priority, "subject": subject, "summary": summary,
            "text": f"New {priority}-priority escalation {ticket_id}: {subject}"}          # `text` is what Slack shows


def sign(secret: str, timestamp: str, body: bytes) -> str:
    return "sha256=" + hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


def verify_signature(secret: str, timestamp: str, body: bytes, signature: str, max_age: int = 300, now: float | None = None) -> bool:
    """For receivers: check authenticity and freshness (rejects replays of old requests)."""
    try:
        age = abs((time.time() if now is None else now) - int(timestamp))
    except ValueError:
        return False
    return age <= max_age and hmac.compare_digest(sign(secret, timestamp, body), signature or "")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):         # a redirect must not silently send ticket text somewhere else
        return None


def deliver(url: str, payload: dict, secret: str = "", timeout: float = 5.0) -> bool:
    if urlparse(url).scheme not in ("http", "https"):
        log.warning("The escalation webhook URL must be http(s); nothing was sent.")
        return False
    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json; charset=utf-8", "User-Agent": "PagelyAI-webhook/1"}
    if secret:
        ts = str(int(time.time()))
        headers.update({"X-Pagely-Timestamp": ts, "X-Pagely-Signature": sign(secret, ts, body)})
    try:
        req = urllib.request.Request(url, data=body, headers=headers, method="POST")
        with urllib.request.build_opener(_NoRedirect).open(req, timeout=timeout) as r:
            return 200 <= r.status < 300
    except Exception as e:  # never log the URL: chat webhook URLs are secrets
        log.warning("Escalation webhook failed (%s). The ticket is saved.", type(e).__name__)
        return False


def new_ticket(ticket_id: str, priority: str, subject: str, summary: str) -> threading.Thread | None:
    """Send in the background if a webhook is configured. Returns the thread (mainly for tests)."""
    st = settings()
    if not st.escalation_webhook_url:
        return None

    def run(url=st.escalation_webhook_url, secret=st.webhook_secret, payload=build_payload(ticket_id, priority, subject, summary)):
        try:
            deliver(url, payload, secret)
        finally:
            _threads.discard(threading.current_thread())

    t = threading.Thread(target=run, name="pagely-webhook", daemon=True)
    _threads.add(t)
    t.start()
    return t


def flush(timeout: float = 10.0) -> None:
    for t in list(_threads):
        t.join(timeout)
