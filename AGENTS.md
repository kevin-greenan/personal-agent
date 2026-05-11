# Instructions for coding agents

This repository is a local-first personal agent runtime. Treat safety and inspectability as product requirements, not implementation details.

## Working principles

- Keep the CLI runnable locally with minimal dependencies.
- Prefer explicit Pydantic models over untyped dictionaries at module boundaries.
- Keep model reasoning, tool execution, safety policy, and loop orchestration separate.
- Default to read-only behavior.
- Do not add autonomous file writes or shell execution without approval gates and tests.
- Never run `sudo`.
- Never push to a remote unless the user explicitly requests it.
- Do not modify files outside the active workspace unless the user explicitly approves.
- Keep structured artifacts human-readable JSON or Markdown.

## Useful commands

- Install editable package: `python -m pip install -e ".[dev]"`
- Run tests: `pytest`
- Run CLI locally: `pa --help`
- Smoke check without install: `python -m pa.cli --help`

## Test expectations

Add or update tests for:

- workspace boundary behavior
- write/shell approval requirements
- destructive command detection
- memory file layout changes
- loop artifact schema changes

## Design taste

Build the bones before autonomy. A stub with a precise interface and tests is better than fake autonomous behavior.
