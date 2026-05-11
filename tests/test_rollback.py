import json
from pathlib import Path

from pa.agent.rollback import RollbackPlanner


def test_rollback_planner_uses_run_artifacts(tmp_path: Path) -> None:
    run_dir = tmp_path / ".pa" / "runs" / "abc123"
    run_dir.mkdir(parents=True)
    (run_dir / "execution_batch.json").write_text(
        json.dumps(
            {
                "goal": "write note",
                "file_writes": [{"path": "notes/example.md", "expected_files_changed": ["notes/example.md"]}],
                "shell_commands": [{"command": "pytest"}],
            }
        ),
        encoding="utf-8",
    )
    (run_dir / "patch.diff").write_text("--- a/notes/example.md\n+++ b/notes/example.md\n", encoding="utf-8")

    plan = RollbackPlanner(tmp_path).create_plan(run_dir)

    assert "notes/example.md" in plan
    assert "pytest" in plan
    assert "No files were reverted automatically" in plan
