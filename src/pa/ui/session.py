from __future__ import annotations

import json
import os
import platform
import resource
import shlex
from pathlib import Path
from typing import Iterable, Optional

from pa.agent.answerer import Answerer
from pa.agent.executor import ExecutionBatch, Executor
from pa.agent.loop import LoopEngine
from pa.agent.planner import Planner
from pa.agent.reviewer import Reviewer
from pa.agent.scaffold import ScaffoldPlanner
from pa.agent.state import LoopBudgets, LoopState
from pa.agent.verifier import Verifier
from pa.config import AppConfig
from pa.logging.audit import AuditLogger
from pa.memory.curation import remember as remember_memory
from pa.memory.store import ProjectMemoryStore
from pa.memory.summarizer import MemorySummarizer
from pa.project.inspect import ProjectInspector
from pa.safety.approvals import ApprovalSession
from pa.safety.policy import SafetyPolicy
from pa.tools.patch import PatchTool


class AgentSession:
    ignored_tree_names = {".git", ".pa", ".venv", "__pycache__", ".pytest_cache", "build", "dist", "node_modules"}
    ignored_tree_suffixes = (".egg-info",)

    def __init__(self, config: AppConfig):
        self.config = config
        self.memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)

    def handle(self, command_line: str) -> tuple[str, bool]:
        command_line = command_line.strip()
        if not command_line:
            return "", False
        if command_line.startswith("/"):
            command_line = command_line[1:]
        if command_line in {"exit", "quit", ":q"}:
            return "bye", True
        if command_line == "help":
            return self.help_text(), False
        try:
            parts = shlex.split(command_line)
        except ValueError as exc:
            return f"Could not parse command: {exc}", False
        name = parts[0]
        rest = " ".join(parts[1:])
        if name == "status":
            return self.status(), False
        if name == "inspect":
            return self.inspect(), False
        if name == "ask" and rest:
            return self.ask(rest), False
        if name == "plan" and rest:
            return self.plan(rest), False
        if name == "verify":
            return self.verify(), False
        if name == "review":
            return self.review(), False
        if name == "scaffold" and rest:
            return self.scaffold(rest), False
        if name == "summarize":
            return self.summarize(), False
        if name == "remember" and len(parts) >= 3:
            return self.remember(parts), False
        if name == "loop" and rest:
            return self.loop(rest), False
        if name == "runs":
            return self.runs(), False
        if name == "show" and rest:
            return self.show_run(rest), False
        if name == "approve":
            return self.approve(rest), False
        if name == "deny":
            return self.deny(rest), False
        if name == "edit" and rest:
            return self.edit_pending(rest), False
        if name == "clear":
            return "__clear__", False
        return "Unknown or incomplete command.\nNext safe action: type `help` or `status`.", False

    def help_text(self) -> str:
        return "\n".join(
            [
                "Commands:",
                "Read: status, inspect, ask <question>, review",
                "Plan: plan <goal>, verify, scaffold <goal>, loop <goal>",
                "Memory: summarize, remember <decision|style|command|note|run> <title> [body]",
                "Runs: runs, show latest|<run_id>",
                "Approvals: approve [latest|<run_id>] [target...], deny [latest|<run_id>]",
                "Edit pending: edit latest path <old> <new>; edit latest content <path> <content>; edit latest timeout <command> <seconds>",
                "Session: clear, exit, quit",
                "",
                "Slash aliases work too, for example /status.",
                "Keys: F5 approves latest, F6 denies latest, PageUp/PageDown scroll history, Up/Down recall commands, Ctrl+C exits.",
            ]
        )

    def status(self) -> str:
        payload = {
            "workspace": str(self.config.workspace),
            "memory_initialized": self.memory.exists(),
            "pa_dir": str(self.memory.pa_dir),
            "project_context": str(self.memory.project_context_path) if self.memory.project_context_path.exists() else None,
            "mode": "read-only",
            "approval_required": self.config.approval_required,
            "network_enabled": self.config.network_enabled,
            "model_provider": "ollama",
            "ollama_base_url": self.config.ollama_base_url,
            "ollama_model": self.config.ollama_model,
            "config_sources": self.config.config_sources,
        }
        return json.dumps(payload, indent=2)

    def inspect(self) -> str:
        if not self.memory.exists():
            self.memory.init()
        context = ProjectInspector(self.config.workspace).inspect()
        self.memory.save_project_context(context)
        self.memory.append_history({"event": "project.inspected", "languages": context.detected_languages, "frameworks": context.detected_frameworks})
        return f"{context.brief()}\nSaved project context to {self.memory.project_context_path}"

    def ask(self, question: str) -> str:
        return Answerer(self.memory).answer(question)

    def progress_summary(self, question: str) -> str:
        return Answerer(self.memory).progress_summary(question)

    def plan(self, goal: str) -> str:
        if not self.memory.exists():
            self.memory.init()
        execution_plan = Planner().create_plan(goal, self.memory.context_summary())
        return execution_plan.model_dump_json(indent=2)

    def verify(self) -> str:
        if not self.memory.exists():
            self.memory.init()
        state = LoopState(goal="verify project")
        run_dir = self.memory.runs_dir / state.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        audit = AuditLogger(run_dir / "audit_log.json")
        audit.record("verify.dry_run.start", {"workspace": str(self.config.workspace), "source": "repl"})
        verification_plan = Verifier(self.config.workspace, self.memory).create_plan()
        (run_dir / "verification_plan.json").write_text(verification_plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
        state.record("Created dry-run verification plan.")
        state.stop_conditions.completed = True
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("verify.dry_run.complete", {"run_id": state.run_id, "command_count": len(verification_plan.commands)})
        lines = ["Discovered verification commands:"]
        if verification_plan.commands:
            lines.extend(f"- {command.name}: {command.command} ({command.source})" for command in verification_plan.commands)
        else:
            lines.append("- none")
        lines.extend(f"Note: {note}" for note in verification_plan.notes)
        lines.append(f"Verification plan written to {run_dir / 'verification_plan.json'}")
        return "\n".join(lines)

    def review(self) -> str:
        return Reviewer(self.config.workspace).review().model_dump_json(indent=2)

    def summarize(self) -> str:
        summary = MemorySummarizer(self.memory).summarize()
        return f"Updated compressed context at {self.memory.compressed_context_path}\n\n{summary}"

    def remember(self, parts: list[str]) -> str:
        kind = parts[1]
        title = parts[2]
        body = " ".join(parts[3:])
        try:
            return remember_memory(self.memory, kind, title, body=body)
        except ValueError as exc:
            return str(exc)

    def scaffold(self, goal: str) -> str:
        if not self.memory.exists():
            self.memory.init()
        plan = ScaffoldPlanner().create(goal, self.config.workspace)
        existing = [file.path for file in plan.files if (self.config.workspace / file.path).exists()]
        if existing:
            lines = ["Scaffold would modify existing files, so the UI preview is blocked.", ""]
            lines.extend(f"- {path}" for path in existing)
            lines.extend(["", "Use `pa scaffold ... --allow-overwrite --dry-run` from the CLI if you want to inspect the overwrite diff."])
            return "\n".join(lines)
        patch_tool = PatchTool(SafetyPolicy(self.config.workspace))
        batch, result = patch_tool.propose_batch([(self.config.workspace / file.path, file.content) for file in plan.files])
        if not result.ok or batch is None:
            return f"Scaffold proposal failed: {result.error}"
        lines = [f"Scaffold dry-run: {plan.template} for {plan.project_name}", ""]
        lines.extend(f"- {file.path}: {file.purpose}" for file in plan.files)
        lines.extend(["", batch.combined_diff or "(no changes)", "", "Use `pa scaffold ... --apply` from the CLI to apply this batch."])
        return "\n".join(lines)

    def loop(self, goal: str) -> str:
        if not self.memory.exists():
            self.memory.init()
        budgets = LoopBudgets(max_iterations=5, dry_run=True, max_shell_commands=0, max_file_modifications=0)
        state, _plan, run_dir = LoopEngine(memory=self.memory, planner=Planner()).dry_run(goal, budgets)
        self.memory.append_history({"event": "loop.dry_run", "goal": goal, "run_id": state.run_id})
        return f"Dry-run loop complete: {run_dir}"

    def runs(self, limit: int = 8) -> str:
        if not self.memory.runs_dir.exists():
            return "No runs yet."
        run_dirs = sorted((path for path in self.memory.runs_dir.iterdir() if path.is_dir()), key=lambda path: path.stat().st_mtime, reverse=True)
        if not run_dirs:
            return "No runs yet."
        lines = ["Recent runs:"]
        for path in run_dirs[:limit]:
            summary = self._run_summary(path)
            lines.append(f"- {path.name}: {summary}")
        return "\n".join(lines)

    def show_run(self, run_id: str) -> str:
        run_dir = self._resolve_run_dir(run_id)
        if run_dir is None:
            return f"Run not found: {run_id}"
        lines = [f"Run: {run_dir.name}", ""]
        loop_state_path = run_dir / "loop_state.json"
        if loop_state_path.exists():
            state = json.loads(loop_state_path.read_text(encoding="utf-8"))
            lines.extend(
                [
                    f"goal: {state.get('goal', '')}",
                    f"iteration: {state.get('iteration', 0)}",
                    f"completed: {state.get('stop_conditions', {}).get('completed', False)}",
                    f"blocked: {state.get('stop_conditions', {}).get('blocked', False)}",
                    "",
                ]
            )
        batch_sections = list(run_dir.glob("execution_batch.json")) + sorted(run_dir.glob("iterations/*/execution_batch.json"))
        for batch_path in batch_sections:
            label = batch_path.parent.name if batch_path.parent.name != run_dir.name else "batch"
            lines.append(f"[{label}]")
            batch = json.loads(batch_path.read_text(encoding="utf-8"))
            for action in batch.get("file_writes", []):
                lines.append(f"- write {action.get('path')}: {action.get('rationale') or 'no rationale'}")
                if action.get("id"):
                    lines.append(f"  id: {action['id']}")
                if action.get("expected_outcome"):
                    lines.append(f"  expect: {action['expected_outcome']}")
                if action.get("success_criteria"):
                    lines.append(f"  success: {action['success_criteria']}")
                if action.get("expected_files_changed"):
                    lines.append(f"  files: {', '.join(action['expected_files_changed'])}")
                if action.get("depends_on"):
                    lines.append(f"  depends on: {', '.join(action['depends_on'])}")
            for action in batch.get("shell_commands", []):
                lines.append(f"- shell {action.get('command')}: {action.get('rationale') or 'no rationale'}")
                if action.get("id"):
                    lines.append(f"  id: {action['id']}")
                if action.get("expected_outcome"):
                    lines.append(f"  expect: {action['expected_outcome']}")
                if action.get("expected_command_output"):
                    lines.append(f"  output: {action['expected_command_output']}")
                if action.get("success_criteria"):
                    lines.append(f"  success: {action['success_criteria']}")
                if action.get("depends_on"):
                    lines.append(f"  depends on: {', '.join(action['depends_on'])}")
        approval_sections = list(run_dir.glob("approval_session.json")) + sorted(run_dir.glob("iterations/*/approval_session.json"))
        for approval_path in approval_sections:
            approval = json.loads(approval_path.read_text(encoding="utf-8"))
            result = approval.get("result") or {}
            requests = approval.get("requests") or []
            edits = approval.get("edit_history") or []
            lines.extend(["", f"approval requests {approval_path.parent.name}:"])
            if edits:
                lines.append("edits:")
                lines.extend(f"- {edit}" for edit in edits)
            if requests:
                for request in requests:
                    lines.append(f"- {request.get('action')}: {request.get('target') or 'unknown target'}")
                    if request.get("action_id"):
                        lines.append(f"  id: {request['action_id']}")
                    lines.append(f"  reason: {request.get('reason') or 'not provided'}")
                    lines.append(f"  risk: {request.get('risk') or 'not provided'}")
                    if request.get("expected_outcome"):
                        lines.append(f"  expect: {request['expected_outcome']}")
                    if request.get("success_criteria"):
                        lines.append(f"  success: {request['success_criteria']}")
            else:
                lines.append("- none")
            if result:
                lines.extend(
                    [
                        "",
                        f"approval {approval_path.parent.name}:",
                        f"- approved: {result.get('approved')}",
                        f"- approved targets: {', '.join(result.get('approved_targets') or []) or 'none'}",
                        f"- denied targets: {', '.join(result.get('denied_targets') or []) or 'none'}",
                    ]
                )
        diff_paths = list(run_dir.glob("patch.diff")) + sorted(run_dir.glob("iterations/*/patch.diff"))
        for diff_path in diff_paths[:3]:
            diff = diff_path.read_text(encoding="utf-8").strip()
            if diff:
                lines.extend(["", f"diff {diff_path.parent.name}:", diff[:4000]])
        return "\n".join(lines).rstrip()

    def approve(self, raw: str) -> str:
        run_id, targets = self._parse_run_action(raw)
        unit = self._pending_approval_unit(run_id)
        if unit is None:
            return f"No pending approval found for {run_id}."
        unit_dir, run_dir = unit
        batch_path = unit_dir / "execution_batch.json"
        approval_path = unit_dir / "approval_session.json"
        batch = ExecutionBatch.model_validate_json(batch_path.read_text(encoding="utf-8"))
        selected_targets = set(targets) if targets else None
        selected_batch = batch.select_targets(selected_targets)
        if selected_batch.action_count == 0:
            return "No proposed actions matched those approval targets."

        policy = SafetyPolicy(self.config.workspace, read_only=True, approval_required=True)
        executor = Executor(self.config.workspace, self.memory, policy)
        patch_batch, proposal_result = executor.propose_file_writes(selected_batch)
        if not proposal_result.ok or patch_batch is None:
            return f"Approval failed during patch proposal: {proposal_result.error}"
        (unit_dir / "patch_proposals.json").write_text(patch_batch.model_dump_json(indent=2) + "\n", encoding="utf-8")
        (unit_dir / "patch.diff").write_text(patch_batch.combined_diff, encoding="utf-8")

        budgets = LoopBudgets(
            dry_run=False,
            max_file_modifications=len(selected_batch.file_writes),
            max_shell_commands=len(selected_batch.shell_commands),
        )
        result = executor.run_batch(selected_batch, budgets, approved=True, patch_batch=patch_batch)
        (unit_dir / "execution_results.json").write_text(result.model_dump_json(indent=2) + "\n", encoding="utf-8")

        approval = ApprovalSession.model_validate_json(approval_path.read_text(encoding="utf-8"))
        approval.decide(True, approver="repl", note="Approved from pa repl.", approved_targets=selected_batch.action_targets())
        approval.write(approval_path)
        self._update_loop_state_after_approval(run_dir, result.ok, selected_batch.action_targets())

        lines = [f"Approved {len(selected_batch.action_targets())} action(s) in {run_dir.name}."]
        for action in result.results:
            status = "ok" if action.ok else "failed"
            lines.append(f"- {status}: {action.target}")
            if action.output.strip():
                lines.append(action.output.rstrip())
            if action.error.strip():
                lines.append(action.error.rstrip())
        return "\n".join(lines)

    def deny(self, raw: str) -> str:
        run_id, _targets = self._parse_run_action(raw)
        unit = self._pending_approval_unit(run_id)
        if unit is None:
            return f"No pending approval found for {run_id}."
        unit_dir, run_dir = unit
        approval_path = unit_dir / "approval_session.json"
        approval = ApprovalSession.model_validate_json(approval_path.read_text(encoding="utf-8"))
        approval.decide(False, approver="repl", note="Denied from pa repl.", approved_targets=[])
        approval.write(approval_path)
        self._update_loop_state_after_denial(run_dir)
        return f"Denied pending approval in {run_dir.name}."

    def edit_pending(self, raw: str) -> str:
        try:
            parts = shlex.split(raw)
        except ValueError as exc:
            return f"Could not parse edit command: {exc}"
        if len(parts) < 3:
            return "Usage: edit latest path <old> <new> | edit latest content <path> <content> | edit latest timeout <command> <seconds>"
        run_id = parts[0]
        edit_kind = parts[1]
        args = parts[2:]
        unit = self._pending_approval_unit(run_id)
        if unit is None:
            return f"No pending approval found for {run_id}."
        unit_dir, _run_dir = unit
        batch_path = unit_dir / "execution_batch.json"
        approval_path = unit_dir / "approval_session.json"
        batch = ExecutionBatch.model_validate_json(batch_path.read_text(encoding="utf-8"))
        approval = ApprovalSession.model_validate_json(approval_path.read_text(encoding="utf-8"))

        if edit_kind == "path" and len(args) == 2:
            old, new = args
            for action in batch.file_writes:
                if action.path == old:
                    action.path = new
                    approval.record_edit(f"file path changed: {old} -> {new}")
                    self._refresh_approval_requests(approval, batch)
                    self._write_edited_batch(batch_path, approval_path, batch, approval)
                    return f"Updated file path `{old}` -> `{new}`."
            return f"No file write target matched `{old}`."
        if edit_kind == "content" and len(args) >= 2:
            target = args[0]
            content = " ".join(args[1:])
            for action in batch.file_writes:
                if action.path == target:
                    action.content = content + ("\n" if content and not content.endswith("\n") else "")
                    approval.record_edit(f"file content changed: {target}")
                    self._refresh_approval_requests(approval, batch)
                    self._write_edited_batch(batch_path, approval_path, batch, approval)
                    return f"Updated file content for `{target}`."
            return f"No file write target matched `{target}`."
        if edit_kind == "timeout" and len(args) >= 2:
            seconds_text = args[-1]
            command = " ".join(args[:-1])
            try:
                seconds = int(seconds_text)
            except ValueError:
                return "Timeout must be an integer number of seconds."
            for action in batch.shell_commands:
                if action.command == command:
                    action.timeout = seconds
                    approval.record_edit(f"shell timeout changed: {command} -> {seconds}s")
                    self._refresh_approval_requests(approval, batch)
                    self._write_edited_batch(batch_path, approval_path, batch, approval)
                    return f"Updated timeout for `{command}` to {seconds}s."
            return f"No shell command matched `{command}`."
        return "Usage: edit latest path <old> <new> | edit latest content <path> <content> | edit latest timeout <command> <seconds>"

    def _resolve_run_dir(self, run_id: str) -> Optional[Path]:
        if not self.memory.runs_dir.exists():
            return None
        if run_id == "latest":
            run_dirs = sorted((path for path in self.memory.runs_dir.iterdir() if path.is_dir()), key=lambda path: path.stat().st_mtime, reverse=True)
            return run_dirs[0] if run_dirs else None
        candidate = self.memory.runs_dir / run_id
        return candidate if candidate.is_dir() else None

    def _parse_run_action(self, raw: str) -> tuple[str, list[str]]:
        parts = shlex.split(raw) if raw else []
        if not parts:
            return "latest", []
        first = parts[0]
        if first == "latest" or (self.memory.runs_dir / first).is_dir():
            return first, parts[1:]
        return "latest", parts

    def _pending_approval_unit(self, run_id: str) -> Optional[tuple[Path, Path]]:
        run_dir = self._resolve_run_dir(run_id)
        if run_dir is None:
            return None
        candidates = [run_dir] + sorted((path.parent for path in run_dir.glob("iterations/*/approval_session.json")), reverse=True)
        for unit_dir in candidates:
            approval_path = unit_dir / "approval_session.json"
            batch_path = unit_dir / "execution_batch.json"
            if not approval_path.exists() or not batch_path.exists():
                continue
            approval = ApprovalSession.model_validate_json(approval_path.read_text(encoding="utf-8"))
            if approval.result is None:
                return unit_dir, run_dir
        return None

    def _update_loop_state_after_approval(self, run_dir: Path, ok: bool, targets: list[str]) -> None:
        state_path = run_dir / "loop_state.json"
        if not state_path.exists():
            return
        state = json.loads(state_path.read_text(encoding="utf-8"))
        stop = state.setdefault("stop_conditions", {})
        stop["pending_approval"] = False
        stop["completed"] = bool(ok)
        stop["blocked"] = not ok
        state["pending_approvals"] = []
        key = "completed_tasks" if ok else "failed_tasks"
        state.setdefault(key, [])
        state[key].extend(target for target in targets if target not in state[key])
        state.setdefault("execution_history", []).append("Pending approval resolved from pa repl.")
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def _update_loop_state_after_denial(self, run_dir: Path) -> None:
        state_path = run_dir / "loop_state.json"
        if not state_path.exists():
            return
        state = json.loads(state_path.read_text(encoding="utf-8"))
        stop = state.setdefault("stop_conditions", {})
        stop["pending_approval"] = False
        stop["blocked"] = True
        state["pending_approvals"] = []
        state.setdefault("execution_history", []).append("Pending approval denied from pa repl.")
        state_path.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")

    def _write_edited_batch(self, batch_path: Path, approval_path: Path, batch: ExecutionBatch, approval: ApprovalSession) -> None:
        batch_path.write_text(batch.model_dump_json(indent=2) + "\n", encoding="utf-8")
        approval.write(approval_path)

    def _refresh_approval_requests(self, approval: ApprovalSession, batch: ExecutionBatch) -> None:
        approval.requests = LoopEngine._approval_session_for_batch(batch).requests

    def _run_summary(self, run_dir: Path) -> str:
        state_path = run_dir / "loop_state.json"
        if not state_path.exists():
            return "no loop state"
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return "invalid loop state"
        goal = state.get("goal", "")
        stop = state.get("stop_conditions", {})
        status = "blocked" if stop.get("blocked") else "pending" if stop.get("pending_approval") else "complete" if stop.get("completed") else "checkpoint"
        return f"{status} - {goal}"

    def file_tree(self, max_depth: int = 3, max_entries: int = 80) -> list[str]:
        lines = [self.config.workspace.name]
        count = 0
        for path in sorted(self.config.workspace.rglob("*")):
            if count >= max_entries:
                lines.append("...")
                break
            relative = path.relative_to(self.config.workspace)
            parts = relative.parts
            if self._ignored_tree_path(parts) or len(parts) > max_depth:
                continue
            prefix = "  " * len(parts)
            suffix = "/" if path.is_dir() else ""
            lines.append(f"{prefix}{path.name}{suffix}")
            count += 1
        return lines

    def _ignored_tree_path(self, parts: Iterable[str]) -> bool:
        for part in parts:
            if part in self.ignored_tree_names:
                return True
            if part.endswith(self.ignored_tree_suffixes):
                return True
        return False

    def runtime_stats(self) -> list[str]:
        usage = resource.getrusage(resource.RUSAGE_SELF)
        rss_mb = usage.ru_maxrss / 1024
        if platform.system() == "Darwin":
            rss_mb = usage.ru_maxrss / (1024 * 1024)
        load = os.getloadavg()[0] if hasattr(os, "getloadavg") else 0.0
        context = self.memory.load_project_context()
        return [
            f"model: {self.config.ollama_model}",
            f"provider: ollama",
            f"network: {'on' if self.config.network_enabled else 'off'}",
            f"approval: {'required' if self.config.approval_required else 'off'}",
            f"rss: {rss_mb:.1f} MB",
            f"load1: {load:.2f}",
            f"python: {platform.python_version()}",
            f"context: {'loaded' if context else 'missing'}",
        ]
