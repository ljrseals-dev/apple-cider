"""Persistent NORTHSTAR runner CLI. Planning is the default; execution is opt-in."""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

from executor.codex_adapter import CodexAdapter, ResponsesProvider
from orchestration.northstar import TASKS
from orchestration.northstar_runner import NorthstarExecutionEngine
from orchestration.scope import Scope


def main() -> None:
    parser = argparse.ArgumentParser(prog="apple-cider-northstar")
    parser.add_argument("--workspace", required=True, help="Existing isolated Northstar checkout; use a feature branch")
    parser.add_argument("--state-db", default=str(Path.home() / ".local" / "state" / "apple-cider" / "northstar.sqlite3"))
    parser.add_argument("--execute", action="store_true", help="Explicitly run external Codex specialist sessions")
    parser.add_argument("--allow-specialist", action="append", default=[],
                        choices=sorted({s.specialist for s in TASKS} | {"review_falsifier", "review_attack_validator"}),
                        help="Explicitly authorize a specialist; repeat for each role")
    parser.add_argument("--max-tasks", type=int, default=1)
    parser.add_argument("--max-attempts", type=int, default=3)
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve(strict=True)
    if not workspace.is_dir():
        parser.error("--workspace must be an existing directory")
    state_path = Path(args.state_db).expanduser().resolve()
    if state_path == workspace or workspace in state_path.parents:
        parser.error("--state-db must be outside the target repository workspace")
    if args.max_tasks < 1 or args.max_tasks > 100:
        parser.error("--max-tasks must be between 1 and 100")
    if args.max_attempts < 1 or args.max_attempts > 10:
        parser.error("--max-attempts must be between 1 and 10")

    if args.execute:
        missing = [name for name in ("APPLE_CIDER_BASE_URL", "APPLE_CIDER_MODEL", "APPLE_CIDER_MODEL_API_KEY") if not os.environ.get(name)]
        if missing:
            parser.error("--execute requires provider settings in environment: " + ", ".join(missing))
        required_reviews = {"review_falsifier", "review_attack_validator"}
        absent = sorted(required_reviews - set(args.allow_specialist))
        engineering_roles = {spec.specialist for spec in TASKS}
        if absent or not (engineering_roles & set(args.allow_specialist)):
            parser.error("--execute requires both independent reviewers and at least one explicitly authorized engineering specialist")
    elif args.allow_specialist:
        parser.error("--allow-specialist is only meaningful with --execute")

    scope = Scope(read_roots=[str(workspace)], allowed_specialists=set(args.allow_specialist))
    provider = ResponsesProvider(
        base_url=os.environ.get("APPLE_CIDER_BASE_URL", "https://api.openai.com/v1"),
        model=os.environ.get("APPLE_CIDER_MODEL", "gpt-4.1"),
    )
    engine = NorthstarExecutionEngine(
        workspace=str(workspace), state_db=str(state_path),
        adapter=CodexAdapter(provider), scope=scope, max_attempts=args.max_attempts, require_git=args.execute,
    )
    try:
        if args.execute:
            result = engine.run(max_tasks=args.max_tasks)
        else:
            engine.sync_ready_tasks(require_authorization=False)
            result = {"mode": "plan_only", "execution_started": False, "tasks": engine.status()}
        print(json.dumps(result, indent=2))
    finally:
        engine.close()


if __name__ == "__main__":
    main()
