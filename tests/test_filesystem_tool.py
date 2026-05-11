from pathlib import Path

from pa.safety.policy import SafetyPolicy
from pa.tools.filesystem import FilesystemTool


def test_filesystem_read_inside_workspace(tmp_path: Path) -> None:
    target = tmp_path / "hello.txt"
    target.write_text("hello", encoding="utf-8")
    tool = FilesystemTool(SafetyPolicy(tmp_path))
    result = tool.read_text(target)
    assert result.ok
    assert result.output == "hello"


def test_filesystem_write_requires_approval_by_default(tmp_path: Path) -> None:
    tool = FilesystemTool(SafetyPolicy(tmp_path))
    result = tool.write_text(tmp_path / "hello.txt", "hello")
    assert not result.ok
    assert result.metadata["requires_approval"] is True
