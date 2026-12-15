"""Smoke test for the full kernel in dry-run mode."""

from orchestration.scope import Scope
from orchestration.kernel import AppleCiderKernel
from evidence.store import EvidenceStore
from trace.expert_trace import ExpertTrace
from executor.codex_adapter import CodexAdapter, ResponsesProvider


def test_kernel_dry_run():
    scope = Scope(lab_hosts=["127.0.0.1"], read_roots=["/tmp"], allowed_specialists={"deployment_engineer"})
    evidence = EvidenceStore()
    trace = ExpertTrace("task-smoke")
    provider = ResponsesProvider(base_url="https://api.openai.com/v1", model="gpt-4.1")
    adapter = CodexAdapter(provider)
    kernel = AppleCiderKernel(scope, evidence, trace, adapter)

    result = kernel.run(
        task_id="task-smoke",
        goal="authorized lab readiness check only",
        max_iterations=3,
        dry_run=True,
    )
    assert result["task_id"] == "task-smoke"
    assert "work_orders" in result
    assert result["trace"]["schema"] == "expert-trace/v1"
    # At least the deployment work order should have been issued
    stages = [wo["stage"] for wo in result["work_orders"].values()]
    assert "lab:environment:deployment" in stages
