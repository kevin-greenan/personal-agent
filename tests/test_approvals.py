from pa.safety.approvals import ApprovalRequest, ApprovalSession


def test_approval_session_records_selective_targets() -> None:
    session = ApprovalSession(
        title="test",
        requests=[
            ApprovalRequest(action="write_file", reason="Create A", risk="Low", target="a.md"),
            ApprovalRequest(action="write_file", reason="Create B", risk="Low", target="b.md"),
        ],
    )

    result = session.decide(True, approved_targets=["b.md"])

    assert result.approved
    assert result.approved_targets == ["b.md"]
    assert result.denied_targets == ["a.md"]
