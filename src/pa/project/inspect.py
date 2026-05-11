from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field


class ProjectCommand(BaseModel):
    name: str
    command: str
    source: str


class ProjectContext(BaseModel):
    workspace: str
    name: str
    detected_languages: list[str] = Field(default_factory=list)
    detected_frameworks: list[str] = Field(default_factory=list)
    package_managers: list[str] = Field(default_factory=list)
    key_files: list[str] = Field(default_factory=list)
    source_roots: list[str] = Field(default_factory=list)
    test_roots: list[str] = Field(default_factory=list)
    commands: list[ProjectCommand] = Field(default_factory=list)
    instruction_files: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)
    inspected_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())

    def brief(self) -> str:
        lines = [f"Project: {self.name}", f"Workspace: {self.workspace}"]
        if self.detected_languages:
            lines.append(f"Languages: {', '.join(self.detected_languages)}")
        if self.detected_frameworks:
            lines.append(f"Frameworks/tools: {', '.join(self.detected_frameworks)}")
        if self.package_managers:
            lines.append(f"Package managers: {', '.join(self.package_managers)}")
        if self.commands:
            commands = ", ".join(f"{command.name}=`{command.command}`" for command in self.commands)
            lines.append(f"Commands: {commands}")
        if self.key_files:
            lines.append(f"Key files: {', '.join(self.key_files[:12])}")
        return "\n".join(lines)


class ProjectInspector:
    ignored_dirs = {".git", ".pa", ".venv", "__pycache__", ".pytest_cache", "build", "dist", "node_modules"}

    def __init__(self, workspace: Path):
        self.workspace = workspace.resolve()

    def inspect(self) -> ProjectContext:
        files = self._relative_files(limit=600)
        key_files = self._key_files(files)
        languages = self._detect_languages(files)
        package_managers = self._detect_package_managers(files)
        frameworks = self._detect_frameworks(files)
        commands = self._detect_commands(files)
        context = ProjectContext(
            workspace=str(self.workspace),
            name=self.workspace.name,
            detected_languages=languages,
            detected_frameworks=frameworks,
            package_managers=package_managers,
            key_files=key_files,
            source_roots=self._roots(("src", "app", "lib")),
            test_roots=self._roots(("tests", "test", "spec")),
            commands=commands,
            instruction_files=[path for path in ("AGENTS.md", "CLAUDE.md", ".cursorrules") if path in files],
            notes=self._notes(files),
        )
        return context

    def _relative_files(self, limit: int) -> set[str]:
        results: set[str] = set()
        for path in self.workspace.rglob("*"):
            if len(results) >= limit:
                break
            if any(part in self.ignored_dirs for part in path.relative_to(self.workspace).parts):
                continue
            if path.is_file():
                results.add(path.relative_to(self.workspace).as_posix())
        return results

    def _key_files(self, files: set[str]) -> list[str]:
        preferred = [
            "AGENTS.md",
            "README.md",
            "pyproject.toml",
            "setup.py",
            "package.json",
            "Makefile",
            "Cargo.toml",
            "go.mod",
            "requirements.txt",
            "uv.lock",
            "poetry.lock",
            "pnpm-lock.yaml",
        ]
        key = [path for path in preferred if path in files]
        key.extend(sorted(path for path in files if path.endswith((".md", ".toml", ".json", ".yaml", ".yml")) and path not in key)[:20])
        return key

    def _detect_languages(self, files: set[str]) -> list[str]:
        extension_map = {
            ".py": "Python",
            ".js": "JavaScript",
            ".jsx": "JavaScript",
            ".ts": "TypeScript",
            ".tsx": "TypeScript",
            ".rs": "Rust",
            ".go": "Go",
            ".java": "Java",
            ".rb": "Ruby",
            ".php": "PHP",
            ".md": "Markdown",
        }
        found = {language for path in files for suffix, language in extension_map.items() if path.endswith(suffix)}
        if "pyproject.toml" in files or "requirements.txt" in files:
            found.add("Python")
        if "package.json" in files:
            found.add("JavaScript")
        return sorted(found)

    def _detect_package_managers(self, files: set[str]) -> list[str]:
        managers = []
        if "pyproject.toml" in files:
            managers.append("pip/pyproject")
        if "requirements.txt" in files:
            managers.append("pip")
        if "poetry.lock" in files:
            managers.append("poetry")
        if "uv.lock" in files:
            managers.append("uv")
        if "package.json" in files:
            managers.append("npm")
        if "pnpm-lock.yaml" in files:
            managers.append("pnpm")
        if "yarn.lock" in files:
            managers.append("yarn")
        if "Cargo.toml" in files:
            managers.append("cargo")
        if "go.mod" in files:
            managers.append("go")
        return managers

    def _detect_frameworks(self, files: set[str]) -> list[str]:
        frameworks = set()
        if "pyproject.toml" in files:
            text = self._read("pyproject.toml")
            if "typer" in text.lower():
                frameworks.add("Typer")
            if "pydantic" in text.lower():
                frameworks.add("Pydantic")
            if "pytest" in text.lower():
                frameworks.add("pytest")
        if "package.json" in files:
            package = self._read_json("package.json")
            deps = {}
            if isinstance(package, dict):
                deps.update(package.get("dependencies", {}))
                deps.update(package.get("devDependencies", {}))
            for candidate in ("react", "next", "vue", "vite", "svelte", "express"):
                if candidate in deps:
                    frameworks.add(candidate)
        if "Makefile" in files:
            frameworks.add("make")
        return sorted(frameworks)

    def _detect_commands(self, files: set[str]) -> list[ProjectCommand]:
        commands: list[ProjectCommand] = []
        if "pyproject.toml" in files or "tests" in self._roots(("tests",)):
            commands.append(ProjectCommand(name="test", command="pytest", source="python project"))
        if "Makefile" in files:
            makefile = self._read("Makefile")
            for target in ("test", "lint", "build", "run"):
                if f"{target}:" in makefile:
                    commands.append(ProjectCommand(name=target, command=f"make {target}", source="Makefile"))
        if "package.json" in files:
            package = self._read_json("package.json")
            scripts = package.get("scripts", {}) if isinstance(package, dict) else {}
            for name in ("test", "lint", "build", "dev"):
                if name in scripts:
                    commands.append(ProjectCommand(name=name, command=f"npm run {name}", source="package.json"))
        return commands

    def _roots(self, names: tuple[str, ...]) -> list[str]:
        return [name for name in names if (self.workspace / name).is_dir()]

    def _notes(self, files: set[str]) -> list[str]:
        notes = []
        if "AGENTS.md" in files:
            notes.append("Agent instructions are present.")
        if "README.md" not in files:
            notes.append("README.md was not found.")
        if not any(path.startswith("tests/") for path in files):
            notes.append("No tests directory was detected.")
        return notes

    def _read(self, relative_path: str) -> str:
        try:
            return (self.workspace / relative_path).read_text(encoding="utf-8")
        except OSError:
            return ""

    def _read_json(self, relative_path: str) -> dict:
        try:
            return json.loads((self.workspace / relative_path).read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return {}
