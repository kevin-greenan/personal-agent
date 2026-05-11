from pathlib import Path

from pa.agent.verifier import Verifier
from pa.memory.store import ProjectMemoryStore
from pa.project.inspect import ProjectCommand
from pa.safety.policy import SafetyPolicy
from pa.tools.shell import ShellTool


def test_verifier_discovers_commands_from_project_context(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n[project.optional-dependencies]\ndev = ["pytest"]\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    store = ProjectMemoryStore(tmp_path)
    store.init()
    plan = Verifier(tmp_path, store).create_plan()
    assert any(command.command == "pytest" for command in plan.commands)
    assert "Project context was generated" in plan.notes[0]
    assert (tmp_path / ".pa" / "project_context.json").exists()


def test_verifier_run_records_command_results(tmp_path: Path) -> None:
    store = ProjectMemoryStore(tmp_path)
    store.init()
    verifier = Verifier(tmp_path, store)
    plan = verifier.create_plan()
    plan.commands = [ProjectCommand(name="smoke", command="python3 -c 'print(123)'", source="test")]
    shell = ShellTool(SafetyPolicy(tmp_path), cwd=tmp_path)
    result = verifier.run(plan, shell=shell, approved=True)
    assert result.ok
    assert result.results[0].output.strip() == "123"


def test_verifier_runner_prefers_workspace_venv_bin(tmp_path: Path) -> None:
    local_bin = tmp_path / ".venv" / "bin"
    local_bin.mkdir(parents=True)
    executable = local_bin / "localcheck"
    executable.write_text("#!/bin/sh\necho local-ok\n", encoding="utf-8")
    executable.chmod(0o755)

    store = ProjectMemoryStore(tmp_path)
    store.init()
    verifier = Verifier(tmp_path, store)
    plan = verifier.create_plan()
    plan.commands = [ProjectCommand(name="local", command="localcheck", source="test")]
    shell = ShellTool(SafetyPolicy(tmp_path), cwd=tmp_path)
    result = verifier.run(plan, shell=shell, approved=True)
    assert result.ok
    assert result.results[0].output.strip() == "local-ok"
