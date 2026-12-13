"""Base specification for all ResolveIQ action tools.

Every tool lives in its own file under `app/tools/` and exports a `TOOL_SPEC`.
Why? During a live exam, adding a new tool takes < 5 minutes: copy
`_template_tool.py`, edit `TOOL_SPEC`, and register it in `registry.py`.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable, Literal, Type
from pydantic import BaseModel

RiskLevel = Literal["read", "write"]


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    risk_level: RiskLevel  # "read" runs automatically; "write" requires human approval
    schema: Type[BaseModel]
    handler: Callable[..., dict[str, Any]]
