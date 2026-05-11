from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional


class AuditLogger:
    def __init__(self, path: Path):
        self.path = path
        self.events: list[dict] = []

    def record(self, action: str, payload: Optional[dict] = None) -> None:
        event = {
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "action": action,
            "payload": payload or {},
        }
        self.events.append(event)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.events, indent=2) + "\n", encoding="utf-8")
