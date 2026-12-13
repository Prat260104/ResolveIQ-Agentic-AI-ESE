"""Tests for FastAPI endpoints, JWT auth, RBAC enforcement, approvals, and audit export."""

import os
os.environ.setdefault("LLM_PROVIDER", "mock")
os.environ.setdefault("EMBEDDING_PROVIDER", "mock")
os.environ.setdefault("VECTORSTORE_PROVIDER", "local")

from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)


def _login(username: str, password: str) -> dict:
    r = client.post("/api/auth/login", json={"username": username, "password": password})
    assert r.status_code == 200
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


def test_health_and_ready():
    assert client.get("/api/health").status_code == 200
    r = client.get("/api/ready")
    assert r.status_code == 200
    assert r.json()["database"] == "ok"


def test_rbac_denies_employee_from_admin_metrics_and_audit_export():
    emp_headers = _login("alex.employee", "demo123")
    assert client.get("/api/admin/metrics", headers=emp_headers).status_code == 403
    assert client.get("/api/admin/audit/export", headers=emp_headers).status_code == 403


def test_rbac_separates_it_agent_from_admin():
    agent_headers = _login("priya.agent", "agent123")
    emp_headers = _login("alex.employee", "demo123")

    # IT Agent CAN view ops metrics & knowledge gaps, CANNOT view security audit log, CSV export, or reindex KB
    assert client.get("/api/admin/metrics", headers=agent_headers).status_code == 200
    assert client.get("/api/admin/audit", headers=agent_headers).status_code == 403
    assert client.get("/api/admin/audit/export", headers=agent_headers).status_code == 403
    assert client.post("/api/kb/reindex", headers=agent_headers).status_code == 403

    # IT Agent CANNOT approve reset_password (Admin-only)
    r_pw = client.post("/api/chat", json={"question": "Reset password for alex.employee"}, headers=emp_headers)
    apr_id = r_pw.json()["pending_approval"]["approval_id"]
    assert client.post(f"/api/approvals/{apr_id}/decide", json={"decision": "approved"}, headers=agent_headers).status_code == 403


def test_admin_can_access_metrics_audit_and_csv_export():
    admin_headers = _login("admin.sam", "admin123")
    m = client.get("/api/admin/metrics", headers=admin_headers)
    assert m.status_code == 200
    assert "tickets_deflected" in m.json()

    csv_res = client.get("/api/admin/audit/export", headers=admin_headers)
    assert csv_res.status_code == 200
    assert "event_type" in csv_res.text


def test_user_self_registration_creates_employee_only():
    import uuid
    uname = f"newuser_{uuid.uuid4().hex[:6]}"
    r = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "full_name": "New Tester",
            "email": f"{uname}@novaretail.com",
            "department": "QA",
            "password": "pass1234",
        },
    )
    assert r.status_code == 200
    assert r.json()["user"]["role"] == "employee"
    assert "access_token" in r.json()
    # Duplicate username rejected with 409
    r_dup = client.post(
        "/api/auth/register",
        json={
            "username": uname,
            "full_name": "New Tester",
            "email": f"{uname}@novaretail.com",
            "password": "pass1234",
        },
    )
    assert r_dup.status_code == 409
    # Verify case-insensitive username AND work email login both succeed
    assert client.post("/api/auth/login", json={"username": uname.upper(), "password": "pass1234"}).status_code == 200
    assert client.post("/api/auth/login", json={"username": f"{uname.upper()}@novaretail.com", "password": "pass1234"}).status_code == 200


