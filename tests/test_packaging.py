import os
import subprocess
import sys
import tomllib
from pathlib import Path


def test_pyproject_exposes_console_script_and_metadata() -> None:
    pyproject = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    project = pyproject["project"]

    assert project["name"] == "personal-agent"
    assert project["scripts"]["pa"] == "pa.cli:app"
    assert "classifiers" in project
    assert "local-first" in project["keywords"]
    assert Path("LICENSE").exists()


def test_module_help_smoke() -> None:
    result = subprocess.run(
        [sys.executable, "-m", "pa.cli", "--help"],
        check=False,
        env={**os.environ, "PYTHONPATH": "src"},
        text=True,
        capture_output=True,
    )

    assert result.returncode == 0
    assert "Local-first personal agent runtime" in result.stdout
    assert "remember" in result.stdout
    assert "rollback" in result.stdout


def test_basic_notes_example_is_packaged_in_repo() -> None:
    assert Path("examples/basic-notes/README.md").exists()
    assert Path("examples/basic-notes/notes/project-brief.md").exists()
