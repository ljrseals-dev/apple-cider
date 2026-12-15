"""Explicit-mode CLI entry point. Execution requires operator-supplied provider settings."""

from __future__ import annotations

import argparse
import json
import os
import uuid
from pathlib import Path

from trace.expert_trace import ExpertTrace

from evidence.store import EvidenceStore
from executor.codex_adapter import CodexAdapter, ResponsesProvider
from orchestration.kernel import AppleCiderKernel
from orchestration.registry import SPECIALISTS
from orchestration.scope import Scope


def main() -> None:
    parser = argparse.ArgumentParser(prog="apple-cider")
    parser.add_argument("goal", help="High-level goal for the conductor")
    parser.add_argument("--workspace", default=".")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Plan and emit structural envelopes only (default)")
    mode.add_argument("--execute", action="store_true", help="Explicitly permit external specialist subprocess execution")
    parser.add_argument("--allow-specialist", action="append", default=[], choices=sorted(SPECIALISTS), help="Explicitly authorize a specialist; repeat as needed")
    parser.add_argument("--max-iterations", type=int, default=5)
    args = parser.parse_args()

    if args.max_iterations < 1 or args.max_iterations > 50:
        parser.error("--max-iterations must be between 1 and 50")

    workspace = str(Path(args.workspace).resolve())
    allowed = set(args.allow_specialist)
    if not allowed:
        parser.error("deny-by-default scope: provide at least one --allow-specialist")

    if args.execute:
        base_url = os.environ.get("APPLE_CIDER_BASE_URL", "").strip()
        model = os.environ.get("APPLE_CIDER_MODEL", "").strip()
        api_key = os.environ.get("APPLE_CIDER_MODEL_API_KEY", "").strip()
        if not base_url or not model or not api_key:
            parser.error("--execute requires APPLE_CIDER_BASE_URL, APPLE_CIDER_MODEL, and APPLE_CIDER_MODEL_API_KEY")
    else:
        base_url = os.environ.get("APPLE_CIDER_BASE_URL", "https://api.openai.com/v1").strip()
        model = os.environ.get("APPLE_CIDER_MODEL", "gpt-4.1").strip()

    scope = Scope(
        lab_hosts=[],
        read_roots=[workspace],
        allowed_specialists=allowed,
    )
    evidence = EvidenceStore(db_path=os.environ.get("APPLE_CIDER_EVIDENCE_DB", ":memory:"))
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    trace = ExpertTrace(task_id)
    provider = ResponsesProvider(base_url=base_url, model=model)
    adapter = CodexAdapter(provider)
    kernel = AppleCiderKernel(scope, evidence, trace, adapter, workspace=workspace)

    result = kernel.run(
        task_id=task_id,
        goal=args.goal,
        max_iterations=args.max_iterations,
        dry_run=not args.execute,
    )
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
