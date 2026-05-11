from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pa.memory.store import ProjectMemoryStore
from pa.models.base import ModelMessage, ModelProvider, ModelRequest


class Answerer:
    def __init__(self, memory: ProjectMemoryStore, model: Optional[ModelProvider] = None):
        self.memory = memory
        self.model = model

    def answer(self, question: str, use_model: bool = False) -> str:
        if not self.memory.exists():
            return "Project memory is not initialized. Run `pa init` or `pa inspect` first."
        context = self.memory.load_project_context()
        lowered = question.lower()
        if use_model and self.model is not None:
            try:
                return self._model_answer(question)
            except Exception as exc:
                return f"{self._local_answer(question)}\n\nModel note: Ollama answer failed, so I used local synthesis. Error: {exc}"
        if any(term in lowered for term in ("implemented", "progress", "coming along", "where are we", "done so far", "built so far")):
            return self.progress_summary(question)
        if any(term in lowered for term in ("risk", "risks", "concern", "concerns")):
            return self.risk_summary(question)
        if any(term in lowered for term in ("verify", "test", "tests", "command", "commands")):
            return self.verification_summary(question)
        if context is not None:
            return self.project_summary(question)
        return self._local_answer(question)

    def progress_summary(self, question: str) -> str:
        context = self.memory.load_project_context()
        commands = context.commands if context else []
        frameworks = ", ".join(context.detected_frameworks) if context and context.detected_frameworks else "unknown"
        languages = ", ".join(context.detected_languages) if context and context.detected_languages else "unknown"
        command_text = ", ".join(f"{command.name}=`{command.command}`" for command in commands) or "none discovered"
        return "\n".join(
            [
                "# Project progress",
                "",
                f"Question: {question}",
                "",
                "Short version: the runtime has moved past a static scaffold. It can inspect a project, plan work, propose approved patches, ask a local model to invent structured execution batches, run approved verification commands, continue through bounded approval-gated loop iterations, keep run artifacts, and provide a terminal panel interface.",
                "",
                "Implemented:",
                "- Python CLI package with Typer and Pydantic models.",
                "- Project memory under `.pa/` with history, decisions, loop summaries, and saved project context.",
                "- `pa inspect` for language/tooling/key-file detection.",
                "- `pa plan` with deterministic fallback planning and optional Ollama notes.",
                "- `pa do` for approval-gated file patches, including model-assisted patch content.",
                "- `pa verify` for command discovery plus approved execution via `--run`.",
                "- `pa loop` checkpoints, resume support, one approved verifier execution step, explicit approved file/shell execution batches, model-proposed execution batches via `--auto --use-model`, and bounded continuation via `--continue`.",
                "- Continuation can run verification after each batch with `--verify-each` and feed observations into replanning.",
                "- Proposed actions include rationale/risk/expected outcome fields, and `--approve-only` can execute selected targets while recording denied ones.",
                "- `pa repl` can inspect run artifacts with `runs` and `show latest`.",
                "- `pa review` for workspace risk review.",
                "- `pa repl` terminal panel UI with file tree, history/output, stats, slash commands, and scrolling.",
                "- Disabled-by-default cloud model and browser/research adapter boundaries.",
                "",
                "Current project context:",
                f"- Languages: {languages}",
                f"- Frameworks/tools: {frameworks}",
                f"- Verification commands: {command_text}",
                "",
                "Next useful work:",
                "- Add interactive approve/deny controls inside the curses UI.",
                "- Add source extraction and citation tracking for local/browser research.",
                "- Add long-running background task scheduling.",
            ]
        )

    def risk_summary(self, question: str) -> str:
        context = self.memory.load_project_context()
        risks = [
            "Loop execution is still intentionally bounded: it can invent structured batches with a model, but only within explicit budgets and approval gates.",
            "The workspace is not currently a git repository, so rollback awareness is limited until git is initialized.",
            "Model-assisted file proposals are full replacement content and still need more structured patch generation.",
            "The curses UI can inspect run approvals and diffs, while approve/deny execution still happens through CLI flags.",
        ]
        if context is not None and not context.commands:
            risks.append("No verification commands were discovered for this project context.")
        return "\n".join(["# Risk summary", "", f"Question: {question}", "", *[f"- {risk}" for risk in risks]])

    def verification_summary(self, question: str) -> str:
        context = self.memory.load_project_context()
        lines = ["# Verification", "", f"Question: {question}", ""]
        if context and context.commands:
            lines.append("Discovered commands:")
            lines.extend(f"- `{command.command}` from {command.source}" for command in context.commands)
            lines.extend(["", "Use:", "", "```bash", "pa verify --run", "pa verify --run --yes", "```"])
        else:
            lines.append("No verification commands are saved yet. Run `pa inspect` or `pa verify` to discover them.")
        return "\n".join(lines)

    def project_summary(self, question: str) -> str:
        context = self.memory.load_project_context()
        if context is None:
            return self._local_answer(question)
        lines = [
            "# Project answer",
            "",
            f"Question: {question}",
            "",
            f"This is `{context.name}`, a local-first personal agent runtime. It is currently a Python CLI project using {', '.join(context.detected_frameworks) or 'detected Python tooling'}.",
            "",
            "What the project can do now:",
            "- Inspect and summarize project structure.",
            "- Maintain local `.pa` memory and run artifacts.",
            "- Create plans and dry-run loop checkpoints.",
            "- Execute explicit approved loop batches.",
            "- Apply explicit approved file patches.",
            "- Discover and run approved verification commands.",
            "- Provide an interactive terminal panel UI.",
            "",
            "Useful next command:",
            "- `pa ask \"what are the risks right now?\"`",
            "- `pa verify --run --yes`",
            "- `pa review`",
        ]
        return "\n".join(lines)

    def _local_answer(self, question: str) -> str:
        return "\n".join(
            [
                "# Project answer",
                "",
                f"Question: {question}",
                "",
                "I can answer from local project memory and inspection data. Run `pa inspect` if this answer feels thin.",
                "",
                self.memory.context_summary(),
            ]
        )

    def _model_answer(self, question: str) -> str:
        if self.model is None:
            return self._local_answer(question)
        prompt = f"""Answer the user's question about this local project.

Use only the context below. Be concise, specific, and mention uncertainty when context is thin.

Question:
{question}

Context:
{self.memory.context_summary()}

Current UTC time:
{datetime.now(timezone.utc).isoformat()}
"""
        response = self.model.generate(
            ModelRequest(
                messages=[
                    ModelMessage(role="system", content="You answer questions about a local project using provided context. Do not claim to inspect files not in context."),
                    ModelMessage(role="user", content=prompt),
                ],
                temperature=0.1,
            )
        )
        return response.content.strip()
