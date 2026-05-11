from __future__ import annotations

import subprocess
import os
from pathlib import Path

from pa.safety.policy import SafetyPolicy
from pa.safety.redaction import redact
from pa.tools.base import ToolResult


class ShellTool:
    def __init__(self, policy: SafetyPolicy, cwd: Path):
        self.policy = policy
        self.cwd = cwd

    def run(self, command: str, timeout: int = 30, approved: bool = False) -> ToolResult:
        decision = self.policy.check_shell(command, approved=approved)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason, metadata={"requires_approval": decision.requires_approval})
        env = os.environ.copy()
        local_bin = self.cwd / ".venv" / "bin"
        if local_bin.is_dir():
            env["PATH"] = f"{local_bin}{os.pathsep}{env.get('PATH', '')}"
        completed = subprocess.run(command, cwd=self.cwd, shell=True, text=True, capture_output=True, timeout=timeout, env=env)
        return ToolResult(
            ok=completed.returncode == 0,
            output=redact(completed.stdout),
            error=redact(completed.stderr),
            metadata={"returncode": completed.returncode},
        )
