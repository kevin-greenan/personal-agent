from pa.agent.planner import Planner
from pa.models.base import ModelRequest, ModelResponse


class FakeModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(content="# Generated\n", provider=self.name, model=self.model)


class FakeBatchModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content='{"goal":"write note","file_writes":[{"path":"note.md","content":"# Note\\n"}],"shell_commands":[]}',
            provider=self.name,
            model=self.model,
        )


class InvalidBatchModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(content="not json", provider=self.name, model=self.model)


class RepairableBatchModel:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: ModelRequest) -> ModelResponse:
        self.calls += 1
        if self.calls == 1:
            return ModelResponse(content="not json", provider=self.name, model=self.model)
        return ModelResponse(
            content='{"goal":"write note","file_writes":[{"path":"note.md","content":"# Note\\n"}],"shell_commands":[]}',
            provider=self.name,
            model=self.model,
        )


def test_planner_proposes_file_content_with_model() -> None:
    content = Planner(FakeModel()).propose_file_content("write title", "README.md", "", "context")
    assert content == "# Generated\n"


def test_planner_proposes_execution_batch_with_model() -> None:
    planner = Planner(FakeBatchModel())
    batch = planner.propose_execution_batch("write note", "context")
    assert batch.action_count == 1
    assert batch.file_writes[0].path == "note.md"
    assert planner.last_validation_report is not None
    assert planner.last_validation_report.status == "accepted"


def test_planner_rejects_invalid_execution_batch_json() -> None:
    try:
        Planner(InvalidBatchModel()).propose_execution_batch("write note", "context")
    except RuntimeError as exc:
        assert "JSON" in str(exc)
    else:
        raise AssertionError("Expected invalid model batch JSON to fail.")


def test_planner_repairs_invalid_execution_batch_json() -> None:
    model = RepairableBatchModel()
    planner = Planner(model)
    batch = planner.propose_execution_batch("write note", "context")
    assert model.calls == 2
    assert batch.file_writes[0].path == "note.md"
    assert planner.last_validation_report is not None
    assert planner.last_validation_report.repaired


def test_planner_records_budget_blocked_validation_report() -> None:
    planner = Planner(FakeBatchModel())
    try:
        planner.propose_execution_batch("write note", "context", max_file_modifications=0)
    except RuntimeError as exc:
        assert "too many file writes" in str(exc)
    else:
        raise AssertionError("Expected budget-blocked proposal to fail.")
    assert planner.last_validation_report is not None
    assert planner.last_validation_report.status == "budget_blocked"
    assert planner.last_validation_report.budget_blocked
