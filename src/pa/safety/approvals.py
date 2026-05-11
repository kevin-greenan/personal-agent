from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional
from uuid import uuid4

from pydantic import BaseModel, Field


def utc_now() -> datetime:
    return datetime.now(timezone.utc)


class ApprovalRequest(BaseModel):
    action_id: str = ""
    action: str
    reason: str
    risk: str
    target: Optional[str] = None
    expected_outcome: str = ""
    success_criteria: str = ""


class ApprovalResult(BaseModel):
    approved: bool
    approver: str = "human"
    note: str = ""
    approved_targets: list[str] = Field(default_factory=list)
    denied_targets: list[str] = Field(default_factory=list)
    decided_at: datetime = Field(default_factory=utc_now)


class ApprovalSession(BaseModel):
    """A reviewable set of approval requests for one bounded operation."""

    id: str = Field(default_factory=lambda: uuid4().hex[:12])
    title: str
    requests: list[ApprovalRequest] = Field(default_factory=list)
    result: Optional[ApprovalResult] = None
    edit_history: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=utc_now)

    @property
    def approved(self) -> bool:
        return bool(self.result and self.result.approved)

    def decide(
        self,
        approved: bool,
        approver: str = "human",
        note: str = "",
        approved_targets: Optional[list[str]] = None,
    ) -> ApprovalResult:
        all_targets = [request.target or request.action for request in self.requests]
        selected = approved_targets if approved_targets is not None else (all_targets if approved else [])
        denied = [target for target in all_targets if target not in selected]
        self.result = ApprovalResult(
            approved=approved,
            approver=approver,
            note=note,
            approved_targets=selected,
            denied_targets=denied,
        )
        return self.result

    def write(self, path: Path) -> None:
        path.write_text(self.model_dump_json(indent=2) + "\n", encoding="utf-8")

    def record_edit(self, description: str) -> None:
        self.edit_history.append(description)
