# personal-agent

A lightweight, local-first personal agent runtime for engineering and non-engineering project work.

`personal-agent` is not a chatbot. It is an inspectable CLI worker with project awareness, explicit state, controlled tools, safety gates, memory files, and bounded loop primitives.

## MVP status

Implemented commands:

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

The loop can create dry-run checkpoints, resume checkpoints, and execute one approved verifier step.
It can also execute one explicit approval-gated batch containing a bounded file write and/or shell command.
With `--auto --use-model`, the local model can propose one structured execution batch for review before anything runs.
With `--continue`, the loop can keep proposing and executing approved model batches until iteration or execution budgets stop it.
With `--verify-each`, continuation runs discovered verification commands after each approved batch and feeds review/verification observations into the next proposal.
With `--approve-only`, execution can approve a subset of proposed action targets while recording denied targets in the approval session.
Proposed actions include rationale, risk, and expected outcome fields so approval review is inspectable.
`pa do` can still apply one explicit file-content patch after approval when you want direct control.
`pa verify --run` can execute discovered verification commands after approval.

## Install

```bash
python -m pip install ".[dev]"
```

For active development, editable installs are useful when your Python packaging toolchain supports them:

```bash
python -m pip install -e ".[dev]"
```

Smoke-check the installed console command:

```bash
pa --help
pa status
```

Optional shell completion is provided by Typer:

```bash
pa --install-completion
pa --show-completion
```

## Usage

Initialize project memory:

```bash
pa init
```

Ask a read-only question about the current project:

```bash
pa ask "explain this project"
pa ask "how is this project coming along?"
pa ask "what are the risks right now?"
pa ask "what test commands exist?"
pa ask "how is this project coming along?" --use-model
```

Create a structured execution plan:

```bash
pa plan "add authentication tests"
```

Compress project context and recent history:

```bash
pa summarize
```

Deliberately promote useful facts into project memory:

```bash
pa remember decision "Keep the loop bounded" --body "Budgets and checkpoints make autonomous work inspectable."
pa remember style "Prefer explicit interfaces" --body "Avoid hidden magic in orchestration code."
pa remember command tests --body "pytest"
pa remember note "Verifier next step" --body "Expand document checks after command verification is stable."
pa remember run <run_id>
```

Create safe local schedule definitions for cron, launchd, or manual maintenance:

```bash
pa schedule daily-summary --action summarize --interval daily
pa schedule weekly-verify --action verify --interval weekly
pa schedules
pa schedule-run daily-summary
pa schedule-run weekly-verify --dry-run
pa schedule-run weekly-verify --run --yes
```

Transform local notes into a Markdown draft:

```bash
pa doc "Cache RFC" --notes "Add a local cache for repeated project inspection."
pa doc "Cache Summary" --file notes.md --format summary
```

Create a multi-file project scaffold as one approval-gated batch:

```bash
pa scaffold "build a small Python CLI app" --dry-run
pa scaffold "build a small Python CLI app" --apply
pa scaffold "build a small Python CLI app" --apply --yes
pa scaffold "create basic project docs" --template basic --apply --yes
pa scaffold "refresh scaffold" --allow-overwrite --dry-run
```

Inspect local agent status:

```bash
pa status
```

Build a saved project context map:

```bash
pa inspect
pa inspect --json
```

Discover verification commands without running them:

```bash
pa verify
pa verify --dry-run
```

Run discovered verification commands after approval:

```bash
pa verify --run
pa verify --run --yes
```

Run a bounded dry-run loop:

```bash
pa loop "work through this task with bounded autonomy" --dry-run
pa loop "add a short project note" --auto --use-model
pa loop "add a short project note" --auto --use-model --run --yes
pa loop "add a note and run a smoke check" --auto --use-model --run --yes --approve-only notes/example.md
pa loop "work through a tiny documentation update" --auto --continue --use-model --run --yes --max-iterations 3
pa loop "work through a tiny documentation update" --auto --continue --verify-each --use-model --run --yes --max-iterations 3
pa loop "verify current work" --run --run-verifier --yes
pa loop "write a project note" --file notes/example.md --content "# Example\n"
pa loop "write a project note" --run --file notes/example.md --content "# Example\n" --yes
pa loop "run a smoke command" --run --command "python3 -c 'print(1)'" --yes
pa loop "ignored on resume" --resume <run_id>
```

Execute one approved file edit:

```bash
pa do "write a project note" --file notes/example.md --content "# Example\n" --dry-run
pa do "write a project note" --file notes/example.md --content "# Example\n"
```

Ask Ollama to generate replacement content for a file, still with diff preview and approval:

```bash
pa do "rewrite the note more clearly" --file notes/example.md --use-model --dry-run
```

Use `--yes` to approve the single proposed patch non-interactively:

```bash
pa do "write a project note" --file notes/example.md --content "# Example\n" --yes
```

