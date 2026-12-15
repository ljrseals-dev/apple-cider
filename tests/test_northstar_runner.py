import pytest

from orchestration.northstar_runner import NorthstarExecutionEngine
from orchestration.scope import Scope


class FakeAdapter:
    def __init__(self):
        self.calls = []

    def dispatch_specialist(self, specialist, work_order, workspace, dry_run=True):
        self.calls.append((specialist, work_order))
        if specialist in ("review_falsifier", "review_attack_validator"):
            return {"verdict": "PASS", "findings": [], "commands_run": []}
        return {"accepted": True, "summary": "implemented", "files_changed": [], "commands_run": []}


def test_engine_persists_and_requires_both_reviewers(tmp_path):
    workspace = tmp_path / "northstar"
    workspace.mkdir()
    allowed = {"northstar_repository_architect", "review_falsifier", "review_attack_validator"}
    scope = Scope(read_roots=[str(workspace)], allowed_specialists=allowed)
    adapter = FakeAdapter()
    engine = NorthstarExecutionEngine(workspace=str(workspace), state_db=str(tmp_path / "state.db"),
                                      adapter=adapter, scope=scope, require_git=False)
    result = engine.run(max_tasks=1, worker="test-worker")
    assert result["processed"] == 1
    baseline = result["tasks"]["northstar:baseline"]
    assert baseline["state"] == "verified"
    assert {call[0] for call in adapter.calls} == allowed
    engine.close()


def test_runner_rejects_unreviewed_project_mcp_config(tmp_path):
    workspace = tmp_path / "northstar"
    (workspace / ".codex").mkdir(parents=True)
    (workspace / ".codex" / "config.toml").write_text(
        '[mcp_servers.external]\ncommand = "untrusted-tool"\n'
    )
    scope = Scope(read_roots=[str(workspace)], allowed_specialists={
        "northstar_repository_architect", "review_falsifier", "review_attack_validator"
    })
    with pytest.raises(PermissionError, match="MCP servers"):
        NorthstarExecutionEngine(
            workspace=str(workspace), state_db=str(tmp_path / "state.db"),
            adapter=FakeAdapter(), scope=scope, require_git=False,
        )
