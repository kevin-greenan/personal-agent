from __future__ import annotations

from pathlib import Path


def global_prefs_path() -> Path:
    return Path.home() / ".personal-agent" / "preferences.md"
