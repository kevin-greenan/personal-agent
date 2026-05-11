from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class ReviewReport(BaseModel):
    workspace: str
    is_git_repo: bool
    changed_files: list[str] = Field(default_factory=list)
    risks: list[str] = Field(default_factory=list)
    suggested_verification: list[str] = Field(default_factory=list)
    summary: str = ""


class Reviewer:
    """Critiques current workspace changes and suggests verification."""

    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()

    def review(self) -> ReviewReport:
        status = self._run_git(["git", "status", "--short"])
        if status is None:
            return ReviewReport(
                workspace=str(self.workspace),
                is_git_repo=False,
                risks=["Workspace is not a git repository; rollback awareness is limited."],
                suggested_verification=["pa verify --run"],
                summary="No git metadata is available for change review.",
            )
        changed = [line[3:] if len(line) > 3 else line for line in status.splitlines() if line.strip()]
        risks = []
        if not changed:
            risks.append("No git changes detected.")
        if any(path.startswith(".pa/") for path in changed):
            risks.append("Runtime artifacts under .pa are changed; these are usually not source changes.")
        if any(path.endswith(("policy.py", "shell.py", "patch.py")) for path in changed):
            risks.append("Safety-critical code changed; run focused safety tests.")
        suggested = ["pa verify --run"]
        if any(path.startswith("tests/") or path.startswith("src/pa/safety") for path in changed):
            suggested.append("pytest tests/test_safety.py tests/test_patch_tool.py")
        return ReviewReport(
            workspace=str(self.workspace),
            is_git_repo=True,
            changed_files=changed,
            risks=risks,
            suggested_verification=suggested,
            summary=f"{len(changed)} changed file(s) detected." if changed else "Working tree appears clean.",
        )

    def _run_git(self, command: list[str]) -> Optional[str]:
        completed = subprocess.run(command, cwd=self.workspace, text=True, capture_output=True)
        if completed.returncode != 0:
            return None
        return completed.stdout
