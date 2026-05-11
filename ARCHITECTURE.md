# personal-agent architecture plan

## Goal

`personal-agent` is a local-first runtime for bounded project work. It is not a chatbot. It is a CLI-oriented worker with explicit state, inspectable tools, conservative safety policy, project memory, and verification-oriented execution loops.

The MVP builds the orchestration bones:

- project initialization and memory layout
- read-only project inspection
- saved project context mapping
- model-agnostic planning interfaces
- Ollama HTTP adapter
- controlled filesystem, shell, git, and search tools
- multi-file scaffold batches
- dry-run loop state and artifacts
- approved single-patch execution
- approved loop execution batches for bounded file writes and shell commands
- approved verification command discovery and execution
- resumable loop checkpoints
- approval session artifacts
- reviewer reports
- rollback guidance from run artifacts
- markdown decision and loop summary memory
- deliberate memory curation for decisions, commands, style rules, notes, and run summaries
- safe local schedule definitions and explicit scheduled action runner
- compressed context summaries
- model-assisted patch proposals routed through approval
- model-proposed structured execution batches routed through approval
- bounded continuation loops that propose, execute, review, and checkpoint per iteration
- optional verification execution after each continuation batch
- review and verification observations carried into the next model proposal
- one-shot malformed JSON repair for model-proposed execution batches
- action-level rationale/risk fields on proposed file writes and shell commands
- action-level expected outcome fields for approval review
- selective approval records with approved and denied targets
- REPL run inspection for recent run artifacts, approvals, and diffs
- concrete disabled-by-default OpenAI-compatible cloud model adapter
- concrete disabled-by-default URL fetch research adapter
- synthesized project answers with optional model grounding
- terminal panel interface for interactive work
- disabled-by-default cloud model and browser/research adapter boundaries
- audit logging
- safety checks before writes or shell execution

## Boundaries

### CLI

`pa.cli` owns user-facing commands:

- `pa init`
- `pa ask`
- `pa plan`
- `pa summarize`
- `pa remember`
- `pa schedule`
- `pa schedules`
- `pa schedule-run`
- `pa doc`
- `pa scaffold`
- `pa status`
- `pa inspect`
- `pa verify`
- `pa loop --dry-run`
- `pa loop --resume`
- `pa do`
- `pa review`
- `pa rollback`
- `pa repl`

The CLI should stay thin. It wires configuration, memory, model adapter, safety policy, and orchestration classes.

`pa repl` starts a curses-based terminal interface when attached to a TTY. It shows a scoped file tree, a main Agent panel with command history/output and embedded input, plus a horizontal runtime strip. It supports plain and slash-style commands, plus history scrolling. It falls back to a plain text loop for non-TTY use.

### Agent orchestration

`pa.agent` owns deterministic control flow:

- planner: turns a goal plus context into an execution plan
- executor: approved bounded tool execution coordinator
- verifier: test/build/document check coordinator
- reviewer: critique of workspace changes and risks
- loop: bounded iterative state machine
- state: Pydantic models for loop state and artifacts

The MVP loop can ask a local model to invent structured execution batches, then routes each batch through validation, diff preview, approval session artifacts, budgets, and safety checks before execution. It creates resumable checkpoints, can run one approved verifier step, can execute one explicit or model-proposed approval-gated batch, and can continue through multiple approved model-proposed batches until budgets or stop conditions end the run. In continuation mode, review reports and optional verification results become part of the next proposal context.

Approval sessions capture every requested action plus its rationale, risk, and expected outcome. A caller may approve the whole batch or restrict execution to selected action targets; denied targets are retained in the approval artifact.

### Tools

`pa.tools` exposes explicit tool classes with structured request/result objects. Tools do not decide whether an action is allowed; they ask `SafetyPolicy` first.

Initial tools:

- filesystem read/list/write stub with safety checks
- shell command execution with approval checks
- git read-only commands
- ripgrep search with Python fallback
- markdown document transformation
- patch proposal/apply tool with unified diff previews

### Safety

`pa.safety` centralizes permissions:

- default read-only mode
- workspace boundary checks
- no `sudo`
- network-deny command heuristics
- destructive shell command detection
- write and shell approval requirements
- output redaction

### Memory

`pa.memory` stores simple Markdown and JSON:

- `.pa/project.json`
- `.pa/project_context.json`
- `.pa/memory.md`
- `.pa/history.jsonl`
- `.pa/architecture.md`
- `.pa/decisions.md`
- `.pa/loop_summaries.md`
- `.pa/context_summary.md`
- `.pa/schedules.json`
- optional global preferences under the user's home directory

`pa remember` is the deliberate curation path. It promotes decisions, known commands, style rules, free-form notes, and selected run summaries into those markdown files so durable project memory is not only a side effect of loop execution.

`pa schedule` records local schedule definitions for safe actions (`verify`, `summarize`, `review`, and `status`). The runtime does not start a hidden daemon; external schedulers can call `pa schedule-run <name>` explicitly, and verification still uses the normal approval and dry-run gates.

### Models

`pa.models` defines a provider interface and an Ollama adapter. The planner can operate without a model by creating a deterministic scaffold plan, which keeps the MVP runnable even when Ollama is not installed.

## Structured artifacts

Loop runs write:

- `.pa/runs/<run_id>/execution_plan.json`
- `.pa/runs/<run_id>/loop_state.json`
- `.pa/runs/<run_id>/audit_log.json`
- `.pa/runs/<run_id>/summary.md`
- `.pa/runs/<run_id>/verification_plan.json`
- `.pa/runs/<run_id>/verification_results.json`
- `.pa/runs/<run_id>/approval_session.json`
- `.pa/runs/<run_id>/execution_batch.json`
- `.pa/runs/<run_id>/execution_results.json`
- `.pa/runs/<run_id>/patch.diff`
- `.pa/runs/<run_id>/patch_proposal.json`
- `.pa/runs/<run_id>/patch_proposals.json`
- `.pa/runs/<run_id>/scaffold_plan.json`
- `.pa/runs/<run_id>/rollback_plan.md`
- `.pa/runs/<run_id>/iterations/<nnn>/execution_batch.json`
- `.pa/runs/<run_id>/iterations/<nnn>/approval_session.json`
- `.pa/runs/<run_id>/iterations/<nnn>/execution_results.json`
- `.pa/runs/<run_id>/iterations/<nnn>/review_report.json`
- `.pa/runs/<run_id>/iterations/<nnn>/verification_plan.json`
- `.pa/runs/<run_id>/iterations/<nnn>/verification_results.json`

## Release posture

The README "Done polish checklist" is complete for the MVP release target. Future work should be tracked as fresh issues or roadmap entries rather than reopening this architecture plan's original near-term checklist.
