from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from pa.agent.state import LoopBudgets
from pa.agent.verifier import VerificationRunResult, Verifier
from pa.memory.store import ProjectMemoryStore
from pa.safety.policy import SafetyPolicy
from pa.tools.base import ToolResult
from pa.tools.patch import PatchBatchProposal, PatchTool
from pa.tools.shell import ShellTool


class FileWriteAction(BaseModel):
    id: str = ""
    path: str
    content: str
    rationale: str = ""
    risk: str = "Modifies a workspace file."
    expected_outcome: str = ""
    expected_files_changed: list[str] = Field(default_factory=list)
    success_criteria: str = ""
    depends_on: list[str] = Field(default_factory=list)

    @field_validator("path")
    @classmethod
    def path_must_be_workspace_relative(cls, value: str) -> str:
        path = Path(value)
        if path.is_absolute() or ".." in path.parts:
            raise ValueError("File write paths must be workspace-relative and cannot contain '..'.")
        return value


class ShellCommandAction(BaseModel):
    id: str = ""
    command: str
    timeout: int = 120
    rationale: str = ""
    risk: str = "Runs a shell command in the workspace."
    expected_outcome: str = ""
    expected_command_output: str = ""
    success_criteria: str = ""
    depends_on: list[str] = Field(default_factory=list)


class ExecutionBatch(BaseModel):
    goal: str
    file_writes: list[FileWriteAction] = Field(default_factory=list)
    shell_commands: list[ShellCommandAction] = Field(default_factory=list)

    @property
    def requires_write(self) -> bool:
        return bool(self.file_writes)

    @property
    def requires_shell(self) -> bool:
        return bool(self.shell_commands)

    @property
    def action_count(self) -> int:
        return len(self.file_writes) + len(self.shell_commands)

    def action_targets(self) -> list[str]:
        return [action.path for action in self.file_writes] + [action.command for action in self.shell_commands]

    def select_targets(self, approved_targets: Optional[set[str]] = None) -> "ExecutionBatch":
        if approved_targets is None:
            return self
        return ExecutionBatch(
            goal=self.goal,
            file_writes=[action for action in self.file_writes if action.path in approved_targets],
            shell_commands=[action for action in self.shell_commands if action.command in approved_targets],
        )


class ExecutionActionResult(BaseModel):
    kind: Literal["file_write", "shell_command"]
    target: str
    ok: bool
    output: str = ""
    error: str = ""
    metadata: dict = Field(default_factory=dict)


class ExecutionBatchResult(BaseModel):
    ok: bool
    results: list[ExecutionActionResult] = Field(default_factory=list)
    error: str = ""


class Executor:
    """Coordinator for approved bounded tool execution."""

    def __init__(self, workspace: Path, memory: ProjectMemoryStore, policy: SafetyPolicy):
        self.workspace = workspace.resolve()
        self.memory = memory
        self.policy = policy

    def run_verifier(self, approved: bool, timeout: int = 120) -> tuple[VerificationRunResult, Path]:
        verifier = Verifier(self.workspace, self.memory)
        plan = verifier.create_plan()
        shell = ShellTool(self.policy, cwd=self.workspace)
        result = verifier.run(plan, shell=shell, approved=approved, timeout=timeout)
        return result, self.memory.runs_dir

    def propose_file_writes(self, batch: ExecutionBatch) -> tuple[Optional[PatchBatchProposal], ToolResult]:
        if not batch.file_writes:
            return PatchBatchProposal(), ToolResult(ok=True)
        patch_tool = PatchTool(self.policy)
        writes = [(self.workspace / action.path, action.content) for action in batch.file_writes]
        return patch_tool.propose_batch(writes)

    def run_batch(
        self,
        batch: ExecutionBatch,
        budgets: LoopBudgets,
        approved: bool,
        patch_batch: Optional[PatchBatchProposal] = None,
        approved_targets: Optional[set[str]] = None,
    ) -> ExecutionBatchResult:
        batch = batch.select_targets(approved_targets)
        if batch.action_count == 0:
            return ExecutionBatchResult(ok=False, error="Execution batch has no actions.")
        if len(batch.file_writes) > budgets.max_file_modifications:
            return ExecutionBatchResult(ok=False, error="File modification budget exceeded.")
        if len(batch.shell_commands) > budgets.max_shell_commands:
            return ExecutionBatchResult(ok=False, error="Shell command budget exceeded.")
        if budgets.dry_run:
            return ExecutionBatchResult(ok=False, error="Execution batch cannot run in dry-run mode.")
        if budgets.approval_required and not approved:
            return ExecutionBatchResult(ok=False, error="Execution batch requires approval.")

        results: list[ExecutionActionResult] = []
        if batch.file_writes:
            if patch_batch is None:
                patch_batch, proposal_result = self.propose_file_writes(batch)
                if not proposal_result.ok or patch_batch is None:
                    return ExecutionBatchResult(ok=False, results=results, error=proposal_result.error)
            patch_tool = PatchTool(self.policy)
            for proposal in patch_batch.proposals:
                apply_result = patch_tool.apply(proposal, approved=approved)
                results.append(
                    ExecutionActionResult(
                        kind="file_write",
                        target=proposal.relative_path,
                        ok=apply_result.ok,
                        output=apply_result.output,
                        error=apply_result.error,
                        metadata=apply_result.metadata,
                    )
                )
                if not apply_result.ok:
                    return ExecutionBatchResult(ok=False, results=results, error=apply_result.error)

        shell = ShellTool(self.policy, cwd=self.workspace)
        for command in batch.shell_commands:
            result = shell.run(command.command, timeout=command.timeout, approved=approved)
            results.append(
                ExecutionActionResult(
                    kind="shell_command",
                    target=command.command,
                    ok=result.ok,
                    output=result.output,
                    error=result.error,
                    metadata=result.metadata,
                )
            )
            if not result.ok:
                return ExecutionBatchResult(ok=False, results=results, error=result.error or result.output)

        return ExecutionBatchResult(ok=True, results=results)
