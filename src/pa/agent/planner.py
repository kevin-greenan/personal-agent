from __future__ import annotations

import json
import re
from typing import Optional

from pydantic import ValidationError
from pydantic import BaseModel, Field

from pa.agent.executor import ExecutionBatch
from pa.agent.prompts import SYSTEM_PLANNER_PROMPT, project_plan_prompt
from pa.agent.state import ExecutionPlan, PlanStep
from pa.models.base import ModelMessage, ModelProvider, ModelRequest


class ModelProposalValidationReport(BaseModel):
    status: str
    repaired: bool = False
    errors: list[str] = Field(default_factory=list)
    budget_blocked: bool = False
    action_count: int = 0


class Planner:
    def __init__(self, model: Optional[ModelProvider] = None):
        self.model = model
        self.last_validation_report: Optional[ModelProposalValidationReport] = None

    def create_plan(self, goal: str, context: str = "") -> ExecutionPlan:
        if self.model is not None:
            try:
                response = self.model.generate(
                    ModelRequest(
                        messages=[
                            ModelMessage(role="system", content=SYSTEM_PLANNER_PROMPT),
                            ModelMessage(role="user", content=project_plan_prompt(goal, context)),
                        ],
                        temperature=0.1,
                    )
                )
                if response.content.strip():
                    return self._fallback_plan(goal, context, model_notes=response.content.strip())
            except Exception:
                pass
        return self._fallback_plan(goal, context)

    def _fallback_plan(self, goal: str, context: str, model_notes: Optional[str] = None) -> ExecutionPlan:
        steps = [
            PlanStep(
                id="inspect",
                title="Inspect project context",
                rationale="Read existing instructions, metadata, and memory before proposing changes.",
                verification="Confirm project files and .pa memory are present.",
            ),
            PlanStep(
                id="decompose",
                title="Decompose the goal into bounded tasks",
                rationale="Keep execution explicit and reviewable.",
                verification="Each task has a clear outcome and risk note.",
            ),
            PlanStep(
                id="verify",
                title="Identify verification commands or document checks",
                rationale="Continuation should be driven by evidence, not optimism.",
                requires_shell=True,
                verification="Commands remain approval-gated until execution mode is implemented.",
            ),
        ]
        summary = "Deterministic local plan scaffold."
        if model_notes:
            summary = f"Model-assisted plan notes captured; deterministic scaffold retained.\n\n{model_notes}"
        risks = ["Autonomous execution is implemented as bounded, approval-gated model-proposed batches."]
        if not context:
            risks.append("Project context is sparse; run pa init and pa status first.")
        return ExecutionPlan(goal=goal, summary=summary, steps=steps, risks=risks)

    def propose_file_content(self, goal: str, relative_path: str, current_content: str, context: str) -> str:
        if self.model is None:
            raise RuntimeError("A model provider is required for model-generated patch proposals.")
        prompt = f"""Goal:
{goal}

Target file:
{relative_path}

Project context:
{context}

Current file content:
```text
{current_content}
```

Return only the complete replacement content for the target file. Do not wrap it in Markdown fences.
"""
        response = self.model.generate(
            ModelRequest(
                messages=[
                    ModelMessage(role="system", content="You produce complete file replacement content for approval-gated local patches."),
                    ModelMessage(role="user", content=prompt),
                ],
                temperature=0.1,
            )
        )
        content = response.content.strip()
        return content + ("\n" if content else "")

    def propose_execution_batch(
        self,
        goal: str,
        context: str,
        max_file_modifications: int = 1,
        max_shell_commands: int = 1,
    ) -> ExecutionBatch:
        if self.model is None:
            raise RuntimeError("A model provider is required for autonomous execution batch proposals.")
        self.last_validation_report = None
        prompt = f"""Propose one bounded local execution batch for this project goal.

Goal:
{goal}

Project context:
{context}

Budgets:
- max_file_modifications: {max_file_modifications}
- max_shell_commands: {max_shell_commands}

Return only JSON matching this shape:
{{
  "goal": "short restatement",
  "file_writes": [
    {{"id": "write-note", "path": "workspace-relative/path.txt", "content": "complete replacement content", "rationale": "why this edit helps", "risk": "what could go wrong", "expected_outcome": "how to tell this worked", "expected_files_changed": ["workspace-relative/path.txt"], "success_criteria": "explicit success condition", "depends_on": []}}
  ],
  "shell_commands": [
    {{"id": "run-tests", "command": "pytest", "timeout": 120, "rationale": "why this command helps", "risk": "what could go wrong", "expected_outcome": "what output or status indicates success", "expected_command_output": "expected output fragment or empty", "success_criteria": "exit code 0", "depends_on": ["write-note"]}}
  ]
}}

Rules:
- Propose at most the budgeted number of file writes and shell commands.
- Use only workspace-relative file paths.
- Do not include absolute paths or parent-directory traversal.
- Do not include destructive commands, sudo, network access, or git push.
- Prefer a small file write plus a verification command when useful.
- Include a concise id, rationale, risk, expected_outcome, and success_criteria for every proposed action.
- Use depends_on to describe ordering dependencies between action IDs.
- If no safe action is clear, return empty arrays.
"""
        response = self._generate_batch_response(prompt)
        repaired = False
        errors: list[str] = []
        try:
            payload = self._extract_json_object(response.content)
        except RuntimeError as exc:
            repaired = True
            errors.append(str(exc))
            response = self._repair_batch_response(prompt, response.content, str(exc))
            payload = self._extract_json_object(response.content)
        try:
            batch = ExecutionBatch.model_validate(payload)
        except ValidationError as exc:
            repaired = True
            errors.append(str(exc))
            response = self._repair_batch_response(prompt, response.content, str(exc))
            payload = self._extract_json_object(response.content)
            try:
                batch = ExecutionBatch.model_validate(payload)
            except ValidationError as second_exc:
                self.last_validation_report = ModelProposalValidationReport(status="rejected", repaired=repaired, errors=[*errors, str(second_exc)])
                raise RuntimeError(f"Model returned an invalid execution batch: {second_exc}") from second_exc
        if len(batch.file_writes) > max_file_modifications:
            self.last_validation_report = ModelProposalValidationReport(
                status="budget_blocked",
                repaired=repaired,
                errors=[*errors, "Model proposed too many file writes for the execution budget."],
                budget_blocked=True,
                action_count=batch.action_count,
            )
            raise RuntimeError("Model proposed too many file writes for the execution budget.")
        if len(batch.shell_commands) > max_shell_commands:
            self.last_validation_report = ModelProposalValidationReport(
                status="budget_blocked",
                repaired=repaired,
                errors=[*errors, "Model proposed too many shell commands for the execution budget."],
                budget_blocked=True,
                action_count=batch.action_count,
            )
            raise RuntimeError("Model proposed too many shell commands for the execution budget.")
        self.last_validation_report = ModelProposalValidationReport(
            status="accepted",
            repaired=repaired,
            errors=errors,
            action_count=batch.action_count,
        )
        return batch

    def _generate_batch_response(self, prompt: str):
        if self.model is None:
            raise RuntimeError("A model provider is required for autonomous execution batch proposals.")
        return self.model.generate(
            ModelRequest(
                messages=[
                    ModelMessage(role="system", content="You propose strict JSON execution batches for an approval-gated local agent runtime."),
                    ModelMessage(role="user", content=prompt),
                ],
                temperature=0.1,
            )
        )

    def _repair_batch_response(self, original_prompt: str, invalid_response: str, error: str):
        if self.model is None:
            raise RuntimeError("A model provider is required for autonomous execution batch proposals.")
        repair_prompt = f"""The previous execution batch response was invalid.

Error:
{error}

Original request:
{original_prompt}

Invalid response:
{invalid_response}

Return only a corrected JSON object matching the requested schema. Do not include Markdown fences or explanation.
"""
        return self.model.generate(
            ModelRequest(
                messages=[
                    ModelMessage(role="system", content="You repair invalid JSON for an approval-gated execution batch. Return only valid JSON."),
                    ModelMessage(role="user", content=repair_prompt),
                ],
                temperature=0,
            )
        )

    @staticmethod
    def _extract_json_object(content: str) -> dict:
        stripped = content.strip()
        if stripped.startswith("```"):
            stripped = re.sub(r"^```(?:json)?\s*", "", stripped)
            stripped = re.sub(r"\s*```$", "", stripped)
        try:
            payload = json.loads(stripped)
        except json.JSONDecodeError as exc:
            match = re.search(r"\{.*\}", stripped, re.DOTALL)
            if not match:
                raise RuntimeError("Model did not return a JSON object.") from exc
            payload = json.loads(match.group(0))
        if not isinstance(payload, dict):
            raise RuntimeError("Model did not return a JSON object.")
        return payload
