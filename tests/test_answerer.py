from pathlib import Path

from pa.agent.answerer import Answerer
from pa.memory.store import ProjectMemoryStore
from pa.project.inspect import ProjectInspector


def test_answerer_progress_summary_is_synthesized(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\ndependencies = ["typer"]\n', encoding="utf-8")
    store = ProjectMemoryStore(tmp_path)
    store.init()
    store.save_project_context(ProjectInspector(tmp_path).inspect())
    answer = Answerer(store).answer("how is this project coming along?")
    assert "Project progress" in answer
    assert "Short version" in answer
    assert "Implemented:" in answer
    assert "Workspace:" not in answer


def test_answerer_verification_summary(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text('[project]\nname = "demo"\n', encoding="utf-8")
    (tmp_path / "tests").mkdir()
    store = ProjectMemoryStore(tmp_path)
    store.init()
    store.save_project_context(ProjectInspector(tmp_path).inspect())
    answer = Answerer(store).answer("what test commands exist?")
    assert "Verification" in answer
    assert "pytest" in answer
