"""Complete REST & SSE API router for ResolveIQ."""

from __future__ import annotations

import asyncio
import difflib
import json
import uuid
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field

from app.core.config import get_settings
from app.core.guardrails import safe_error_message
from app.core.security import (
    create_access_token,
    enforce_rate_limit,
    get_current_user,
    get_optional_user,
    hash_password,
    require_role,
    verify_password,
    allowed_access_levels_for_role,
)
from app.db.database import get_conn, get_thread_history, save_message, utc_now_iso
from app.rag.vectorstore import (
    add_documents,
    delete_document_from_local_index,
    get_document_chunks,
    get_local_index_stats,
    rebuild_local_index_from_sample_kb,
    retrieve_documents,
)
from app.rag.workflow import ask
from app.services.audit import (
    export_audit_csv,
    get_dashboard_metrics,
    get_knowledge_gaps,
    log_event,
    query_audit_logs,
    write_audit,
)
from app.services.ingestion import SUPPORTED, chunk_documents, load_file
from app.services.tickets import (
    create_ticket_record,
    decide_approval,
    get_approval_by_id,
    get_ticket_by_id,
    list_approvals,
    list_feedback,
    list_tickets,
    save_feedback,
    update_ticket_status,
)
from app.tools.registry import execute_tool, list_tools

router = APIRouter(prefix="/api")
settings = get_settings()


# ---------------------------------------------------------------------------
# Request Schemas
# ---------------------------------------------------------------------------
class LoginRequest(BaseModel):
    username: str = Field(min_length=2, max_length=80)
    password: str = Field(min_length=2, max_length=120)


class RegisterRequest(BaseModel):
    username: str = Field(min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9._-]+$")
    full_name: str = Field(min_length=2, max_length=80)
    email: str = Field(min_length=5, max_length=120)
    department: str = Field(default="General", max_length=60)
    password: str = Field(min_length=4, max_length=120)


