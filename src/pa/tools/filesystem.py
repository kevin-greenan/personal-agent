from __future__ import annotations

from pathlib import Path

from pa.safety.policy import SafetyPolicy
from pa.tools.base import ToolResult


class FilesystemTool:
    def __init__(self, policy: SafetyPolicy):
        self.policy = policy

    def list_dir(self, path: Path) -> ToolResult:
        decision = self.policy.check_read(path)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason)
        try:
            entries = sorted(p.name for p in path.iterdir())
            return ToolResult(ok=True, output="\n".join(entries))
        except OSError as exc:
            return ToolResult(ok=False, error=str(exc))

    def read_text(self, path: Path) -> ToolResult:
        decision = self.policy.check_read(path)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason)
        try:
            return ToolResult(ok=True, output=path.read_text(encoding="utf-8"))
        except OSError as exc:
            return ToolResult(ok=False, error=str(exc))

    def write_text(self, path: Path, content: str, approved: bool = False) -> ToolResult:
        decision = self.policy.check_write(path, approved=approved)
        if not decision.allowed:
            return ToolResult(ok=False, error=decision.reason, metadata={"requires_approval": decision.requires_approval})
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
            return ToolResult(ok=True, output=f"Wrote {path}")
        except OSError as exc:
            return ToolResult(ok=False, error=str(exc))
