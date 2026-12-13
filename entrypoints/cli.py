"""Minimal CLI entry point."""

from __future__ import annotations

import argparse
import json
import uuid

from orchestration.scope import Scope
from orchestration.kernel import AppleCiderKernel
from evidence.store import EvidenceStore
from trace.expert_trace import ExpertTrace
from executor.codex_adapter import CodexAdapter, ResponsesProvider


def main() -> None:
    parser = argparse.ArgumentParser(prog="apple-cider")
    parser.add_argument("goal", help="High-level goal for the conductor")
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--dry-run", action="store_true", default=True)
    parser.add_argument("--max-iterations", type=int, default=5)
    args = parser.parse_args()

    scope = Scope(
        lab_hosts=["127.0.0.1"],
        read_roots=["/tmp"],
        allowed_specialists=set(),  # empty = all allowed
    )
    evidence = EvidenceStore()
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    trace = ExpertTrace(task_id)
    provider = ResponsesProvider(
        base_url="https://api.example.com/v1",
        model="placeholder",
    )
    adapter = CodexAdapter(provider)
    kernel = AppleCiderKernel(scope, evidence, trace, adapter, workspace=args.workspace)

    result = kernel.run(
        task_id=task_id,
        goal=args.goal,
        max_iterations=args.max_iterations,
        dry_run=args.dry_run,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