class ChatRequest(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    thread_id: Optional[str] = None


class ApprovalDecisionRequest(BaseModel):
    decision: str = Field(pattern="^(approved|rejected)$")
    note: str = Field(default="", max_length=500)


class CreateTicketRequest(BaseModel):
    title: str = Field(min_length=3, max_length=160)
    description: str = Field(min_length=3, max_length=2000)
    priority: str = Field(default="medium")
    category: str = Field(default="General")


class UpdateTicketRequest(BaseModel):
    status: str
    assigned_to: Optional[str] = None


class DiffRequest(BaseModel):
    file_a: str
    file_b: str


class RoleUpdateRequest(BaseModel):
    role: str = Field(pattern="^(employee|it_agent|admin)$")


class DebugRetrieveRequest(BaseModel):
    query: str = Field(min_length=2, max_length=1000)
    role_override: Optional[str] = Field(default=None, pattern="^(employee|it_agent|admin)$")
    top_k: int = Field(default=4, ge=1, le=12)


class RuntimeSettingsRequest(BaseModel):
    confidence_threshold: Optional[float] = Field(default=None, ge=0.1, le=0.95)
    top_k: Optional[int] = Field(default=None, ge=1, le=10)
    enable_hybrid_search: Optional[bool] = None
    enable_web_search: Optional[bool] = None


class FeedbackRequest(BaseModel):
    question: str = Field(min_length=1, max_length=3000)
    answer: str = Field(min_length=1, max_length=8000)
    rating: str = Field(pattern="^(up|down)$")
    comment: str = Field(default="", max_length=1000)
    source_used: str = Field(default="")
    audit_id: Optional[int] = None


# ---------------------------------------------------------------------------
# Health & Readiness
# ---------------------------------------------------------------------------
@router.get("/health")
def health():
    return {
        "status": "ok",
        "service": settings.app_name,
        "tagline": settings.app_tagline,
        "version": "2.0.0",
        "llm_provider": settings.llm_provider,
        "embedding_provider": settings.embedding_provider,
        "vectorstore_provider": settings.vectorstore_provider,
    }


@router.get("/ready")
def ready():
    try:
        with get_conn() as con:
            con.execute("SELECT 1").fetchone()
        stats = get_local_index_stats()
        return {
            "status": "ready",
            "database": "ok",
            "local_kb_chunks": stats["total_chunks"],
            "hybrid_search": settings.enable_hybrid_search,
        }
    except Exception as exc:
        raise HTTPException(status_code=503, detail=safe_error_message(exc, "Service not ready")) from exc


# ---------------------------------------------------------------------------
# Auth & Demo Users
# ---------------------------------------------------------------------------
@router.get("/auth/demo-users")
def demo_users():
    """Return safe public metadata for demo quick-login buttons (no hashes)."""
    return {
        "users": [
            {"username": "alex.employee", "full_name": "Alex Rivera", "role": "employee", "department": "Store Operations"},
            {"username": "priya.agent", "full_name": "Priya Nair", "role": "it_agent", "department": "IT Service Desk"},
            {"username": "admin.sam", "full_name": "Sam Kapoor", "role": "admin", "department": "IT Security"},
        ]
    }


@router.post("/auth/login")
def login(payload: LoginRequest):
    ident = payload.username.strip().lower()
    with get_conn() as con:
        row = con.execute(
            "SELECT * FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
            (ident, ident),
        ).fetchone()
    if not row or not verify_password(payload.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid username or password")

    user_info = {
        "username": row["username"],
        "email": row["email"],
        "full_name": row["full_name"],
        "role": row["role"],
        "department": row["department"],
    }
    token = create_access_token(user_info)
    log_event(event_type="auth_login", user=row["username"], role=row["role"], outputs={"status": "success"})
    return {"access_token": token, "token_type": "bearer", "user": user_info}


@router.post("/auth/register")
def register(payload: RegisterRequest):
    """Self-service registration for new users (always assigns least-privilege `employee` role)."""
    uname = payload.username.strip().lower()
    email = payload.email.strip().lower()
    with get_conn() as con:
        existing = con.execute(
            "SELECT username, email FROM users WHERE LOWER(username) = ? OR LOWER(email) = ?",
            (uname, email),
        ).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="Username or email already exists.")
        con.execute(
            """INSERT INTO users(username, email, full_name, role, department, password_hash, created_at)
               VALUES (?, ?, ?, 'employee', ?, ?, ?)""",
            (uname, email, payload.full_name.strip(), payload.department.strip() or "General", hash_password(payload.password), utc_now_iso()),
        )
    user_info = {
        "username": uname,
        "email": email,
        "full_name": payload.full_name.strip(),
        "role": "employee",
        "department": payload.department.strip() or "General",
    }
    token = create_access_token(user_info)
    log_event(event_type="auth_register", user=uname, role="employee", outputs={"status": "success"})
    return {"access_token": token, "token_type": "bearer", "user": user_info}


@router.get("/auth/me")
def me(user: dict = Depends(get_current_user)):
    return {"user": user}


# ---------------------------------------------------------------------------
# Chat & SSE Streaming
# ---------------------------------------------------------------------------
@router.post("/chat")
def chat(payload: ChatRequest, request: Request, user: dict = Depends(get_optional_user)):
    enforce_rate_limit(request, user_key=user.get("username", ""))
    if len(payload.question) > settings.max_input_length:
        raise HTTPException(status_code=400, detail=f"Input exceeds max length ({settings.max_input_length} chars).")

    try:
        thread_id = payload.thread_id or uuid.uuid4().hex[:12]
        history = get_thread_history(thread_id, limit=8)
        save_message(thread_id, user.get("username", "guest"), "user", payload.question)

        result = ask(payload.question, user=user, thread_id=thread_id, history=history)
        save_message(
            thread_id,
            user.get("username", "guest"),
            "assistant",
            result["answer"],
            {"source_used": result["source_used"], "confidence": result["confidence"]},
        )

        # Legacy + full structured audit log
        write_audit(payload.question, result["source_used"], result.get("trace", []))
        audit_id = log_event(
            event_type="chat_answer",
            user=user.get("username", "guest"),
            role=user.get("role", "employee"),
            question=payload.question,
            inputs={"thread_id": thread_id, "intent": result.get("intent"), "urgency": result.get("urgency")},
            outputs={"answer_preview": result["answer"][:300], "escalated_ticket_id": result.get("escalated_ticket_id")},
            source_used=result["source_used"],
            confidence=result.get("confidence", 0.0),
            latency_ms=result.get("latency_ms", 0),
            tokens_used=result.get("tokens_used", 0),
            estimated_cost=result.get("estimated_cost", 0.0),
            decision_path=result.get("trace_steps", []),
            redactions=result.get("redactions", []),
        )
        result["audit_id"] = audit_id
        return result
    except HTTPException:
        raise
    except Exception as exc:
        raise HTTPException(status_code=500, detail=safe_error_message(exc)) from exc


@router.post("/chat/stream")
async def chat_stream(payload: ChatRequest, request: Request, user: dict = Depends(get_optional_user)):
    """Server-Sent Events (SSE) endpoint streaming trace steps, answer tokens, and metadata."""
    enforce_rate_limit(request, user_key=user.get("username", ""))
    thread_id = payload.thread_id or uuid.uuid4().hex[:12]
    history = get_thread_history(thread_id, limit=8)
    save_message(thread_id, user.get("username", "guest"), "user", payload.question)

    async def event_gen():
        def sse(event: str, data: dict) -> str:
            return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"

        yield sse("status", {"message": "Analyzing request..."})
        try:
            task = asyncio.create_task(
                asyncio.to_thread(ask, payload.question, user=user, thread_id=thread_id, history=history)
            )
            waited = 0
            while not task.done():
                done_set, _ = await asyncio.wait({task}, timeout=4.0)
                if done_set:
                    break
                waited += 4
                yield ": keepalive\n\n"
                if waited >= 60:
                    task.cancel()
                    raise TimeoutError("Request timed out while waiting for AI response.")
            result = await task
            save_message(
                thread_id,
                user.get("username", "guest"),
                "assistant",
                result["answer"],
                {"source_used": result["source_used"], "confidence": result["confidence"]},
            )
            audit_id = log_event(
                event_type="chat_answer",
                user=user.get("username", "guest"),
                role=user.get("role", "employee"),
                question=payload.question,
                inputs={"thread_id": thread_id, "intent": result.get("intent"), "urgency": result.get("urgency")},
                outputs={"answer_preview": result["answer"][:300], "escalated_ticket_id": result.get("escalated_ticket_id")},
                source_used=result["source_used"],
                confidence=result.get("confidence", 0.0),
                latency_ms=result.get("latency_ms", 0),
                tokens_used=result.get("tokens_used", 0),
                estimated_cost=result.get("estimated_cost", 0.0),
                decision_path=result.get("trace_steps", []),
                redactions=result.get("redactions", []),
            )
            result["audit_id"] = audit_id

            for step in result.get("trace_steps", []):
                yield sse("trace", step)
                await asyncio.sleep(0.03)

            # Stream answer smoothly in small word chunks for a responsive UX
            words = result["answer"].split(" ")
            chunk_size = 4
            for i in range(0, len(words), chunk_size):
                piece = " ".join(words[i : i + chunk_size])
                if i + chunk_size < len(words):
                    piece += " "
                yield sse("token", {"text": piece})
                await asyncio.sleep(0.015)

            yield sse("done", result)
        except Exception as exc:
            yield sse("error", {"detail": safe_error_message(exc)})

    return StreamingResponse(event_gen(), media_type="text/event-stream")


@router.get("/chat/history/{thread_id}")
def chat_history(thread_id: str, user: dict = Depends(get_optional_user)):
    return {"thread_id": thread_id, "messages": get_thread_history(thread_id, limit=50)}


# ---------------------------------------------------------------------------
# Tools Registry
# ---------------------------------------------------------------------------
@router.get("/tools")
def get_tools():
    return {"tools": list_tools()}


# ---------------------------------------------------------------------------
# Human-in-the-Loop Approvals
# ---------------------------------------------------------------------------
@router.get("/approvals")
def api_list_approvals(status: Optional[str] = None, user: dict = Depends(get_optional_user)):
    items = list_approvals(status=status)
    if user.get("role") == "employee":
        uname = user.get("username", "")
        items = [a for a in items if a.get("requested_by") == uname]
    return {"approvals": items}


@router.post("/approvals/{approval_id}/decide")
def api_decide_approval(
    approval_id: str,
    payload: ApprovalDecisionRequest,
    user: dict = Depends(get_optional_user),
):
    apr = get_approval_by_id(approval_id)
    if not apr:
        raise HTTPException(status_code=404, detail="Approval request not found")
    if apr["status"] != "pending":
        raise HTTPException(status_code=400, detail=f"Approval already decided ({apr['status']})")
    # Tiered RBAC: Employees cannot self-approve; IT Agents can approve software access; Admin required for password resets
    role = user.get("role", "employee")
    if payload.decision == "approved":
        if role == "employee":
            raise HTTPException(
                status_code=403,
                detail="Employees cannot self-approve risky actions. An IT Agent or Admin must approve.",
            )
        if apr["tool_name"] == "reset_password" and role != "admin":
            raise HTTPException(
                status_code=403,
                detail="Only Admin may approve corporate password resets.",
            )

    decider = user.get("username", "demo-approver")
    if payload.decision == "approved":
        try:
            tool_result = execute_tool(apr["tool_name"], apr["tool_args"], user)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=safe_error_message(exc, "Tool execution failed")) from exc
        updated = decide_approval(
            approval_id,
            decision="approved",
            decided_by=decider,
            note=payload.note,
            result=tool_result,
        )
        log_event(
            event_type="tool_call",
            user=decider,
            role=user.get("role", "employee"),
            question=f"Approved {apr['tool_name']}",
            inputs=apr["tool_args"],
            outputs=tool_result,
            source_used=f"tool:{apr['tool_name']}",
            confidence=1.0,
        )
        log_event(
            event_type="approval_decision",
            user=decider,
            role=user.get("role", "employee"),
            inputs={"approval_id": approval_id, "tool_name": apr["tool_name"]},
            outputs={"decision": "approved", "note": payload.note},
        )
        return {"approval": updated, "tool_result": tool_result, "message": tool_result.get("message", "Action executed.")}

    updated = decide_approval(
        approval_id,
        decision="rejected",
        decided_by=decider,
        note=payload.note,
        result={"status": "cancelled", "message": "Action was rejected by human reviewer and NOT executed."},
    )
    log_event(
        event_type="approval_decision",
        user=decider,
        role=user.get("role", "employee"),
        inputs={"approval_id": approval_id, "tool_name": apr["tool_name"]},
        outputs={"decision": "rejected", "note": payload.note},
    )
    return {
        "approval": updated,
        "tool_result": {"status": "cancelled"},
        "message": f"Action `{apr['tool_name']}` ({approval_id}) was **rejected** and cancelled.",
    }


