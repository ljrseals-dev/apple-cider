"""Validated, one-work-order Codex runner for project-scoped execution.

The runner transports a bounded work order. It does not accept, verify, merge,
or publish a specialist delivery. Allowed paths are checked after execution;
Codex's workspace-write sandbox itself is workspace-wide, not path-granular.
"""
from __future__ import annotations

import fnmatch
import json
import subprocess
from pathlib import Path, PurePosixPath
from typing import Any
from urllib.parse import urlparse

from orchestration.registry import get_specialist

REQUIRED_FIELDS = (
    "wo_id",
    "specialist",
    "repository",
    "branch",
    "prompt",
    "allowed_paths",
    "acceptance_criteria",
)


def load_work_order(path: str | Path) -> dict[str, Any]:
    try:
        value = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"cannot read work-order JSON: {exc}") from exc
    if not isinstance(value, dict):
        raise ValueError("work order must be a JSON object")
    missing = [key for key in REQUIRED_FIELDS if key not in value]
    if missing:
        raise ValueError("work order missing required fields: " + ", ".join(missing))
    for key in ("wo_id", "specialist", "repository", "branch", "prompt"):
        if not isinstance(value[key], str) or not value[key].strip():
            raise ValueError(f"work order field {key!r} must be a non-empty string")
    for key in ("allowed_paths", "acceptance_criteria"):
        if not isinstance(value[key], list) or not value[key]:
            raise ValueError(f"work order field {key!r} must be a non-empty list")
        if not all(isinstance(item, str) and item.strip() for item in value[key]):
            raise ValueError(f"work order field {key!r} must contain non-empty strings")
    for pattern in value["allowed_paths"]:
        path_pattern = PurePosixPath(pattern.replace(chr(92), "/"))
        if path_pattern.is_absolute() or ".." in path_pattern.parts:
            raise ValueError("allowed_paths entries must stay inside the repository")
    get_specialist(value["specialist"])
    return value


def _git(workspace: Path, *args: str) -> str:
    result = subprocess.run(
        ["git", "-C", str(workspace), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    if result.returncode:
        raise RuntimeError(result.stderr.strip() or f"git {' '.join(args)} failed")
    return result.stdout.strip()


def _repository_slug(value: str) -> str:
    parsed = urlparse(value)
    if parsed.scheme:
        path = parsed.path
    elif value.startswith("git@") and ":" in value:
        path = value.split(":", 1)[1]
    else:
        path = value
    return path.strip("/").removesuffix(".git").lower()


def verify_workspace(workspace: str | Path, work_order: dict[str, Any]) -> dict[str, str]:
    root = Path(workspace).resolve()
    if not root.is_dir():
        raise ValueError(f"workspace does not exist: {root}")
    repo_root = Path(_git(root, "rev-parse", "--show-toplevel")).resolve()
    branch = _git(repo_root, "branch", "--show-current")
    head = _git(repo_root, "rev-parse", "HEAD")
    if branch in {"main", "master"}:
        raise PermissionError("refusing specialist writes on the protected main branch")
    if branch != work_order["branch"]:
        raise PermissionError(
            f"work-order branch {work_order['branch']!r} does not match checkout {branch!r}"
        )
    if _git(repo_root, "status", "--porcelain"):
        raise PermissionError("workspace must be clean before specialist execution")
    remote = _git(repo_root, "remote", "get-url", "origin")
    if _repository_slug(work_order["repository"]) != _repository_slug(remote):
        raise PermissionError(
            f"work-order repository {work_order['repository']!r} does not match origin {remote!r}"
        )
    expected_head = work_order.get("expected_head")
    if expected_head and expected_head != head:
        raise PermissionError(
            f"work-order expected HEAD {expected_head!r} does not match checkout {head!r}"
        )
    return {"workspace": str(repo_root), "branch": branch, "head_before": head, "origin": remote}


def _changed_paths(workspace: Path, base_head: str) -> list[str]:
    committed = _git(workspace, "diff", "--name-only", f"{base_head}..HEAD").splitlines()
    unstaged = _git(workspace, "diff", "--name-only").splitlines()
    staged = _git(workspace, "diff", "--cached", "--name-only").splitlines()
    untracked = _git(workspace, "ls-files", "--others", "--exclude-standard").splitlines()
    return sorted(set(committed + unstaged + staged + untracked))


def _is_allowed(path: str, allowed_paths: list[str]) -> bool:
    normalized = path.replace("\\", "/")
    for pattern in allowed_paths:
        candidate = pattern.replace("\\", "/")
        if candidate.endswith("/") and normalized.startswith(candidate):
            return True
        if fnmatch.fnmatchcase(normalized, candidate):
            return True
    return False


def execute_work_order(
    work_order: dict[str, Any],
    workspace: str | Path,
    adapter: Any,
    *,
    dry_run: bool = True,
    sandbox_mode: str = "read-only",
    timeout_seconds: int = 1800,
) -> dict[str, Any]:
    identity = verify_workspace(workspace, work_order)
    bounded_order = dict(work_order)
    bounded_order["execution_contract"] = {
        "allowed_paths": work_order["allowed_paths"],
        "acceptance_criteria": work_order["acceptance_criteria"],
        "do_not_merge": True,
        "do_not_push": True,
        "do_not_modify_main": True,
        "report_tests_as_not_run_unless_executed": True,
    }
    delivery = adapter.dispatch_specialist(
        specialist=work_order["specialist"],
        work_order=bounded_order,
        workspace=identity["workspace"],
        dry_run=dry_run,
        sandbox_mode=sandbox_mode,
        timeout_seconds=timeout_seconds,
    )
    changed = (
        []
        if dry_run
        else _changed_paths(Path(identity["workspace"]), identity["head_before"])
    )
    head_after = (
        identity["head_before"]
        if dry_run
        else _git(Path(identity["workspace"]), "rev-parse", "HEAD")
    )
    out_of_scope = [
        path for path in changed if not _is_allowed(path, work_order["allowed_paths"])
    ]
    if dry_run:
        state = "NOT_EXECUTED"
    elif out_of_scope:
        state = "OUT_OF_SCOPE_DELIVERY"
    elif delivery.get("transport") == "codex-cli" and delivery.get("exit_code") == 0:
        state = "DELIVERY_RECEIVED"
    else:
        state = "EXECUTION_UNCONFIRMED"
    return {
        "wo_id": work_order["wo_id"],
        "specialist": work_order["specialist"],
        "repository": work_order["repository"],
        **identity,
        "head_after": head_after,
        "state": state,
        "changed_paths": changed,
        "out_of_scope_paths": out_of_scope,
        "scope_note": (
            "Allowed paths are post-checked; Codex workspace-write sandbox is not path-granular."
        ),
        "delivery": delivery,
        "acceptance": "PENDING_INDEPENDENT_REVIEW",
    }
