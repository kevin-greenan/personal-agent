from __future__ import annotations

import shlex
from pathlib import Path

from pydantic import BaseModel


class SafetyDecision(BaseModel):
    allowed: bool
    requires_approval: bool = False
    reason: str


class SafetyPolicy:
    destructive_commands = {"rm", "rmdir", "mv", "dd", "chmod", "chown", "truncate"}
    network_commands = {"curl", "wget", "ssh", "scp", "rsync", "git"}

    def __init__(
        self,
        workspace: Path,
        read_only: bool = True,
        approval_required: bool = True,
        network_enabled: bool = False,
        allowlisted_commands: tuple[str, ...] = (),
    ):
        self.workspace = workspace.resolve()
        self.read_only = read_only
        self.approval_required = approval_required
        self.network_enabled = network_enabled
        self.allowlisted_commands = allowlisted_commands

    def is_inside_workspace(self, path: Path) -> bool:
        try:
            path.resolve().relative_to(self.workspace)
            return True
        except ValueError:
            return False

    def check_read(self, path: Path) -> SafetyDecision:
        if not self.is_inside_workspace(path):
            return SafetyDecision(allowed=False, reason="Path is outside the active workspace.")
        return SafetyDecision(allowed=True, reason="Read is allowed.")

    def check_write(self, path: Path, approved: bool = False) -> SafetyDecision:
        if not self.is_inside_workspace(path):
            return SafetyDecision(allowed=False, reason="Writes outside the active workspace are blocked.")
        if self.read_only and not approved:
            return SafetyDecision(allowed=False, requires_approval=True, reason="Writes require explicit non-read-only mode.")
        if self.approval_required and not approved:
            return SafetyDecision(allowed=False, requires_approval=True, reason="Write requires human approval.")
        return SafetyDecision(allowed=True, reason="Write is allowed.")

    def check_shell(self, command: str, approved: bool = False) -> SafetyDecision:
        stripped = command.strip()
        if not stripped:
            return SafetyDecision(allowed=False, reason="Empty shell command is blocked.")
        try:
            parts = shlex.split(stripped)
        except ValueError as exc:
            return SafetyDecision(allowed=False, reason=f"Invalid shell command: {exc}")
        executable = parts[0]
        if executable == "sudo":
            return SafetyDecision(allowed=False, reason="sudo is never allowed.")
        if executable in self.destructive_commands:
            return SafetyDecision(allowed=False, requires_approval=True, reason="Destructive command is blocked by this policy.")
        if executable in self.network_commands and not self.network_enabled:
            if stripped.startswith(("git status", "git diff", "git log")):
                pass
            else:
                return SafetyDecision(allowed=False, requires_approval=True, reason="Network-capable command is blocked while network is disabled.")
        if any(stripped == allowed or stripped.startswith(f"{allowed} ") for allowed in self.allowlisted_commands):
            return SafetyDecision(allowed=True, reason="Command is allowlisted.")
        if self.approval_required and not approved:
            return SafetyDecision(allowed=False, requires_approval=True, reason="Shell command requires human approval.")
        return SafetyDecision(allowed=True, reason="Shell command is allowed.")
