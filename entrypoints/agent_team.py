"""CLI for launching the Coding-agent Builder/Research/Critic team."""
from __future__ import annotations

import argparse
import json
import sys

from executor.coding_agent_adapter import CodingAgentAdapter, CodingAgentConfig


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="apple-cider-agents")
    parser.add_argument("goal")
    parser.add_argument("--workspace", default=".")
    parser.add_argument("--binary", default="cma")
    parser.add_argument("--backend", choices=("local", "anthropic"), default="local")
    parser.add_argument("--model")
    parser.add_argument("--local-url")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--execute", action="store_true",
                        help="launch model-backed processes; without this flag only print dry-run plan")
    args = parser.parse_args(argv)

    config = CodingAgentConfig(
        binary=args.binary,
        backend=args.backend,
        model=args.model,
        local_url=args.local_url,
        timeout_seconds=args.timeout,
        max_steps=args.max_steps,
    )
    try:
        result = CodingAgentAdapter(config).run_team(
            args.goal, args.workspace, dry_run=not args.execute
        )
    except (FileNotFoundError, ValueError, OSError) as exc:
        print(f"agent team error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(result, indent=2))
    if not args.execute:
        return 0
    return 0 if all(result[name].get("accepted") for name in ("research", "builder", "critic")) else 1


if __name__ == "__main__":
    raise SystemExit(main())
