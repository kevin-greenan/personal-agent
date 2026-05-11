from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Optional

from click.exceptions import Abort
import typer

from pa.agent.answerer import Answerer
from pa.agent.executor import ExecutionBatch, FileWriteAction, ShellCommandAction
from pa.agent.loop import LoopEngine
from pa.agent.planner import Planner
from pa.agent.reviewer import Reviewer
from pa.agent.rollback import RollbackPlanner
from pa.agent.scheduler import ScheduleSpec, ScheduleStore
from pa.agent.scaffold import ScaffoldPlanner
from pa.agent.state import LoopBudgets, LoopState
from pa.agent.verifier import Verifier
from pa.config import load_config
from pa.logging.audit import AuditLogger
from pa.memory.curation import remember as remember_memory
from pa.memory.store import ProjectMemoryStore
from pa.memory.summarizer import MemorySummarizer
from pa.models.ollama import OllamaProvider
from pa.project.inspect import ProjectInspector
from pa.safety.policy import SafetyPolicy
from pa.tools.patch import PatchTool
from pa.tools.docs import DocsTool, MarkdownTransformRequest
from pa.tools.shell import ShellTool
from pa.ui.session import AgentSession
from pa.ui.tui import CursesInterface

app = typer.Typer(help="Local-first personal agent runtime.")


def _workspace() -> Path:
    return Path.cwd().resolve()


def _memory() -> ProjectMemoryStore:
    config = load_config(_workspace())
    return ProjectMemoryStore(config.workspace, config.pa_dir_name)


def _planner(use_model: bool = False) -> Planner:
    config = load_config(_workspace())
    model = OllamaProvider(config.ollama_base_url, config.ollama_model) if use_model else None
    return Planner(model=model)


@app.command()
def init() -> None:
    """Initialize local project memory."""
    memory = _memory()
    memory.init()
    typer.echo(f"Initialized personal-agent memory at {memory.pa_dir}")


@app.command()
def status() -> None:
    """Show project agent status."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    policy = SafetyPolicy(
        workspace=config.workspace,
        read_only=True,
        approval_required=config.approval_required,
        network_enabled=config.network_enabled,
        allowlisted_commands=config.allowlisted_commands,
    )
    payload = {
        "workspace": str(config.workspace),
        "memory_initialized": memory.exists(),
        "pa_dir": str(memory.pa_dir),
        "project_context": str(memory.project_context_path) if memory.project_context_path.exists() else None,
        "mode": "read-only",
        "approval_required": config.approval_required,
        "network_enabled": config.network_enabled,
        "model_provider": "ollama",
        "ollama_base_url": config.ollama_base_url,
        "ollama_model": config.ollama_model,
        "config_sources": config.config_sources,
        "workspace_read_allowed": policy.check_read(config.workspace).allowed,
    }
    typer.echo(json.dumps(payload, indent=2))


@app.command("inspect")
def inspect_command(json_output: bool = typer.Option(False, "--json", help="Print the full context JSON.")) -> None:
    """Inspect the workspace and save a project context map."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    if not memory.exists():
        memory.init()
    context = ProjectInspector(config.workspace).inspect()
    memory.save_project_context(context)
    memory.append_history({"event": "project.inspected", "languages": context.detected_languages, "frameworks": context.detected_frameworks})
    if json_output:
        typer.echo(context.model_dump_json(indent=2))
    else:
        typer.echo(context.brief())
        typer.echo(f"Saved project context to {memory.project_context_path}")


@app.command()
def ask(question: str, use_model: bool = typer.Option(False, "--use-model", help="Try local Ollama for a grounded answer.")) -> None:
    """Answer a read-only project question using local context."""
    memory = _memory()
    if not memory.exists():
        typer.echo("Project memory is not initialized.")
        typer.echo("Next safe action: run `pa init` or `pa inspect`.")
        raise typer.Exit(code=1)
    model = OllamaProvider(load_config(_workspace()).ollama_base_url, load_config(_workspace()).ollama_model) if use_model else None
    typer.echo(Answerer(memory, model=model).answer(question, use_model=use_model))


