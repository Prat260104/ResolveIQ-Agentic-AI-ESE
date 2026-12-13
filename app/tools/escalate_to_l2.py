"""Tool: escalate_to_l2 — creates an escalated L2 ticket with auto-generated context summary."""

from pydantic import BaseModel, Field
from app.services.tickets import create_ticket_record
from app.tools.base import ToolSpec


class EscalateToL2Input(BaseModel):
    summary: str = Field(description="Context summary including user question, steps tried, and reason for escalation")
    title: str = Field(default="Escalated IT Support Issue", description="Short ticket title")


def run(args: EscalateToL2Input, user: dict) -> dict:
    ticket = create_ticket_record(
        title=args.title[:160],
        description=args.summary[:2000],
        priority="high",
        category="L2 Escalation",
        created_by=user.get("username", "employee"),
        assigned_to="L2 IT Engineering",
        status="escalated",
        context_summary=args.summary[:2000],
    )
    return {
        "status": "escalated",
        "ticket_id": ticket["ticket_id"],
        "message": (
            f"Escalated to **L2 IT Engineering** with full context summary. "
            f"Ticket ID: **{ticket['ticket_id']}**."
        ),
    }


TOOL_SPEC = ToolSpec(
    name="escalate_to_l2",
    description="Escalate an unresolved or low-confidence issue to L2 IT Engineering with an auto-generated summary.",
    risk_level="read",
    schema=EscalateToL2Input,
    handler=run,
)
