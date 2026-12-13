"""TEMPLATE TOOL — Copy this file to add a new ResolveIQ action tool in < 5 minutes.

Steps:
1. Copy `_template_tool.py` to `app/tools/<your_tool_name>.py`.
2. Edit the Pydantic input schema, `run()` function, and `TOOL_SPEC`.
3. Import and add `TOOL_SPEC` to `TOOL_REGISTRY` in `app/tools/registry.py`.
4. See `docs/ADD_A_FEATURE.md` for routing and testing instructions.
"""

from pydantic import BaseModel, Field
from app.tools.base import ToolSpec


class ExampleToolInput(BaseModel):
    target: str = Field(description="Target item or identifier")


def run(args: ExampleToolInput, user: dict) -> dict:
    return {
        "status": "ok",
        "target": args.target,
        "message": f"Example tool executed for **{args.target}** by {user.get('username', 'employee')}.",
    }


TOOL_SPEC = ToolSpec(
    name="example_tool",
    description="Describe clearly what this tool does so the LLM router can pick it.",
    risk_level="read",  # Change to "write" to require Human-in-the-Loop approval!
    schema=ExampleToolInput,
    handler=run,
)
