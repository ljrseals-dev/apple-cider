"""Guarded Apple Cider entry point for building the NORTHSTAR host prototype.

The Builder runs in Coding-agent's isolated Git worktree. This command never
applies the worktree patch, commits, merges, or touches firmware/boot media.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from pathlib import Path
from typing import Any

from executor.coding_agent_adapter import CodingAgentAdapter, CodingAgentConfig

EXPECTED_REMOTE = "github.com/ljrseals-dev/Northstar"
DEFAULT_GOAL = (
    "Build and verify the NORTHSTAR host-side C prototype. First inspect README.md, "
    "STATUS.md, CONTRIBUTING.md, Makefile, source, headers, and tests. Work only in "
    "Coding-agent's isolated Git worktree. Run and record the exact environment and "
    "outputs for: make clean; make all; make test. If a command fails because of a "
    "source defect, identify the smallest in-scope fix, add or update a regression "
    "test, then rerun the relevant command and the complete make test suite. If a "
    "toolchain or environment prerequisite is missing, stop and report it; do not "
    "install packages or fetch dependencies. Preserve the documented host-only "
    "evidence boundary. Do not claim Darwin, PureDarwin, EFI linking, QEMU/OVMF, "
    "firmware, ESP, boot-chain, or power-loss verification. Do not change STATUS.md "
    "to VERIFIED without exact reproducible logs, platform, and commit. Do not "
    "modify upstream PureDarwin or xnu-loader, PR #2, or the separate Apple Cider "
    "integration PR #12. No network access, secrets, destructive operations, "
    "firmware variables, disks, ESPs, boot configuration, commits, merges, or "
    "deployment. Do not apply the isolated patch to the original checkout."
)


def _git(root: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", *args],
        cwd=str(root),
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        shell=False,
    )
    if proc.returncode != 0:
        detail = proc.stderr.strip() or proc.stdout.strip()
        raise ValueError(f"git {' '.join(args)} failed: {detail}")
    return proc.stdout.strip()


def preflight_northstar_workspace(workspace: str) -> dict[str, str]:
    """Validate exact repository identity and refuse dirty workspaces."""
    root = Path(workspace).expanduser().resolve()
    if not root.is_dir():
        raise ValueError(f"workspace is not a directory: {root}")
    top = Path(_git(root, "rev-parse", "--show-toplevel")).resolve()
    if top != root:
        raise ValueError(f"workspace must be the Git repository root: {top}")
    remote = _git(root, "remote", "get-url", "origin")
    normalized = remote.removesuffix(".git").removesuffix("/")
    if normalized not in {
        "https://" + EXPECTED_REMOTE,
        "http://" + EXPECTED_REMOTE,
        "git@github.com:" + EXPECTED_REMOTE.split("/", 1)[1],
        "ssh://" + EXPECTED_REMOTE,
        "ssh://git@" + EXPECTED_REMOTE,
    }:
        raise ValueError(f"origin is not {EXPECTED_REMOTE}: {remote}")
    status = _git(root, "status", "--porcelain", "--untracked-files=all")
    if status:
        raise ValueError(
            "workspace has uncommitted or untracked files; preserve them and "
            "use a clean checkout before launching an isolated build"
        )
    return {
        "workspace": str(root),
        "origin": remote,
        "branch": _git(root, "branch", "--show-current"),
        "head": _git(root, "rev-parse", "HEAD"),
    }


def run_northstar(
    workspace: str,
    *,
    execute: bool = False,
    binary: str = "cma",
    model: str | None = None,
    local_url: str | None = None,
    timeout_seconds: int = 1800,
    max_steps: int = 30,
    goal: str = DEFAULT_GOAL,
    adapter: CodingAgentAdapter | None = None,
) -> dict[str, Any]:
    preflight = preflight_northstar_workspace(workspace)
    runner = adapter or CodingAgentAdapter(
        CodingAgentConfig(
            binary=binary,
            model=model,
            local_url=local_url,
            timeout_seconds=timeout_seconds,
            max_steps=max_steps,
            isolate_builder=True,
        )
    )
    team = runner.run_team(
        goal + "\nPinned starting HEAD: " + preflight["head"]
        + "\nStarting branch: " + preflight["branch"],
        preflight["workspace"],
        dry_run=not execute,
    )
    # Hash the exact bounded result envelopes returned by CodingAgentAdapter.
    # The adapter caps captured stdout/stderr; this is not a hash of uncaptured
    # process output or a claim that the build itself passed.
    evidence_hashes = {
        role: hashlib.sha256(
            json.dumps(team.get(role, {}), sort_keys=True, separators=(",", ":")).encode("utf-8")
        ).hexdigest()
        for role in ("research", "builder", "critic")
    }
    return {
        "project": "NORTHSTAR",
        "execution": "executed" if execute else "dry_run",
        "preflight": preflight,
        "team": team,
        "evidence_sha256": evidence_hashes,
        "evidence_hash_scope": "SHA-256 of each captured role-result envelope; stdout/stderr remain subject to CodingAgentAdapter output caps",
        "patch_applied": False,
        "commit_created": False,
        "merge_performed": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="apple-cider-northstar")
    parser.add_argument("--workspace", required=True)
    parser.add_argument("--binary", default="cma")
    parser.add_argument("--model")
    parser.add_argument("--local-url")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--max-steps", type=int, default=30)
    parser.add_argument("--goal", default=DEFAULT_GOAL)
    parser.add_argument(
        "--execute",
        action="store_true",
        help="launch local Research/Builder/Critic processes; default is dry-run",
    )
    args = parser.parse_args(argv)
    try:
        result = run_northstar(
            args.workspace,
            execute=args.execute,
            binary=args.binary,
            model=args.model,
            local_url=args.local_url,
            timeout_seconds=args.timeout,
            max_steps=args.max_steps,
            goal=args.goal,
        )
    except (FileNotFoundError, OSError, ValueError, subprocess.TimeoutExpired) as exc:
        print(json.dumps({"project": "NORTHSTAR", "error": str(exc)}, indent=2))
        return 2
    print(json.dumps(result, indent=2))
    if not args.execute:
        return 0
    return 0 if all(
        result["team"].get(role, {}).get("accepted")
        for role in ("research", "builder", "critic")
    ) else 1


if __name__ == "__main__":
    raise SystemExit(main())