Review workspace changes and risk:

```bash
pa review
```

Generate rollback guidance from a saved run without reverting anything automatically:

```bash
pa rollback <run_id>
```

Start the interactive panel session:

```bash
pa repl
```

The terminal UI has a file tree panel, a large Agent panel with embedded input, and a horizontal runtime stats strip at the bottom. In non-TTY contexts or tests, use the plain fallback:

```bash
pa repl --plain
```

Inside either session:

```text
status
/status
inspect
plan add a verifier runner
verify
/scaffold build a small Python CLI app
loop summarize next steps
runs
show latest
remember command tests "pytest"
ask what has been implemented so far?
clear
exit
```

In the panel UI, use PageUp/PageDown to scroll output history and Up/Down to recall prior commands.

## Ollama

The MVP includes an Ollama adapter using the local HTTP API. By default it targets:

- base URL: `http://localhost:11434`
- model: `llama3.1`

If Ollama is unavailable, planning falls back to a deterministic local plan scaffold so the CLI remains useful offline.

## Project memory

`pa init` creates:

```text
.pa/
  project.json
  project_context.json
  memory.md
  history.jsonl
  architecture.md
  decisions.md
  loop_summaries.md
  context_summary.md
```

Loop runs create:

```text
.pa/runs/<run_id>/
  execution_plan.json
  loop_state.json
  audit_log.json
  summary.md
  verification_plan.json
  verification_results.json
  approval_session.json
  execution_batch.json
  execution_results.json
  patch.diff
  patch_proposal.json
  patch_proposals.json
  scaffold_plan.json
  iterations/
    001/
      execution_batch.json
      approval_session.json
      patch.diff
      patch_proposals.json
      execution_results.json
      review_report.json
      verification_plan.json
      verification_results.json
```

## Examples

The `examples/basic-notes` workspace shows a small non-code project you can use to try inspection, document drafting, deliberate memory curation, and scheduled summaries.

`approval_session.json` records all requested actions, per-action rationale/risk, approved targets, and denied targets.
`pa repl` can inspect recent runs with `runs` and show proposal, approval, and diff details with `show latest` or `show <run_id>`.

## Design rationale

The project is split into clear boundaries:

- `pa.models`: model provider interfaces and adapters
- `pa.agent`: planning and loop orchestration
- `pa.agent.executor`: approved bounded execution
- `pa.agent.reviewer`: workspace change review
- `pa.agent.planner`: deterministic plans plus model-proposed structured execution batches
- `pa.agent.loop`: bounded continuation with review/verification-aware replanning context
- `pa.safety.approvals`: batch and selective approval records
- `pa.tools`: controlled local capabilities
- `pa.safety`: policy, approvals, and redaction
- `pa.models.cloud`: disabled-by-default cloud provider boundary
- `pa.tools.research`: local synthesis and disabled-by-default URL fetch boundary
- `pa.memory`: markdown/json project memory
- `pa.logging`: audit log models and writer

The runtime should be deterministic around probabilistic model output. Models may propose plans, but the host program owns permissions, state transitions, artifacts, and verification.

## Done polish checklist

These are the distinct product polishes that would move the runtime from MVP-complete to product-complete:

- [x] Interactive approval review in `pa repl`: inspect proposed actions, diffs, rationale, risk, and expected outcomes before approving.
- [x] Curses-native approve/deny controls: approve all, deny all, or approve selected action targets without leaving the panel UI.
- [x] Editable approval sessions: modify proposed action targets, shell timeouts, or file content before execution, with edited approvals recorded.
- [x] Run artifact browser: browse runs, iterations, diffs, approvals, verification results, and review reports from the TTY without opening JSON files manually.
- [x] Stronger action schemas: add action IDs, dependencies, expected files changed, expected command outputs, and explicit success criteria.
- [x] Model proposal validation reports: explain why a model batch was accepted, repaired, rejected, or budget-blocked.
- [x] Verification-aware continuation polish: summarize verification failures and force the next proposal to address them directly.
- [x] Provider configuration UX: project/global config files for Ollama and optional cloud adapters, with `pa status` showing provider health.
- [x] Cloud adapter hardening: local fake-transport tests, timeout handling, clear auth errors, and provider-specific response normalization.
- [x] Research source handling: local note/source ingestion, source extraction, citation tracking, and disabled-by-default URL fetching.
- [x] Memory curation commands: promote run summaries, decisions, commands, and style rules into project memory deliberately.
- [x] Background/scheduled runs: safe local scheduling for recurring checks, summaries, or maintenance tasks.
- [x] Undo/rollback guidance: generate rollback plans from patches, git state, and run artifacts.
- [x] Packaging polish: release metadata, shell completion docs, example projects, and installation smoke tests.
- [x] UX copy pass: make CLI and REPL messages consistent, concise, and oriented around the next safe action.

## Development

```bash
pytest
python -m pa.cli --help
```
