from __future__ import annotations

import re
from pathlib import Path

from pydantic import BaseModel, Field


class ScaffoldFile(BaseModel):
    path: str
    content: str
    purpose: str


class ScaffoldPlan(BaseModel):
    goal: str
    template: str
    project_name: str
    package_name: str
    files: list[ScaffoldFile] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class ScaffoldPlanner:
    def create(self, goal: str, workspace: Path, template: str = "python-cli") -> ScaffoldPlan:
        project_name = self._project_name(workspace)
        package_name = self._package_name(project_name)
        if template == "basic":
            return self._basic(goal, project_name, package_name)
        if template == "python-cli":
            return self._python_cli(goal, project_name, package_name)
        raise ValueError(f"Unknown scaffold template: {template}")

    def _basic(self, goal: str, project_name: str, package_name: str) -> ScaffoldPlan:
        return ScaffoldPlan(
            goal=goal,
            template="basic",
            project_name=project_name,
            package_name=package_name,
            files=[
                ScaffoldFile(path="README.md", purpose="Project overview", content=f"# {project_name}\n\n{goal}\n"),
                ScaffoldFile(
                    path="AGENTS.md",
                    purpose="Agent instructions",
                    content="# Instructions for coding agents\n\n- Keep changes scoped.\n- Run verification before summarizing work.\n",
                ),
            ],
            notes=["Basic scaffold creates documentation only."],
        )

    def _python_cli(self, goal: str, project_name: str, package_name: str) -> ScaffoldPlan:
        cli_module = f"""from __future__ import annotations

import typer

app = typer.Typer(help="{project_name} command line interface.")


@app.command()
def hello(name: str = "world") -> None:
    \"\"\"Print a friendly greeting.\"\"\"
    typer.echo(f"Hello, {{name}}!")


if __name__ == "__main__":
    app()
"""
        test_module = f"""from typer.testing import CliRunner

from {package_name}.cli import app


def test_hello() -> None:
    runner = CliRunner()
    result = runner.invoke(app, ["hello", "agent"])
    assert result.exit_code == 0
    assert "Hello, agent!" in result.output
"""
        pyproject = f"""[build-system]
requires = ["setuptools>=68", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "{project_name}"
version = "0.1.0"
description = "{goal}"
readme = "README.md"
requires-python = ">=3.10"
dependencies = [
  "typer>=0.12,<1",
]

[project.optional-dependencies]
dev = [
  "pytest>=8,<9",
]

[project.scripts]
{project_name} = "{package_name}.cli:app"

[tool.setuptools.packages.find]
where = ["src"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
"""
        return ScaffoldPlan(
            goal=goal,
            template="python-cli",
            project_name=project_name,
            package_name=package_name,
            files=[
                ScaffoldFile(path="README.md", purpose="Project overview", content=f"# {project_name}\n\n{goal}\n\n## Usage\n\n```bash\n{project_name} hello agent\n```\n"),
                ScaffoldFile(path="pyproject.toml", purpose="Python package metadata", content=pyproject),
                ScaffoldFile(path=f"src/{package_name}/__init__.py", purpose="Package marker", content='"""Project package."""\n'),
                ScaffoldFile(path=f"src/{package_name}/cli.py", purpose="Typer CLI entrypoint", content=cli_module),
                ScaffoldFile(path="tests/test_cli.py", purpose="CLI smoke test", content=test_module),
                ScaffoldFile(path=".gitignore", purpose="Generated and local files to ignore", content=".venv/\n__pycache__/\n*.py[cod]\n.pytest_cache/\nbuild/\ndist/\n*.egg-info/\n"),
                ScaffoldFile(
                    path="AGENTS.md",
                    purpose="Agent instructions",
                    content="# Instructions for coding agents\n\n- Keep changes scoped and explicit.\n- Run `pytest` after code changes.\n- Do not commit generated artifacts or virtual environments.\n",
                ),
            ],
            notes=["Python CLI scaffold creates a Typer app with a pytest smoke test."],
        )

    def _project_name(self, workspace: Path) -> str:
        name = workspace.name.strip() or "new-project"
        return re.sub(r"[^a-zA-Z0-9_.-]+", "-", name).strip("-").lower() or "new-project"

    def _package_name(self, project_name: str) -> str:
        package = project_name.replace("-", "_").replace(".", "_")
        package = re.sub(r"[^a-zA-Z0-9_]+", "", package)
        if not package or package[0].isdigit():
            package = f"app_{package}"
        return package
