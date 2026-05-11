from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pa.agent.executor import ExecutionBatch, Executor
from pa.agent.planner import Planner
from pa.agent.reviewer import Reviewer
from pa.agent.state import ExecutionPlan, LoopBudgets, LoopState
from pa.agent.verifier import Verifier
from pa.logging.audit import AuditLogger
from pa.memory.store import ProjectMemoryStore
from pa.safety.approvals import ApprovalRequest, ApprovalSession
from pa.safety.policy import SafetyPolicy
from pa.tools.shell import ShellTool


class LoopEngine:
    def __init__(self, memory: ProjectMemoryStore, planner: Planner):
        self.memory = memory
        self.planner = planner

    def dry_run(self, goal: str, budgets: LoopBudgets) -> tuple[LoopState, ExecutionPlan, Path]:
        state = LoopState(goal=goal, budgets=budgets)
        context = self.memory.context_summary()
        plan = self.planner.create_plan(goal, context)
        state.current_context_summary = context
        state.known_risks.extend(plan.risks)
        state.open_questions.extend(plan.open_questions)
        state.record("Created dry-run execution plan.")
        state.stop_conditions.completed = True

        run_dir = self.memory.runs_dir / state.run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        audit = AuditLogger(run_dir / "audit_log.json")
        audit.record("loop.dry_run.start", {"goal": goal, "budgets": budgets.model_dump(mode="json")})
        self._write_json(run_dir / "execution_plan.json", plan.model_dump(mode="json"))
        self._write_json(run_dir / "loop_state.json", state.model_dump(mode="json"))
        self._write_summary(run_dir / "summary.md", state, plan)
        audit.record("loop.dry_run.complete", {"run_id": state.run_id})
        return state, plan, run_dir

    def run_once(
        self,
        goal: str,
        budgets: LoopBudgets,
        execute_verifier: bool = False,
        execution_batch: Optional[ExecutionBatch] = None,
        auto_propose: bool = False,
        approved: bool = False,
        approved_targets: Optional[set[str]] = None,
        resume_run_id: Optional[str] = None,
    ) -> tuple[LoopState, ExecutionPlan, Path]:
        if resume_run_id:
            state, plan, run_dir = self.load_run(resume_run_id)
            state.record("Resumed loop checkpoint.")
        else:
            state = LoopState(goal=goal, budgets=budgets)
            plan = self.planner.create_plan(goal, self.memory.context_summary())
            run_dir = self.memory.runs_dir / state.run_id
            run_dir.mkdir(parents=True, exist_ok=True)
            self._write_json(run_dir / "execution_plan.json", plan.model_dump(mode="json"))

        audit = AuditLogger(run_dir / "audit_log.json")
        audit.record(
            "loop.run_once.start",
            {
                "run_id": state.run_id,
                "execute_verifier": execute_verifier,
                "has_execution_batch": execution_batch is not None,
                "auto_propose": auto_propose,
                "approved": approved,
            },
        )
        state.iteration += 1
        state.current_context_summary = self.memory.context_summary()

        if state.iteration > state.budgets.max_iterations:
            state.stop_conditions.max_iterations_reached = True
            state.stop_conditions.blocked = True
            state.record("Maximum iteration budget reached.")
        elif auto_propose and execution_batch is None:
            try:
                execution_batch = self.planner.propose_execution_batch(
                    state.goal,
                    state.current_context_summary,
                    max_file_modifications=state.budgets.max_file_modifications,
                    max_shell_commands=state.budgets.max_shell_commands,
                )
                self._write_validation_report(run_dir)
                state.record("Model proposed an execution batch.")
                audit.record("loop.execution_batch.proposed_by_model", {"action_count": execution_batch.action_count})
            except Exception as exc:
                self._write_validation_report(run_dir)
                state.failed_tasks.append("propose execution batch")
                state.stop_conditions.blocked = True
                state.record(f"Model execution batch proposal failed: {exc}")
                audit.record("loop.execution_batch.proposal_failed", {"error": str(exc)})

        if state.stop_conditions.blocked:
            pass
        elif execution_batch is not None and execution_batch.action_count > 0:
            self._write_json(run_dir / "execution_batch.json", execution_batch.model_dump(mode="json"))
            approval_session = self._approval_session_for_batch(execution_batch)
            if state.budgets.dry_run:
                state.record("Execution batch proposed, but loop is in dry-run mode.")
                state.pending_approvals.append("Execute proposed batch in non-dry-run mode")
                state.stop_conditions.pending_approval = True
                policy = SafetyPolicy(self.memory.workspace, read_only=True, approval_required=True)
                patch_batch, proposal_result = Executor(self.memory.workspace, self.memory, policy).propose_file_writes(execution_batch)
                if proposal_result.ok and patch_batch is not None:
                    self._write_json(run_dir / "patch_proposals.json", patch_batch.model_dump(mode="json"))
                    (run_dir / "patch.diff").write_text(patch_batch.combined_diff, encoding="utf-8")
                else:
                    state.failed_tasks.append("propose execution batch")
                    state.record(proposal_result.error)
                    state.stop_conditions.blocked = True
                approval_session.write(run_dir / "approval_session.json")
            elif not approved and state.budgets.approval_required:
                state.record("Execution batch requires approval.")
                state.pending_approvals.extend(self._approval_labels(approval_session))
                state.stop_conditions.pending_approval = True
                approval_session.write(run_dir / "approval_session.json")
            else:
                selected_batch = execution_batch.select_targets(approved_targets)
                if selected_batch.action_count == 0:
                    state.failed_tasks.append("select execution batch")
                    state.stop_conditions.blocked = True
                    state.record("No proposed actions matched the selective approval targets.")
                    approval_session.decide(False, note="No proposed actions matched the selective approval targets.", approved_targets=[])
                    approval_session.write(run_dir / "approval_session.json")
                    result = None
                    self._write_json(run_dir / "loop_state.json", state.model_dump(mode="json"))
                    self._write_summary(run_dir / "summary.md", state, plan)
                    audit.record("loop.run_once.selective_approval_empty", {"run_id": state.run_id})
                    return state, plan, run_dir
                approval_session.decide(
                    True,
                    note="Approved for this bounded loop step.",
                    approved_targets=selected_batch.action_targets(),
                )
                approval_session.write(run_dir / "approval_session.json")
                policy = SafetyPolicy(self.memory.workspace, read_only=True, approval_required=True)
                executor = Executor(self.memory.workspace, self.memory, policy)
                patch_batch, proposal_result = executor.propose_file_writes(selected_batch)
                if proposal_result.ok and patch_batch is not None:
                    self._write_json(run_dir / "patch_proposals.json", patch_batch.model_dump(mode="json"))
                    (run_dir / "patch.diff").write_text(patch_batch.combined_diff, encoding="utf-8")
                    result = executor.run_batch(selected_batch, state.budgets, approved=True, patch_batch=patch_batch)
                else:
                    result = None
                    state.failed_tasks.append("propose execution batch")
                    state.stop_conditions.blocked = True
                    state.record(proposal_result.error)
                if result is not None:
                    self._write_json(run_dir / "execution_results.json", result.model_dump(mode="json"))
                    if result.ok:
                        state.completed_tasks.extend(action.target for action in result.results)
                        state.stop_conditions.completed = True
                        state.record("Approved execution batch completed successfully.")
                    else:
                        state.failed_tasks.extend(action.target for action in result.results if not action.ok)
                        state.stop_conditions.blocked = True
                        state.record(result.error or "Approved execution batch failed.")
        elif execute_verifier:
            if state.budgets.dry_run:
                state.record("Verifier execution requested, but loop is in dry-run mode.")
                state.pending_approvals.append("Run verifier with non-dry-run loop budget")
                state.stop_conditions.pending_approval = True
            elif not approved and state.budgets.approval_required:
                state.record("Verifier execution requires approval.")
                state.pending_approvals.append("Verifier command execution")
                state.stop_conditions.pending_approval = True
            else:
                policy = SafetyPolicy(self.memory.workspace, read_only=True, approval_required=True)
                result, _runs_dir = Executor(self.memory.workspace, self.memory, policy).run_verifier(approved=True)
                self._write_json(run_dir / "verification_results.json", result.model_dump(mode="json"))
                if result.ok:
                    state.completed_tasks.append("verification")
                    state.stop_conditions.completed = True
                    state.record("Approved verifier execution completed successfully.")
                else:
                    state.failed_tasks.append("verification")
                    state.stop_conditions.blocked = True
                    state.record("Approved verifier execution failed.")
        else:
            state.record("Created checkpoint without executing tools.")
            state.stop_conditions.completed = True

        self._write_json(run_dir / "loop_state.json", state.model_dump(mode="json"))
        self._write_summary(run_dir / "summary.md", state, plan)
        self.memory.append_loop_summary(state.run_id, "\n".join(state.execution_history[-5:]))
        audit.record("loop.run_once.complete", {"run_id": state.run_id, "completed": state.stop_conditions.completed, "blocked": state.stop_conditions.blocked})
        return state, plan, run_dir

    def run_continuation(
        self,
        goal: str,
        budgets: LoopBudgets,
        approved: bool = False,
        run_verifier_each: bool = False,
        verifier_timeout: int = 120,
        approved_targets: Optional[set[str]] = None,
    ) -> tuple[LoopState, ExecutionPlan, Path]:
        state = LoopState(goal=goal, budgets=budgets)
        plan = self.planner.create_plan(goal, self.memory.context_summary())
        run_dir = self.memory.runs_dir / state.run_id
        iterations_dir = run_dir / "iterations"
        iterations_dir.mkdir(parents=True, exist_ok=True)
        audit = AuditLogger(run_dir / "audit_log.json")
        audit.record("loop.continuation.start", {"goal": goal, "budgets": budgets.model_dump(mode="json"), "approved": approved})
        self._write_json(run_dir / "execution_plan.json", plan.model_dump(mode="json"))

        remaining_file_modifications = budgets.max_file_modifications
        remaining_shell_commands = budgets.max_shell_commands
        observations: list[str] = []

        for index in range(1, budgets.max_iterations + 1):
            state.iteration = index
            state.current_context_summary = self.memory.context_summary()
            iteration_dir = iterations_dir / f"{index:03d}"
            iteration_dir.mkdir(parents=True, exist_ok=True)
            audit.record(
                "loop.continuation.iteration.start",
                {
                    "iteration": index,
                    "remaining_file_modifications": remaining_file_modifications,
                    "remaining_shell_commands": remaining_shell_commands,
                },
            )

            try:
                batch = self.planner.propose_execution_batch(
                    state.goal,
                    self._continuation_context(state, observations),
                    max_file_modifications=remaining_file_modifications,
                    max_shell_commands=remaining_shell_commands,
                )
                self._write_validation_report(iteration_dir)
            except Exception as exc:
                self._write_validation_report(iteration_dir)
                state.failed_tasks.append("propose execution batch")
                state.stop_conditions.blocked = True
                state.record(f"Model execution batch proposal failed: {exc}")
                audit.record("loop.continuation.proposal_failed", {"iteration": index, "error": str(exc)})
                break

            self._write_json(iteration_dir / "execution_batch.json", batch.model_dump(mode="json"))
            approval_session = self._approval_session_for_batch(batch)
            approval_session.write(iteration_dir / "approval_session.json")
            state.record(f"Model proposed execution batch for iteration {index}.")

            if batch.action_count == 0:
                state.stop_conditions.completed = True
                state.record("Model proposed no further actions; continuation completed.")
                audit.record("loop.continuation.no_actions", {"iteration": index})
                break
            if len(batch.file_writes) > remaining_file_modifications or len(batch.shell_commands) > remaining_shell_commands:
                state.stop_conditions.blocked = True
                state.failed_tasks.append("execution budget")
                state.record("Model proposed actions beyond the remaining execution budgets.")
                audit.record("loop.continuation.budget_exceeded", {"iteration": index})
                break

            policy = SafetyPolicy(self.memory.workspace, read_only=True, approval_required=True)
            executor = Executor(self.memory.workspace, self.memory, policy)
            patch_batch, proposal_result = executor.propose_file_writes(batch)
            if proposal_result.ok and patch_batch is not None:
                self._write_json(iteration_dir / "patch_proposals.json", patch_batch.model_dump(mode="json"))
                (iteration_dir / "patch.diff").write_text(patch_batch.combined_diff, encoding="utf-8")
            else:
                state.failed_tasks.append("propose execution batch")
                state.stop_conditions.blocked = True
                state.record(proposal_result.error)
                audit.record("loop.continuation.patch_proposal_failed", {"iteration": index, "error": proposal_result.error})
                break

            if budgets.dry_run:
                state.pending_approvals.append(f"Execute continuation iteration {index}")
                state.stop_conditions.pending_approval = True
                state.record("Continuation stopped for dry-run approval.")
                audit.record("loop.continuation.pending_dry_run_approval", {"iteration": index})
                break

            if budgets.approval_required and not approved:
                state.pending_approvals.extend(self._approval_labels(approval_session))
                state.stop_conditions.pending_approval = True
                state.record("Continuation execution requires approval.")
                audit.record("loop.continuation.pending_approval", {"iteration": index})
                break

            selected_batch = batch.select_targets(approved_targets)
            if selected_batch.action_count == 0:
                state.failed_tasks.append("select execution batch")
                state.stop_conditions.blocked = True
                state.record("No proposed actions matched the selective approval targets.")
                approval_session.decide(False, note="No proposed actions matched the selective approval targets.", approved_targets=[])
                approval_session.write(iteration_dir / "approval_session.json")
                audit.record("loop.continuation.selective_approval_empty", {"iteration": index})
                break
            approval_session.decide(
                True,
                note=f"Approved continuation iteration {index}.",
                approved_targets=selected_batch.action_targets(),
            )
            approval_session.write(iteration_dir / "approval_session.json")
            step_budgets = LoopBudgets(
                max_iterations=1,
                max_runtime_seconds=budgets.max_runtime_seconds,
                max_shell_commands=remaining_shell_commands,
                max_file_modifications=remaining_file_modifications,
                dry_run=False,
                approval_required=budgets.approval_required,
            )
            selected_patch_batch, selected_proposal_result = executor.propose_file_writes(selected_batch)
            if not selected_proposal_result.ok or selected_patch_batch is None:
                state.failed_tasks.append("propose selected execution batch")
                state.stop_conditions.blocked = True
                state.record(selected_proposal_result.error)
                audit.record("loop.continuation.selected_patch_proposal_failed", {"iteration": index, "error": selected_proposal_result.error})
                break
            result = executor.run_batch(selected_batch, step_budgets, approved=True, patch_batch=selected_patch_batch)
            self._write_json(iteration_dir / "execution_results.json", result.model_dump(mode="json"))
            review = Reviewer(self.memory.workspace).review()
            self._write_json(iteration_dir / "review_report.json", review.model_dump(mode="json"))
            verification_plan = Verifier(self.memory.workspace, self.memory).create_plan()
            self._write_json(iteration_dir / "verification_plan.json", verification_plan.model_dump(mode="json"))
            observations.append(self._review_observation(review))
            observations.append(self._verification_plan_observation(verification_plan))

            if run_verifier_each and verification_plan.commands:
                if len(verification_plan.commands) > remaining_shell_commands:
                    state.stop_conditions.blocked = True
                    state.failed_tasks.append("verification budget")
                    state.record("Verification commands exceeded the remaining shell command budget.")
                    audit.record("loop.continuation.verification_budget_exceeded", {"iteration": index})
                    break
                verifier_policy = SafetyPolicy(self.memory.workspace, read_only=True, approval_required=True)
                verifier_shell = ShellTool(verifier_policy, cwd=self.memory.workspace)
                verification_result = Verifier(self.memory.workspace, self.memory).run(
                    verification_plan,
                    shell=verifier_shell,
                    approved=True,
                    timeout=verifier_timeout,
                )
                self._write_json(iteration_dir / "verification_results.json", verification_result.model_dump(mode="json"))
                remaining_shell_commands -= len(verification_plan.commands)
                observations.append(self._verification_result_observation(verification_result))
                if verification_result.ok:
                    state.record(f"Continuation iteration {index} verification completed successfully.")
                    audit.record("loop.continuation.verification.complete", {"iteration": index, "ok": True})
                else:
                    state.failed_tasks.append("verification")
                    failure_summary = self._verification_failure_summary(verification_result)
                    (iteration_dir / "verification_failure_summary.md").write_text(failure_summary, encoding="utf-8")
                    observations.append(failure_summary)
                    state.record("Continuation verification failed; failure summary will guide the next proposal.")
                    audit.record("loop.continuation.verification.complete", {"iteration": index, "ok": False})

            if result.ok:
                remaining_file_modifications -= len(selected_batch.file_writes)
                remaining_shell_commands -= len(selected_batch.shell_commands)
                state.completed_tasks.extend(action.target for action in result.results)
                state.record(f"Continuation iteration {index} completed successfully.")
                audit.record("loop.continuation.iteration.complete", {"iteration": index, "ok": True})
            else:
                state.failed_tasks.extend(action.target for action in result.results if not action.ok)
                state.stop_conditions.blocked = True
                state.record(result.error or "Continuation iteration failed.")
                audit.record("loop.continuation.iteration.complete", {"iteration": index, "ok": False, "error": result.error})
                break
        else:
            state.stop_conditions.max_iterations_reached = True
            state.record("Maximum continuation iteration budget reached.")

        if not state.stop_conditions.blocked and not state.stop_conditions.pending_approval:
            state.stop_conditions.completed = True
        self._write_json(run_dir / "loop_state.json", state.model_dump(mode="json"))
        self._write_summary(run_dir / "summary.md", state, plan)
        self.memory.append_loop_summary(state.run_id, "\n".join(state.execution_history[-8:]))
        self.memory.append_history({"event": "loop.continuation", "run_id": state.run_id, "iterations": state.iteration})
        audit.record(
            "loop.continuation.complete",
            {
                "run_id": state.run_id,
                "iteration": state.iteration,
                "completed": state.stop_conditions.completed,
                "blocked": state.stop_conditions.blocked,
                "pending_approval": state.stop_conditions.pending_approval,
            },
        )
        return state, plan, run_dir

    def load_run(self, run_id: str) -> tuple[LoopState, ExecutionPlan, Path]:
        run_dir = self.memory.runs_dir / run_id
        state_path = run_dir / "loop_state.json"
        plan_path = run_dir / "execution_plan.json"
        if not state_path.exists() or not plan_path.exists():
            raise FileNotFoundError(f"Run checkpoint not found: {run_id}")
        state = LoopState.model_validate_json(state_path.read_text(encoding="utf-8"))
        plan = ExecutionPlan.model_validate_json(plan_path.read_text(encoding="utf-8"))
        return state, plan, run_dir

    @staticmethod
    def _write_json(path: Path, payload: dict) -> None:
        path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")

    def _write_validation_report(self, directory: Path) -> None:
        report = self.planner.last_validation_report
        if report is not None:
            self._write_json(directory / "validation_report.json", report.model_dump(mode="json"))

    @staticmethod
    def _approval_session_for_batch(batch: ExecutionBatch) -> ApprovalSession:
        requests = [
            ApprovalRequest(
                action_id=write.id,
                action="write_file",
                reason=write.rationale or f"Apply proposed content for `{write.path}`.",
                risk=write.risk or "Modifies workspace files.",
                target=write.path,
                expected_outcome=write.expected_outcome,
                success_criteria=write.success_criteria,
            )
            for write in batch.file_writes
        ]
        requests.extend(
            ApprovalRequest(
                action_id=command.id,
                action="run_shell",
                reason=command.rationale or f"Run `{command.command}`.",
                risk=command.risk or "Shell commands may modify files or execute project code.",
                target=command.command,
                expected_outcome=command.expected_outcome,
                success_criteria=command.success_criteria,
            )
            for command in batch.shell_commands
        )
        return ApprovalSession(title=f"Loop execution batch: {batch.goal}", requests=requests)

    @staticmethod
    def _approval_labels(session: ApprovalSession) -> list[str]:
        return [request.target or request.action for request in session.requests]

    @staticmethod
    def _continuation_context(state: LoopState, observations: Optional[list[str]] = None) -> str:
        history = "\n".join(f"- {entry}" for entry in state.execution_history[-8:])
        completed = ", ".join(state.completed_tasks[-8:]) or "none"
        failed = ", ".join(state.failed_tasks[-8:]) or "none"
        observation_text = "\n".join(f"- {entry}" for entry in (observations or [])[-12:]) or "- none"
        return "\n".join(
            [
                state.current_context_summary,
                "",
                "Continuation state:",
                f"- completed: {completed}",
                f"- failed: {failed}",
                "Recent history:",
                history or "- none",
                "Review and verification observations:",
                observation_text,
            ]
        )

    @staticmethod
    def _review_observation(review) -> str:
        risks = "; ".join(review.risks) if review.risks else "no risks reported"
        return f"review: {review.summary}; risks: {risks}"

    @staticmethod
    def _verification_plan_observation(plan) -> str:
        commands = ", ".join(command.command for command in plan.commands) or "none"
        notes = "; ".join(plan.notes) if plan.notes else "no notes"
        return f"verification plan: commands={commands}; notes={notes}"

    @staticmethod
    def _verification_result_observation(result) -> str:
        statuses = ", ".join(f"{item.command}={'ok' if item.ok else 'failed'}" for item in result.results) or "none"
        return f"verification result: ok={result.ok}; commands={statuses}"

    @staticmethod
    def _verification_failure_summary(result) -> str:
        lines = ["# Verification failure summary", "", "The next proposal must address these failed checks.", ""]
        for item in result.results:
            if item.ok:
                continue
            lines.append(f"- `{item.command}` failed with return code {item.returncode}.")
            if item.error.strip():
                lines.append(f"  stderr: {item.error.strip()[:500]}")
            if item.output.strip():
                lines.append(f"  stdout: {item.output.strip()[:500]}")
        return "\n".join(lines) + "\n"

    @staticmethod
    def _write_summary(path: Path, state: LoopState, plan: ExecutionPlan) -> None:
        lines = [
            f"# Dry-run summary: {state.goal}",
            "",
            f"Run ID: `{state.run_id}`",
            "",
            "## Plan",
            "",
            plan.summary,
            "",
            "## Steps",
            "",
        ]
        for step in plan.steps:
            lines.append(f"- `{step.id}`: {step.title}")
        if plan.risks:
            lines.extend(["", "## Risks", ""])
            lines.extend(f"- {risk}" for risk in plan.risks)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