# ---------------------------------------------------------------------------
# Tickets (Mock ITSM)
# ---------------------------------------------------------------------------
@router.get("/tickets")
def api_list_tickets(
    status: Optional[str] = None,
    priority: Optional[str] = None,
    mine: bool = False,
    user: dict = Depends(get_optional_user),
):
    creator = user.get("username") if mine else None
    return {"tickets": list_tickets(created_by=creator, status=status, priority=priority)}


@router.get("/tickets/{ticket_id}")
def api_get_ticket(ticket_id: str, user: dict = Depends(get_optional_user)):
    t = get_ticket_by_id(ticket_id)
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return {"ticket": t}


@router.post("/tickets")
def api_create_ticket(payload: CreateTicketRequest, user: dict = Depends(get_optional_user)):
    t = create_ticket_record(
        title=payload.title,
        description=payload.description,
        priority=payload.priority,
        category=payload.category,
        created_by=user.get("username", "employee"),
    )
    log_event(
        event_type="ticket_created",
        user=user.get("username", "employee"),
        role=user.get("role", "employee"),
        inputs=payload.model_dump(),
        outputs={"ticket_id": t["ticket_id"]},
    )
    return {"ticket": t}


@router.patch("/tickets/{ticket_id}")
def api_update_ticket(
    ticket_id: str,
    payload: UpdateTicketRequest,
    user: dict = Depends(require_role("it_agent", "admin")),
):
    try:
        t = update_ticket_status(ticket_id, payload.status, payload.assigned_to)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    if not t:
        raise HTTPException(status_code=404, detail="Ticket not found")
    return {"ticket": t}


