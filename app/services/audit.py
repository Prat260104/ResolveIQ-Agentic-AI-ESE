"""Comprehensive Audit Logging, Observability Metrics & Knowledge Gap Reporting.

Keeps backward compatibility with the base template's `init_db()` and `write_audit()`
while adding structured `audit_log` rows (with PII redaction applied automatically),
filterable queries, CSV export, dashboard metrics, and knowledge-gap reporting.
"""

from __future__ import annotations

import csv
import io
import json
from typing import Any, Optional

from app.core.guardrails import redact_pii
from app.db.database import get_conn, init_db as _init_db, rows_to_dicts, utc_now_iso


def init_db() -> None:
    _init_db()


def write_audit(question: str, source_used: str, trace: list[str]) -> None:
    """Legacy audit writer (kept so existing callers never break)."""
    redacted_q, _ = redact_pii(question)
    with get_conn() as con:
        con.execute(
            "INSERT INTO query_audit(created_at, question, source_used, trace_json) VALUES (?, ?, ?, ?)",
            (utc_now_iso(), redacted_q, source_used, json.dumps(trace)),
        )


def log_event(
    *,
    event_type: str,
    user: str = "anonymous",
    role: str = "employee",
    question: str = "",
    inputs: dict[str, Any] | None = None,
    outputs: dict[str, Any] | None = None,
    source_used: str = "",
    confidence: float = 0.0,
    latency_ms: int = 0,
    tokens_used: int = 0,
    estimated_cost: float = 0.0,
    decision_path: list[Any] | None = None,
    redactions: list[str] | None = None,
) -> int:
    """Record a structured, PII-redacted event in `audit_log` and return its ID."""
    redacted_q, q_redactions = redact_pii(question or "")
    redacted_inputs, i_redactions = redact_pii(json.dumps(inputs or {}, default=str))
    redacted_outputs, o_redactions = redact_pii(json.dumps(outputs or {}, default=str))
    all_redactions = list(dict.fromkeys([*(redactions or []), *q_redactions, *i_redactions, *o_redactions]))

    with get_conn() as con:
        cur = con.execute(
            """INSERT INTO audit_log(
                timestamp, user, role, event_type, question,
                inputs_json, outputs_json, source_used, confidence,
                latency_ms, tokens_used, estimated_cost, decision_path_json, redactions_json
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                utc_now_iso(),
                user,
                role,
                event_type,
                redacted_q,
                redacted_inputs,
                redacted_outputs,
                source_used,
                round(float(confidence or 0.0), 3),
                int(latency_ms or 0),
                int(tokens_used or 0),
                round(float(estimated_cost or 0.0), 6),
                json.dumps(decision_path or [], default=str),
                json.dumps(all_redactions),
            ),
        )
        return int(cur.lastrowid)


def query_audit_logs(
    *,
    event_type: Optional[str] = None,
    user: Optional[str] = None,
    source_used: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 200,
) -> list[dict]:
    """Return filtered audit logs, newest first."""
    clauses = []
    params: list[Any] = []
    if event_type:
        clauses.append("event_type = ?")
        params.append(event_type)
    if user:
        clauses.append("user LIKE ?")
        params.append(f"%{user}%")
    if source_used:
        clauses.append("source_used = ?")
        params.append(source_used)
    if search:
        clauses.append("(question LIKE ? OR outputs_json LIKE ? OR inputs_json LIKE ?)")
        like = f"%{search}%"
        params.extend([like, like, like])

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(min(max(limit, 1), 1000))

    with get_conn() as con:
        rows = con.execute(
            f"SELECT * FROM audit_log {where} ORDER BY id DESC LIMIT ?",
            params,
        ).fetchall()

    results = rows_to_dicts(rows)
    for row in results:
        for field in ("inputs_json", "outputs_json", "decision_path_json", "redactions_json"):
            try:
                row[field.replace("_json", "")] = json.loads(row.get(field) or "{}")
            except Exception:
                row[field.replace("_json", "")] = row.get(field)
    return results


def export_audit_csv(rows: list[dict]) -> str:
    """Serialize audit log rows into CSV text for admin download."""
    buf = io.StringIO()
    cols = [
        "id", "timestamp", "user", "role", "event_type", "question",
        "source_used", "confidence", "latency_ms", "tokens_used",
        "estimated_cost", "redactions_json", "decision_path_json",
    ]
    writer = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore")
    writer.writeheader()
    for r in rows:
        writer.writerow(r)
    return buf.getvalue()


def get_dashboard_metrics() -> dict:
    """Aggregate KPIs for the Admin Observability Dashboard."""
    with get_conn() as con:
        total_chats = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'chat_answer'"
        ).fetchone()[0]
        kb_hits = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'chat_answer' AND source_used = 'private_kb'"
        ).fetchone()[0]
        web_hits = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'chat_answer' AND source_used IN ('web_search', 'web')"
        ).fetchone()[0]
        abstained = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'chat_answer' AND source_used IN ('insufficient_evidence', 'abstained')"
        ).fetchone()[0]
        direct_hits = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'chat_answer' AND source_used = 'direct'"
        ).fetchone()[0]
        tool_hits = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE event_type = 'tool_call'"
        ).fetchone()[0]
        avg_latency = con.execute(
            "SELECT COALESCE(AVG(latency_ms), 0) FROM audit_log WHERE event_type = 'chat_answer'"
        ).fetchone()[0]
        total_tokens = con.execute(
            "SELECT COALESCE(SUM(tokens_used), 0) FROM audit_log"
        ).fetchone()[0]
        total_cost = con.execute(
            "SELECT COALESCE(SUM(estimated_cost), 0) FROM audit_log"
        ).fetchone()[0]
        pii_redactions = con.execute(
            "SELECT COUNT(*) FROM audit_log WHERE redactions_json != '[]' AND redactions_json != ''"
        ).fetchone()[0]
        tickets_total = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
        tickets_open = con.execute("SELECT COUNT(*) FROM tickets WHERE status IN ('open', 'in_progress', 'escalated')").fetchone()[0]
        approvals_pending = con.execute("SELECT COUNT(*) FROM approvals WHERE status = 'pending'").fetchone()[0]
        approvals_approved = con.execute("SELECT COUNT(*) FROM approvals WHERE status = 'approved'").fetchone()[0]
        approvals_rejected = con.execute("SELECT COUNT(*) FROM approvals WHERE status = 'rejected'").fetchone()[0]
        thumbs_up = con.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'up'").fetchone()[0]
        thumbs_down = con.execute("SELECT COUNT(*) FROM feedback WHERE rating = 'down'").fetchone()[0]

        cat_rows = con.execute(
            "SELECT category, COUNT(*) as count FROM tickets GROUP BY category ORDER BY count DESC LIMIT 8"
        ).fetchall()
        top_categories = [{"category": r["category"], "count": r["count"]} for r in cat_rows]

    deflected = kb_hits + direct_hits
    resolution_rate = round((deflected / total_chats) * 100, 1) if total_chats > 0 else 0.0

    return {
        "total_queries": total_chats,
        "tickets_deflected": deflected,
        "resolution_rate_pct": resolution_rate,
        "kb_hits": kb_hits,
        "web_fallbacks": web_hits,
        "abstained": abstained,
        "direct_answers": direct_hits,
        "tool_calls": tool_hits,
        "avg_latency_ms": round(avg_latency, 1),
        "total_tokens": int(total_tokens),
        "estimated_cost_usd": round(float(total_cost), 4),
        "pii_redactions": pii_redactions,
        "tickets_total": tickets_total,
        "tickets_open": tickets_open,
        "approvals": {
            "pending": approvals_pending,
            "approved": approvals_approved,
            "rejected": approvals_rejected,
        },
        "feedback": {
            "up": thumbs_up,
            "down": thumbs_down,
        },
        "top_categories": top_categories,
    }


def get_knowledge_gaps(limit: int = 50) -> list[dict]:
    """List questions that triggered web fallback, abstention, or negative feedback."""
    with get_conn() as con:
        rows = con.execute(
            """SELECT timestamp, user, question, source_used, confidence
               FROM audit_log
               WHERE event_type = 'chat_answer'
                 AND source_used IN ('web_search', 'web', 'insufficient_evidence', 'abstained')
               ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()
        fb_rows = con.execute(
            """SELECT created_at as timestamp, user, question, source_used, comment
               FROM feedback
               WHERE rating = 'down'
               ORDER BY id DESC LIMIT ?""",
            (limit,),
        ).fetchall()

    gaps = []
    for r in rows:
        gaps.append({
            "timestamp": r["timestamp"],
            "user": r["user"],
            "question": r["question"],
            "reason": f"source:{r['source_used']}",
            "confidence": r["confidence"],
            "comment": "",
        })
    for r in fb_rows:
        gaps.append({
            "timestamp": r["timestamp"],
            "user": r["user"],
            "question": r["question"],
            "reason": "negative_feedback",
            "confidence": 0.0,
            "comment": r["comment"],
        })
    gaps.sort(key=lambda x: x["timestamp"], reverse=True)
    return gaps[:limit]
