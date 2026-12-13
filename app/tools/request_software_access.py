"""Tool: request_software_access — RISKY write action requiring human-in-the-loop approval."""

from pydantic import BaseModel, Field
from app.services.tickets import create_ticket_record
from app.tools.base import ToolSpec


class RequestSoftwareAccessInput(BaseModel):
    app: str = Field(description="Name of the software application requested (e.g. Figma Pro, Jira, Tableau)")
    reason: str = Field(description="Business justification for needing access", min_length=3, max_length=500)


def run(args: RequestSoftwareAccessInput, user: dict) -> dict:
    ticket = create_ticket_record(
        title=f"Software access approved: {args.app}",
        description=f"Requested by {user.get('username', 'employee')}. Reason: {args.reason}",
        priority="medium",
        category="Software Access",
        created_by=user.get("username", "employee"),
        assigned_to="Software Asset Mgmt",
        status="in_progress",
    )
    return {
        "status": "provisioned",
        "app": args.app,
        "ticket_id": ticket["ticket_id"],
        "message": (
            f"Access request for **{args.app}** has been approved and sent for provisioning "
            f"(Tracking Ticket: **{ticket['ticket_id']}**)."
        ),
    }


TOOL_SPEC = ToolSpec(
    name="request_software_access",
    description="Request a software license or application access. RISKY: requires human approval.",
    risk_level="write",
    schema=RequestSoftwareAccessInput,
    handler=run,
)
