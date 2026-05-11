from pathlib import Path

from pa.agent.loop import LoopEngine
from pa.agent.planner import Planner
from pa.agent.executor import ExecutionBatch, FileWriteAction
from pa.agent.state import LoopBudgets
from pa.memory.store import ProjectMemoryStore
from pa.models.base import ModelRequest, ModelResponse


class FakeBatchModel:
    name = "fake"
    model = "fake-model"

    def generate(self, request: ModelRequest) -> ModelResponse:
        return ModelResponse(
            content='{"goal":"write note","file_writes":[{"path":"note.md","content":"# Note\\n"}],"shell_commands":[]}',
            provider=self.name,
            model=self.model,
        )


class CountingBatchModel:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.calls = 0

    def generate(self, request: ModelRequest) -> ModelResponse:
        if "Return only JSON matching this shape" not in request.messages[-1].content:
            return ModelResponse(content="plan notes", provider=self.name, model=self.model)
        self.calls += 1
        return ModelResponse(
            content=(
                '{"goal":"write note","file_writes":['
                f'{{"path":"note{self.calls}.md","content":"# Note {self.calls}\\n"}}'
                '],"shell_commands":[]}'
            ),
            provider=self.name,
            model=self.model,
        )


class ObservationAwareModel:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.batch_prompts: list[str] = []

    def generate(self, request: ModelRequest) -> ModelResponse:
        prompt = request.messages[-1].content
        if "Return only JSON matching this shape" not in prompt:
            return ModelResponse(content="plan notes", provider=self.name, model=self.model)
        self.batch_prompts.append(prompt)
        if len(self.batch_prompts) == 1:
            content = '{"goal":"write note","file_writes":[{"path":"note.md","content":"# Note\\n"}],"shell_commands":[]}'
        else:
            content = '{"goal":"done","file_writes":[],"shell_commands":[]}'
        return ModelResponse(content=content, provider=self.name, model=self.model)


class VerificationFixModel:
    name = "fake"
    model = "fake-model"

    def __init__(self) -> None:
        self.batch_prompts: list[str] = []

    def generate(self, request: ModelRequest) -> ModelResponse:
        prompt = request.messages[-1].content
        if "Return only JSON matching this shape" not in prompt:
            return ModelResponse(content="plan notes", provider=self.name, model=self.model)
        self.batch_prompts.append(prompt)
        if len(self.batch_prompts) == 1:
            content = '{"goal":"write wrong file","file_writes":[{"path":"wrong.txt","content":"nope\\n"}],"shell_commands":[]}'
        elif "Verification failure summary" in prompt:
            content = '{"goal":"fix verification","file_writes":[{"path":"fixed.txt","content":"ok\\n"}],"shell_commands":[]}'
        else:
            content = '{"goal":"done","file_writes":[],"shell_commands":[]}'
        return ModelResponse(content=content, provider=self.name, model=self.model)


def test_dry_run_loop_writes_artifacts(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner())
    state, plan, run_dir = engine.dry_run("summarize project", LoopBudgets())
    assert state.stop_conditions.completed
    assert plan.goal == "summarize project"
    assert (run_dir / "execution_plan.json").exists()
    assert (run_dir / "loop_state.json").exists()
    assert (run_dir / "audit_log.json").exists()
    assert (run_dir / "summary.md").exists()


def test_loop_run_once_can_resume_checkpoint(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner())
    state, _plan, run_dir = engine.run_once("checkpoint task", LoopBudgets())
    resumed_state, _resumed_plan, resumed_dir = engine.run_once("ignored", LoopBudgets(), resume_run_id=state.run_id)
    assert resumed_dir == run_dir
    assert resumed_state.run_id == state.run_id
    assert "Resumed loop checkpoint." in resumed_state.execution_history


def test_loop_run_once_proposes_execution_batch_in_dry_run(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner())
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])

    state, _plan, run_dir = engine.run_once("write note", LoopBudgets(max_file_modifications=1), execution_batch=batch)

    assert state.stop_conditions.pending_approval
    assert not (tmp_path / "note.md").exists()
    assert (run_dir / "execution_batch.json").exists()
    assert (run_dir / "approval_session.json").exists()
    assert (run_dir / "patch_proposals.json").exists()


def test_loop_run_once_executes_approved_batch(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner())
    batch = ExecutionBatch(goal="write note", file_writes=[FileWriteAction(path="note.md", content="# Note\n")])
    budgets = LoopBudgets(dry_run=False, max_file_modifications=1)

    state, _plan, run_dir = engine.run_once("write note", budgets, execution_batch=batch, approved=True)

    assert state.stop_conditions.completed
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"
    assert (run_dir / "execution_results.json").exists()


