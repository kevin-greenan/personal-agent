from __future__ import annotations

from pydantic import BaseModel, Field


class ToolResult(BaseModel):
    ok: bool
    output: str = ""
    error: str = ""
    metadata: dict = Field(default_factory=dict)
