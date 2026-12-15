import subprocess
import time

import pytest

from evidence.store import EvidenceStore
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
    index = EvidenceStore(db_path=str(tmp_path / "state.db"), table_name="evidence_index")
    assert index.manifest()
    index.conn.close()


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


def test_runner_pins_feature_branch_and_head(tmp_path):
    workspace = tmp_path / "northstar"
    workspace.mkdir()
    subprocess.run(["git", "init", "-b", "feature/northstar-test", str(workspace)], check=True, capture_output=True)
    subprocess.run(["git", "-C", str(workspace), "config", "user.name", "Test"], check=True)
    subprocess.run(["git", "-C", str(workspace), "config", "user.email", "test@example.invalid"], check=True)
    (workspace / "README.md").write_text("baseline\n")
    subprocess.run(["git", "-C", str(workspace), "add", "README.md"], check=True)
    subprocess.run(["git", "-C", str(workspace), "commit", "-m", "baseline"], check=True, capture_output=True)
    allowed = {"northstar_repository_architect", "review_falsifier", "review_attack_validator"}
    scope = Scope(read_roots=[str(workspace)], allowed_specialists=allowed)
    db = tmp_path / "state.db"
    engine = NorthstarExecutionEngine(workspace=str(workspace), state_db=str(db),
                                      adapter=FakeAdapter(), scope=scope, require_git=True)
    engine.run(max_tasks=1, worker="git-test")
    pinned = engine.store.get_context()
    assert pinned["branch"] == "feature/northstar-test"
    engine.close()

    subprocess.run(["git", "-C", str(workspace), "commit", "--allow-empty", "-m", "unexpected head change"],
                   check=True, capture_output=True)
    restarted = NorthstarExecutionEngine(workspace=str(workspace), state_db=str(db),
                                         adapter=FakeAdapter(), scope=scope, require_git=True)
    with pytest.raises(PermissionError, match="HEAD changed"):
        restarted.run(max_tasks=1, worker="git-test")
    restarted.close()


def test_runner_rejects_state_database_inside_checkout(tmp_path):
    workspace = tmp_path / "northstar"
    workspace.mkdir()
    scope = Scope(read_roots=[str(workspace)], allowed_specialists=set())
    with pytest.raises(PermissionError, match="outside the target checkout"):
        NorthstarExecutionEngine(
            workspace=str(workspace), state_db=str(workspace / ".state.sqlite3"),
            adapter=FakeAdapter(), scope=scope, require_git=False,
        )

def test_runner_renews_lease_during_long_specialist_dispatch(tmp_path):
    from orchestration.execution_store import PersistentExecutionStore

    workspace = tmp_path / "northstar"
    workspace.mkdir()
    db = tmp_path / "state.sqlite3"
    allowed = {"northstar_repository_architect", "review_falsifier", "review_attack_validator"}
    scope = Scope(read_roots=[str(workspace)], allowed_specialists=allowed)

    class SlowAdapter:
        observed_lease = None

        def dispatch_specialist(self, specialist, work_order, workspace, dry_run=True):
            time.sleep(3.6)
            observer = PersistentExecutionStore(db)
            try:
                self.observed_lease = observer.get_task(work_order["wo_id"])["lease_until"]
            finally:
                observer.close()
            return {"accepted": True, "summary": "lease heartbeat observed"}

    adapter = SlowAdapter()
    engine = NorthstarExecutionEngine(
        workspace=str(workspace), state_db=str(db), adapter=adapter, scope=scope,
        lease_seconds=10, require_git=False,
    )
    engine.sync_ready_tasks()
    task = engine.store.claim_next("heartbeat-test", lease_seconds=10,
                                   allowed_specialists=allowed)
    assert task is not None
    started = time.time()
    result = engine._dispatch(
        task["specialist"], {"wo_id": task["wo_id"]},
        lease_task=task, worker="heartbeat-test",
    )
    assert result["accepted"] is True
    assert adapter.observed_lease is not None
    assert adapter.observed_lease > started + 10
    engine.close()

