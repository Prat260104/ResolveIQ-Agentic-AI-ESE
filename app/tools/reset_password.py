"""Tool: reset_password — RISKY write action requiring human-in-the-loop approval."""

import secrets
from pydantic import BaseModel, Field
from app.tools.base import ToolSpec


class ResetPasswordInput(BaseModel):
    username: str = Field(description="Corporate username whose password should be reset", min_length=2, max_length=80)


def run(args: ResetPasswordInput, user: dict) -> dict:
    # Mock ITSM execution: generate a one-time reset token (never log real passwords).
    temp_code = f"RST-{secrets.token_hex(4).upper()}"
    return {
        "status": "completed",
        "username": args.username,
        "reset_reference": temp_code,
        "message": (
            f"Password reset initiated for **{args.username}** (Ref: `{temp_code}`). "
            "A secure one-time reset link has been queued for the user's verified email."
        ),
    }


TOOL_SPEC = ToolSpec(
    name="reset_password",
    description="Trigger a corporate account password reset. RISKY: requires human approval before execution.",
    risk_level="write",
    schema=ResetPasswordInput,
    handler=run,
)
