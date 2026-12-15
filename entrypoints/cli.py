"""Apple Cider CLI: dry-run planning and bounded specialist work orders."""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
import uuid

from orchestration.scope import Scope
from orchestration.kernel import AppleCiderKernel
from evidence.store import EvidenceStore
from trace.expert_trace import ExpertTrace
from executor.codex_adapter import CodexAdapter, ResponsesProvider
from executor.runner import execute_work_order, load_work_order


def _provider_from_environment(args: argparse.Namespace) -> ResponsesProvider:
    return ResponsesProvider(
        base_url=args.base_url or os.environ.get("APPLE_CIDER_BASE_URL", ""),
        model=args.model or os.environ.get("APPLE_CIDER_MODEL", ""),
        api_key_env=args.api_key_env,
    )


def main() -> None:
    parser = argparse.ArgumentParser(prog="apple-cider")
    parser.add_argument("goal", nargs="?", help="Legacy conductor goal")
    parser.add_argument("--workspace", default=".")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--dry-run", action="store_true", help="Plan without starting Codex (default)")
    mode.add_argument("--execute", action="store_true", help="Execute the supplied work order")
    parser.add_argument("--work-order-file", help="JSON file containing one bounded work order")
    parser.add_argument("--sandbox-mode", choices=("read-only", "workspace-write"), default="read-only")
    parser.add_argument("--timeout-seconds", type=int, default=1800)
    parser.add_argument("--codex-binary", default=os.environ.get("CODEX_BIN", "codex"))
    parser.add_argument("--base-url", default="")
    parser.add_argument("--model", default="")
    parser.add_argument("--api-key-env", default="APPLE_CIDER_MODEL_API_KEY")
    parser.add_argument("--output-file")
    parser.add_argument("--max-iterations", type=int, default=5)
    args = parser.parse_args()

    if args.timeout_seconds < 1:
        parser.error("--timeout-seconds must be positive")
    if args.work_order_file and args.goal:
        parser.error("use either --work-order-file or the legacy positional goal")
    if not args.work_order_file and not args.goal:
        parser.error("provide a goal or --work-order-file")
    dry_run = not args.execute

    if args.work_order_file:
        work_order = load_work_order(args.work_order_file)
        provider = _provider_from_environment(args)
        adapter = CodexAdapter(provider, codex_binary=args.codex_binary)
        result = execute_work_order(
            work_order,
            workspace=args.workspace,
            adapter=adapter,
            dry_run=dry_run,
            sandbox_mode=args.sandbox_mode,
            timeout_seconds=args.timeout_seconds,
        )
    else:
        scope = Scope(
            lab_hosts=["127.0.0.1"],
            read_roots=[str(Path(args.workspace).resolve())],
            allowed_specialists=set(),
        )
        evidence = EvidenceStore()
        task_id = f"task-{uuid.uuid4().hex[:8]}"
        trace = ExpertTrace(task_id)
        provider = _provider_from_environment(args)
        adapter = CodexAdapter(provider, codex_binary=args.codex_binary)
        kernel = AppleCiderKernel(
            scope, evidence, trace, adapter, workspace=args.workspace
        )
        result = kernel.run(
            task_id=task_id,
            goal=args.goal,
            max_iterations=args.max_iterations,
            dry_run=dry_run,
        )

    rendered = json.dumps(result, indent=2)
    if args.output_file:
        Path(args.output_file).write_text(rendered + "\n", encoding="utf-8")
    print(rendered)


if __name__ == "__main__":
    main()
