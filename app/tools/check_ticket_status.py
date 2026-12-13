"""Tool: check_ticket_status — read-only lookup of a ticket by ID (e.g. INC-AB12CD)."""

from pydantic import BaseModel, Field
from app.services.tickets import get_ticket_by_id
from app.tools.base import ToolSpec


class CheckTicketStatusInput(BaseModel):
    ticket_id: str = Field(description="Ticket identifier such as INC-1A2B3C")


def run(args: CheckTicketStatusInput, user: dict) -> dict:
    ticket = get_ticket_by_id(args.ticket_id)
    if not ticket:
        return {
            "status": "not_found",
            "ticket_id": args.ticket_id,
            "message": f"No ticket found with ID **{args.ticket_id}**. Use `list_my_tickets` to view your tickets.",
        }
    return {
        "status": "found",
        "ticket": ticket,
        "message": (
            f"Ticket **{ticket['ticket_id']}** ({ticket['title']}) is currently **{ticket['status']}** "
            f"| Priority: **{ticket['priority']}** | Assigned to: **{ticket['assigned_to']}**."
        ),
    }


TOOL_SPEC = ToolSpec(
    name="check_ticket_status",
    description="Look up the status, priority, and assignee of an IT ticket by ticket ID.",
    risk_level="read",
    schema=CheckTicketStatusInput,
    handler=run,
)