def test_kb_viewer_acl_diff_and_admin_console_endpoints():
    emp_headers = _login("alex.employee", "demo123")
    admin_headers = _login("admin.sam", "admin123")

    # KB viewer respects ACL
    assert client.get("/api/kb/docs/vpn_remote_access.md", headers=emp_headers).status_code == 200
    assert client.get("/api/kb/docs/admin_incident_playbook.md", headers=emp_headers).status_code == 403
    assert client.get("/api/kb/docs/admin_incident_playbook.md", headers=admin_headers).status_code == 200

    # Policy diff endpoint
    diff_res = client.post(
        "/api/kb/diff",
        json={"file_a": "vpn_remote_access.md", "file_b": "password_policy.md"},
        headers=emp_headers,
    )
    assert diff_res.status_code == 200
    assert "diff" in diff_res.json()

    # Admin users, memory, and eval endpoints
    assert client.get("/api/admin/users", headers=emp_headers).status_code == 403
    assert client.get("/api/admin/users", headers=admin_headers).status_code == 200
    assert client.get("/api/admin/memory", headers=admin_headers).status_code == 200
    ev = client.post("/api/admin/eval/run", headers=admin_headers)
    assert ev.status_code == 200
    assert ev.json()["total"] == 22


def test_hitl_approval_approve_and_reject_paths():
    emp_headers = _login("alex.employee", "demo123")
    admin_headers = _login("admin.sam", "admin123")

    # Approve path
    r1 = client.post("/api/chat", json={"question": "Reset password for alex.employee"}, headers=emp_headers)
    assert r1.status_code == 200
    apr1 = r1.json()["pending_approval"]["approval_id"]
    dec1 = client.post(f"/api/approvals/{apr1}/decide", json={"decision": "approved", "note": "Verified identity"}, headers=admin_headers)
    assert dec1.status_code == 200
    assert dec1.json()["approval"]["status"] == "approved"

    # Reject path
    r2 = client.post("/api/chat", json={"question": "Request access to Tableau"}, headers=emp_headers)
    assert r2.status_code == 200
    apr2 = r2.json()["pending_approval"]["approval_id"]
    dec2 = client.post(f"/api/approvals/{apr2}/decide", json={"decision": "rejected", "note": "No manager sign-off"}, headers=admin_headers)
    assert dec2.status_code == 200
    assert dec2.json()["approval"]["status"] == "rejected"


def test_overview_debug_retrieve_and_admin_settings_endpoints():
    emp_headers = _login("alex.employee", "demo123")
    admin_headers = _login("admin.sam", "admin123")

    # Home overview endpoint
    ov = client.get("/api/overview", headers=emp_headers)
    assert ov.status_code == 200
    ov_data = ov.json()
    assert "accessible_policies" in ov_data
    assert "my_tickets" in ov_data

    # Retrieval debug respects ACL and allows admin role_override
    dbg = client.post(
        "/api/debug/retrieve",
        json={"query": "VPN setup", "role_override": "employee", "top_k": 3},
        headers=emp_headers,
    )
    assert dbg.status_code == 200
    assert dbg.json()["effective_role"] == "employee"

    # Settings are strictly admin-only
    assert client.get("/api/admin/settings", headers=emp_headers).status_code == 403
    assert client.patch("/api/admin/settings", json={"top_k": 5}, headers=emp_headers).status_code == 403

    s_get = client.get("/api/admin/settings", headers=admin_headers)
    assert s_get.status_code == 200
    orig_top_k = s_get.json()["top_k"]

    s_patch = client.patch("/api/admin/settings", json={"top_k": 5}, headers=admin_headers)
    assert s_patch.status_code == 200
    assert s_patch.json()["top_k"] == 5

    # Restore original setting
    client.patch("/api/admin/settings", json={"top_k": orig_top_k}, headers=admin_headers)


def test_employee_cannot_self_approve_risky_action_but_can_cancel():
    emp_headers = _login("alex.employee", "demo123")
    r = client.post("/api/chat", json={"question": "Reset password for alex.employee"}, headers=emp_headers)
    apr_id = r.json()["pending_approval"]["approval_id"]

    # Self-approval must be blocked with 403
    assert client.post(
        f"/api/approvals/{apr_id}/decide",
        json={"decision": "approved"},
        headers=emp_headers,
    ).status_code == 403

    # Requester can cancel/reject their own request
    cancel_res = client.post(
        f"/api/approvals/{apr_id}/decide",
        json={"decision": "rejected", "note": "Cancelled by requester"},
        headers=emp_headers,
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["approval"]["status"] == "rejected"


