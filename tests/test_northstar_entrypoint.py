"""Offline tests for the guarded NORTHSTAR build entry point."""
from types import SimpleNamespace

import pytest

from entrypoints.northstar import (
    DEFAULT_GOAL,
    preflight_northstar_workspace,
    run_northstar,
)


def _git_result(stdout: str):
    return SimpleNamespace(returncode=0, stdout=stdout, stderr="")


def test_preflight_accepts_exact_clean_northstar_repo(tmp_path, monkeypatch):
    calls = []
    outputs = {
        ("rev-parse", "--show-toplevel"): str(tmp_path),
        ("remote", "get-url", "origin"): "git@github.com:ljrseals-dev/Northstar.git",
        ("status", "--porcelain", "--untracked-files=all"): "",
        ("branch", "--show-current"): "main",
        ("rev-parse", "HEAD"): "a" * 40,
    }

    def fake_run(command, **kwargs):
        assert command[0] == "git"
        assert kwargs["shell"] is False
        calls.append(tuple(command[1:]))
        return _git_result(outputs[tuple(command[1:])])

    monkeypatch.setattr("entrypoints.northstar.subprocess.run", fake_run)
    result = preflight_northstar_workspace(str(tmp_path))
    assert result["origin"] == "git@github.com:ljrseals-dev/Northstar.git"
    assert result["branch"] == "main"
    assert result["head"] == "a" * 40


@pytest.mark.parametrize(
    "remote",
    [
        "https://github.com/attacker/Northstar.git",
        "git@github.com:someone-else/Northstar.git",
        "https://github.com/ljrseals-dev/apple-cider.git",
    ],
)
def test_preflight_rejects_wrong_remote(tmp_path, monkeypatch, remote):
    outputs = {
        ("rev-parse", "--show-toplevel"): str(tmp_path),
        ("remote", "get-url", "origin"): remote,
    }

    def fake_run(command, **kwargs):
        return _git_result(outputs[tuple(command[1:])])

    monkeypatch.setattr("entrypoints.northstar.subprocess.run", fake_run)
    with pytest.raises(ValueError, match="origin is not"):
        preflight_northstar_workspace(str(tmp_path))


def test_preflight_rejects_dirty_checkout(tmp_path, monkeypatch):
    outputs = {
        ("rev-parse", "--show-toplevel"): str(tmp_path),
        ("remote", "get-url", "origin"): "https://github.com/ljrseals-dev/Northstar",
        ("status", "--porcelain", "--untracked-files=all"): " M src/txn.c",
    }

    def fake_run(command, **kwargs):
        return _git_result(outputs[tuple(command[1:])])

    monkeypatch.setattr("entrypoints.northstar.subprocess.run", fake_run)
    with pytest.raises(ValueError, match="uncommitted or untracked"):
        preflight_northstar_workspace(str(tmp_path))


def test_dry_run_calls_team_without_execution(tmp_path, monkeypatch):
    outputs = {
        ("rev-parse", "--show-toplevel"): str(tmp_path),
        ("remote", "get-url", "origin"): "https://github.com/ljrseals-dev/Northstar.git",
        ("status", "--porcelain", "--untracked-files=all"): "",
        ("branch", "--show-current"): "main",
        ("rev-parse", "HEAD"): "b" * 40,
    }

    def fake_run(command, **kwargs):
        return _git_result(outputs[tuple(command[1:])])

    class FakeAdapter:
        def run_team(self, goal, workspace, *, dry_run=False):
            assert dry_run is True
            assert "make clean" in goal
            assert "make all" in goal
            assert "make test" in goal
            assert "Pinned starting HEAD: " + "b" * 40 in goal
            return {
                "research": {"accepted": False, "stop_reason": "dry_run"},
                "builder": {"accepted": False, "stop_reason": "dry_run"},
                "critic": {"accepted": False, "stop_reason": "dry_run"},
            }

    monkeypatch.setattr("entrypoints.northstar.subprocess.run", fake_run)
    result = run_northstar(str(tmp_path), adapter=FakeAdapter())
    assert result["execution"] == "dry_run"
    assert result["patch_applied"] is False
    assert result["commit_created"] is False
    assert result["merge_performed"] is False
    assert set(result["evidence_sha256"]) == {"research", "builder", "critic"}
    assert all(len(value) == 64 for value in result["evidence_sha256"].values())


def test_default_goal_preserves_target_boundaries():
    assert "make test" in DEFAULT_GOAL
    assert "PureDarwin" in DEFAULT_GOAL
    assert "firmware" in DEFAULT_GOAL
    assert "Do not apply the isolated patch" in DEFAULT_GOAL
