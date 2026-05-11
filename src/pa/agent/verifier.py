from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from pa.memory.store import ProjectMemoryStore
from pa.project.inspect import ProjectCommand, ProjectInspector
from pa.tools.shell import ShellTool


class VerificationPlan(BaseModel):
    workspace: str
    commands: list[ProjectCommand] = Field(default_factory=list)
    dry_run: bool = True
    notes: list[str] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class VerificationCommandResult(BaseModel):
    name: str
    command: str
    source: str
    ok: bool
    returncode: Optional[int] = None
    output: str = ""
    error: str = ""
    skipped: bool = False
    reason: str = ""


class VerificationRunResult(BaseModel):
    workspace: str
    ok: bool
    dry_run: bool = False
    results: list[VerificationCommandResult] = Field(default_factory=list)
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())


class Verifier:
    """Discovers verification commands from saved or freshly inspected project context."""

    def __init__(self, workspace: Path, memory: ProjectMemoryStore):
        self.workspace = workspace.resolve()
        self.memory = memory

    def create_plan(self) -> VerificationPlan:
        context = self.memory.load_project_context()
        notes = []
        if context is None:
            context = ProjectInspector(self.workspace).inspect()
            self.memory.save_project_context(context)
            notes.append("Project context was generated because no saved context existed.")
        if not context.commands:
            notes.append("No verification commands were discovered.")
        return VerificationPlan(workspace=str(self.workspace), commands=context.commands, notes=notes)

    def run(self, plan: VerificationPlan, shell: ShellTool, approved: bool, timeout: int = 120) -> VerificationRunResult:
        results: list[VerificationCommandResult] = []
        for command in plan.commands:
            result = shell.run(command.command, timeout=timeout, approved=approved)
            results.append(
                VerificationCommandResult(
                    name=command.name,
                    command=command.command,
                    source=command.source,
                    ok=result.ok,
                    returncode=result.metadata.get("returncode"),
                    output=result.output,
                    error=result.error,
                    skipped=not result.ok and result.metadata.get("requires_approval", False),
                    reason=result.error,
                )
            )
        return VerificationRunResult(workspace=str(self.workspace), ok=all(result.ok for result in results), results=results)
