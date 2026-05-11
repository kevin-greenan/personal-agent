from __future__ import annotations

import json
from datetime import datetime, timezone

from pa.memory.store import ProjectMemoryStore


class MemorySummarizer:
    def __init__(self, memory: ProjectMemoryStore):
        self.memory = memory

    def summarize(self) -> str:
        self.memory.init()
        context = self.memory.load_project_context()
        history = self._recent_history(limit=12)
        decisions = self._tail_text("decisions.md", max_chars=1600)
        loop_summaries = self._tail_text("loop_summaries.md", max_chars=1600)

        lines = [
            "# Compressed project context",
            "",
            f"Updated: {datetime.now(timezone.utc).isoformat()}",
            "",
            "## Project",
            "",
        ]
        if context is None:
            lines.append("No saved project context. Run `pa inspect`.")
        else:
            lines.extend(
                [
                    f"- Name: {context.name}",
                    f"- Workspace: {context.workspace}",
                    f"- Languages: {', '.join(context.detected_languages) or 'unknown'}",
                    f"- Frameworks/tools: {', '.join(context.detected_frameworks) or 'unknown'}",
                    f"- Package managers: {', '.join(context.package_managers) or 'unknown'}",
                    f"- Commands: {', '.join(f'{command.name}={command.command}' for command in context.commands) or 'none'}",
                    f"- Key files: {', '.join(context.key_files[:12]) or 'none'}",
                ]
            )
        lines.extend(["", "## Recent history", ""])
        if history:
            lines.extend(f"- {item}" for item in history)
        else:
            lines.append("- No history yet.")
        lines.extend(["", "## Decisions", "", decisions or "No decisions recorded yet."])
        lines.extend(["", "## Loop summaries", "", loop_summaries or "No loop summaries recorded yet."])
        lines.extend(
            [
                "",
                "## Working guidance",
                "",
                "- Keep execution explicit and approval-gated.",
                "- Prefer `pa verify --run` after code changes.",
                "- Use resumable loop checkpoints for bounded work.",
            ]
        )
        summary = "\n".join(lines).rstrip() + "\n"
        self.memory.save_compressed_context(summary)
        self.memory.append_history({"event": "memory.summarized", "path": str(self.memory.compressed_context_path)})
        return summary

    def _recent_history(self, limit: int) -> list[str]:
        path = self.memory.pa_dir / "history.jsonl"
        if not path.exists():
            return []
        items = []
        for line in path.read_text(encoding="utf-8").splitlines()[-limit:]:
            try:
                payload = json.loads(line)
            except json.JSONDecodeError:
                continue
            event = payload.get("event", "event")
            timestamp = payload.get("timestamp", "unknown time")
            run_id = payload.get("run_id")
            suffix = f" (run {run_id})" if run_id else ""
            items.append(f"{timestamp}: {event}{suffix}")
        return items

    def _tail_text(self, filename: str, max_chars: int) -> str:
        path = self.memory.pa_dir / filename
        if not path.exists():
            return ""
        text = path.read_text(encoding="utf-8").strip()
        lines = text.splitlines()
        if lines and lines[0].startswith("# "):
            text = "\n".join(lines[1:]).strip()
        if len(text) <= max_chars:
            return text
        return text[-max_chars:]
