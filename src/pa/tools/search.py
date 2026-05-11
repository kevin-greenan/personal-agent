from __future__ import annotations

import os
import subprocess
from pathlib import Path

from pa.safety.policy import SafetyPolicy
from pa.tools.base import ToolResult


class SearchTool:
    def __init__(self, policy: SafetyPolicy, cwd: Path):
        self.policy = policy
        self.cwd = cwd

    def search(self, query: str) -> ToolResult:
        decision = self.policy.check_read(self.cwd)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason)
        try:
            completed = subprocess.run(["rg", query], cwd=self.cwd, text=True, capture_output=True, timeout=20)
            if completed.returncode in (0, 1):
                return ToolResult(ok=True, output=completed.stdout)
            return ToolResult(ok=False, error=completed.stderr)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            matches: list[str] = []
            for root, dirs, files in os.walk(self.cwd):
                dirs[:] = [d for d in dirs if d not in {".git", ".pa", "__pycache__"}]
                for name in files:
                    path = Path(root) / name
                    try:
                        text = path.read_text(encoding="utf-8")
                    except (UnicodeDecodeError, OSError):
                        continue
                    for line_no, line in enumerate(text.splitlines(), start=1):
                        if query in line:
                            matches.append(f"{path.relative_to(self.cwd)}:{line_no}:{line}")
            return ToolResult(ok=True, output="\n".join(matches))