@app.command()
def plan(goal: str, use_model: bool = typer.Option(False, "--use-model", help="Try local Ollama for plan notes.")) -> None:
    """Create a structured execution plan."""
    memory = _memory()
    if not memory.exists():
        memory.init()
    execution_plan = _planner(use_model=use_model).create_plan(goal, memory.context_summary())
    typer.echo(execution_plan.model_dump_json(indent=2))


@app.command()
def summarize() -> None:
    """Compress project context, history, decisions, and loop summaries."""
    memory = _memory()
    summary = MemorySummarizer(memory).summarize()
    typer.echo(summary)


@app.command()
def remember(
    kind: str = typer.Argument(..., help="Memory kind: decision, style, command, note, or run."),
    title: str = typer.Argument(..., help="Title, rule, command label, or run id."),
    body: str = typer.Option("", "--body", "-b", help="Memory details, rationale, command text, or run summary override."),
    run_id: Optional[str] = typer.Option(None, "--run-id", help="Run id to promote when kind is `run`."),
) -> None:
    """Deliberately promote decisions, commands, style rules, notes, or run summaries into project memory."""
    memory = _memory()
    try:
        typer.echo(remember_memory(memory, kind, title, body=body, run_id=run_id))
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)


@app.command()
def schedule(
    name: str,
    action: str = typer.Option("verify", "--action", "-a", help="Scheduled action: verify, summarize, review, or status."),
    goal: str = typer.Option("", "--goal", "-g", help="Optional goal or note for the schedule."),
    interval: str = typer.Option("manual", "--interval", "-i", help="Interval label: manual, hourly, daily, or weekly."),
    enabled: bool = typer.Option(True, "--enabled/--disabled", help="Whether the schedule is active."),
) -> None:
    """Create or update a safe local schedule definition."""
    memory = _memory()
    store = ScheduleStore(memory)
    spec = ScheduleSpec(name=name, action=action, goal=goal, interval=interval, enabled=enabled)
    try:
        saved = store.upsert(spec)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)
    typer.echo(f"Saved schedule `{saved.name}`: {saved.action} ({saved.interval}, {'enabled' if saved.enabled else 'disabled'})")
    typer.echo(f"Schedule file: {store.path}")


@app.command()
def schedules() -> None:
    """List safe local schedule definitions."""
    memory = _memory()
    items = ScheduleStore(memory).list()
    if not items:
        typer.echo("No schedules configured.")
        return
    for item in items:
        status_label = "enabled" if item.enabled else "disabled"
        last = item.last_run_at or "never"
        typer.echo(f"{item.name}: {item.action} ({item.interval}, {status_label}, last: {last})")
        if item.goal:
            typer.echo(f"  goal: {item.goal}")
        if item.last_result:
            typer.echo(f"  result: {item.last_result}")


