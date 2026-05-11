from pathlib import Path

from pa.agent.reviewer import Reviewer


def test_reviewer_handles_non_git_workspace(tmp_path: Path) -> None:
    report = Reviewer(tmp_path).review()
    assert not report.is_git_repo
    assert report.risks
    assert "pa verify --run" in report.suggested_verification
