"""apple-cider-run: Codex-exec-style single session. Exit 0 completed, 1 not completed, 2 config/usage."""

from __future__ import annotations

import argparse
import json
import os
import sys
import uuid

from config.loader import load_config, provider_from_config, scope_from_config
from evidence.store import EvidenceStore
from executor.responses_client import ResponsesClient
from executor.runner import ModelRunner, RunLimits
from executor.sandbox import Sandbox
from trace.expert_trace import ExpertTrace


def main(argv: "list[str] | None" = None) -> int:
    """Purpose: CLI entry. In: argv. Out: process exit code."""
    ap = argparse.ArgumentParser(prog="apple-cider-run")
    ap.add_argument("task")
    ap.add_argument("--config", required=True)
    ap.add_argument("--provider")
    ap.add_argument("--workspace", default=os.getcwd())
    ap.add_argument("--allow-exec", action="store_true", help="enable run_command (OFF by default)")
    ap.add_argument("--allow-executable", action="append", help="restrict run_command to these program names")
    ap.add_argument("--max-turns", type=int, default=20)
    ap.add_argument("--timeout", type=float, default=900.0)
    ap.add_argument("--evidence-db", default=":memory:")
    ap.add_argument("--trace-out")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--watchtower", action="store_true", help="observe tool calls (queue only, never enforces)")
    a = ap.parse_args(argv)
    try:
        cfg = load_config(a.config)
        provider, scope = provider_from_config(cfg, a.provider), scope_from_config(cfg)
        client = ResponsesClient(provider)
        sandbox = Sandbox(a.workspace, read_roots=scope.read_roots, allow_exec=a.allow_exec,
                          allowed_executables=a.allow_executable)
    except (ValueError, KeyError) as e:
        print(f"config error: {e}", file=sys.stderr)
        return 2
    watch = None
    if a.watchtower:
        from core.security import WatchtowerGuard
        watch = WatchtowerGuard()
    task_id = f"task-{uuid.uuid4().hex[:8]}"
    trace = ExpertTrace(task_id)
    runner = ModelRunner(client, sandbox, trace, EvidenceStore(a.evidence_db), watch,
                         RunLimits(max_turns=a.max_turns, wall_clock_s=a.timeout))
    res = runner.run(f"wo-{uuid.uuid4().hex[:8]}", "runner", a.task, task_id)
    if a.trace_out:
        with open(a.trace_out, "w", encoding="utf-8") as f:
            json.dump(trace.export(), f, indent=2)
    if a.json:
        print(json.dumps(res, indent=2))
    else:
        print(res["final_message"] or f"[{res['stop_reason']}]")
        print(f"-- {res['stop_reason']} turns={res['turns']} tool_calls={res['tool_calls']}", file=sys.stderr)
    return 0 if res["accepted"] else 1


if __name__ == "__main__":
    sys.exit(main())
