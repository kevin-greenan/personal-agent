from typer.testing import CliRunner

import pa.cli
from pa.agent.planner import Planner
from pa.cli import app
from pa.models.base import ModelRequest, ModelResponse


class FakeBatchModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content='{"goal":"write note","file_writes":[{"path":"note.md","content":"# Note\\n"}],"shell_commands":[]}',
            provider=self.name,
            model=self.model,
        )


class CountingBatchModel:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: ModelRequest) -> ModelResponse:
        if "Return only JSON matching this shape" not in request.messages[-1].content:
            return ModelResponse(content="plan notes", provider=self.name, model=self.model)
        self.calls += 1
        return ModelResponse(
            content=(
                '{"goal":"write note","file_writes":['
                f'{{"path":"note{self.calls}.md","content":"# Note {self.calls}\\n"}}'
                '],"shell_commands":[]}'
            ),
            provider=self.name,
            model=self.model,
        )


class MultiActionModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        if "Return only JSON matching this shape" not in request.messages[-1].content:
            return ModelResponse(content="plan notes", provider=self.name, model=self.model)
        return ModelResponse(
            content=(
                '{"goal":"write notes","file_writes":['
                '{"path":"a.md","content":"# A\\n","rationale":"Create A","risk":"Low"}'
                '],"shell_commands":[{"command":"python3 -c \\"print(42)\\"","timeout":120,"rationale":"Smoke output","risk":"Runs Python"}]}'
            ),
            provider=self.name,
            model=self.model,
        )


