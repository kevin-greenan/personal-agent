from pathlib import Path

from pa.agent.scaffold import ScaffoldPlanner


def test_python_cli_scaffold_contains_expected_files(tmp_path: Path) -> None:
    workspace = tmp_path / "my-tool"
    workspace.mkdir()
    plan = ScaffoldPlanner().create("build a tiny CLI", workspace)
    paths = {file.path for file in plan.files}
    assert "README.md" in paths
    assert "pyproject.toml" in paths
    assert "src/my_tool/cli.py" in paths
    assert "tests/test_cli.py" in paths
    assert plan.package_name == "my_tool"


def test_basic_scaffold_contains_docs(tmp_path: Path) -> None:
    plan = ScaffoldPlanner().create("document a project", tmp_path, template="basic")
    paths = {file.path for file in plan.files}
    assert paths == {"README.md", "AGENTS.md"}