# ---------------------------------------------------------------------------
# Knowledge Base & Ingestion
# ---------------------------------------------------------------------------
@router.get("/kb/docs")
def api_list_kb_docs():
    return get_local_index_stats()


@router.post("/ingest")
async def ingest(
    file: UploadFile = File(...),
    category: str = Form(default="General"),
    access_level: str = Form(default="employee"),
    owner: str = Form(default="IT Operations"),
    user: dict = Depends(require_role("admin", "it_agent")),
):
    if access_level == "admin" and user.get("role") != "admin":
        raise HTTPException(status_code=403, detail="Only Admin can upload admin-restricted KB documents.")
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in SUPPORTED:
        raise HTTPException(status_code=400, detail=f"Supported types: {', '.join(sorted(SUPPORTED))}")

    data = await file.read()
    max_bytes = settings.max_upload_mb * 1024 * 1024
    if len(data) > max_bytes:
        raise HTTPException(status_code=413, detail=f"File too large (max {settings.max_upload_mb} MB).")

    upload_dir = Path(settings.upload_dir)
    upload_dir.mkdir(parents=True, exist_ok=True)
    safe_name = Path(file.filename or "document.txt").name
    dest = upload_dir / safe_name
    dest.write_bytes(data)

    docs = load_file(dest, extra_metadata={"category": category, "access_level": access_level, "owner": owner})
    chunks = chunk_documents(docs)
    ids = add_documents(chunks)
    log_event(
        event_type="kb_ingest",
        user=user.get("username", "admin"),
        role=user.get("role", "admin"),
        inputs={"file": safe_name, "category": category, "access_level": access_level},
        outputs={"chunks": len(chunks), "ids_created": len(ids)},
    )
    return {"message": "Document indexed", "file": safe_name, "chunks": len(chunks), "ids_created": len(ids)}


