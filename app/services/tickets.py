"""Mock ITSM service backed by SQLite (Tickets + Approvals + Feedback)."""

from __future__ import annotations

import json
import uuid
from typing import Optional

from app.db.database import get_conn, rows_to_dicts, utc_now_iso


def generate_ticket_id() -> str:
    return f"INC-{uuid.uuid4().hex[:6].upper()}"


def generate_approval_id() -> str:
    return f"APR-{uuid.uuid4().hex[:6].upper()}"


def create_ticket_record(
    *,
    title: str,
    description: str,
    priority: str = "medium",
    category: str = "General",
    created_by: str = "employee",
    assigned_to: str = "IT Service Desk",
    status: str = "open",
    context_summary: str = "",
) -> dict:
    ticket_id = generate_ticket_id()
    now = utc_now_iso()
    priority = priority.lower() if priority.lower() in {"low", "medium", "high", "critical"} else "medium"
    with get_conn() as con:
        con.execute(
            """INSERT INTO tickets(
                ticket_id, title, description, priority, category, status,
                created_by, assigned_to, context_summary, created_at, updated_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (ticket_id, title, description, priority, category, status, created_by, assigned_to, context_summary, now, now),
        )
        row = con.execute("SELECT * FROM tickets WHERE ticket_id = ?", (ticket_id,)).fetchone()
    return dict(row)


def get_ticket_by_id(ticket_id: str) -> Optional[dict]:
    with get_conn() as con:
        row = con.execute("SELECT * FROM tickets WHERE UPPER(ticket_id) = UPPER(?)", (ticket_id.strip(),)).fetchone()
    return dict(row) if row else None


def list_tickets(
    *,
    created_by: Optional[str] = None,
    status: Optional[str] = None,
    priority: Optional[str] = None,
    limit: int = 100,
) -> list[dict]:
    clauses, params = [], []
    if created_by:
        clauses.append("created_by = ?")
        params.append(created_by)
    if status:
        clauses.append("status = ?")
        params.append(status)
    if priority:
        clauses.append("priority = ?")
        params.append(priority)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(min(max(limit, 1), 500))
    with get_conn() as con:
        rows = con.execute(f"SELECT * FROM tickets {where} ORDER BY id DESC LIMIT ?", params).fetchall()
    return rows_to_dicts(rows)


def update_ticket_status(ticket_id: str, status: str, assigned_to: Optional[str] = None) -> Optional[dict]:
    allowed = {"open", "in_progress", "pending_user", "escalated", "resolved", "closed"}
    if status not in allowed:
        raise ValueError(f"Invalid status. Allowed: {', '.join(sorted(allowed))}")
    with get_conn() as con:
        if assigned_to:
            con.execute(
                "UPDATE tickets SET status = ?, assigned_to = ?, updated_at = ? WHERE UPPER(ticket_id) = UPPER(?)",
                (status, assigned_to, utc_now_iso(), ticket_id),
            )
        else:
            con.execute(
                "UPDATE tickets SET status = ?, updated_at = ? WHERE UPPER(ticket_id) = UPPER(?)",
                (status, utc_now_iso(), ticket_id),
            )
    return get_ticket_by_id(ticket_id)


def create_approval_record(
    *,
    thread_id: str,
    tool_name: str,
    tool_args: dict,
    risk_level: str,
    reason: str,
    requested_by: str,
) -> dict:
    approval_id = generate_approval_id()
    now = utc_now_iso()
    with get_conn() as con:
        con.execute(
            """INSERT INTO approvals(
                approval_id, thread_id, tool_name, tool_args_json, risk_level,
                reason, requested_by, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, 'pending', ?)""",
            (approval_id, thread_id, tool_name, json.dumps(tool_args), risk_level, reason, requested_by, now),
        )
        row = con.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
    d = dict(row)
    d["tool_args"] = tool_args
    return d


def get_approval_by_id(approval_id: str) -> Optional[dict]:
    with get_conn() as con:
        row = con.execute("SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)).fetchone()
    if not row:
        return None
    d = dict(row)
    d["tool_args"] = json.loads(d.get("tool_args_json") or "{}")
    if d.get("result_json"):
        try:
            d["result"] = json.loads(d["result_json"])
        except Exception:
            d["result"] = d["result_json"]
    return d


def list_approvals(status: Optional[str] = None, limit: int = 100) -> list[dict]:
    with get_conn() as con:
        if status:
            rows = con.execute(
                "SELECT * FROM approvals WHERE status = ? ORDER BY id DESC LIMIT ?", (status, limit)
            ).fetchall()
        else:
            rows = con.execute("SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    out = rows_to_dicts(rows)
    for d in out:
        d["tool_args"] = json.loads(d.get("tool_args_json") or "{}")
        if d.get("result_json"):
            try:
                d["result"] = json.loads(d["result_json"])
            except Exception:
                d["result"] = d["result_json"]
    return out


def decide_approval(
    approval_id: str,
    *,
    decision: str,
    decided_by: str,
    note: str = "",
    result: dict | None = None,
) -> Optional[dict]:
    if decision not in {"approved", "rejected"}:
        raise ValueError("Decision must be 'approved' or 'rejected'")
    with get_conn() as con:
        con.execute(
            """UPDATE approvals
               SET status = ?, decided_by = ?, decision_note = ?, result_json = ?, decided_at = ?
               WHERE approval_id = ?""",
            (decision, decided_by, note, json.dumps(result or {}), utc_now_iso(), approval_id),
        )
    return get_approval_by_id(approval_id)


def save_feedback(
    *,
    user: str,
    question: str,
    answer: str,
    rating: str,
    comment: str = "",
    source_used: str = "",
    audit_id: Optional[int] = None,
) -> dict:
    if rating not in {"up", "down"}:
        raise ValueError("Rating must be 'up' or 'down'")
    now = utc_now_iso()
    with get_conn() as con:
        cur = con.execute(
            """INSERT INTO feedback(audit_id, user, question, answer, rating, comment, source_used, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (audit_id, user, question, answer, rating, comment, source_used, now),
        )
        row = con.execute("SELECT * FROM feedback WHERE id = ?", (cur.lastrowid,)).fetchone()
    return dict(row)


def list_feedback(limit: int = 100) -> list[dict]:
    with get_conn() as con:
        rows = con.execute("SELECT * FROM feedback ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    return rows_to_dicts(rows)


def seed_default_tickets() -> None:
    """Seed 10 realistic enterprise IT tickets if the tickets table is empty."""
    with get_conn() as con:
        count = con.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    if count > 0:
        return

    samples = [
        ("VPN disconnects every 10 minutes on macOS", "GlobalProtect drops connection after upgrading to macOS 15.", "high", "VPN & Network", "open", "alex.employee", "Network Ops"),
        ("Password locked out after 5 failed attempts", "Unable to sign into SSO portal from store terminal.", "high", "Identity & Access", "in_progress", "alex.employee", "priya.agent"),
        ("Request Figma Pro license for UI review", "Need read/comment access to collaborate on store signage mockups.", "low", "Software Access", "open", "alex.employee", "Software Asset Mgmt"),
        ("Microsoft Teams audio echoes in conference room B", "Only happens when two laptops join the same meeting.", "medium", "Collaboration", "resolved", "priya.agent", "AV Support"),
        ("Warehouse zebra printer offline", "Label printer ZP-04 on Aisle 7 shows red blinking LED.", "critical", "Hardware & Printers", "escalated", "alex.employee", "L2 Field Support"),
        ("Outlook search not returning emails older than 30 days", "Cached Exchange mode seems stuck after laptop restart.", "medium", "Email", "open", "alex.employee", "IT Service Desk"),
        ("New hire laptop provisioning - Store 14", "Requires standard Windows image, VPN, Teams, and POS client.", "medium", "Onboarding", "in_progress", "priya.agent", "Endpoint Engineering"),
        ("MFA push notification delayed on iOS", "Okta Verify push arrives after 2 minutes causing timeout.", "high", "Security & MFA", "open", "alex.employee", "Identity & Access"),
        ("Guest Wi-Fi captive portal blank page", "Visitors cannot accept terms page on NovaGuest SSID.", "low", "VPN & Network", "resolved", "priya.agent", "Network Ops"),
        ("Suspicious phishing email reported from external vendor", "Email asks to reset payroll banking details via bit.ly link.", "critical", "Security & MFA", "closed", "admin.sam", "SOC Team"),
    ]
    for title, desc, prio, cat, st, creator, assignee in samples:
        create_ticket_record(
            title=title,
            description=desc,
            priority=prio,
            category=cat,
            created_by=creator,
            assigned_to=assignee,
            status=st,
            context_summary=f"Seeded demo ticket in category '{cat}'.",
        )
