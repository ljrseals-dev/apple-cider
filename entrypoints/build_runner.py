"""Constrained M0 software-build runner for Apple Cider.

This runner is deliberately read-only with respect to the target repository.
It checks out no code, changes no target files, and never marks work VERIFIED.
A successful specialist delivery is only ACCEPTED pending independent reviews.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from evidence.store import EvidenceStore
from executor.codex_adapter import CodexAdapter, ResponsesProvider
from orchestration.conductor import Conductor
from orchestration.persistence import WorkOrderStore
from orchestration.scope import Scope
from orchestration.work_order import WOState


def git_value(workspace: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True, text=True, check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
    return proc.stdout.strip()


def validate_target(workspace: Path, expected_branch: str, expected_head: str) -> dict[str, Any]:
    branch = git_value(workspace, "branch", "--show-current")
    head = git_value(workspace, "rev-parse", "HEAD")
    status = git_value(workspace, "status", "--porcelain")
    if branch != expected_branch:
        raise RuntimeError(f"refusing target branch {branch!r}; expected {expected_branch!r}")
    if head != expected_head:
        raise RuntimeError(f"refusing target HEAD {head}; expected {expected_head}")
    if status:
        raise RuntimeError("refusing dirty target worktree; commit or stash changes first")
    return {"branch": branch, "head": head, "worktree_clean": True}


def validate_delivery(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("specialist delivery must be a JSON object")
    required = {"accepted", "summary", "findings", "limitations"}
    missing = required.difference(value)
    if missing:
        raise ValueError("delivery missing required fields: " + ", ".join(sorted(missing)))
    if value["accepted"] is not True:
        raise ValueError("architecture specialist did not accept the work order")
    if not isinstance(value["summary"], str) or not value["summary"].strip():
        raise ValueError("delivery summary must be a non-empty string")
    if not isinstance(value["findings"], list) or not isinstance(value["limitations"], list):
        raise ValueError("findings and limitations must be arrays")
    return value


def run(args: argparse.Namespace) -> dict[str, Any]:
    workspace = Path(args.target_workspace).expanduser().resolve()
    target = validate_target(workspace, args.target_branch, args.expected_head)
    state_dir = Path(args.state_dir).expanduser().resolve()
    evidence_dir = Path(args.evidence_dir).expanduser().resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    evidence_dir.mkdir(parents=True, exist_ok=True)

    state_store = WorkOrderStore(str(state_dir / "work_orders.sqlite3"))
    evidence_store = EvidenceStore(str(state_dir / "evidence.sqlite3"))
    scope = Scope(
        read_roots=[str(workspace)],
        allowed_specialists={"architecture_integrator"},
    )
    conductor = Conductor(evidence_store, scope, state_store)
    task_id = args.task_id
    existing = [
        wo for wo in conductor.work_orders.values()
        if wo.research_stage == f"build:{task_id}:architecture"
    ]
    if existing:
        wo = existing[-1]
        if wo.state not in {WOState.CREATED, WOState.REWORK_REQUIRED}:
            raise RuntimeError(f"architecture work order already in state {wo.state.value}")
    else:
        planned = conductor.plan_software_build(task_id, args.goal)
        if len(planned) != 1:
            raise RuntimeError("M0 planner did not produce exactly one architecture work order")
        wo = planned[0]

    result: dict[str, Any] = {
        "task_id": task_id,
        "target": target,
        "work_order": wo.to_dict(),
        "execution": "NOT_RUN",
        "verified": False,
        "next_gate": "independent falsification and blind replay",
    }
    if args.execute and not args.allow_model_egress:
        raise RuntimeError(
            "Codex may transmit inspected repository content to its configured model; "
            "pass --allow-model-egress only after approving that data flow"
        )
    if not args.execute:
        result["note"] = "Planning only. Pass --execute to invoke Codex in read-only sandbox."
        state_store.close()
        evidence_store.conn.close()
        return result

    if wo.state == WOState.REWORK_REQUIRED:
        wo.transition(WOState.DISPATCHED, actor_role="conductor")
    else:
        conductor.dispatch(wo.wo_id)
    state_store.save(wo)
    wo.transition(WOState.IN_PROGRESS, actor_role=wo.specialist)
    state_store.save(wo)

    prompt = (
        "Perform ONLY the M0 architecture/integration inventory for the supplied "
        "target repository. READ ONLY: do not edit, create, delete, install, build, "
        "or execute project code. Inspect source and documentation. Distinguish "
        "implemented, partial, planned, unknown, and not verified. Preserve "
        "authorship/provenance; do not call the project clean-room. Return one JSON "
        "object with required keys accepted (boolean), summary (string), findings "
        "(array), limitations (array), and optionally interfaces, dependency_graph, "
        "evidence_paths. Never claim tests ran unless observed.\n\n"
        + json.dumps({
            "task_id": task_id,
            "goal": args.goal,
            "target": target,
            "workspace": str(workspace),
            "work_order": wo.to_dict(),
        }, sort_keys=True)
    )
    adapter = CodexAdapter(ResponsesProvider(protocol="responses"))
    delivery_raw = adapter.dispatch_specialist(
        wo.specialist,
        {"wo_id": wo.wo_id, "prompt": prompt, "stage": wo.research_stage},
        workspace=str(workspace),
        dry_run=False,
        sandbox_mode="read-only",
        timeout_seconds=args.timeout,
    )
    delivery = validate_delivery(delivery_raw)
    artifact = {
        "schema": "apple-cider.m0-architecture-delivery.v1",
        "task_id": task_id,
        "work_order_id": wo.wo_id,
        "target": target,
        "created_at_unix": time.time(),
        "delivery": delivery,
    }
    payload = (json.dumps(artifact, sort_keys=True, indent=2) + "\n").encode("utf-8")
    digest = hashlib.sha256(payload).hexdigest()
    artifact_path = evidence_dir / f"{digest}.json"
    artifact_path.write_bytes(payload)
    item = evidence_store.ingest(
        payload, source_host="local-target-worktree",
        artifact_type="m0-architecture-delivery",
        payload_ref=str(artifact_path),
    )
    wo.evidence_refs.append(item.evidence_id)
    wo.transition(WOState.DELIVERED, actor_role=wo.specialist)
    state_store.save(wo)
    wo.transition(WOState.ACCEPTED, actor_role="conductor")
    state_store.save(wo)
    result.update({
        "execution": "COMPLETED",
        "delivery": delivery,
        "evidence": {
            "evidence_id": item.evidence_id,
            "sha256": item.sha256,
            "path": str(artifact_path),
        },
        "work_order": wo.to_dict(),
        "verified": False,
        "next_gate": "two independent reviewers must inspect this evidence; no auto-verification",
    })
    state_store.close()
    evidence_store.conn.close()
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Run Apple Cider M0 in a read-only target workspace")
    parser.add_argument("--target-workspace", required=True)
    parser.add_argument("--target-branch", default="apple-cider/5-senses-autonomous-build")
    parser.add_argument("--expected-head", required=True)
    parser.add_argument("--task-id", default="5-senses")
    parser.add_argument("--goal", default="Build and verify 5-Senses BODY OF SECRETS")
    parser.add_argument("--state-dir", default=".apple-cider/state")
    parser.add_argument("--evidence-dir", default=".apple-cider/evidence")
    parser.add_argument("--timeout", type=int, default=1800)
    parser.add_argument("--execute", action="store_true", help="invoke Codex; otherwise plan only")
    parser.add_argument("--allow-model-egress", action="store_true", help="explicitly approve sending inspected content to the configured Codex model")
    args = parser.parse_args()
    try:
        print(json.dumps(run(args), indent=2, sort_keys=True))
        return 0
    except Exception as exc:
        print(json.dumps({"status": "BLOCKED", "error": str(exc)}, indent=2), file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
