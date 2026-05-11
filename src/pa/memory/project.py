from __future__ import annotations

from pydantic import BaseModel


class ProjectMemory(BaseModel):
    name: str
    instructions: str = ""
    known_commands: list[str] = []
    style_rules: list[str] = []