@router.post("/kb/reindex")
def api_reindex(user: dict = Depends(require_role("admin"))):
    count = rebuild_local_index_from_sample_kb()
    log_event(event_type="kb_reindex", user=user.get("username", "admin"), role=user.get("role", "admin"), outputs={"chunks": count})
    return {"message": "Knowledge base re-indexed", "total_chunks": count}


@router.get("/kb/docs/{filename}")
def api_get_kb_doc(filename: str, user: dict = Depends(get_optional_user)):
    try:
        chunks = get_document_chunks(filename, role=user.get("role", "employee"))
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not chunks:
        raise HTTPException(status_code=404, detail="Document not found")
    meta = chunks[0].get("metadata", {})
    return {
        "filename": Path(filename).name,
        "metadata": meta,
        "chunks": chunks,
        "content": "\n\n---\n\n".join(c["content"] for c in chunks),
    }


@router.post("/kb/diff")
def api_diff_kb_docs(payload: DiffRequest, user: dict = Depends(get_optional_user)):
    role = user.get("role", "employee")
    try:
        chunks_a = get_document_chunks(payload.file_a, role=role)
        chunks_b = get_document_chunks(payload.file_b, role=role)
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail=str(exc)) from exc
    if not chunks_a or not chunks_b:
        raise HTTPException(status_code=404, detail="One or both documents not found")
    lines_a = "\n\n".join(c["content"] for c in chunks_a).splitlines()
    lines_b = "\n\n".join(c["content"] for c in chunks_b).splitlines()
    diff_lines = list(difflib.unified_diff(lines_a, lines_b, fromfile=payload.file_a, tofile=payload.file_b, lineterm=""))
    added = sum(1 for l in diff_lines if l.startswith("+") and not l.startswith("+++"))
    removed = sum(1 for l in diff_lines if l.startswith("-") and not l.startswith("---"))
    return {"file_a": payload.file_a, "file_b": payload.file_b, "added": added, "removed": removed, "diff": diff_lines}


@router.delete("/kb/docs/{filename}")
def api_delete_kb_doc(filename: str, user: dict = Depends(require_role("admin"))):
    removed = delete_document_from_local_index(Path(filename).name)
    if removed == 0:
        raise HTTPException(status_code=404, detail="Document not found in local index")
    return {"message": f"Removed {filename}", "chunks_removed": removed}


# ---------------------------------------------------------------------------
# Feedback
# ---------------------------------------------------------------------------
@router.post("/feedback")
def api_save_feedback(payload: FeedbackRequest, user: dict = Depends(get_optional_user)):
    fb = save_feedback(
        user=user.get("username", "guest"),
        question=payload.question,
        answer=payload.answer,
        rating=payload.rating,
        comment=payload.comment,
        source_used=payload.source_used,
        audit_id=payload.audit_id,
    )
    return {"feedback": fb}


@router.get("/feedback")
def api_list_feedback(user: dict = Depends(require_role("it_agent", "admin"))):
    return {"feedback": list_feedback()}


# ---------------------------------------------------------------------------
# Admin Observability, Audit Log & Knowledge Gap Report
# ---------------------------------------------------------------------------
@router.get("/admin/metrics")
def api_admin_metrics(user: dict = Depends(require_role("it_agent", "admin"))):
    return get_dashboard_metrics()


