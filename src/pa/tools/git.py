from __future__ import annotations

from pa.tools.base import ToolResult
from pa.tools.shell import ShellTool


class GitTool:
    def __init__(self, shell: ShellTool):
        self.shell = shell

    def status(self) -> ToolResult:
        return self.shell.run("git status --short")

    def diff(self) -> ToolResult:
        return self.shell.run("git diff")

    def log(self, limit: int = 5) -> ToolResult:
        return self.shell.run(f"git log --oneline -{limit}")
