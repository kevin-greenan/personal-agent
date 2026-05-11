from pathlib import Path

from pa.memory.store import ProjectMemoryStore


def test_memory_init_creates_expected_files(tmp_path: Path) -> None:
    store = ProjectMemoryStore(tmp_path)
    store.init()
    assert (tmp_path / ".pa" / "project.json").exists()
    assert (tmp_path / ".pa" / "memory.md").exists()
    assert (tmp_path / ".pa" / "history.jsonl").exists()
    assert (tmp_path / ".pa" / "architecture.md").exists()
    assert (tmp_path / ".pa" / "decisions.md").exists()
    assert (tmp_path / ".pa" / "loop_summaries.md").exists()
    assert (tmp_path / ".pa" / "context_summary.md").exists()
    assert (tmp_path / ".pa" / "runs").is_dir()


def test_memory_appends_decisions_and_loop_summaries(tmp_path: Path) -> None:
    store = ProjectMemoryStore(tmp_path)
    store.init()
    store.append_decision("Use explicit state", "State files make resume possible.")
    store.append_loop_summary("abc123", "Checkpoint created.")
    store.append_style_rule("Prefer explicit tools", "Hidden magic is harder to inspect.")
    store.append_known_command("tests", "pytest")
    store.append_note("Architecture note", "Keep orchestration deterministic.")
    store.save_compressed_context("# Summary\n")
    assert "Use explicit state" in (tmp_path / ".pa" / "decisions.md").read_text(encoding="utf-8")
    assert "abc123" in (tmp_path / ".pa" / "loop_summaries.md").read_text(encoding="utf-8")
    memory_text = (tmp_path / ".pa" / "memory.md").read_text(encoding="utf-8")
    assert "Prefer explicit tools" in memory_text
    assert "Command: `pytest`" in memory_text
    assert "Keep orchestration deterministic" in memory_text
    assert "Summary" in store.load_compressed_context()