@app.command("schedule-run")
def schedule_run(
    name: str,
    dry_run: bool = typer.Option(True, "--dry-run/--run", help="Preview scheduled work or run approved local action."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Approve scheduled verification commands non-interactively."),
    timeout: int = typer.Option(120, min=1, help="Timeout per scheduled verification command in seconds."),
) -> None:
    """Run one configured schedule explicitly; useful from cron or launchd."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    if not memory.exists():
        memory.init()
    store = ScheduleStore(memory)
    spec = store.get(name)
    if spec is None:
        typer.echo(f"Unknown schedule `{name}`.")
        raise typer.Exit(code=2)
    if not spec.enabled:
        typer.echo(f"Schedule `{name}` is disabled.")
        raise typer.Exit(code=2)

    result_label = "ok"
    if spec.action == "status":
        typer.echo(json.dumps({"workspace": str(config.workspace), "memory_initialized": memory.exists(), "schedule": spec.name}, indent=2))
    elif spec.action == "summarize":
        typer.echo(MemorySummarizer(memory).summarize())
    elif spec.action == "review":
        typer.echo(Reviewer(config.workspace).review().model_dump_json(indent=2))
    elif spec.action == "verify":
        verifier = Verifier(config.workspace, memory)
        verification_plan = verifier.create_plan()
        if verification_plan.commands:
            typer.echo("Scheduled verification commands:")
            for command in verification_plan.commands:
                typer.echo(f"- {command.name}: {command.command} ({command.source})")
        else:
            typer.echo("No verification commands discovered.")
        if dry_run or not verification_plan.commands:
            result_label = "dry-run"
        else:
            approved = yes or typer.confirm("Run scheduled verification commands?")
            if not approved:
                typer.echo("Scheduled verification not run.")
                result_label = "not-approved"
            else:
                policy = SafetyPolicy(
                    workspace=config.workspace,
                    read_only=True,
                    approval_required=True,
                    network_enabled=config.network_enabled,
                    allowlisted_commands=config.allowlisted_commands,
                )
                shell = ShellTool(policy=policy, cwd=config.workspace)
                run_result = verifier.run(verification_plan, shell=shell, approved=True, timeout=timeout)
                for result in run_result.results:
                    status_label = "ok" if result.ok else "failed"
                    typer.echo(f"{status_label}: {result.command}")
                    if result.output.strip():
                        typer.echo(result.output.rstrip())
                    if result.error.strip():
                        typer.echo(result.error.rstrip())
                result_label = "ok" if run_result.ok else "failed"
    else:
        typer.echo(f"Unsupported schedule action `{spec.action}`.")
        raise typer.Exit(code=2)

    store.record_result(name, result_label)
    if result_label == "failed":
        raise typer.Exit(code=1)


@app.command("doc")
def doc_command(
    title: str,
    notes: str = typer.Option("", "--notes", "-n", help="Notes to transform into a document."),
    source_file: Optional[Path] = typer.Option(None, "--file", "-f", help="Workspace-relative notes file to transform."),
    format: str = typer.Option("rfc", "--format", help="Document format: rfc, summary, or plan."),
) -> None:
    """Transform local notes into a Markdown document draft."""
    config = load_config(_workspace())
    if source_file is not None:
        source_path = (config.workspace / source_file).resolve()
        policy = SafetyPolicy(config.workspace)
        decision = policy.check_read(source_path)
        if not decision.allowed:
            typer.echo(decision.reason)
            raise typer.Exit(code=1)
        notes = source_path.read_text(encoding="utf-8")
    if not notes.strip():
        typer.echo("Provide --notes or --file.")
        raise typer.Exit(code=2)
    result = DocsTool().transform(MarkdownTransformRequest(title=title, notes=notes, format=format))
    if not result.ok:
        typer.echo(result.error)
        raise typer.Exit(code=2)
    typer.echo(result.output)


@app.command()
def scaffold(
    goal: str,
    template: str = typer.Option("python-cli", "--template", "-t", help="Scaffold template: python-cli or basic."),
    allow_overwrite: bool = typer.Option(False, "--allow-overwrite", help="Allow scaffold files to modify existing paths."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Apply the full scaffold batch without an interactive prompt."),
    dry_run: bool = typer.Option(True, "--dry-run/--apply", help="Preview scaffold diffs or apply after approval."),
) -> None:
    """Create a multi-file scaffold plan and optionally apply it as one approved batch."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    if not memory.exists():
        memory.init()

    state = LoopState(goal=goal)
    run_dir = memory.runs_dir / state.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    audit = AuditLogger(run_dir / "audit_log.json")
    audit.record("scaffold.start", {"goal": goal, "template": template, "dry_run": dry_run})

    try:
        plan = ScaffoldPlanner().create(goal, config.workspace, template=template)
    except ValueError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)

    (run_dir / "scaffold_plan.json").write_text(plan.model_dump_json(indent=2) + "\n", encoding="utf-8")
    existing = [file.path for file in plan.files if (config.workspace / file.path).exists()]
    if existing and not allow_overwrite:
        audit.record("scaffold.blocked_existing_files", {"existing": existing})
        typer.echo("Scaffold would modify existing files. Re-run with --allow-overwrite to preview or apply anyway.")
        for path in existing:
            typer.echo(f"- {path}")
        raise typer.Exit(code=2)

    policy = SafetyPolicy(
        workspace=config.workspace,
        read_only=True,
        approval_required=True,
        network_enabled=config.network_enabled,
        allowlisted_commands=config.allowlisted_commands,
    )
    patch_tool = PatchTool(policy)
    writes = [(config.workspace / file.path, file.content) for file in plan.files]
    batch, result = patch_tool.propose_batch(writes)
    if not result.ok or batch is None:
        audit.record("scaffold.proposal.failed", {"error": result.error, "metadata": result.metadata})
        typer.echo(result.error)
        raise typer.Exit(code=1)

    (run_dir / "patch.diff").write_text(batch.combined_diff, encoding="utf-8")
    (run_dir / "patch_proposals.json").write_text(batch.model_dump_json(indent=2) + "\n", encoding="utf-8")
    audit.record("scaffold.proposed", {"file_count": len(batch.proposals)})

    typer.echo(f"Scaffold plan: {plan.template} for {plan.project_name}")
    for file in plan.files:
        typer.echo(f"- {file.path}: {file.purpose}")
    typer.echo("")
    typer.echo(batch.combined_diff or "(no changes)")

    if dry_run:
        state.record("Scaffold batch proposed in dry-run mode; no files were modified.")
        state.pending_approvals.append("Apply scaffold batch")
        state.stop_conditions.pending_approval = True
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("scaffold.dry_run.complete", {"run_id": state.run_id})
        memory.append_history({"event": "scaffold.dry_run", "run_id": state.run_id, "template": template, "file_count": len(plan.files)})
        typer.echo(f"Dry-run scaffold artifacts written to {run_dir}")
        return

    approved = yes or typer.confirm("Apply this scaffold batch?")
    audit.record("scaffold.approval", {"approved": approved, "source": "yes-flag" if yes else "interactive"})
    if not approved:
        state.record("Scaffold batch was not approved; no files were modified.")
        state.pending_approvals.append("Apply scaffold batch")
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        typer.echo("Scaffold not applied.")
        return

    apply_result = patch_tool.apply_batch(batch, approved=True)
    if not apply_result.ok:
        state.failed_tasks.append("Apply scaffold batch")
        state.record(apply_result.error)
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("scaffold.apply.failed", {"error": apply_result.error})
        typer.echo(apply_result.error)
        raise typer.Exit(code=1)

    state.completed_tasks.append("Apply scaffold batch")
    state.stop_conditions.completed = True
    state.record(f"Applied scaffold batch with {len(plan.files)} file(s).")
    (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
    audit.record("scaffold.applied", {"file_count": len(plan.files)})
    memory.append_history({"event": "scaffold.applied", "run_id": state.run_id, "template": template, "file_count": len(plan.files)})
    memory.append_decision("Applied scaffold batch", f"Template `{template}` applied for goal: {goal}")
    typer.echo(apply_result.output)
    typer.echo(f"Scaffold artifacts written to {run_dir}")


@app.command()
def verify(
    dry_run: bool = typer.Option(True, "--dry-run/--run", help="Discover commands or execute approved verification."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Approve discovered verification commands non-interactively."),
    timeout: int = typer.Option(120, min=1, help="Timeout per verification command in seconds."),
) -> None:
    """Discover or execute verification commands with approval gates."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    if not memory.exists():
        memory.init()

    state = LoopState(goal="verify project")
    run_dir = memory.runs_dir / state.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    audit = AuditLogger(run_dir / "audit_log.json")
    audit.record("verify.start", {"workspace": str(config.workspace), "dry_run": dry_run})

    verifier = Verifier(config.workspace, memory)
    verification_plan = verifier.create_plan()
    (run_dir / "verification_plan.json").write_text(verification_plan.model_dump_json(indent=2) + "\n", encoding="utf-8")

    if verification_plan.commands:
        typer.echo("Discovered verification commands:")
        for command in verification_plan.commands:
            typer.echo(f"- {command.name}: {command.command} ({command.source})")
    else:
        typer.echo("No verification commands discovered.")
    for note in verification_plan.notes:
        typer.echo(f"Note: {note}")

    if dry_run or not verification_plan.commands:
        state.record("Created dry-run verification plan.")
        state.stop_conditions.completed = True
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("verify.dry_run.complete", {"run_id": state.run_id, "command_count": len(verification_plan.commands)})
        memory.append_history({"event": "verify.dry_run", "run_id": state.run_id, "command_count": len(verification_plan.commands)})
        typer.echo(f"Verification plan written to {run_dir / 'verification_plan.json'}")
        return

    approved = yes or typer.confirm("Run these verification commands?")
    audit.record("verify.approval", {"approved": approved, "source": "yes-flag" if yes else "interactive"})
    if not approved:
        state.pending_approvals.extend(command.command for command in verification_plan.commands)
        state.record("Verification commands were not approved; nothing was executed.")
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        typer.echo("Verification not run.")
        return

    policy = SafetyPolicy(
        workspace=config.workspace,
        read_only=True,
        approval_required=True,
        network_enabled=config.network_enabled,
        allowlisted_commands=config.allowlisted_commands,
    )
    shell = ShellTool(policy=policy, cwd=config.workspace)
    run_result = verifier.run(verification_plan, shell=shell, approved=True, timeout=timeout)
    (run_dir / "verification_results.json").write_text(run_result.model_dump_json(indent=2) + "\n", encoding="utf-8")

    for result in run_result.results:
        status_label = "ok" if result.ok else "failed"
        typer.echo(f"{status_label}: {result.command}")
        if result.output.strip():
            typer.echo(result.output.rstrip())
        if result.error.strip():
            typer.echo(result.error.rstrip())

    if run_result.ok:
        state.completed_tasks.extend(result.command for result in run_result.results)
        state.stop_conditions.completed = True
        state.record("Verification commands completed successfully.")
        audit.record("verify.run.complete", {"run_id": state.run_id, "ok": True})
        exit_code = 0
    else:
        state.failed_tasks.extend(result.command for result in run_result.results if not result.ok)
        state.stop_conditions.blocked = True
        state.record("One or more verification commands failed.")
        audit.record("verify.run.complete", {"run_id": state.run_id, "ok": False})
        exit_code = 1

    (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
    memory.append_history({"event": "verify.run", "run_id": state.run_id, "ok": run_result.ok, "command_count": len(run_result.results)})
    typer.echo(f"Verification results written to {run_dir / 'verification_results.json'}")
    raise typer.Exit(code=exit_code)


@app.command("do")
def do_command(
    goal: str,
    target_file: Optional[Path] = typer.Option(None, "--file", "-f", help="Workspace-relative file to patch."),
    content: Optional[str] = typer.Option(None, "--content", "-c", help="Full replacement content for --file."),
    use_model: bool = typer.Option(False, "--use-model", help="Ask local Ollama to generate replacement content for --file."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Apply the proposed patch without an interactive prompt."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Create artifacts and show the diff without applying it."),
) -> None:
    """Execute one bounded approved action."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    if not memory.exists():
        memory.init()

    state = LoopState(goal=goal)
    run_dir = memory.runs_dir / state.run_id
    run_dir.mkdir(parents=True, exist_ok=True)
    audit = AuditLogger(run_dir / "audit_log.json")
    audit.record("do.start", {"goal": goal, "dry_run": dry_run})

    execution_plan = _planner(use_model=False).create_plan(goal, memory.context_summary())
    (run_dir / "execution_plan.json").write_text(execution_plan.model_dump_json(indent=2) + "\n", encoding="utf-8")

    if target_file is None and content is None and not use_model:
        state.record("Created a plan; no patch target was provided.")
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("do.no_patch_target", {"run_id": state.run_id})
        typer.echo(f"Created bounded action plan: {run_dir}")
        typer.echo("No patch was proposed.")
        typer.echo("Next safe action: provide --file with --content, or inspect the plan artifact first.")
        return

    if target_file is None or (content is None and not use_model):
        audit.record("do.invalid_patch_request", {"has_file": target_file is not None, "has_content": content is not None})
        typer.echo("Provide --file with either --content or --use-model to propose a patch.")
        raise typer.Exit(code=2)

    if target_file is not None and content is None and use_model:
        target_path = config.workspace / target_file
        try:
            current_content = target_path.read_text(encoding="utf-8") if target_path.exists() else ""
            content = _planner(use_model=True).propose_file_content(goal, str(target_file), current_content, memory.context_summary())
            audit.record("patch.model_content.generated", {"target": str(target_file)})
        except Exception as exc:
            audit.record("patch.model_content.failed", {"error": str(exc)})
            typer.echo(f"Model-generated patch content failed: {exc}")
            raise typer.Exit(code=1)

    policy = SafetyPolicy(
        workspace=config.workspace,
        read_only=True,
        approval_required=True,
        network_enabled=config.network_enabled,
        allowlisted_commands=config.allowlisted_commands,
    )
    patch_tool = PatchTool(policy)
    proposal, result = patch_tool.propose_write(config.workspace / target_file, content)
    if not result.ok or proposal is None:
        audit.record("patch.proposal.failed", {"error": result.error})
        typer.echo(result.error)
        raise typer.Exit(code=1)

    (run_dir / "patch.diff").write_text(proposal.diff, encoding="utf-8")
    (run_dir / "patch_proposal.json").write_text(proposal.model_dump_json(indent=2) + "\n", encoding="utf-8")
    audit.record("patch.proposed", {"target": proposal.relative_path, "is_new_file": proposal.is_new_file})

    typer.echo(f"Patch proposal for {proposal.relative_path}:")
    typer.echo(proposal.diff or "(no changes)")

    if dry_run:
        state.record("Patch proposal created in dry-run mode; no files were modified.")
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("do.dry_run.complete", {"run_id": state.run_id})
        typer.echo(f"Dry-run artifacts written to {run_dir}")
        return

    approved = yes or typer.confirm("Apply this patch?")
    audit.record("patch.approval", {"approved": approved, "source": "yes-flag" if yes else "interactive"})
    if not approved:
        state.pending_approvals.append(f"Patch for {proposal.relative_path}")
        state.record("Patch was not approved; no files were modified.")
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        typer.echo("Patch not applied.")
        return

    apply_result = patch_tool.apply(proposal, approved=True)
    if not apply_result.ok:
        state.failed_tasks.append(f"Apply patch to {proposal.relative_path}")
        state.record(apply_result.error)
        (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
        audit.record("patch.apply.failed", {"error": apply_result.error})
        typer.echo(apply_result.error)
        raise typer.Exit(code=1)

    state.completed_tasks.append(f"Apply patch to {proposal.relative_path}")
    state.record(apply_result.output)
    state.stop_conditions.completed = True
    (run_dir / "loop_state.json").write_text(state.model_dump_json(indent=2) + "\n", encoding="utf-8")
    audit.record("patch.applied", {"target": proposal.relative_path})
    memory.append_history({"event": "do.patch_applied", "goal": goal, "run_id": state.run_id, "target": proposal.relative_path})
    typer.echo(apply_result.output)
    typer.echo(f"Artifacts written to {run_dir}")


@app.command()
def loop(
    goal: str,
    dry_run: bool = typer.Option(True, "--dry-run/--run", help="Create a checkpoint or run approved bounded loop work."),
    max_iterations: int = typer.Option(5, min=1),
    resume: Optional[str] = typer.Option(None, "--resume", help="Resume a run id from .pa/runs."),
    run_verifier: bool = typer.Option(False, "--run-verifier", help="Execute verifier commands as the bounded loop action."),
    auto: bool = typer.Option(False, "--auto", help="Ask the model to propose one bounded execution batch."),
    continue_loop: bool = typer.Option(False, "--continue", help="Keep proposing approved model batches until budgets or stop conditions."),
    verify_each: bool = typer.Option(False, "--verify-each", help="Run discovered verification commands after each approved continuation batch."),
    use_model: bool = typer.Option(False, "--use-model", help="Use local Ollama for --auto batch proposal."),
    target_file: Optional[Path] = typer.Option(None, "--file", "-f", help="Workspace-relative file to write as part of this loop step."),
    content: Optional[str] = typer.Option(None, "--content", "-c", help="Full replacement content for --file."),
    command: Optional[str] = typer.Option(None, "--command", help="One shell command to run as part of this loop step."),
    approve_only: Optional[list[str]] = typer.Option(None, "--approve-only", help="Approve only the action target matching this value. Repeat for multiple targets."),
    yes: bool = typer.Option(False, "--yes", "-y", help="Approve the bounded loop action non-interactively."),
) -> None:
    """Create, resume, or execute one bounded loop checkpoint."""
    memory = _memory()
    if not memory.exists():
        memory.init()
    budgets = LoopBudgets(
        max_iterations=max_iterations,
        dry_run=dry_run,
        max_shell_commands=(max_iterations * 2) if (continue_loop and auto and verify_each) else (max_iterations if (continue_loop and auto) else (1 if (run_verifier or command or auto) else 0)),
        max_file_modifications=max_iterations if (continue_loop and auto) else (1 if ((target_file and content is not None) or auto) else 0),
    )
    if (target_file is None) != (content is None):
        typer.echo("Provide --file and --content together for loop file writes.")
        raise typer.Exit(code=2)
    if continue_loop and not auto:
        typer.echo("--continue requires --auto.")
        raise typer.Exit(code=2)
    if verify_each and not continue_loop:
        typer.echo("--verify-each requires --continue.")
        raise typer.Exit(code=2)
    if run_verifier and (target_file is not None or command or auto or continue_loop):
        typer.echo("--run-verifier cannot be combined with --continue, --auto, --file/--content, or --command in the same loop step.")
        raise typer.Exit(code=2)
    if auto and (target_file is not None or command):
        typer.echo("--auto cannot be combined with explicit --file/--content or --command in the same loop step.")
        raise typer.Exit(code=2)
    if auto and not use_model:
        typer.echo("--auto requires --use-model so a local model can propose the execution batch.")
        raise typer.Exit(code=2)

    batch = None
    if target_file is not None or command:
        batch = ExecutionBatch(goal=goal)
        if target_file is not None and content is not None:
            batch.file_writes.append(FileWriteAction(path=str(target_file), content=content))
        if command:
            batch.shell_commands.append(ShellCommandAction(command=command))

    engine = LoopEngine(memory=memory, planner=_planner(use_model=auto and use_model))
    try:
        if continue_loop:
            approval_needed = not dry_run
            approved = yes or (approval_needed and typer.confirm("Approve bounded continuation?"))
            state, _plan, run_dir = engine.run_continuation(
                goal,
                budgets,
                approved=approved,
                run_verifier_each=verify_each,
                approved_targets=set(approve_only) if approve_only else None,
            )
        elif dry_run and not resume and not run_verifier and batch is None and not auto:
            state, _plan, run_dir = engine.dry_run(goal, budgets)
        else:
            approval_needed = (run_verifier or batch is not None or auto) and not dry_run
            approved = yes or (approval_needed and typer.confirm("Approve this bounded loop step?"))
            state, _plan, run_dir = engine.run_once(
                goal,
                budgets,
                execute_verifier=run_verifier,
                execution_batch=batch,
                auto_propose=auto,
                approved=approved,
                approved_targets=set(approve_only) if approve_only else None,
                resume_run_id=resume,
            )
    except FileNotFoundError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=1)
    memory.append_history({"event": "loop", "goal": state.goal, "run_id": state.run_id, "iteration": state.iteration})
    typer.echo(f"Loop checkpoint complete: {run_dir}")
    iterations_dir = run_dir / "iterations"
    if iterations_dir.exists():
        typer.echo("Continuation iterations:")
        for iteration_dir in sorted(path for path in iterations_dir.iterdir() if path.is_dir()):
            typer.echo(f"- {iteration_dir.name}")
            batch_path = iteration_dir / "execution_batch.json"
            if batch_path.exists():
                proposed = json.loads(batch_path.read_text(encoding="utf-8"))
                for write in proposed.get("file_writes", []):
                    typer.echo(f"  write: {write.get('path')}")
                for shell in proposed.get("shell_commands", []):
                    typer.echo(f"  shell: {shell.get('command')}")
            results_path = iteration_dir / "execution_results.json"
            if results_path.exists():
                results = json.loads(results_path.read_text(encoding="utf-8"))
                for action in results.get("results", []):
                    status_label = "ok" if action.get("ok") else "failed"
                    typer.echo(f"  {status_label}: {action.get('target')}")
            verification_results_path = iteration_dir / "verification_results.json"
            if verification_results_path.exists():
                verification = json.loads(verification_results_path.read_text(encoding="utf-8"))
                typer.echo(f"  verification: {'ok' if verification.get('ok') else 'failed'}")
    batch_path = run_dir / "execution_batch.json"
    if batch_path.exists() and not (run_dir / "execution_results.json").exists():
        proposed = json.loads(batch_path.read_text(encoding="utf-8"))
        typer.echo("Proposed execution batch:")
        for write in proposed.get("file_writes", []):
            typer.echo(f"- write: {write.get('path')}")
        for shell in proposed.get("shell_commands", []):
            typer.echo(f"- shell: {shell.get('command')}")
        diff_path = run_dir / "patch.diff"
        if diff_path.exists() and diff_path.read_text(encoding="utf-8").strip():
            typer.echo(diff_path.read_text(encoding="utf-8").rstrip())
    results_path = run_dir / "execution_results.json"
    if results_path.exists():
        results = json.loads(results_path.read_text(encoding="utf-8"))
        for action in results.get("results", []):
            status_label = "ok" if action.get("ok") else "failed"
            typer.echo(f"{status_label}: {action.get('target')}")
            if action.get("output", "").strip():
                typer.echo(action["output"].rstrip())
            if action.get("error", "").strip():
                typer.echo(action["error"].rstrip())
    if state.stop_conditions.pending_approval:
        typer.echo("Pending approval: " + ", ".join(state.pending_approvals))
        typer.echo("Next safe action: run `pa repl`, then `show latest` and `approve latest` or `deny latest`.")
    if state.stop_conditions.blocked:
        raise typer.Exit(code=1)


@app.command()
def review() -> None:
    """Review current workspace changes and risks."""
    config = load_config(_workspace())
    report = Reviewer(config.workspace).review()
    typer.echo(report.model_dump_json(indent=2))


@app.command()
def rollback(run_id: str) -> None:
    """Generate rollback guidance from a run's saved artifacts without reverting files."""
    config = load_config(_workspace())
    memory = ProjectMemoryStore(config.workspace, config.pa_dir_name)
    run_dir = memory.runs_dir / run_id
    try:
        plan = RollbackPlanner(config.workspace).create_plan(run_dir)
    except FileNotFoundError as exc:
        typer.echo(str(exc))
        raise typer.Exit(code=2)
    output_path = run_dir / "rollback_plan.md"
    output_path.write_text(plan, encoding="utf-8")
    memory.append_history({"event": "rollback.planned", "run_id": run_id, "path": str(output_path)})
    typer.echo(plan)
    typer.echo(f"Rollback guidance written to {output_path}")


@app.command()
def repl(plain: bool = typer.Option(False, "--plain", help="Use the plain text interface instead of the panel UI.")) -> None:
    """Start an interactive agent session."""
    config = load_config(_workspace())
    session = AgentSession(config)
    if not plain and sys.stdin.isatty() and sys.stdout.isatty():
        CursesInterface(session).run()
        return

    typer.echo("personal-agent plain session. Type `help` for commands, `exit` to leave.")
    while True:
        try:
            raw = typer.prompt("pa")
        except (EOFError, KeyboardInterrupt, Abort):
            typer.echo("")
            return
        output, should_exit = session.handle(raw)
        if output == "__clear__":
            typer.echo("[cleared]")
        elif output:
            typer.echo(output)
        if should_exit:
            return


if __name__ == "__main__":
    app()
