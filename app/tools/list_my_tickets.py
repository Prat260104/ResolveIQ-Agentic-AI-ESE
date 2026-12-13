"""Tool: list_my_tickets — lists tickets created by the current user."""

from pydantic import BaseModel
from app.services.tickets import list_tickets
from app.tools.base import ToolSpec


class ListMyTicketsInput(BaseModel):
    pass


def run(args: ListMyTicketsInput, user: dict) -> dict:
    username = user.get("username", "employee")
    # Agents/admins can see all recent tickets; employees see only their own.
    if user.get("role") in {"it_agent", "admin"}:
        tickets = list_tickets(limit=10)
    else:
        tickets = list_tickets(created_by=username, limit=10)

    if not tickets:
        return {"status": "empty", "tickets": [], "message": f"No tickets found for **{username}**."}

    lines = [
        f"- **{t['ticket_id']}** [{t['status']}] ({t['priority']}) — {t['title']}"
        for t in tickets[:8]
    ]
    return {
        "status": "found",
        "count": len(tickets),
        "tickets": tickets,
        "message": f"Here are your recent tickets ({len(tickets)}):\n" + "\n".join(lines),
    }


TOOL_SPEC = ToolSpec(
    name="list_my_tickets",
    description="List recent IT support tickets for the signed-in user.",
    risk_level="read",
    schema=ListMyTicketsInput,
    handler=run,
)
