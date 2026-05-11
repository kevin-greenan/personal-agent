import json
from pathlib import Path

from pa.memory.store import ProjectMemoryStore
from pa.project.inspect import ProjectInspector


def test_inspector_detects_python_project(tmp_path: Path) -> None:
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nname = "demo"\ndependencies = ["typer", "pydantic"]\n[project.optional-dependencies]\ndev = ["pytest"]\n',
        encoding="utf-8",
    )
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "demo.py").write_text("print('hi')\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    context = ProjectInspector(tmp_path).inspect()
    assert "Python" in context.detected_languages
    assert "Typer" in context.detected_frameworks
    assert "Pydantic" in context.detected_frameworks
    assert "pytest" in context.detected_frameworks
    assert "src" in context.source_roots
    assert "tests" in context.test_roots
    assert any(command.command == "pytest" for command in context.commands)


def test_memory_saves_and_loads_project_context(tmp_path: Path) -> None:
    (tmp_path / "package.json").write_text(json.dumps({"scripts": {"test": "vitest"}, "dependencies": {"react": "latest"}}), encoding="utf-8")
    store = ProjectMemoryStore(tmp_path)
    store.init()
    context = ProjectInspector(tmp_path).inspect()
    store.save_project_context(context)
    loaded = store.load_project_context()
    assert loaded is not None
    assert "JavaScript" in loaded.detected_languages
    assert "react" in loaded.detected_frameworks
    assert "Project context:" in store.context_summary()
