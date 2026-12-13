"""SQLite database layer for ResolveIQ (Mock ITSM + Audit + Feedback + KB metadata).

Tables:
- users          : Seeded demo users with hashed passwords and RBAC roles
- tickets        : IT support tickets (create, status check, escalation)
- approvals      : Human-in-the-loop approval queue for risky write actions
- audit_log      : Every tool call, approval decision, KB/web retrieval, answer
- feedback       : Thumbs up/down + comments for knowledge-gap analysis
- conversations  : Multi-turn per-thread conversation memory
- kb_documents   : Metadata & ACL registry for indexed knowledge documents
- query_audit    : Legacy table kept for backward compatibility
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterator

from app.core.config import get_settings


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_db_path() -> str:
    path = Path(get_settings().audit_db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    return str(path)


@contextmanager
def get_conn() -> Iterator[sqlite3.Connection]:
    """Yield a SQLite connection with Row dict-like access and safe commit."""
    con = sqlite3.connect(get_db_path(), timeout=10.0)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL;")
    con.execute("PRAGMA foreign_keys=ON;")
    try:
        yield con
        con.commit()
    except Exception:
        con.rollback()
        raise
    finally:
        con.close()


def init_db() -> None:
    """Create all ResolveIQ tables if they do not already exist."""
    with get_conn() as con:
        con.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                username TEXT UNIQUE NOT NULL,
                email TEXT UNIQUE NOT NULL,
                full_name TEXT NOT NULL,
                role TEXT NOT NULL CHECK(role IN ('employee', 'it_agent', 'admin')),
                department TEXT NOT NULL DEFAULT 'General',
                password_hash TEXT NOT NULL,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS tickets (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ticket_id TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                description TEXT NOT NULL,
                priority TEXT NOT NULL DEFAULT 'medium',
                category TEXT NOT NULL DEFAULT 'General',
                status TEXT NOT NULL DEFAULT 'open',
                created_by TEXT NOT NULL,
                assigned_to TEXT DEFAULT 'IT Service Desk',
                context_summary TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS approvals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                approval_id TEXT UNIQUE NOT NULL,
                thread_id TEXT NOT NULL,
                tool_name TEXT NOT NULL,
                tool_args_json TEXT NOT NULL,
                risk_level TEXT NOT NULL DEFAULT 'write',
                reason TEXT NOT NULL DEFAULT '',
                requested_by TEXT NOT NULL,
                status TEXT NOT NULL DEFAULT 'pending',
                decided_by TEXT DEFAULT '',
                decision_note TEXT DEFAULT '',
                result_json TEXT DEFAULT '',
                created_at TEXT NOT NULL,
                decided_at TEXT DEFAULT ''
            );

            CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT NOT NULL,
                user TEXT NOT NULL DEFAULT 'anonymous',
                role TEXT NOT NULL DEFAULT 'employee',
                event_type TEXT NOT NULL,
                question TEXT DEFAULT '',
                inputs_json TEXT DEFAULT '{}',
                outputs_json TEXT DEFAULT '{}',
                source_used TEXT DEFAULT '',
                confidence REAL DEFAULT 0.0,
                latency_ms INTEGER DEFAULT 0,
                tokens_used INTEGER DEFAULT 0,
                estimated_cost REAL DEFAULT 0.0,
                decision_path_json TEXT DEFAULT '[]',
                redactions_json TEXT DEFAULT '[]'
            );

            CREATE TABLE IF NOT EXISTS feedback (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                audit_id INTEGER,
                user TEXT NOT NULL,
                question TEXT NOT NULL,
                answer TEXT NOT NULL,
                rating TEXT NOT NULL CHECK(rating IN ('up', 'down')),
                comment TEXT DEFAULT '',
                source_used TEXT DEFAULT '',
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS conversations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                thread_id TEXT NOT NULL,
                user TEXT NOT NULL,
                role TEXT NOT NULL,
                content TEXT NOT NULL,
                meta_json TEXT DEFAULT '{}',
                created_at TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_conversations_thread
                ON conversations(thread_id, id);

            CREATE TABLE IF NOT EXISTS kb_documents (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                filename TEXT UNIQUE NOT NULL,
                category TEXT NOT NULL DEFAULT 'General',
                owner TEXT NOT NULL DEFAULT 'IT Operations',
                access_level TEXT NOT NULL DEFAULT 'employee',
                chunk_count INTEGER NOT NULL DEFAULT 0,
                last_updated TEXT NOT NULL,
                source_type TEXT NOT NULL DEFAULT 'sample_kb'
            );

            -- Legacy table kept for compatibility with the base reference template
            CREATE TABLE IF NOT EXISTS query_audit (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT NOT NULL,
                question TEXT NOT NULL,
                source_used TEXT NOT NULL,
                trace_json TEXT NOT NULL
            );
            """
        )


def rows_to_dicts(rows: list[sqlite3.Row]) -> list[dict]:
    return [dict(r) for r in rows]


def save_message(thread_id: str, user: str, role: str, content: str, meta: dict | None = None) -> None:
    with get_conn() as con:
        con.execute(
            """INSERT INTO conversations(thread_id, user, role, content, meta_json, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (thread_id, user, role, content, json.dumps(meta or {}), utc_now_iso()),
        )


def get_thread_history(thread_id: str, limit: int = 8) -> list[dict]:
    with get_conn() as con:
        rows = con.execute(
            """SELECT role, content, meta_json, created_at
               FROM conversations
               WHERE thread_id = ?
               ORDER BY id DESC LIMIT ?""",
            (thread_id, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def seed_default_users() -> None:
    """Seed realistic demo users if the users table is empty."""
    from app.core.security import hash_password

    demo_users = [
        ("alex.employee", "alex.employee@novaretail.com", "Alex Rivera", "employee", "Store Operations", "demo123"),
        ("priya.agent", "priya.agent@novaretail.com", "Priya Nair", "it_agent", "IT Service Desk", "agent123"),
        ("admin.sam", "admin.sam@novaretail.com", "Sam Kapoor", "admin", "IT Security", "admin123"),
    ]
    with get_conn() as con:
        for username, email, full_name, role, dept, raw_pw in demo_users:
            con.execute(
                """INSERT OR IGNORE INTO users(username, email, full_name, role, department, password_hash, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (username, email, full_name, role, dept, hash_password(raw_pw), utc_now_iso()),
            )
