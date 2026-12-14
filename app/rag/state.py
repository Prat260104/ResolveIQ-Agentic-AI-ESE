"""LangGraph state schema and structured LLM decision models for ResolveIQ."""

from __future__ import annotations

from typing import Any, List, Literal
from typing_extensions import TypedDict
from pydantic import BaseModel, Field


IntentType = Literal[
    "greeting",
    "capabilities",
    "how_to",
    "incident",
    "access_request",
    "ticket_status",
    "clarify",
    "out_of_scope",
]
UrgencyType = Literal["low", "medium", "high", "critical"]


class RouteDecision(BaseModel):
    route: Literal["kb", "direct", "tool", "clarify"] = Field(
        description="kb=IT policy/docs; direct=greetings/out-of-scope; tool=ITSM action; clarify=vague request"
    )
    intent: IntentType = Field(default="how_to")
    urgency: UrgencyType = Field(default="low")
    tool_name: str = Field(default="", description="Tool name from allow-list if route==tool")
    tool_args: dict[str, Any] = Field(default_factory=dict)
    clarifying_question: str = Field(default="")


class EvidenceGrade(BaseModel):
    grade: Literal["good", "weak"] = Field(description="Whether evidence is sufficient to answer")
    reason: str = Field(default="")


class GroundednessCheck(BaseModel):
    supported: bool = Field(description="True if every key claim is grounded in the provided evidence")
    confidence: float = Field(ge=0.0, le=1.0, default=0.7)
    reason: str = Field(default="")


class SupervisorVerdict(BaseModel):
    decision: Literal["approve", "revise", "escalate", "block"] = Field(
        description="approve=safe to proceed; revise=missing/invalid params; escalate=send to L2; block=policy violation"
    )
    risk_score: float = Field(ge=0.0, le=1.0, default=0.1)
    reason: str = Field(default="")
    policy_checks: List[str] = Field(default_factory=list)


class AgentState(TypedDict, total=False):
    thread_id: str
    question: str
    redacted_question: str
    redactions: List[str]
    current_query: str
    user: dict[str, Any]
    history: List[dict[str, Any]]
    intent: str
    urgency: str
    route: str
    tool_name: str
    tool_args: dict[str, Any]
    tool_result: dict[str, Any]
    pending_approval: dict[str, Any]
    clarifying_question: str
    kb_docs: List[Any]
    web_results: str
    kb_grade: str
    web_grade: str
    injection_warnings: List[str]
    answer: str
    source_used: str
    confidence: float
    grounded: bool
    retry_count: int
    trace: List[str]
    trace_steps: List[dict[str, Any]]
    citations: List[dict[str, Any]]
    escalated_ticket_id: str
    tokens_used: int
    estimated_cost: float
    supervisor_decision: str
    supervisor_reason: str
    supervisor_risk_score: float
