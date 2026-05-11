from pathlib import Path

from pa.agent.executor import ExecutionBatch, Executor, FileWriteAction, ShellCommandAction
from pa.agent.state import LoopBudgets
from pa.memory.store import ProjectMemoryStore
from pa.safety.policy import SafetyPolicy


def test_executor_batch_requires_budget_for_file_writes(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    executor = Executor(tmp_path, memory, SafetyPolicy(tmp_path))

    result = executor.run_batch(batch, LoopBudgets(dry_run=False, max_file_modifications=0), approved=True)

    assert not result.ok
    assert "budget" in result.error
    assert not (tmp_path / "note.md").exists()


def test_executor_batch_applies_approved_file_write(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    executor = Executor(tmp_path, memory, SafetyPolicy(tmp_path))

    patch_batch, proposal_result = executor.propose_file_writes(batch)
    result = executor.run_batch(
        batch,
        LoopBudgets(dry_run=False, max_file_modifications=1),
        approved=True,
        patch_batch=patch_batch,
    )

    assert proposal_result.ok
    assert result.ok
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"


def test_executor_batch_runs_approved_shell_command(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="run command", shell_commands=[ShellCommandAction(command='python3 -c "print(7)"')])
    executor = Executor(tmp_path, memory, SafetyPolicy(tmp_path))

    result = executor.run_batch(batch, LoopBudgets(dry_run=False, max_shell_commands=1), approved=True)

    assert result.ok
    assert "7" in result.results[0].output


def test_executor_batch_can_select_approved_targets(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(
        goal="write notes",
        file_writes=[
            FileWriteAction(path="a.md", content="# A\n", rationale="Create A", risk="Low"),
            FileWriteAction(
                id="write-b",
                path="b.md",
                content="# B\n",
                rationale="Create B",
                risk="Low",
                expected_files_changed=["b.md"],
                success_criteria="b.md exists",
            ),
        ],
    )
    executor = Executor(tmp_path, memory, SafetyPolicy(tmp_path))
    selected = batch.select_targets({"b.md"})
    patch_batch, proposal_result = executor.propose_file_writes(selected)

    result = executor.run_batch(
        selected,
        LoopBudgets(dry_run=False, max_file_modifications=1),
        approved=True,
        patch_batch=patch_batch,
    )

    assert proposal_result.ok
    assert result.ok
    assert selected.file_writes[0].id == "write-b"
    assert selected.file_writes[0].success_criteria == "b.md exists"
    assert not (tmp_path / "a.md").exists()
    assert (tmp_path / "b.md").read_text(encoding="utf-8") == "# B\n"


def test_file_write_action_rejects_parent_traversal() -> None:
    try:
        FileWriteAction(path="../outside.md", content="nope")
    except ValueError as exc:
        assert "workspace-relative" in str(exc)
    else:
        raise AssertionError("Expected parent traversal path to fail.")
