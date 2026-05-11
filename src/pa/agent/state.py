from __future__ import annotations

from datetime import datetime, timezone
from enum import Enum
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class TaskStatus(str, Enum):
    pending = "pending"
    active = "active"
    completed = "completed"
    failed = "failed"
    blocked = "blocked"


class PlanStep(BaseModel):
    id: str
    title: str
    rationale: str
    status: TaskStatus = TaskStatus.pending
    requires_write: bool = False
    requires_shell: bool = False
    verification: Optional[str] = None


class ExecutionPlan(BaseModel):
    goal: str
    summary: str
    steps: list[PlanStep]
    risks: list[str] = Field(default_factory=list)
    open_questions: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)


class StopConditionStatus(BaseModel):
    max_iterations_reached: bool = False
    max_runtime_reached: bool = False
    pending_approval: bool = False
    completed: bool = False
    blocked: bool = False


class LoopBudgets(BaseModel):
    max_iterations: int = 5
    max_runtime_seconds: int = 900
    max_shell_commands: int = 0
    max_file_modifications: int = 0
    dry_run: bool = True
    approval_required: bool = True


class LoopState(BaseModel):
    run_id: str = Field(default_factory=lambda: uuid4().hex[:12])
    goal: str
    active_task: Optional[str] = None
    completed_tasks: list[str] = Field(default_factory=list)
    failed_tasks: list[str] = Field(default_factory=list)
    pending_approvals: list[str] = Field(default_factory=list)
    execution_history: list[str] = Field(default_factory=list)
    known_risks: list[str] = Field(default_factory=list)
    current_context_summary: str = ""
    open_questions: list[str] = Field(default_factory=list)
    stop_conditions: StopConditionStatus = Field(default_factory=StopConditionStatus)
    budgets: LoopBudgets = Field(default_factory=LoopBudgets)
    iteration: int = 0
    created_at: datetime = Field(default_factory=utc_now)
    updated_at: datetime = Field(default_factory=utc_now)

    def record(self, message: str) -> None:
        self.execution_history.append(message)
        self.updated_at = utc_now()
