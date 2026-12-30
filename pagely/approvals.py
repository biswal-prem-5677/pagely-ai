"""Approval workflow. With REQUIRE_APPROVAL on, new documents and owner answers wait in the `pending_approval` state, which every
reader already ignores (retrieval, chat, suggestions, health, version ranking), until someone with the approve permission
releases them. A pending replacement leaves the current version live until then.

Four-eyes rule: with named accounts, nobody approves their own submission (ALLOW_SELF_APPROVAL=1 for a one-person team).
In open or shared-password mode there is only one identity, so approval is a review step, not a second person."""
from __future__ import annotations

import json
import logging
import time

from . import auth, db, ingest
from .config import settings

PENDING = "pending_approval"
log = logging.getLogger("pagely.approvals")


class ApprovalError(Exception):
    pass


def pending() -> list[dict]:
    return [d for d in db.list_documents() if d["processing_status"] == PENDING]


def blocked_reason(doc: dict, actor: str, role: str | None, mode: str) -> str | None:
    """None if `actor` may approve this document, otherwise why not."""
    if not auth.can(role, "approve"):
        return "Only an approver (an admin) can approve."
    if mode == "accounts" and doc.get("submitted_by") == actor and not settings().allow_self_approval:
        return "You submitted this, so someone else must approve it (four-eyes rule)."
    return None


def _waiting(doc_id: str) -> dict:
    d = db.get_document(doc_id)
    if not d or d["processing_status"] != PENDING:
        raise ApprovalError("That item is no longer waiting for approval.")
    return d


def approve(doc_id: str, actor: str, role: str | None, mode: str) -> dict:
    d = _waiting(doc_id)
    why = blocked_reason(d, actor, role, mode)
    if why:
        raise ApprovalError(why)
    with db.connect() as c:   # the WHERE clause makes two simultaneous approvals harmless: only one of them changes the row
        changed = c.execute("UPDATE documents SET processing_status='ready', approved_by=?, approved_at=? WHERE id=? AND processing_status=?",
                            (actor, time.time(), doc_id, PENDING)).rowcount
    if changed != 1:
        raise ApprovalError("That item is no longer waiting for approval.")
    replaced = d.get("replaced_from")
    if replaced and db.get_document(replaced):
        ingest.delete_document(replaced, _refresh=False)
    ingest.refresh_family_status()
    db.bump_kb_version()
    try:  # suggestions are a nicety, never fatal
        from .suggestions import generate_for_document

        generate_for_document(doc_id)
    except Exception:  # pragma: no cover
        log.exception("suggestion generation failed")
    gap_ids = json.loads(d.get("gap_ids") or "[]")
    if gap_ids:
        from .authoring import mark_resolved

        mark_resolved(gap_ids, doc_id)
    auth.audit(actor, role, "approval.approved", f"{d['filename']} (submitted by {d.get('submitted_by') or 'unknown'})")
    return db.get_document(doc_id)


def reject(doc_id: str, actor: str, role: str | None, reason: str = "") -> None:
    """An approver rejects, or the submitter withdraws: the pending file and its passages are removed; the live version stays."""
    d = _waiting(doc_id)
    approver = auth.can(role, "approve")
    if not approver and d.get("submitted_by") != actor:
        raise ApprovalError("Only an approver or the person who submitted it can reject it.")
    ingest.delete_document(doc_id)
    auth.audit(actor, role, "approval.rejected" if approver else "approval.withdrawn", f"{d['filename']}: {reason.strip() or 'no reason given'}")
