from __future__ import annotations

from typing import Optional

from pa.memory.store import ProjectMemoryStore


VALID_MEMORY_KINDS = {"decision", "style", "command", "note", "run"}


def remember(memory: ProjectMemoryStore, kind: str, title: str, body: str = "", run_id: Optional[str] = None) -> str:
    memory.init()
    normalized = kind.strip().lower()
    clean_title = title.strip()
    clean_body = body.strip()
    if normalized not in VALID_MEMORY_KINDS:
        choices = ", ".join(sorted(VALID_MEMORY_KINDS))
        raise ValueError(f"Unknown memory kind `{kind}`. Use one of: {choices}.")
    if not clean_title:
        raise ValueError("Provide a title, rule, command, or run id to remember.")

    if normalized == "decision":
        if not clean_body:
            raise ValueError("Decision memory requires --body with the rationale.")
        memory.append_decision(clean_title, clean_body)
        memory.append_history({"event": "memory.curated", "kind": normalized, "title": clean_title})
        return f"Remembered decision: {clean_title}"

    if normalized == "style":
        memory.append_style_rule(clean_title, clean_body)
        memory.append_history({"event": "memory.curated", "kind": normalized, "title": clean_title})
        return f"Remembered style rule: {clean_title}"

    if normalized == "command":
        label = clean_title
        command = clean_body or clean_title
        if not clean_body:
            label = "Command"
        memory.append_known_command(label, command)
        memory.append_history({"event": "memory.curated", "kind": normalized, "title": label, "command": command})
        return f"Remembered command: {command}"

    if normalized == "note":
        memory.append_note(clean_title, clean_body or "No details recorded.")
        memory.append_history({"event": "memory.curated", "kind": normalized, "title": clean_title})
        return f"Remembered note: {clean_title}"

    selected_run_id = (run_id or clean_title).strip()
    summary = clean_body
    if not summary:
        summary_path = memory.runs_dir / selected_run_id / "summary.md"
        if not summary_path.exists():
            raise ValueError(f"No summary found for run `{selected_run_id}` at {summary_path}.")
        summary = summary_path.read_text(encoding="utf-8").strip()
    memory.append_loop_summary(selected_run_id, summary)
    memory.append_history({"event": "memory.curated", "kind": normalized, "run_id": selected_run_id})
    return f"Remembered run summary: {selected_run_id}"
