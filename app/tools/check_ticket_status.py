"""Tool: check_ticket_status — read-only lookup of a ticket (INC-...) or approval request (APR-...)."""

from pydantic import BaseModel, Field
from app.services.tickets import get_approval_by_id, get_ticket_by_id
from app.tools.base import ToolSpec


class CheckTicketStatusInput(BaseModel):
    ticket_id: str = Field(description="Ticket ID (INC-1A2B3C) or Approval ID (APR-1A2B3C)")


def run(args: CheckTicketStatusInput, user: dict) -> dict:
    ref_id = args.ticket_id.strip().upper()

    # Support checking HITL approval requests (APR-...) directly in chat!
    if ref_id.startswith("APR-"):
        apr = get_approval_by_id(ref_id)
        if not apr:
            return {
                "status": "not_found",
                "approval_id": ref_id,
                "message": f"No approval request found with ID **{ref_id}**. Open **Support Tickets** to view your requests.",
            }
        if user.get("role") == "employee" and apr.get("requested_by") != user.get("username"):
            return {
                "status": "forbidden",
                "approval_id": ref_id,
                "message": f"Access denied: **{ref_id}** belongs to another user.",
            }
        st = apr["status"]
        decider = apr.get("decided_by") or "Pending IT Review"
        note = f" | Note: {apr['decision_note']}" if apr.get("decision_note") else ""
        if st == "pending":
            msg = (
                f"Approval request **{ref_id}** (`{apr['tool_name']}`) is currently **pending** review "
                f"(Requested by: **{apr['requested_by']}**)."
            )
        else:
            msg = (
                f"Approval request **{ref_id}** (`{apr['tool_name']}`) was **{st.upper()}** "
                f"by **{decider}**{note}."
            )
        return {"status": "found", "approval": apr, "message": msg}

    ticket = get_ticket_by_id(ref_id)
    if not ticket:
        return {
            "status": "not_found",
            "ticket_id": ref_id,
            "message": f"No ticket or approval request found with ID **{ref_id}**. Use `list_my_tickets` or open **Support Tickets**.",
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
    description="Look up the status of an IT ticket (INC-...) or HITL approval request (APR-...) by ID.",
    risk_level="read",
    schema=CheckTicketStatusInput,
    handler=run,
)
