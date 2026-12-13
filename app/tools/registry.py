"""Allow-list registry for ResolveIQ action tools.

Security rule:
- The LLM can ONLY propose tools listed in `TOOL_REGISTRY`.
- Unknown tool names are rejected immediately.
- Tools with `risk_level == "write"` MUST pause for human approval before executing.
"""

from __future__ import annotations

from typing import Any

from app.tools.base import ToolSpec
from app.tools import (
    create_ticket,
    check_ticket_status,
    list_my_tickets,
    reset_password,
    request_software_access,
    escalate_to_l2,
)

# Allow-list of enabled tools (add new tools here!)
TOOL_REGISTRY: dict[str, ToolSpec] = {
    spec.name: spec
    for spec in [
        create_ticket.TOOL_SPEC,
        check_ticket_status.TOOL_SPEC,
        list_my_tickets.TOOL_SPEC,
        reset_password.TOOL_SPEC,
        request_software_access.TOOL_SPEC,
        escalate_to_l2.TOOL_SPEC,
    ]
}


def get_tool(name: str) -> ToolSpec:
    if name not in TOOL_REGISTRY:
        raise ValueError(f"Tool '{name}' is not in the allow-list registry.")
    return TOOL_REGISTRY[name]


def list_tools() -> list[dict[str, Any]]:
    return [
        {
            "name": spec.name,
            "description": spec.description,
            "risk_level": spec.risk_level,
            "schema": spec.schema.model_json_schema(),
        }
        for spec in TOOL_REGISTRY.values()
    ]


def execute_tool(name: str, raw_args: dict[str, Any], user: dict[str, Any]) -> dict[str, Any]:
    """Validate arguments with Pydantic and execute an allow-listed tool."""
    spec = get_tool(name)
    validated = spec.schema.model_validate(raw_args or {})
    return spec.handler(validated, user)


def get_tool_specs_prompt() -> str:
    """Format tool specs for inclusion in the router prompt."""
    lines = []
    for spec in TOOL_REGISTRY.values():
        props = list(spec.schema.model_fields.keys())
        lines.append(
            f"- {spec.name}({', '.join(props)}) [risk={spec.risk_level}]: {spec.description}"
        )
    return "\n".join(lines)