def test_init_and_status(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    init_result = runner.invoke(app, ["init"])
    assert init_result.exit_code == 0
    status_result = runner.invoke(app, ["status"])
    assert status_result.exit_code == 0
    assert '"memory_initialized": true' in status_result.output
    assert '"model_provider": "ollama"' in status_result.output


def test_ask_returns_synthesized_answer(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    runner = CliRunner()
    runner.invoke(app, ["inspect"])
    result = runner.invoke(app, ["ask", "how is this project coming along?"])
    assert result.exit_code == 0
    assert "Project progress" in result.output
    assert "Short version" in result.output


def test_summarize_command_writes_compressed_context(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    runner = CliRunner()
    runner.invoke(app, ["inspect"])
    result = runner.invoke(app, ["summarize"])
    assert result.exit_code == 0
    assert "Compressed project context" in result.output
    assert (tmp_path / ".pa" / "context_summary.md").exists()


def test_remember_command_curates_project_memory(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["remember", "style", "Prefer explicit interfaces", "--body", "Avoid hidden magic."])
    assert result.exit_code == 0
    assert "Remembered style rule" in result.output
    memory_text = (tmp_path / ".pa" / "memory.md").read_text(encoding="utf-8")
    assert "Prefer explicit interfaces" in memory_text
    assert "Avoid hidden magic" in memory_text


def test_remember_run_promotes_summary(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    run_dir = tmp_path / ".pa" / "runs" / "run-1"
    run_dir.mkdir(parents=True)
    (run_dir / "summary.md").write_text("Loop finished cleanly.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["remember", "run", "run-1"])
    assert result.exit_code == 0
    assert "Remembered run summary" in result.output
    assert "Loop finished cleanly" in (tmp_path / ".pa" / "loop_summaries.md").read_text(encoding="utf-8")


def test_schedule_commands_create_list_and_run_safe_action(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    create = runner.invoke(app, ["schedule", "daily-summary", "--action", "summarize", "--interval", "daily"])
    listed = runner.invoke(app, ["schedules"])
    run = runner.invoke(app, ["schedule-run", "daily-summary"])

    assert create.exit_code == 0
    assert listed.exit_code == 0
    assert "daily-summary" in listed.output
    assert run.exit_code == 0
    assert "Compressed project context" in run.output
    assert "ok" in (tmp_path / ".pa" / "schedules.json").read_text(encoding="utf-8")


def test_doc_command_transforms_inline_notes(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["doc", "Cache RFC", "--notes", "Add local cache."])
    assert result.exit_code == 0
    assert "# Cache RFC" in result.output
    assert "## Proposal" in result.output


def test_doc_command_reads_workspace_file(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "notes.md").write_text("Add local cache.\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["doc", "Cache Summary", "--file", "notes.md", "--format", "summary"])
    assert result.exit_code == 0
    assert "Add local cache." in result.output


def test_scaffold_dry_run_does_not_write_files(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["scaffold", "build a tiny CLI", "--dry-run"])
    assert result.exit_code == 0
    assert "Scaffold plan" in result.output
    assert "Dry-run scaffold artifacts" in result.output
    assert not (tmp_path / "pyproject.toml").exists()
    assert list((tmp_path / ".pa" / "runs").glob("*/scaffold_plan.json"))


def test_scaffold_apply_writes_files(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["scaffold", "build a tiny CLI", "--apply", "--yes"])
    assert result.exit_code == 0
    assert (tmp_path / "pyproject.toml").exists()
    assert (tmp_path / "src" / tmp_path.name.replace("-", "_") / "cli.py").exists()


def test_scaffold_blocks_existing_files_without_override(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "README.md").write_text("# Existing\n", encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["scaffold", "build a tiny CLI", "--dry-run"])
    assert result.exit_code == 2
    assert "would modify existing files" in result.output


def test_inspect_writes_project_context(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["inspect"])
    assert result.exit_code == 0
    assert "Saved project context" in result.output
    assert (tmp_path / ".pa" / "project_context.json").exists()


def test_verify_dry_run_writes_plan(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    runner = CliRunner()
    result = runner.invoke(app, ["verify"])
    assert result.exit_code == 0
    assert "Discovered verification commands" in result.output
    assert "pytest" in result.output
    assert list((tmp_path / ".pa" / "runs").glob("*/verification_plan.json"))


def test_verify_run_yes_executes_commands(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Makefile").write_text('test:\n\tpython3 -c "print(\\"ok\\")"\n', encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["verify", "--run", "--yes"])
    assert result.exit_code == 0
    assert "ok: make test" in result.output
    assert "ok" in result.output
    assert list((tmp_path / ".pa" / "runs").glob("*/verification_results.json"))


def test_verify_run_declined_does_not_execute(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Makefile").write_text('test:\n\tpython3 -c "print(\\"ok\\")"\n', encoding="utf-8")
    runner = CliRunner()
    result = runner.invoke(app, ["verify", "--run"], input="n\n")
    assert result.exit_code == 0
    assert "Verification not run" in result.output
    assert not list((tmp_path / ".pa" / "runs").glob("*/verification_results.json"))


def test_repl_help_and_exit(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["repl", "--plain"], input="help\nexit\n")
    assert result.exit_code == 0
    assert "plain session" in result.output
    assert "Commands:" in result.output


def test_loop_dry_run(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "make a plan", "--dry-run"])
    assert result.exit_code == 0
    assert "Loop checkpoint complete" in result.output


def test_loop_resume_checkpoint(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "make a plan", "--dry-run"])
    assert result.exit_code == 0
    run_id = next((tmp_path / ".pa" / "runs").iterdir()).name
    resumed = runner.invoke(app, ["loop", "ignored", "--resume", run_id])
    assert resumed.exit_code == 0
    assert "Loop checkpoint complete" in resumed.output


def test_loop_dry_run_batch_does_not_write_file(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write note", "--file", "note.md", "--content", "# Note\n"])
    assert result.exit_code == 0
    assert "Pending approval" in result.output
    assert not (tmp_path / "note.md").exists()
    assert list((tmp_path / ".pa" / "runs").glob("*/approval_session.json"))


def test_loop_run_batch_yes_writes_file(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write note", "--run", "--file", "note.md", "--content", "# Note\n", "--yes"])
    assert result.exit_code == 0
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"
    assert list((tmp_path / ".pa" / "runs").glob("*/execution_results.json"))


def test_loop_run_command_prints_output(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "run smoke", "--run", "--command", 'python3 -c "print(42)"', "--yes"])
    assert result.exit_code == 0
    assert "ok: python3 -c" in result.output
    assert "42" in result.output


def test_loop_auto_requires_model_flag(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write note", "--auto"])
    assert result.exit_code == 2
    assert "--auto requires --use-model" in result.output


def test_loop_auto_uses_model_to_propose_batch(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pa.cli, "_planner", lambda use_model=False: Planner(FakeBatchModel()))
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write note", "--auto", "--use-model"])
    assert result.exit_code == 0
    assert "Pending approval" in result.output
    assert "Proposed execution batch" in result.output
    assert "write: note.md" in result.output
    assert not (tmp_path / "note.md").exists()
    assert list((tmp_path / ".pa" / "runs").glob("*/execution_batch.json"))


def test_loop_auto_run_yes_applies_model_batch(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pa.cli, "_planner", lambda use_model=False: Planner(FakeBatchModel()))
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write note", "--auto", "--use-model", "--run", "--yes"])
    assert result.exit_code == 0
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"


def test_loop_auto_run_approve_only_applies_selected_action(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(pa.cli, "_planner", lambda use_model=False: Planner(MultiActionModel()))
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["loop", "write notes", "--auto", "--use-model", "--run", "--yes", "--approve-only", 'python3 -c "print(42)"'],
    )
    assert result.exit_code == 0
    assert not (tmp_path / "a.md").exists()
    assert "42" in result.output


def test_loop_auto_continue_runs_multiple_iterations(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    model = CountingBatchModel()
    monkeypatch.setattr(pa.cli, "_planner", lambda use_model=False: Planner(model))
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write notes", "--auto", "--continue", "--use-model", "--run", "--yes", "--max-iterations", "2"])
    assert result.exit_code == 0
    assert "Continuation iterations" in result.output
    assert (tmp_path / "note1.md").read_text(encoding="utf-8") == "# Note 1\n"
    assert (tmp_path / "note2.md").read_text(encoding="utf-8") == "# Note 2\n"
    assert list((tmp_path / ".pa" / "runs").glob("*/iterations/001/execution_results.json"))


def test_loop_continue_requires_auto(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write notes", "--continue", "--use-model"])
    assert result.exit_code == 2
    assert "--continue requires --auto" in result.output


def test_loop_verify_each_requires_continue(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["loop", "write notes", "--verify-each"])
    assert result.exit_code == 2
    assert "--verify-each requires --continue" in result.output


def test_loop_auto_continue_verify_each_runs_verification(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    (tmp_path / "Makefile").write_text('test:\n\tpython3 -c "print(\\"ok\\")"\n', encoding="utf-8")
    monkeypatch.setattr(pa.cli, "_planner", lambda use_model=False: Planner(FakeBatchModel()))
    runner = CliRunner()
    result = runner.invoke(
        app,
        ["loop", "write note", "--auto", "--continue", "--verify-each", "--use-model", "--run", "--yes", "--max-iterations", "1"],
    )
    assert result.exit_code == 0
    assert "verification: ok" in result.output
    assert list((tmp_path / ".pa" / "runs").glob("*/iterations/001/verification_results.json"))


def test_review_command_reports_non_git_workspace(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["review"])
    assert result.exit_code == 0
    assert '"is_git_repo": false' in result.output


def test_rollback_command_writes_guidance(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    loop_result = runner.invoke(app, ["loop", "write note", "--run", "--file", "note.md", "--content", "# Note\n", "--yes"])
    assert loop_result.exit_code == 0
    run_id = next((tmp_path / ".pa" / "runs").iterdir()).name

    result = runner.invoke(app, ["rollback", run_id])

    assert result.exit_code == 0
    assert "Rollback guidance" in result.output
    assert (tmp_path / ".pa" / "runs" / run_id / "rollback_plan.md").exists()


def test_do_dry_run_does_not_write_target(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["do", "write note", "--file", "note.md", "--content", "# Note\n", "--dry-run"])
    assert result.exit_code == 0
    assert "Dry-run artifacts written" in result.output
    assert not (tmp_path / "note.md").exists()


def test_do_yes_applies_patch(tmp_path, monkeypatch) -> None:
    monkeypatch.chdir(tmp_path)
    runner = CliRunner()
    result = runner.invoke(app, ["do", "write note", "--file", "note.md", "--content", "# Note\n", "--yes"])
    assert result.exit_code == 0
    assert "Applied patch to note.md" in result.output
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"