@router.get("/admin/audit")
def api_admin_audit(
    event_type: Optional[str] = None,
    user_filter: Optional[str] = None,
    source_used: Optional[str] = None,
    search: Optional[str] = None,
    limit: int = 200,
    user: dict = Depends(require_role("admin")),
):
    rows = query_audit_logs(event_type=event_type, user=user_filter, source_used=source_used, search=search, limit=limit)
    return {"logs": rows, "count": len(rows)}


@router.get("/admin/audit/export")
def api_export_audit_csv(user: dict = Depends(require_role("admin"))):
    rows = query_audit_logs(limit=1000)
    csv_text = export_audit_csv(rows)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="resolveiq_audit_log.csv"'},
    )


@router.get("/admin/knowledge-gaps")
def api_knowledge_gaps(user: dict = Depends(require_role("it_agent", "admin"))):
    return {"gaps": get_knowledge_gaps()}


@router.get("/admin/users")
def api_admin_users(user: dict = Depends(require_role("admin"))):
    with get_conn() as con:
        rows = con.execute(
            "SELECT id, username, email, full_name, role, department, created_at FROM users ORDER BY id ASC"
        ).fetchall()
    return {"users": [dict(r) for r in rows]}


@router.patch("/admin/users/{username}/role")
def api_update_user_role(username: str, payload: RoleUpdateRequest, user: dict = Depends(require_role("admin"))):
    with get_conn() as con:
        cur = con.execute("UPDATE users SET role = ? WHERE LOWER(username) = LOWER(?)", (payload.role, username))
        if cur.rowcount == 0:
            raise HTTPException(status_code=404, detail="User not found")
    log_event(event_type="rbac_role_change", user=user["username"], role=user["role"], inputs={"target": username, "role": payload.role})
    return {"username": username, "role": payload.role}


@router.get("/admin/memory")
def api_admin_memory(user: dict = Depends(require_role("it_agent", "admin"))):
    rss_mb = 0.0
    try:
        import psutil  # type: ignore
        rss_mb = round(psutil.Process().memory_info().rss / (1024 * 1024), 2)
    except Exception:
        import resource
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        rss_mb = round(rss / (1024 * 1024 if rss > 10_000_000 else 1024), 2)
    return {
        "rss_mb": rss_mb,
        "llm_provider": settings.llm_provider,
        "embedding_provider": settings.embedding_provider,
        "vectorstore_provider": settings.vectorstore_provider,
        "confidence_threshold": settings.confidence_threshold,
    }


@router.post("/admin/eval/run")
def api_run_eval(mode: str = "fast", user: dict = Depends(require_role("admin"))):
    """Run the 22-case golden evaluation suite.

    Defaults to `fast` (deterministic offline router/local KB) so cloud hosts
    like Render never hit the 100s HTTP proxy timeout; pass `?mode=live` for
    sequential live Groq+Pinecone calls.
    """
    from app.core.config import BASE_DIR
    eval_path = BASE_DIR / "tests" / "eval" / "golden_set.jsonl"
    if not eval_path.exists():
        raise HTTPException(status_code=404, detail="Evaluation dataset (tests/eval/golden_set.jsonl) not found in container.")
    cases = [json.loads(ln) for ln in eval_path.read_text(encoding="utf-8").splitlines() if ln.strip()]
    demo_emp = {"username": "alex.employee", "role": "employee", "full_name": "Alex Rivera"}
    rows = []
    passed = 0
    orig_llm = settings.llm_provider
    orig_vs = settings.vectorstore_provider
    use_fast = mode != "live"
    try:
        if use_fast:
            settings.llm_provider = "mock"
            settings.vectorstore_provider = "local"
        for c in cases:
            res = ask(c["question"], user=demo_emp)
            ok = res["source_used"] == c["expected_source"]
            if ok:
                passed += 1
            rows.append({
                "id": c["id"],
                "category": c["category"],
                "expected": c["expected_source"],
                "actual": res["source_used"],
                "confidence": res["confidence"],
                "latency_ms": res["latency_ms"],
                "passed": ok,
            })
    finally:
        settings.llm_provider = orig_llm
        settings.vectorstore_provider = orig_vs
    return {
        "total": len(cases),
        "passed": passed,
        "accuracy_pct": round((passed / len(cases)) * 100, 1) if cases else 0.0,
        "provider": "fast-deterministic" if use_fast else orig_llm,
        "results": rows,
    }


