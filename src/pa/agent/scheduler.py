from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from pydantic import BaseModel, Field

from pa.memory.store import ProjectMemoryStore


VALID_SCHEDULE_ACTIONS = {"verify", "summarize", "review", "status"}
VALID_SCHEDULE_INTERVALS = {"manual", "hourly", "daily", "weekly"}


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


class ScheduleSpec(BaseModel):
    name: str
    action: str
    goal: str = ""
    interval: str = "manual"
    enabled: bool = True
    created_at: str = Field(default_factory=utc_now)
    updated_at: str = Field(default_factory=utc_now)
    last_run_at: Optional[str] = None
    last_result: Optional[str] = None

    def validate_safe(self) -> None:
        if self.action not in VALID_SCHEDULE_ACTIONS:
            choices = ", ".join(sorted(VALID_SCHEDULE_ACTIONS))
            raise ValueError(f"Unknown schedule action `{self.action}`. Use one of: {choices}.")
        if self.interval not in VALID_SCHEDULE_INTERVALS:
            choices = ", ".join(sorted(VALID_SCHEDULE_INTERVALS))
            raise ValueError(f"Unknown schedule interval `{self.interval}`. Use one of: {choices}.")
        if not self.name.strip():
            raise ValueError("Schedule name cannot be empty.")


class ScheduleStore:
    def __init__(self, memory: ProjectMemoryStore):
        self.memory = memory
        self.path = memory.pa_dir / "schedules.json"

    def list(self) -> list[ScheduleSpec]:
        if not self.path.exists():
            return []
        try:
            payload = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            return []
        return [ScheduleSpec.model_validate(item) for item in payload.get("schedules", [])]

    def upsert(self, spec: ScheduleSpec) -> ScheduleSpec:
        spec.validate_safe()
        self.memory.init()
        schedules = [item for item in self.list() if item.name != spec.name]
        existing = self.get(spec.name)
        if existing is not None:
            spec.created_at = existing.created_at
        spec.updated_at = utc_now()
        schedules.append(spec)
        self._write(schedules)
        self.memory.append_history({"event": "schedule.upserted", "name": spec.name, "action": spec.action, "interval": spec.interval})
        return spec

    def get(self, name: str) -> Optional[ScheduleSpec]:
        for spec in self.list():
            if spec.name == name:
                return spec
        return None

    def record_result(self, name: str, result: str) -> ScheduleSpec:
        schedules = self.list()
        for index, spec in enumerate(schedules):
            if spec.name == name:
                spec.last_run_at = utc_now()
                spec.last_result = result
                spec.updated_at = utc_now()
                schedules[index] = spec
                self._write(schedules)
                self.memory.append_history({"event": "schedule.ran", "name": spec.name, "action": spec.action, "result": result})
                return spec
        raise ValueError(f"Unknown schedule `{name}`.")

    def _write(self, schedules: list[ScheduleSpec]) -> None:
        self.memory.pa_dir.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "schedules": [spec.model_dump(mode="json") for spec in sorted(schedules, key=lambda item: item.name)]}
        self.path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")
