from pathlib import Path

from pa.safety.policy import SafetyPolicy
from pa.tools.patch import PatchTool


def test_patch_proposal_blocks_outside_workspace(tmp_path: Path) -> None:
    tool = PatchTool(SafetyPolicy(tmp_path))
    proposal, result = tool.propose_write(tmp_path.parent / "outside.txt", "nope")
    assert proposal is None
    assert not result.ok


def test_patch_apply_requires_approval(tmp_path: Path) -> None:
    tool = PatchTool(SafetyPolicy(tmp_path))
    proposal, result = tool.propose_write(tmp_path / "note.md", "# Note\n")
    assert result.ok
    assert proposal is not None
    apply_result = tool.apply(proposal)
    assert not apply_result.ok
    assert apply_result.metadata["requires_approval"] is True


def test_patch_apply_with_approval_writes_file(tmp_path: Path) -> None:
    tool = PatchTool(SafetyPolicy(tmp_path))
    proposal, result = tool.propose_write(tmp_path / "note.md", "# Note\n")
    assert result.ok
    assert proposal is not None
    apply_result = tool.apply(proposal, approved=True)
    assert apply_result.ok
    assert (tmp_path / "note.md").read_text(encoding="utf-8") == "# Note\n"


def test_patch_batch_apply_writes_multiple_files(tmp_path: Path) -> None:
    tool = PatchTool(SafetyPolicy(tmp_path))
    batch, result = tool.propose_batch([(tmp_path / "a.txt", "a\n"), (tmp_path / "b.txt", "b\n")])
    assert result.ok
    assert batch is not None
    apply_result = tool.apply_batch(batch, approved=True)
    assert apply_result.ok
    assert (tmp_path / "a.txt").read_text(encoding="utf-8") == "a\n"
    assert (tmp_path / "b.txt").read_text(encoding="utf-8") == "b\n"
