from pathlib import Path

from pa.safety.policy import SafetyPolicy


def test_write_blocked_in_read_only_workspace(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path, read_only=True)
    decision = policy.check_write(tmp_path / "note.md")
    assert not decision.allowed
    assert decision.requires_approval


def test_write_outside_workspace_blocked(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path, read_only=False, approval_required=False)
    decision = policy.check_write(tmp_path.parent / "outside.md")
    assert not decision.allowed


def test_sudo_never_allowed(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path)
    decision = policy.check_shell("sudo ls")
    assert not decision.allowed
    assert "sudo" in decision.reason


def test_destructive_command_requires_approval(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path)
    decision = policy.check_shell("rm -rf build")
    assert not decision.allowed
    assert decision.requires_approval


def test_allowlisted_command_allowed(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path, allowlisted_commands=("git status",))
    decision = policy.check_shell("git status --short")
    assert decision.allowed


def test_approved_shell_bypasses_generic_approval(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path, approval_required=True)
    decision = policy.check_shell("python3 -c 'print(1)'", approved=True)
    assert decision.allowed


def test_approved_shell_does_not_bypass_destructive_block(tmp_path: Path) -> None:
    policy = SafetyPolicy(tmp_path, approval_required=True)
    decision = policy.check_shell("rm -rf build", approved=True)
    assert not decision.allowed