def test_loop_auto_proposes_batch_in_dry_run(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner(FakeBatchModel()))
    budgets = LoopBudgets(max_file_modifications=1, max_shell_commands=1)

    state, _plan, run_dir = engine.run_once("write note", budgets, auto_propose=True)

    assert state.stop_conditions.pending_approval
    assert not (tmp_path / "note.md").exists()
    assert (run_dir / "execution_batch.json").exists()
    assert (run_dir / "validation_report.json").exists()
    assert (run_dir / "patch.diff").exists()


def test_loop_auto_executes_approved_batch(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner(FakeBatchModel()))
    budgets = LoopBudgets(dry_run=False, max_file_modifications=1, max_shell_commands=1)

    state, _plan, run_dir = engine.run_once("write note", budgets, auto_propose=True, approved=True)

    assert state.stop_conditions.completed
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"
    assert (run_dir / "execution_results.json").exists()


def test_loop_auto_executes_only_selectively_approved_target(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    batch = ExecutionBatch(
        goal="write notes",
        file_writes=[
            FileWriteAction(path="a.md", content="# A\n", rationale="Create A", risk="Low"),
            FileWriteAction(path="b.md", content="# B\n", rationale="Create B", risk="Low"),
        ],
    )
    engine = LoopEngine(memory, Planner())
    budgets = LoopBudgets(dry_run=False, max_file_modifications=1, max_shell_commands=0)

    state, _plan, run_dir = engine.run_once("write notes", budgets, execution_batch=batch, approved=True, approved_targets={"b.md"})

    assert state.stop_conditions.completed
    assert not (tmp_path / "a.md").exists()
    assert (tmp_path / "b.md").read_text(encoding="utf-8") == "# B\n"
    approval_json = (run_dir / "approval_session.json").read_text(encoding="utf-8")
    assert '"approved_targets": [\n      "b.md"\n    ]' in approval_json


def test_loop_continuation_executes_until_iteration_budget(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner(CountingBatchModel()))
    budgets = LoopBudgets(dry_run=False, max_iterations=2, max_file_modifications=2, max_shell_commands=0)

    state, _plan, run_dir = engine.run_continuation("write notes", budgets, approved=True)

    assert state.stop_conditions.completed
    assert state.stop_conditions.max_iterations_reached
    assert (tmp_path / "note1.md").read_text(encoding="utf-8") == "# Note 1\n"
    assert (tmp_path / "note2.md").read_text(encoding="utf-8") == "# Note 2\n"
    assert (run_dir / "iterations" / "001" / "execution_results.json").exists()
    assert (run_dir / "iterations" / "002" / "review_report.json").exists()
    assert (run_dir / "iterations" / "001" / "validation_report.json").exists()


def test_loop_continuation_dry_run_stops_for_approval(tmp_path: Path) -> None:
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    engine = LoopEngine(memory, Planner(CountingBatchModel()))
    budgets = LoopBudgets(max_iterations=3, max_file_modifications=3, max_shell_commands=0)

    state, _plan, run_dir = engine.run_continuation("write notes", budgets)

    assert state.stop_conditions.pending_approval
    assert state.iteration == 1
    assert not (tmp_path / "note1.md").exists()
    assert (run_dir / "iterations" / "001" / "approval_session.json").exists()


def test_loop_continuation_feeds_verification_results_into_next_prompt(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text('test:\n\tpython3 -c "print(\\"ok\\")"\n', encoding="utf-8")
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    model = ObservationAwareModel()
    engine = LoopEngine(memory, Planner(model))
    budgets = LoopBudgets(dry_run=False, max_iterations=2, max_file_modifications=2, max_shell_commands=2)

    state, _plan, run_dir = engine.run_continuation("write note", budgets, approved=True, run_verifier_each=True)

    assert state.stop_conditions.completed
    assert (run_dir / "iterations" / "001" / "verification_results.json").exists()
    assert len(model.batch_prompts) == 2
    assert "verification result: ok=True" in model.batch_prompts[1]
    assert "review:" in model.batch_prompts[1]


def test_loop_continuation_uses_verification_failure_for_next_proposal(tmp_path: Path) -> None:
    (tmp_path / "Makefile").write_text("test:\n\ttest -f fixed.txt\n", encoding="utf-8")
    memory = ProjectMemoryStore(tmp_path)
    memory.init()
    model = VerificationFixModel()
    engine = LoopEngine(memory, Planner(model))
    budgets = LoopBudgets(dry_run=False, max_iterations=2, max_file_modifications=2, max_shell_commands=2)

    state, _plan, run_dir = engine.run_continuation("make verification pass", budgets, approved=True, run_verifier_each=True)

    assert state.stop_conditions.completed
    assert (tmp_path / "fixed.txt").read_text(encoding="utf-8") == "ok\n"
    assert (run_dir / "iterations" / "001" / "verification_failure_summary.md").exists()
    assert "Verification failure summary" in model.batch_prompts[1]
