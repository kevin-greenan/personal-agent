from __future__ import annotations

import json
from pathlib import Path


class RollbackPlanner:
    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()

    def create_plan(self, run_dir: Path) -> str:
        if not run_dir.exists():
            raise FileNotFoundError(f"Run not found: {run_dir}")

        lines = [
            "# Rollback guidance",
            "",
            f"Run: `{run_dir.name}`",
            "",
            "This is a guidance document only. No files were reverted automatically.",
            "",
        ]
        changed_files = self._changed_files(run_dir)
        shell_commands = self._shell_commands(run_dir)

        lines.extend(["## Changed files", ""])
        if changed_files:
            for path in changed_files:
                lines.append(f"- `{path}`")
        else:
            lines.append("- No file writes found in run artifacts.")
        lines.append("")

        lines.extend(["## Recommended rollback path", ""])
        if changed_files:
            lines.append("1. Review the saved diff artifacts before reverting:")
            for diff_path in self._diff_paths(run_dir):
                lines.append(f"   - `{diff_path.relative_to(run_dir)}`")
            lines.append("2. If this workspace is in git and these changes are uncommitted, use git to inspect and selectively restore the listed paths.")
            lines.append("3. If the files are not tracked by git, use the saved diffs and execution batch artifacts to manually restore the prior content.")
            lines.append("4. Run verification after rollback.")
        else:
            lines.append("1. No file rollback appears necessary from the recorded artifacts.")
            lines.append("2. Check command side effects below before marking the run resolved.")
        lines.append("")

        lines.extend(["## Shell side effects", ""])
        if shell_commands:
            for command in shell_commands:
                lines.append(f"- `{command}`")
            lines.append("")
            lines.append("Shell commands may have external or generated-file side effects. Inspect their recorded output before deleting or reverting anything.")
        else:
            lines.append("- No shell commands found in run artifacts.")
        lines.append("")

        lines.extend(["## Verification", "", "After rollback, run the normal verifier:", "", "```bash", "pa verify --run", "```", ""])
        return "\n".join(lines)

    def _changed_files(self, run_dir: Path) -> list[str]:
        files: set[str] = set()
        for batch_path in self._batch_paths(run_dir):
            try:
                payload = json.loads(batch_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            for write in payload.get("file_writes", []):
                path = write.get("path")
                if path:
                    files.add(str(path))
                for expected in write.get("expected_files_changed", []):
                    files.add(str(expected))
        return sorted(files)

    def _shell_commands(self, run_dir: Path) -> list[str]:
        commands: list[str] = []
        for batch_path in self._batch_paths(run_dir):
            try:
                payload = json.loads(batch_path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError):
                continue
            commands.extend(str(item.get("command")) for item in payload.get("shell_commands", []) if item.get("command"))
        return commands

    def _batch_paths(self, run_dir: Path) -> list[Path]:
        paths = list(run_dir.glob("execution_batch.json"))
        paths.extend(sorted(run_dir.glob("iterations/*/execution_batch.json")))
        return paths

    def _diff_paths(self, run_dir: Path) -> list[Path]:
        paths = list(run_dir.glob("patch.diff"))
        paths.extend(sorted(run_dir.glob("iterations/*/patch.diff")))
        return paths
