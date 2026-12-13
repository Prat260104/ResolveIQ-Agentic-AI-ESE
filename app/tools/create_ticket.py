"""Tool: create_ticket — creates a new IT support ticket in the mock SQLite ITSM."""

from pydantic import BaseModel, Field
from app.services.tickets import create_ticket_record
from app.tools.base import ToolSpec


class CreateTicketInput(BaseModel):
    title: str = Field(description="Short summary of the IT issue", min_length=3, max_length=160)
    description: str = Field(description="Detailed description of the issue", min_length=3, max_length=2000)
    priority: str = Field(default="medium", description="low | medium | high | critical")
    category: str = Field(default="General", description="Category e.g. VPN & Network, Identity & Access, Hardware")


def run(args: CreateTicketInput, user: dict) -> dict:
    ticket = create_ticket_record(
        title=args.title,
        description=args.description,
        priority=args.priority,
        category=args.category,
        created_by=user.get("username", "employee"),
    )
    return {
        "status": "created",
        "ticket_id": ticket["ticket_id"],
        "title": ticket["title"],
        "priority": ticket["priority"],
        "category": ticket["category"],
        "message": f"Ticket **{ticket['ticket_id']}** created with priority **{ticket['priority']}** and assigned to IT Service Desk.",
    }


TOOL_SPEC = ToolSpec(
    name="create_ticket",
    description="Create a new IT support ticket in the ITSM system for an employee issue.",
    risk_level="read",  # Low-risk logging action: allowed to run automatically
    schema=CreateTicketInput,
    handler=run,
)
