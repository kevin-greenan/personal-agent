from __future__ import annotations

import json
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field


class AppConfig(BaseModel):
    workspace: Path
    pa_dir_name: str = ".pa"
    ollama_base_url: str = "http://localhost:11434"
    ollama_model: str = "llama3.1"
    max_iterations: int = 5
    max_shell_commands: int = 0
    max_file_modifications: int = 0
    approval_required: bool = True
    network_enabled: bool = False
    allowlisted_commands: tuple[str, ...] = Field(default_factory=lambda: ("git status", "git diff", "git log", "rg"))
    config_sources: list[str] = Field(default_factory=list)

    @property
    def pa_dir(self) -> Path:
        return self.workspace / self.pa_dir_name


def load_config(workspace: Optional[Path] = None) -> AppConfig:
    resolved = (workspace or Path.cwd()).resolve()
    payload: dict = {"workspace": resolved}
    sources: list[str] = []
    for path in (Path.home() / ".personal-agent" / "config.json", resolved / ".pa" / "config.json"):
        if not path.exists():
            continue
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError(f"Config file must contain a JSON object: {path}")
        payload.update(data)
        sources.append(str(path))
    payload["workspace"] = resolved
    payload["config_sources"] = sources
    return AppConfig.model_validate(payload)
