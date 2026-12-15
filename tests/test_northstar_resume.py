from orchestration.northstar_runner import NorthstarExecutionEngine
from orchestration.scope import Scope


class ResumeAdapter:
    def dispatch_specialist(self, specialist, work_order, workspace, dry_run=True):
        return {"verdict": "PASS", "findings": [], "commands_run": []}


def test_runner_resumes_missing_reviewer_after_restart(tmp_path):
    workspace = tmp_path / "northstar"
    workspace.mkdir()
    db = tmp_path / "persistent.sqlite3"
    allowed = {"northstar_repository_architect", "review_falsifier", "review_attack_validator"}
    scope = Scope(read_roots=[str(workspace)], allowed_specialists=allowed)
    engine = NorthstarExecutionEngine(workspace=str(workspace), state_db=str(db), adapter=ResumeAdapter(), scope=scope, require_git=False)
    engine.sync_ready_tasks()
    task = engine.store.claim_next("crashed-worker", allowed_specialists=allowed)
    delivery = b'{"accepted":true,"summary":"done"}'
    engine.store.record_delivery(task["wo_id"], "crashed-worker", delivery, accepted=True)
    engine.store.record_review(task["wo_id"], "review_falsifier", "PASS", b'{"verdict":"PASS"}')
    engine.close()

    restarted = NorthstarExecutionEngine(workspace=str(workspace), state_db=str(db), adapter=ResumeAdapter(), scope=scope, require_git=False)
    result = restarted.run(max_tasks=1, worker="restart-worker")
    assert len(result["resumed_reviews"]) == 1
    assert result["resumed_reviews"][0]["state"] == "verified"
    restarted.close()
