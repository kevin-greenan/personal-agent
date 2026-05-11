from __future__ import annotations

import difflib
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from pa.safety.policy import SafetyPolicy
from pa.tools.base import ToolResult


class PatchProposal(BaseModel):
    target_path: str
    relative_path: str
    before: str
    after: str
    diff: str
    is_new_file: bool = False
    approved: bool = False


class PatchBatchProposal(BaseModel):
    proposals: list[PatchProposal] = Field(default_factory=list)

    @property
    def combined_diff(self) -> str:
        return "\n".join(proposal.diff for proposal in self.proposals if proposal.diff)


class PatchTool:
    def __init__(self, policy: SafetyPolicy):
        self.policy = policy

    def propose_write(self, path: Path, content: str) -> tuple[Optional[PatchProposal], ToolResult]:
        target = path.resolve()
        if not self.policy.is_inside_workspace(target):
            return None, ToolResult(ok=False, error="Patch target is outside the active workspace.")

        before = ""
        is_new_file = not target.exists()
        if target.exists():
            read_decision = self.policy.check_read(target)
            if not read_decision.allowed:
                return None, ToolResult(ok=False, error=read_decision.reason)
            try:
                before = target.read_text(encoding="utf-8")
            except OSError as exc:
                return None, ToolResult(ok=False, error=str(exc))

        relative = str(target.relative_to(self.policy.workspace))
        diff = "".join(
            difflib.unified_diff(
                before.splitlines(keepends=True),
                content.splitlines(keepends=True),
                fromfile=f"a/{relative}",
                tofile=f"b/{relative}",
            )
        )
        proposal = PatchProposal(
            target_path=str(target),
            relative_path=relative,
            before=before,
            after=content,
            diff=diff,
            is_new_file=is_new_file,
        )
        return proposal, ToolResult(ok=True, output=diff)

    def apply(self, proposal: PatchProposal, approved: bool = False) -> ToolResult:
        target = Path(proposal.target_path).resolve()
        decision = self.policy.check_write(target, approved=approved)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason, metadata={"requires_approval": decision.requires_approval})
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(proposal.after, encoding="utf-8")
            return ToolResult(ok=True, output=f"Applied patch to {proposal.relative_path}")
        except OSError as exc:
            return ToolResult(ok=False, error=str(exc))

    def propose_batch(self, writes: list[tuple[Path, str]]) -> tuple[Optional[PatchBatchProposal], ToolResult]:
        proposals: list[PatchProposal] = []
        for path, content in writes:
            proposal, result = self.propose_write(path, content)
            if not result.ok or proposal is None:
                return None, ToolResult(ok=False, error=result.error, metadata={"path": str(path)})
            proposals.append(proposal)
        batch = PatchBatchProposal(proposals=proposals)
        return batch, ToolResult(ok=True, output=batch.combined_diff)

    def apply_batch(self, batch: PatchBatchProposal, approved: bool = False) -> ToolResult:
        applied: list[str] = []
        for proposal in batch.proposals:
            result = self.apply(proposal, approved=approved)
            if not result.ok:
                return ToolResult(ok=False, error=result.error, output="\n".join(applied), metadata=result.metadata)
            applied.append(result.output)
        return ToolResult(ok=True, output="\n".join(applied), metadata={"count": len(applied)})
