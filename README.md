# ResolveIQ — Enterprise IT Support Agentic RAG Copilot

> **Grounded answers. Governed actions. Faster resolution.**

**Author:** Prateek Rai ([GitHub](https://github.com/Prat260104))

---

## Overview

**ResolveIQ** is an Agentic RAG IT Support Copilot designed for enterprise service desks (modeled for **NovaRetail**). Instead of a linear `Retrieve → Generate` chatbot, it follows a **Retrieve → Reason → Act** loop:

1. **Retrieve (Trusted Private KB First):** Hybrid search combining **Pinecone** dense vectors (`sentence-transformers/all-MiniLM-L6-v2`, 384-dim local CPU embeddings) + **BM25** keyword ranking fused via **Reciprocal Rank Fusion (RRF)**, filtered by document **ACL** (`employee`, `it_agent`, `admin`).
2. **Reason (Guardrails & Verification):**
   - **PII Redaction** & **Prompt-Injection Defence** before LLM calls and audit logging.
   - Intent & urgency routing (`greeting`, `how_to`, `incident`, `access_request`, `ticket_status`, `clarify`, `out_of_scope`).
   - Evidence grading → **Tavily** web fallback (with external-source warning) → bounded query rewrite & retry → post-generation **groundedness check** → honest abstention + **L2 escalation** with auto-summary.
3. **Act (Governed ITSM Tools):** Modular allow-listed tool registry (`app/tools/`) backed by SQLite mock ITSM. Low-risk `read` tools auto-execute; risky `write` tools (`reset_password`, `request_software_access`) pause for **Human-in-the-Loop (HITL)** Approve/Reject decisions.

---

## Key Features

- **Agentic RAG + Web Fallback:** Groq LLM (`openai/gpt-oss-20b`), local 384-dim HuggingFace embeddings (zero OpenAI key required), Pinecone + BM25 hybrid retrieval, Tavily fallback, and inline `[1],[2]` source citation cards.
- **Human-in-the-Loop Governance:** Durable SQLite-backed `approvals` queue with Approve/Reject cards in chat and Admin Queue, plus double-decision protection.
- **Enterprise Security:** JWT authentication (`employee`, `it_agent`, `admin`), endpoint RBAC (`403`), KB ACL filtering, regex PII redaction, indirect prompt-injection sanitization, sliding-window rate limiting (`429`), and security headers.
- **ITSM & Knowledge Management:** 6 modular tools (`create_ticket`, `check_ticket_status`, `list_my_tickets`, `reset_password`, `request_software_access`, `escalate_to_l2`), ticket drawer, and live `.pdf`/`.txt`/`.md`/`.docx` upload & re-index.
- **Observability & Evaluation:** Admin dashboard (Chart.js), per-request latency/token/cost tracking, filterable audit log with CSV export, feedback loop, Knowledge Gap Report, and a 22-case evaluation harness ([docs/EVAL_RESULTS.md](docs/EVAL_RESULTS.md)).
- **Modern SaaS UI:** Dark/light themes, SSE streaming chat, markdown + copyable code blocks, live Reasoning Trace timeline, and mobile responsiveness.

---

## Architecture

See detailed system, state-machine, sequence, and SQLite ER diagrams in [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

```text
User Browser (HTML/CSS/JS + Chart.js)
        │  POST /api/chat/stream (SSE) + Bearer JWT
        ▼
FastAPI Gateway (app/api/routes.py)
  ├── Security & RBAC (app/core/security.py)
  ├── Guardrails: PII + Injection (app/core/guardrails.py)
  └── Agentic Workflow (app/rag/workflow.py)
        ├── Hybrid Retrieval: Pinecone + BM25 RRF + ACL (app/rag/vectorstore.py)
        ├── External Web Fallback: Tavily
        ├── Tool Registry + HITL Pause (app/tools/registry.py)
        └── SQLite ITSM & Audit (app/db/database.py, app/services/)
```

---

## Quick Start (Local)

### 1. Setup & Seed
```bash
python3.11 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
python seed_all.py
```
- **Offline Mock Mode (zero API keys needed):** Keep `LLM_PROVIDER=mock`, `EMBEDDING_PROVIDER=mock`, `VECTORSTORE_PROVIDER=local` in `.env`.
- **Live Mode:** Set `GROQ_API_KEY`, `PINECONE_API_KEY`, `TAVILY_API_KEY`, and `LLM_PROVIDER=groq`, `EMBEDDING_PROVIDER=huggingface`, `VECTORSTORE_PROVIDER=pinecone`, then re-run `python seed_all.py`.

### 2. Run Server
```bash
python run.py
```
Open **http://127.0.0.1:8080** (Swagger API docs at **http://127.0.0.1:8080/docs**).

### Demo Accounts
| Role | Username | Password |
|---|---|---|
| Employee | `alex.employee` | `demo123` |
| IT Agent | `priya.agent` | `agent123` |
| Admin | `admin.sam` | `admin123` |

---

## Run with Docker

```bash
docker compose up --build
```
Exposes port **8080** with automatic `/api/health` healthcheck and persistent `./data` volume.

---

## Testing & Evaluation

```bash
pytest -v                       # 16 unit & integration tests (RBAC, guardrails, HITL, tools)
python scripts/smoke_test.py    # End-to-end smoke check
python scripts/run_eval.py      # 22-case golden set -> updates docs/EVAL_RESULTS.md
```

- **Pytest:** `16/16` passing (`1.27s` in mock mode)
- **Evaluation (`golden_set.jsonl`, 22 cases):** `22/22 (100.0%)` in offline mock mode; `18/22 (81.8%)` with `86.1%` average confidence in live Groq (`openai/gpt-oss-20b`) + Pinecone mode.

---

## Project Structure

```text
├── app/
│   ├── api/routes.py           # 25 REST & SSE endpoints
│   ├── core/                   # config.py, security.py (JWT/RBAC/rate-limit), guardrails.py
│   ├── db/database.py          # SQLite schema (8 tables, WAL mode)
│   ├── rag/                    # state.py, vectorstore.py (Hybrid + ACL), workflow.py
│   ├── services/               # audit.py, ingestion.py, tickets.py
│   ├── tools/                  # base.py, registry.py, _template_tool.py + 6 ITSM tools
│   └── main.py                 # FastAPI app + security headers
├── data/sample_kb/             # 13 enterprise IT knowledge markdown docs
├── docs/                       # ARCHITECTURE.md, EVAL_RESULTS.md
├── scripts/                    # smoke_test.py, run_eval.py
├── static/ & templates/        # ResolveIQ SaaS frontend
├── tests/                      # pytest suite + eval/golden_set.jsonl
├── Dockerfile & docker-compose.yml
├── seed_all.py & run.py
```
