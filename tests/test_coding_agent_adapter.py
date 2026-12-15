"""Tests for the Coding-agent subprocess bridge; no model or cma binary required."""
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from executor.coding_agent_adapter import CodingAgentAdapter, CodingAgentConfig


def test_dry_run_does_not_launch_process(tmp_path, monkeypatch):
    adapter = CodingAgentAdapter()
    def forbidden(*args, **kwargs):
        raise AssertionError("subprocess must not launch in dry-run")
    monkeypatch.setattr("executor.coding_agent_adapter.subprocess.run", forbidden)
    result = adapter.dispatch_agent("builder", "make a change", str(tmp_path), dry_run=True)
    assert result["stop_reason"] == "dry_run"
    assert result["accepted"] is False


def test_builder_launch_uses_isolated_worktree_and_no_shell(tmp_path, monkeypatch):
    adapter = CodingAgentAdapter(CodingAgentConfig(binary="/bin/true"))
    monkeypatch.setattr(
        "executor.coding_agent_adapter.subprocess.run",
        lambda command, **kwargs: assert_command(command, kwargs),
    )
    result = adapter.dispatch_agent("builder", "implement feature", str(tmp_path))
    assert result["accepted"] is True
    assert result["worktree"] == str((tmp_path / "agent-worktree").resolve())
    assert result["branch"] == "cma/run-test"


def assert_command(command, kwargs):
    assert command[1:3] == ["run", "--mode"]
    assert command[3] == "builder"
    assert "--isolate" in command
    assert kwargs["shell"] is False
    assert kwargs["check"] is False
    return SimpleNamespace(
        returncode=0,
        stdout=f"isolated attempt: worktree={Path(kwargs['cwd']) / 'agent-worktree'} branch=cma/run-test\\nEVIDENCE",
        stderr="",
    )


def test_provider_secrets_are_not_passed_to_runner_or_shell(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "must-not-leak")
    monkeypatch.setenv("CMA_LOCAL_KEY", "must-not-leak-either")
    monkeypatch.setenv("CMA_LOCAL_MODEL", "test-model")
    captured = {}
    def fake(command, **kwargs):
        captured.update(kwargs["env"])
        return SimpleNamespace(returncode=0, stdout="EVIDENCE", stderr="")
    monkeypatch.setattr("executor.coding_agent_adapter.subprocess.run", fake)
    adapter = CodingAgentAdapter(CodingAgentConfig(binary="/bin/true"))
    result = adapter.dispatch_agent("research", "inspect", str(tmp_path))
    assert result["accepted"] is True
    assert "ANTHROPIC_API_KEY" not in captured
    assert "CMA_LOCAL_KEY" not in captured
    assert captured["CMA_LOCAL_MODEL"] == "test-model"


def test_critic_cannot_request_builder_isolation(tmp_path):
    adapter = CodingAgentAdapter()
    with pytest.raises(ValueError, match="only for Builder"):
        adapter.dispatch_agent("critic", "review", str(tmp_path), isolate=True)


def test_unknown_role_rejected(tmp_path):
    adapter = CodingAgentAdapter()
    with pytest.raises(ValueError, match="unsupported"):
        adapter.dispatch_agent("deployment_engineer", "task", str(tmp_path))


def test_run_team_orders_critic_after_builder(tmp_path, monkeypatch):
    adapter = CodingAgentAdapter()
    calls = []
    def fake(role, task, workspace, **kwargs):
        calls.append((role, workspace))
        if role == "builder":
            return {"role": role, "accepted": True, "worktree": str(tmp_path / "wt")}
        return {"role": role, "accepted": True}
    monkeypatch.setattr(adapter, "dispatch_agent", fake)
    result = adapter.run_team("goal", str(tmp_path))
    assert result["builder"]["accepted"]
    assert result["critic"]["accepted"]
    assert ("critic", str(tmp_path / "wt")) in calls
    assert calls.index(("critic", str(tmp_path / "wt")))>calls.index(("builder", str(tmp_path)))
