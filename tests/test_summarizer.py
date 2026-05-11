from pathlib import Path

from pa.memory.store import ProjectMemoryStore
from pa.memory.summarizer import MemorySummarizer
from pa.project.inspect import ProjectInspector


def test_summarizer_writes_compressed_context(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    memory.save_project_context(ProjectInspector(tmp_path).inspect())
    memory.append_decision("Keep it local", "Local-first is a design principle.")
    summary = MemorySummarizer(memory).summarize()
    assert "Compressed project context" in summary
    assert "Languages:" in summary
    assert "Keep it local" in summary
    assert (tmp_path / ".pa" / "context_summary.md").exists()
