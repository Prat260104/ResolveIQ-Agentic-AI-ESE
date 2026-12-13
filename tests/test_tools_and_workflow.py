"""Tests for ResolveIQ tools, router decisions, RAG retrieval, ACL, and HITL approval."""

import os
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBEDDING_PROVIDER", "mock")
os.environ.setdefault("VECTORSTORE_PROVIDER", "local")

from app.db.database import init_db, seed_default_users
from app.rag.vectorstore import rebuild_local_index_from_sample_kb, retrieve_documents
from app.rag.workflow import ask
from app.tools.registry import execute_tool, list_tools


def setup_module():
    init_db()
    seed_default_users()
    rebuild_local_index_from_sample_kb()


def test_tool_registry_contains_all_required_tools():
    names = {t["name"] for t in list_tools()}
    expected = {
        "create_ticket",
        "check_ticket_status",
        "list_my_tickets",
        "reset_password",
        "request_software_access",
        "escalate_to_l2",
    }
    assert expected.issubset(names)


def test_greeting_routes_directly():
    res = ask("Hello!", user={"username": "alex.employee", "role": "employee", "full_name": "Alex Rivera"})
    assert res["source_used"] == "direct"
    assert res["citations"] == []


def test_kb_hit_returns_citations_and_confidence():
    res = ask("How do I connect to the company VPN from home?", user={"username": "alex.employee", "role": "employee"})
    assert res["source_used"] == "private_kb"
    assert len(res["citations"]) >= 1
    assert res["citations"][0]["type"] == "private_kb"
    assert res["confidence"] > 0.4


def test_web_fallback_for_latest_outage():
    res = ask("What is the latest Microsoft Teams outage guidance?", user={"username": "alex.employee", "role": "employee"})
    assert res["source_used"] == "web_search"
    assert res["citations"][0]["type"] == "external_web"


def test_vague_query_triggers_clarifying_question():
    res = ask("not working", user={"username": "alex.employee", "role": "employee"})
    assert res["source_used"] == "clarify"


def test_risky_reset_password_pauses_for_hitl_approval():
    res = ask("Reset password for alex.employee", user={"username": "alex.employee", "role": "employee"})
    assert res["source_used"] == "awaiting_approval"
    assert res["pending_approval"] is not None
    assert res["pending_approval"]["tool_name"] == "reset_password"
    assert res["pending_approval"]["status"] == "pending"


def test_create_and_check_ticket_tools():
    user = {"username": "alex.employee", "role": "employee"}
    created = execute_tool(
        "create_ticket",
        {"title": "Test printer jam", "description": "Paper jam on floor 2", "priority": "medium", "category": "Hardware & Printers"},
        user,
    )
    assert created["status"] == "created"
    tid = created["ticket_id"]
    checked = execute_tool("check_ticket_status", {"ticket_id": tid}, user)
    assert checked["status"] == "found"
    assert checked["ticket"]["ticket_id"] == tid


def test_acl_blocks_admin_playbook_for_employee():
    emp_hits = retrieve_documents("Severity-1 containment CrowdStrike Falcon revoke Okta", role="employee")
    adm_hits = retrieve_documents("Severity-1 containment CrowdStrike Falcon revoke Okta", role="admin")
    emp_files = {d.metadata.get("filename") for d, _ in emp_hits}
    adm_files = {d.metadata.get("filename") for d, _ in adm_hits}
    assert "admin_incident_playbook.md" not in emp_files
    assert "admin_incident_playbook.md" in adm_files