@router.get("/overview")
def api_overview(user: dict = Depends(get_optional_user)):
    """Executive Home Overview summary tailored to the signed-in user's role."""
    role = user.get("role", "employee")
    uname = user.get("username", "guest")
    allowed_acl = allowed_access_levels_for_role(role)
    kb = get_local_index_stats()
    accessible_policies = sum(1 for d in kb["documents"] if str(d.get("access_level", "employee")).lower() in allowed_acl)

    with get_conn() as con:
        my_convs = con.execute("SELECT COUNT(DISTINCT thread_id) FROM conversations WHERE user = ?", (uname,)).fetchone()[0]
        pending_aprs = con.execute("SELECT COUNT(*) FROM approvals WHERE status = 'pending'").fetchone()[0]
        open_escs = con.execute("SELECT COUNT(*) FROM tickets WHERE status = 'escalated'").fetchone()[0]
        my_tickets = con.execute("SELECT COUNT(*) FROM tickets WHERE created_by = ?", (uname,)).fetchone()[0]
        avg_conf = con.execute("SELECT COALESCE(AVG(confidence), 0) FROM audit_log WHERE event_type = 'chat_answer'").fetchone()[0]
        reg_users = con.execute("SELECT COUNT(*) FROM users").fetchone()[0]
        recent_threads = [
            dict(r)
            for r in con.execute(
                "SELECT thread_id, content, created_at FROM conversations WHERE user = ? AND role = 'user' ORDER BY id DESC LIMIT 4",
                (uname,),
            ).fetchall()
        ]
        recent_audit = (
            [
                dict(r)
                for r in con.execute(
                    "SELECT id, timestamp, user, event_type, source_used FROM audit_log ORDER BY id DESC LIMIT 4"
                ).fetchall()
            ]
            if role in {"it_agent", "admin"}
            else []
        )

    return {
        "accessible_policies": accessible_policies,
        "my_conversations": my_convs,
        "my_tickets": my_tickets,
        "pending_approvals": pending_aprs,
        "open_escalations": open_escs,
        "avg_confidence_pct": round(float(avg_conf or 0.0) * 100, 1),
        "registered_users": reg_users,
        "recent_threads": recent_threads,
        "recent_audit": recent_audit,
    }


@router.post("/debug/retrieve")
def api_debug_retrieve(payload: DebugRetrieveRequest, user: dict = Depends(get_optional_user)):
    """Retrieval Debug playground showing ACL-filtered chunks and hybrid scores."""
    caller_role = user.get("role", "employee")
    effective_role = payload.role_override if (payload.role_override and caller_role == "admin") else caller_role
    hits = retrieve_documents(payload.query, role=effective_role, top_k=payload.top_k)
    return {
        "query": payload.query,
        "effective_role": effective_role,
        "allowed_acl": sorted(allowed_access_levels_for_role(effective_role)),
        "hybrid_enabled": settings.enable_hybrid_search,
        "results": [
            {
                "rank": idx,
                "filename": doc.metadata.get("filename", "unknown"),
                "section": doc.metadata.get("section", "General"),
                "category": doc.metadata.get("category", "General"),
                "access_level": doc.metadata.get("access_level", "employee"),
                "score": round(float(score), 4),
                "snippet": doc.page_content[:420],
            }
            for idx, (doc, score) in enumerate(hits, start=1)
        ],
    }


@router.get("/admin/settings")
def api_get_settings(user: dict = Depends(require_role("admin"))):
    return {
        "confidence_threshold": settings.confidence_threshold,
        "top_k": settings.top_k,
        "max_retries": settings.max_retries,
        "enable_hybrid_search": settings.enable_hybrid_search,
        "enable_web_search": settings.enable_web_search,
        "llm_provider": settings.llm_provider,
        "groq_model": settings.groq_model,
        "embedding_provider": settings.embedding_provider,
        "vectorstore_provider": settings.vectorstore_provider,
    }


@router.patch("/admin/settings")
def api_update_settings(payload: RuntimeSettingsRequest, user: dict = Depends(require_role("admin"))):
    if payload.confidence_threshold is not None:
        settings.confidence_threshold = payload.confidence_threshold
    if payload.top_k is not None:
        settings.top_k = payload.top_k
    if payload.enable_hybrid_search is not None:
        settings.enable_hybrid_search = payload.enable_hybrid_search
    if payload.enable_web_search is not None:
        settings.enable_web_search = payload.enable_web_search
    log_event(event_type="settings_update", user=user["username"], role=user["role"], inputs=payload.model_dump(exclude_none=True))
    return api_get_settings(user=user)
