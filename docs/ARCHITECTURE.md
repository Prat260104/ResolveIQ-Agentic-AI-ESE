# ResolveIQ — Architecture & Diagrams

All diagram labels match the exact module and table names in the codebase.

## 1. System Architecture

```mermaid
flowchart LR
    U["User (Employee / IT Agent / Admin)"] --> UI["Web UI (HTML/CSS/JS + Chart.js)"]
    UI -->|"POST /api/chat/stream (SSE)"| API["FastAPI (app/api/routes.py)"]
    API --> AUTH["RBAC & Rate Limiter (app/core/security.py)"]
    API --> WF["Agentic Workflow (app/rag/workflow.py)"]
    WF --> GR["Guardrails (app/core/guardrails.py)"]
    WF --> VS["Hybrid Store (app/rag/vectorstore.py)"]
    VS --> PC["Pinecone / Local JSON + BM25"]
    WF --> WEB["Tavily Web Search"]
    WF --> TOOLS["Tool Registry (app/tools/registry.py)"]
    WF --> DB["SQLite ITSM & Audit (app/db/database.py)"]
    API --> DB
```

## 2. Agentic RAG + HITL State Machine

```mermaid
stateDiagram-v2
    [*] --> Guardrails: Question
    Guardrails --> Blocked: Injection / Spoofing / Destructive Cmd
    Guardrails --> Router: Redacted Question
    Router --> DirectAnswer: greeting / capabilities / out_of_scope
    Router --> Clarify: vague request
    Router --> ToolNode: action intent
    ToolNode --> ExecuteRead: risk=read (incl. INC-/APR- lookup)
    ToolNode --> PauseHITL: risk=write
    PauseHITL --> Approved: IT Agent (software) / Admin (all)
    PauseHITL --> Rejected: IT Agent / Admin / Requester Cancels
    Router --> RetrieveKB: kb intent
    RetrieveKB --> GradeKB: Hybrid + ACL filtered
    GradeKB --> GenerateKB: GOOD
    GradeKB --> WebSearch: WEAK
    WebSearch --> GenerateWeb: Web GOOD
    WebSearch --> RewriteRetry: Web WEAK
    RewriteRetry --> RetrieveKB: retry < max_retries
    RewriteRetry --> EscalateL2: still weak (abstain)
    GenerateKB --> VerifyGroundedness
    VerifyGroundedness --> Done: supported
    VerifyGroundedness --> EscalateL2: low confidence
    DirectAnswer --> Done
    Clarify --> Done
    ExecuteRead --> Done
    Approved --> Done
    Rejected --> Done
    GenerateWeb --> Done
    EscalateL2 --> Done
    Blocked --> Done
    Done --> [*]
```

## 3. Data Flow (Request Lifecycle)

```mermaid
sequenceDiagram
    participant U as User Browser
    participant A as FastAPI (/api/chat/stream)
    participant G as guardrails.py
    participant W as workflow.py
    participant V as vectorstore.py
    participant D as SQLite (audit_log)
    U->>A: POST question + Bearer JWT
    A->>W: ask(question, user, thread_id, history)
    W->>G: redact_pii() + detect_injection() + detect_access_abuse()
    G-->>W: Redacted query / security block
    W->>V: retrieve_documents(query, role)
    V-->>W: ACL-filtered hybrid chunks + scores
    W-->>A: Answer + citations + confidence + trace_steps
    A->>D: log_event(chat_answer)
    A-->>U: SSE stream (trace, token, done)
```

## 4. SQLite Entity-Relationship Diagram

```mermaid
erDiagram
    users ||--o{ tickets : creates
    users ||--o{ approvals : requests
    users ||--o{ feedback : submits
    users ||--o{ audit_log : triggers
    audit_log ||--o{ feedback : rates
    kb_documents {
        int id PK
        string filename
        string category
        string owner
        string access_level
        int chunk_count
        string last_updated
    }
    users {
        int id PK
        string username
        string role
        string department
        string password_hash
    }
    tickets {
        int id PK
        string ticket_id
        string title
        string priority
        string category
        string status
        string created_by
        string assigned_to
        string context_summary
    }
    approvals {
        int id PK
        string approval_id
        string thread_id
        string tool_name
        string tool_args_json
        string risk_level
        string status
        string decided_by
    }
    audit_log {
        int id PK
        string timestamp
        string user
        string role
        string event_type
        string source_used
        float confidence
        int latency_ms
        string redactions_json
    }
    feedback {
        int id PK
        int audit_id
        string user
        string rating
        string comment
    }
```
