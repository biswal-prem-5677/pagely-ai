"""Query analytics for the business owner: what is asked, what is unanswered, which documents are used."""
from __future__ import annotations

import json
import re
import time
from collections import Counter

import pandas as pd

from . import db
from .text_utils import content_terms


def question_key(text: str | None) -> str:
    return re.sub(r"[^\w\s]", "", (text or "").lower()).strip()


def load_queries(days: int | None = None) -> pd.DataFrame:
    with db.connect() as c:
        rows = [dict(r) for r in c.execute("SELECT * FROM queries WHERE status != 'smalltalk' ORDER BY ts").fetchall()]
    df = pd.DataFrame(rows)
    if df.empty:
        return df
    if days:
        df = df[df["ts"] >= time.time() - days * 86400]
    df["date"] = pd.to_datetime(df["ts"], unit="s").dt.date
    df["key"] = df["search_query"].fillna(df["question"]).map(question_key)
    return df


def summary(days: int | None = None) -> dict:
    df = load_queries(days)
    with db.connect() as c:
        escalated = c.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        open_tix = c.execute("SELECT COUNT(*) FROM tickets WHERE status!='resolved'").fetchone()[0]
    if df.empty:
        return {"empty": True, "escalated": escalated, "open_tickets": open_tix}
    st = df["status"].value_counts().to_dict()
    answered = st.get("answered", 0) + st.get("partial", 0) + st.get("conflict", 0)
    gap_rows = df[df["status"] == "refused"]
    resolved = int(gap_rows["resolved_by"].notna().sum())
    unanswered_df = gap_rows[gap_rows["resolved_by"].isna()]
    gradable = len(df) - st.get("clarify", 0) - st.get("guarded", 0)
    verified = int((df["trust_level"] == "verified").sum()) if "trust_level" in df else 0
    top = (df.groupby("key").agg(count=("id", "count"), example=("question", "last"), last_status=("status", "last")).sort_values("count", ascending=False).head(10).reset_index())
    unans = (unanswered_df.groupby("key").agg(count=("id", "count"), example=("question", "last")).sort_values("count", ascending=False).head(15).reset_index())
    usage: Counter = Counter()
    for v in df["cited_docs"].dropna():
        for f in json.loads(v):
            usage[f] += 1
    # knowledge-gap insights: terms that recur across unanswered questions
    term_q: dict[str, list[str]] = {}
    for q in unanswered_df["question"]:
        for t in set(content_terms(q)):
            term_q.setdefault(t, []).append(q)
    gaps = sorted(((t, qs) for t, qs in term_q.items() if len(qs) >= 2), key=lambda x: -len(x[1]))[:5]
    lat = df["latency_ms"].dropna()
    fb = df["feedback"].dropna()
    return {
        "empty": False,
        "total": len(df),
        "conversations": df["session_id"].nunique(),
        "answered": answered,
        "refused": len(unanswered_df),
        "resolved_gaps": resolved,
        "clarified": st.get("clarify", 0),
        "guarded": st.get("guarded", 0),
        "verified": verified,
        "verified_rate": (verified / answered) if answered else None,
        "conflicts": st.get("conflict", 0),
        "partial": st.get("partial", 0),
        "escalated": escalated,
        "open_tickets": open_tix,
        "status_counts": st,
        "answer_rate": (answered / gradable) if gradable > 0 else 0.0,
        "top_questions": top,
        "unanswered": unans,
        "doc_usage": pd.DataFrame(usage.most_common(), columns=["document", "citations"]) if usage else pd.DataFrame(columns=["document", "citations"]),
        "gaps": [{"topic": t, "count": len(qs), "examples": list(dict.fromkeys(qs))[:3]} for t, qs in gaps],
        "latency_p50": float(lat.median()) if len(lat) else None,
        "latency_p95": float(lat.quantile(0.95)) if len(lat) else None,
        "thumbs_up": int((fb == 1).sum()),
        "thumbs_down": int((fb == -1).sum()),
        "daily": df.groupby("date").size().rename("questions").reset_index(),
    }
