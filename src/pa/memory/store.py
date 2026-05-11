from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pa.project.inspect import ProjectContext


class ProjectMemoryStore:
    def __init__(self, workspace: Path, pa_dir_name: str = ".pa"):
        self.workspace = workspace.resolve()
        self.pa_dir = self.workspace / pa_dir_name
        self.runs_dir = self.pa_dir / "runs"
        self.project_context_path = self.pa_dir / "project_context.json"
        self.compressed_context_path = self.pa_dir / "context_summary.md"

    def init(self) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        self.runs_dir.mkdir(parents=True, exist_ok=True)
        self._write_if_missing(
            self.pa_dir / "project.json",
            json.dumps(
                {
                    "name": self.workspace.name,
                    "created_at": datetime.now(timezone.utc).isoformat(),
                    "version": 1,
                },
                indent=2,
            )
            + "\n",
        )
        self._write_if_missing(self.pa_dir / "memory.md", f"# Project memory: {self.workspace.name}\n\n")
        self._write_if_missing(self.pa_dir / "architecture.md", "# Architecture notes\n\n")
        self._write_if_missing(self.pa_dir / "decisions.md", "# Decisions\n\n")
        self._write_if_missing(self.pa_dir / "loop_summaries.md", "# Loop summaries\n\n")
        self._write_if_missing(self.compressed_context_path, "# Compressed project context\n\nRun `pa summarize` to update this file.\n")
        self._write_if_missing(self.pa_dir / "history.jsonl", "")

    def save_project_context(self, context: ProjectContext) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        self.project_context_path.write_text(context.model_dump_json(indent=2) + "\n", encoding="utf-8")

    def load_project_context(self) -> Optional[ProjectContext]:
        if not self.project_context_path.exists():
            return None
        try:
            return ProjectContext.model_validate_json(self.project_context_path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None

    def exists(self) -> bool:
        return self.pa_dir.exists()

    def context_summary(self) -> str:
        parts = [f"Workspace: {self.workspace}"]
        for filename in ("AGENTS.md", "README.md", "pyproject.toml"):
            path = self.workspace / filename
            if path.exists():
                parts.append(f"{filename}: present")
        memory = self.pa_dir / "memory.md"
        if memory.exists():
            text = memory.read_text(encoding="utf-8").strip()
            if text:
                parts.append(f"Memory excerpt:\n{text[:1200]}")
        project_context = self.load_project_context()
        if project_context is not None:
            parts.append(f"Project context:\n{project_context.brief()}")
        compressed = self.load_compressed_context()
        if compressed:
            parts.append(f"Compressed context:\n{compressed[:1800]}")
        return "\n".join(parts)

    def append_history(self, event: dict) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        payload = {"timestamp": datetime.now(timezone.utc).isoformat(), **event}
        with (self.pa_dir / "history.jsonl").open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload) + "\n")

    def append_decision(self, title: str, rationale: str) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat()
        with (self.pa_dir / "decisions.md").open("a", encoding="utf-8") as handle:
            handle.write(f"## {timestamp} - {title}\n\n{rationale}\n\n")

    def append_note(self, title: str, body: str) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat()
        with (self.pa_dir / "memory.md").open("a", encoding="utf-8") as handle:
            handle.write(f"## {timestamp} - {title}\n\n{body}\n\n")

    def append_style_rule(self, rule: str, rationale: str = "") -> None:
        body = rationale.strip() or "No rationale recorded."
        self.append_note(f"Style rule: {rule}", body)

    def append_known_command(self, label: str, command: str, notes: str = "") -> None:
        body = f"Command: `{command}`"
        if notes.strip():
            body += f"\n\n{notes.strip()}"
        self.append_note(f"Known command: {label}", body)

    def append_loop_summary(self, run_id: str, summary: str) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now(timezone.utc).isoformat()
        with (self.pa_dir / "loop_summaries.md").open("a", encoding="utf-8") as handle:
            handle.write(f"## {timestamp} - {run_id}\n\n{summary}\n\n")

    def save_compressed_context(self, summary: str) -> None:
        self.pa_dir.mkdir(parents=True, exist_ok=True)
        self.compressed_context_path.write_text(summary, encoding="utf-8")

    def load_compressed_context(self) -> str:
        if not self.compressed_context_path.exists():
            return ""
        return self.compressed_context_path.read_text(encoding="utf-8").strip()

    @staticmethod
    def _write_if_missing(path: Path, content: str) -> None:
        if not path.exists():
            path.write_text(content, encoding="utf-8")
