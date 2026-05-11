from pathlib import Path

from pa.config import AppConfig
from pa.agent.executor import ExecutionBatch, FileWriteAction
from pa.agent.loop import LoopEngine
from pa.agent.state import LoopBudgets
from pa.memory.store import ProjectMemoryStore
from pa.agent.planner import Planner
from pa.ui.session import AgentSession


def test_session_status_and_help(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("help")
    assert not should_exit
    assert "Commands:" in output
    status, _ = session.handle("status")
    assert str(tmp_path) in status


def test_session_file_tree_ignores_runtime_dirs(tmp_path: Path) -> None:
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "app.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / ".venv").mkdir()
    (tmp_path / ".venv" / "secret").write_text("ignore\n", encoding="utf-8")
    (tmp_path / "demo.egg-info").mkdir()
    (tmp_path / "demo.egg-info" / "PKG-INFO").write_text("ignore\n", encoding="utf-8")
    session = AgentSession(AppConfig(workspace=tmp_path))
    tree = "\n".join(session.file_tree())
    assert "src/" in tree
    assert "app.py" in tree
    assert ".venv" not in tree
    assert "egg-info" not in tree


def test_session_runtime_stats_include_model(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path, ollama_model="local-model"))
    stats = "\n".join(session.runtime_stats())
    assert "local-model" in stats


def test_session_slash_aliases_work(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("/status")
    assert not should_exit
    assert "memory_initialized" in output


def test_session_progress_question_is_synthesized(tmp_path: Path) -> None:
    store_dir = tmp_path / ".pa"
    store_dir.mkdir()
    (store_dir / "memory.md").write_text("# Project memory\n", encoding="utf-8")
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("ask what has been implemented so far?")
    assert not should_exit
    assert "Project progress" in output
    assert "pa verify" in output


def test_session_summarize_command(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("/summarize")
    assert not should_exit
    assert "Updated compressed context" in output
    assert (tmp_path / ".pa" / "context_summary.md").exists()


def test_session_remember_command_curates_memory(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle('remember command tests "pytest -q"')
    assert not should_exit
    assert "Remembered command" in output
    assert "pytest -q" in (tmp_path / ".pa" / "memory.md").read_text(encoding="utf-8")


def test_session_scaffold_dry_run(tmp_path: Path) -> None:
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("/scaffold build a tiny CLI")
    assert not should_exit
    assert "Scaffold dry-run" in output
    assert "pyproject.toml" in output
    assert not (tmp_path / "pyproject.toml").exists()


def test_session_scaffold_blocks_existing_files(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Existing\n", encoding="utf-8")
    session = AgentSession(AppConfig(workspace=tmp_path))
    output, should_exit = session.handle("/scaffold build a tiny CLI")
    assert not should_exit
    assert "would modify existing files" in output


def test_session_runs_and_show_latest_include_batch_details(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(
        goal="write note",
        file_writes=[
            FileWriteAction(
                id="write-note",
                path="note.md",
                content="# Note\n",
                rationale="Create a project note",
                risk="Low",
                expected_outcome="note.md exists",
                expected_files_changed=["note.md"],
                success_criteria="note.md exists",
            )
        ],
    )
    LoopEngine(memory, Planner()).run_once(
        "write note",
        LoopBudgets(dry_run=False, max_file_modifications=1),
        execution_batch=batch,
        approved=True,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    runs, _ = session.handle("runs")
    shown, _ = session.handle("show latest")

    assert "Recent runs" in runs
    assert "Create a project note" in shown
    assert "id: write-note" in shown
    assert "risk: Low" in shown
    assert "expect: note.md exists" in shown
    assert "success: note.md exists" in shown
    assert "files: note.md" in shown
    assert "approved targets: note.md" in shown


def test_session_approve_latest_applies_pending_batch(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(
        goal="write note",
        file_writes=[
            FileWriteAction(
                path="note.md",
                content="# Note\n",
                rationale="Create a project note",
                risk="Low",
                expected_outcome="note.md exists",
            )
        ],
    )
    LoopEngine(memory, Planner()).run_once(
        "write note",
        LoopBudgets(max_file_modifications=1),
        execution_batch=batch,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    output, should_exit = session.handle("approve latest")

    assert not should_exit
    assert "Approved 1 action" in output
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"
    shown, _ = session.handle("show latest")
    assert "approved targets: note.md" in shown


def test_session_approve_latest_can_select_targets(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(
        goal="write notes",
        file_writes=[
            FileWriteAction(path="a.md", content="# A\n"),
            FileWriteAction(path="b.md", content="# B\n"),
        ],
    )
    LoopEngine(memory, Planner()).run_once(
        "write notes",
        LoopBudgets(max_file_modifications=2),
        execution_batch=batch,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    output, _ = session.handle("approve latest b.md")

    assert "Approved 1 action" in output
    assert not (tmp_path / "a.md").exists()
    assert (tmp_path / "b.md").read_text(encoding="utf-8") == "# B\n"


def test_session_deny_latest_records_denial(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    LoopEngine(memory, Planner()).run_once(
        "write note",
        LoopBudgets(max_file_modifications=1),
        execution_batch=batch,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    output, _ = session.handle("deny latest")

    assert "Denied pending approval" in output
    assert not (tmp_path / "note.md").exists()
    shown, _ = session.handle("show latest")
    assert "approved: False" in shown
    assert "denied targets: note.md" in shown


def test_session_edit_latest_path_before_approval(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    LoopEngine(memory, Planner()).run_once(
        "write note",
        LoopBudgets(max_file_modifications=1),
        execution_batch=batch,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    edit_output, _ = session.handle("edit latest path note.md renamed.md")
    approve_output, _ = session.handle("approve latest")

    assert "Updated file path" in edit_output
    assert "Approved 1 action" in approve_output
    assert not (tmp_path / "note.md").exists()
    assert (tmp_path / "renamed.md").read_text(encoding="utf-8") == "# Note\n"
    shown, _ = session.handle("show latest")
    assert "file path changed: note.md -> renamed.md" in shown


def test_session_edit_latest_content_before_approval(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    LoopEngine(memory, Planner()).run_once(
        "write note",
        LoopBudgets(max_file_modifications=1),
        execution_batch=batch,
    )
    session = AgentSession(AppConfig(workspace=tmp_path))

    edit_output, _ = session.handle("edit latest content note.md # Better")
    session.handle("approve latest")

    assert "Updated file content" in edit_output
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Better\n"
