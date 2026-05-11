from pathlib import Path

from pa.agent.scheduler import ScheduleSpec, ScheduleStore
from pa.memory.store import ProjectMemoryStore


def test_schedule_store_upserts_and_records_results(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    store = ScheduleStore(memory)

    spec = store.upsert(ScheduleSpec(name="daily-summary", action="summarize", interval="daily"))
    updated = store.record_result(spec.name, "ok")

    assert updated.last_result == "ok"
    assert updated.last_run_at is not None
    assert store.get("daily-summary") is not None
    assert "daily-summary" in (tmp_path / ".pa" / "schedules.json").read_text(encoding="utf-8")


def test_schedule_store_rejects_unknown_actions(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    store = ScheduleStore(memory)

    try:
        store.upsert(ScheduleSpec(name="bad", action="push-to-prod"))
    except ValueError as exc:
        assert "Unknown schedule action" in str(exc)
    else:
        raise AssertionError("Expected invalid schedule action to fail")
