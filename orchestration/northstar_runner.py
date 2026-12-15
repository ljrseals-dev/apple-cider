"""Persistent NORTHSTAR execution loop.

Execution is deliberately explicit: callers must provide an allow-listed Scope,
a configured CodexAdapter, a durable database path, and an existing target checkout.
No firmware, disk, ESP, or boot-variable writes are part of this runner.
"""
from __future__ import annotations

import hashlib
import json
import os
import socket
import subprocess
import threading
import time
import tomllib
from pathlib import Path
from trace.expert_trace import ExpertTrace
from typing import Any

from evidence.store import EvidenceStore
from executor.codex_adapter import CodexAdapter
from orchestration.conductor import Conductor
from orchestration.execution_store import PersistentExecutionStore
from orchestration.northstar import NorthstarPlanner, NorthstarTaskSpec
from orchestration.registry import get_specialist
from orchestration.scope import Scope
from orchestration.work_order import WorkOrder, WOState
from review.falsifier import ReviewAttackValidator, ReviewFalsifier

REVIEWERS = ("review_falsifier", "review_attack_validator")


class NorthstarExecutionEngine:
    def __init__(self, *, workspace: str, state_db: str,
                 adapter: CodexAdapter, scope: Scope,
                 max_attempts: int = 3, lease_seconds: int = 1800, require_git: bool = True) -> None:
        if state_db == ":memory:":
            raise ValueError("Northstar autonomous execution requires a durable on-disk state database")
        if max_attempts < 1 or max_attempts > 10:
            raise ValueError("max_attempts must be between 1 and 10")
        if lease_seconds < 10 or lease_seconds > 86400:
            raise ValueError("lease_seconds must be between 10 and 86400")
        self.workspace = str(Path(workspace).resolve(strict=True))
        db_path = Path(state_db).expanduser().resolve()
        if db_path == Path(self.workspace) or Path(self.workspace) in db_path.parents:
            raise PermissionError("persistent state database must be outside the target checkout")
        if not Path(self.workspace).is_dir():
            raise ValueError("workspace must be an existing directory")
        scope.assert_read_root_allowed(self.workspace)
        self._assert_project_mcp_disabled()
        self.scope = scope
        self.adapter = adapter
        self.max_attempts = max_attempts
        self.lease_seconds = lease_seconds
        self.require_git = require_git
        self.store = PersistentExecutionStore(str(db_path))
        self.evidence_store = EvidenceStore(db_path=str(db_path), table_name="evidence_index")
        self.conductor = Conductor(self.evidence_store, scope)
        trace_id = "northstar-" + hashlib.sha256(self.workspace.encode("utf-8")).hexdigest()[:12]
        self.trace = ExpertTrace(trace_id)
        self.review_falsifier = ReviewFalsifier()
        self.review_attack_validator = ReviewAttackValidator()
        self.planner = NorthstarPlanner()
        self.specs = self.planner.spec_by_stage

    def _validate_git_workspace(self) -> None:
        def git(*args: str) -> str:
            try:
                result = subprocess.run(
                    ["git", "-C", self.workspace, *args],
                    capture_output=True, text=True, timeout=15, check=True,
                )
            except (OSError, subprocess.SubprocessError) as exc:
                raise RuntimeError("unable to validate the target Git checkout") from exc
            return result.stdout.strip()

        root = str(Path(git("rev-parse", "--show-toplevel")).resolve())
        branch = git("branch", "--show-current")
        head = git("rev-parse", "HEAD")
        if root != self.workspace:
            raise PermissionError("workspace is not the root of the authorized Git repository")
        if not branch or branch in {"main", "master"}:
            raise PermissionError("autonomous execution requires a named feature branch; default branches are forbidden")
        pinned = self.store.get_context()
        current = {"workspace": root, "branch": branch, "base_head": head}
        if not pinned:
            dirty = git("status", "--porcelain", "--untracked-files=all")
            if dirty:
                raise PermissionError("initial target checkout must be clean to preserve unrelated user work")
            self.store.set_context_once(current)
        elif pinned != current:
            raise PermissionError("target repository root, branch, or HEAD changed from the pinned execution context")

    def _assert_project_mcp_disabled(self) -> None:
        config = Path(self.workspace) / ".codex" / "config.toml"
        if not config.exists():
            return
        try:
            parsed = tomllib.loads(config.read_text(encoding="utf-8"))
        except (OSError, tomllib.TOMLDecodeError) as exc:
            raise PermissionError("cannot validate project Codex configuration; refusing execution") from exc
        if parsed.get("mcp_servers"):
            raise PermissionError(
                "project-defined Codex MCP servers are not permitted in autonomous workspace execution"
            )

    def close(self) -> None:
        self.evidence_store.conn.close()
        self.store.close()

    def sync_ready_tasks(self, *, require_authorization: bool = True) -> int:
        """Persist dependency-ready task contracts; never creates dependent work early."""
        created = 0
        for spec in self.specs.values():
            if self.store.task_for_stage(spec.stage):
                continue
            dependencies = [self.store.task_for_stage(stage) for stage in spec.depends_on]
            if any(dep is None or dep["state"] != "verified" for dep in dependencies):
                continue
            get_specialist(spec.specialist)
            if require_authorization and spec.specialist not in self.scope.allowed_specialists:
                continue
            dependency_ids = [dep["wo_id"] for dep in dependencies if dep is not None]
            wo = self.conductor.issue_typed_work_order(
                specialist=spec.specialist,
                stage=spec.stage,
                depends_on=dependency_ids,
                reason=spec.objective,
            )
            contract = self._contract(spec)
            created += int(self.store.enqueue(
                wo_id=wo.wo_id,
                stage=spec.stage,
                specialist=spec.specialist,
                objective=spec.objective,
                contract=contract,
                depends_on=list(spec.depends_on),
                max_attempts=self.max_attempts,
            ))
        return created

    def run(self, *, max_tasks: int = 1, worker: str | None = None) -> dict[str, Any]:
        if max_tasks < 1 or max_tasks > 100:
            raise ValueError("max_tasks must be between 1 and 100")
        worker = worker or f"{socket.gethostname()}:{os.getpid()}"
        if self.require_git:
            self._validate_git_workspace()
        completed = []
        self._sync_evidence_index()
        resumed_reviews = self._resume_pending_reviews()
        self.store.recover_expired()
        for _ in range(max_tasks):
            self.sync_ready_tasks()
            task = self.store.claim_next(worker, lease_seconds=self.lease_seconds, allowed_specialists=self.scope.allowed_specialists)
            if task is None:
                break
            completed.append(self._execute_claimed(task, worker))
        return {
            "workspace": self.workspace,
            "worker": worker,
            "processed": len(completed),
            "resumed_reviews": resumed_reviews,
            "results": completed,
            "tasks": self.status(),
        }

    def status(self) -> dict[str, Any]:
        result = {}
        for spec in self.specs.values():
            task = self.store.task_for_stage(spec.stage)
            if task:
                result[spec.stage] = {
                    "wo_id": task["wo_id"],
                    "specialist": task["specialist"],
                    "state": task["state"],
                    "attempts": task["attempts"],
                    "max_attempts": task["max_attempts"],
                    "evidence": self.store.evidence_manifest(task["wo_id"]),
                    "last_error": task["last_error"],
                }
        return result

    def _execute_claimed(self, task: dict[str, Any], worker: str) -> dict[str, Any]:
        spec = self.specs[task["stage"]]
        self.trace.record("transition", task["wo_id"], spec.specialist, {
            "from": "created_or_rework_required", "to": "in_progress",
            "attempt": task["attempts"],
        })
        envelope = {
            "wo_id": task["wo_id"],
            "stage": spec.stage,
            "objective": spec.objective,
            "repository_scope": self.workspace,
            "relevant_paths": list(spec.relevant_paths),
            "dependencies": task["depends_on"],
            "acceptance_criteria": list(spec.acceptance_criteria),
            "required_evidence": list(spec.required_evidence),
            "allowed_operations": list(spec.allowed_operations),
            "prohibited_operations": list(spec.prohibited_operations),
            "attempt": task["attempts"],
            "max_attempts": task["max_attempts"],
            "instructions": (
                "Work only inside repository_scope. Inspect existing work before editing. "
                "Preserve unrelated user changes. Never modify main, force-push, delete branches, "
                "write firmware/ESP/disks/boot variables, or modify upstream projects. "
                "Run only safe host-side checks. Report exact files, commands, full outputs, "
                "and limitations. Return JSON with accepted=true only when the work is complete."
            ),
        }
        delivery = self._dispatch(spec.specialist, envelope, lease_task=task, worker=worker)
        accepted = delivery.get("accepted") is True and not delivery.get("error")
        delivery_bytes = self._json_bytes(delivery)
        ev = self.store.record_delivery(
            task["wo_id"], worker, delivery_bytes, accepted=accepted,
            error=delivery.get("error") or delivery.get("rejection_reason"),
        )
        indexed_delivery = self.evidence_store.ingest(
            delivery_bytes, "northstar", "specialist_delivery", f"sqlite://{ev['evidence_id']}"
        )
        self.trace.record("delivery", task["wo_id"], spec.specialist, {
            "accepted": accepted, "evidence_id": ev["evidence_id"], "sha256": ev["sha256"],
        })
        if not accepted:
            self._persist_trace(task["wo_id"], task["attempts"])
            return {"wo_id": task["wo_id"], "stage": spec.stage,
                    "state": self.store.get_task(task["wo_id"])["state"],
                    "delivery_evidence": ev, "reason": delivery.get("error") or delivery.get("rejection_reason", "delivery not accepted")}

        delivery_for_review = dict(delivery)
        delivery_for_review["evidence_refs"] = [indexed_delivery.evidence_id]
        review_results = self._run_reviews(task, spec, delivery_for_review, ev, REVIEWERS)
        self._persist_trace(task["wo_id"], task["attempts"])
        return {"wo_id": task["wo_id"], "stage": spec.stage,
                "state": self.store.get_task(task["wo_id"])["state"],
                "delivery_evidence": ev, "reviews": review_results}

    def _run_reviews(self, task: dict[str, Any], spec: NorthstarTaskSpec,
                     delivery: dict[str, Any], delivery_evidence: dict[str, str],
                     roles: tuple[str, ...] | list[str]) -> dict[str, Any]:
        wo = WorkOrder(
            task["wo_id"], task["specialist"], task["stage"], state=WOState.ACCEPTED
        )
        evidence_manifest = self.evidence_store.manifest()
        falsifier_preflight = self.review_falsifier.review_northstar(
            wo, delivery, evidence_manifest
        )
        attack_preflight = self.review_attack_validator.validate_northstar(
            wo, delivery,
            {"scope": self.workspace, "workspace": self.workspace},
            list(spec.relevant_paths),
        )
        preflights = {
            "review_falsifier": falsifier_preflight,
            "review_attack_validator": attack_preflight,
        }
        review_results = {}
        for role in roles:
            self.scope.assert_specialist_allowed(role)
            preflight = preflights[role]
            review_envelope = {
                "wo_id": task["wo_id"],
                "stage": spec.stage,
                "review_role": role,
                "objective": "Independently review this exact delivery. Do not trust the specialist's claims.",
                "acceptance_criteria": list(spec.acceptance_criteria),
                "required_evidence": list(spec.required_evidence),
                "delivery": delivery,
                "delivery_evidence": delivery_evidence,
                "structural_preflight": preflight,
                "repository_scope": self.workspace,
                "instructions": (
                    "Inspect the changed repository state and independently test claims where feasible. "
                    "Do not edit files. Return JSON with verdict exactly PASS or FAIL, findings, "
                    "commands_run, and evidence. PASS requires sufficient reproducible evidence. "
                    "A structural_preflight FAIL cannot be overridden."
                ),
            }
            review = self._dispatch(role, review_envelope)
            verdict = (
                "PASS" if review.get("verdict") == "PASS"
                and not review.get("error") and preflight.get("verdict") == "PASS"
                else "FAIL"
            )
            review_payload = self._json_bytes({"codex_review": review, "structural_preflight": preflight})
            result = self.store.record_review(task["wo_id"], role, verdict, review_payload)
            self.evidence_store.ingest(
                review_payload, "northstar", f"{role}_review", f"sqlite://{result['evidence_id']}"
            )
            self.trace.record("review", task["wo_id"], role, {
                "verdict": verdict, "preflight": preflight.get("verdict"),
                "evidence_id": result["evidence_id"], "sha256": result["sha256"],
            })
            review_results[role] = {"verdict": verdict, "preflight": preflight, **result}
        return review_results

    def _persist_trace(self, wo_id: str, attempt: int) -> None:
        payload = self._json_bytes(self.trace.export())
        evidence = self.store.add_evidence(wo_id, attempt, "expert_trace", payload)
        self.evidence_store.ingest(
            payload, "northstar", "expert_trace", f"sqlite://{evidence['evidence_id']}"
        )

    def _sync_evidence_index(self) -> None:
        for spec in self.specs.values():
            task = self.store.task_for_stage(spec.stage)
            if task is None:
                continue
            for record in self.store.evidence_manifest(task["wo_id"]):
                payload = self.store.evidence_payload(record["evidence_id"])
                self.evidence_store.ingest(
                    payload, "northstar", record["kind"],
                    f"sqlite://{record['evidence_id']}",
                )

    def _resume_pending_reviews(self) -> list[dict[str, Any]]:
        resumed = []
        for task in self.store.accepted_tasks():
            spec = self.specs[task["stage"]]
            completed = self.store.reviews_for_attempt(task["wo_id"], task["attempts"])
            missing = [role for role in REVIEWERS if role not in completed]
            if not missing:
                continue
            delivery_record = next(
                (item for item in reversed(self.store.evidence_manifest(task["wo_id"]))
                 if item["kind"] == "specialist_delivery" and item["attempt"] == task["attempts"]),
                None,
            )
            if delivery_record is None:
                continue
            delivery_bytes = self.store.evidence_payload(delivery_record["evidence_id"])
            delivery = json.loads(delivery_bytes.decode("utf-8"))
            indexed = self.evidence_store.ingest(
                delivery_bytes, "northstar", "specialist_delivery",
                f"sqlite://{delivery_record['evidence_id']}",
            )
            delivery["evidence_refs"] = [indexed.evidence_id]
            evidence_ref = {"evidence_id": delivery_record["evidence_id"], "sha256": delivery_record["sha256"]}
            reviews = self._run_reviews(task, spec, delivery, evidence_ref, missing)
            self._persist_trace(task["wo_id"], task["attempts"])
            resumed.append({"wo_id": task["wo_id"], "stage": task["stage"],
                            "state": self.store.get_task(task["wo_id"])["state"], "reviews": reviews})
        return resumed

    def _dispatch(self, specialist: str, envelope: dict[str, Any], *,
                  lease_task: dict[str, Any] | None = None,
                  worker: str | None = None) -> dict[str, Any]:
        self._assert_project_mcp_disabled()
        self.scope.assert_specialist_allowed(specialist)
        stop_heartbeat = threading.Event()
        lease_lost = threading.Event()
        heartbeat_thread = None

        if lease_task is not None:
            if not worker:
                raise ValueError("worker identity is required when dispatching a leased task")
            state_path = self.store.path

            def maintain_lease() -> None:
                heartbeat_store = PersistentExecutionStore(state_path)
                try:
                    interval = max(1.0, self.lease_seconds / 3)
                    while not stop_heartbeat.wait(interval):
                        if not heartbeat_store.renew_lease(
                            lease_task["wo_id"], worker, lease_seconds=self.lease_seconds
                        ):
                            lease_lost.set()
                            return
                except Exception:
                    lease_lost.set()
                finally:
                    heartbeat_store.close()

            heartbeat_thread = threading.Thread(
                target=maintain_lease, name="northstar-lease-heartbeat", daemon=True
            )
            heartbeat_thread.start()

        try:
            result = self.adapter.dispatch_specialist(
                specialist, envelope, workspace=self.workspace, dry_run=False
            )
        finally:
            stop_heartbeat.set()
            if heartbeat_thread is not None:
                heartbeat_thread.join(timeout=max(2.0, self.lease_seconds / 3 + 1))

        if heartbeat_thread is not None and heartbeat_thread.is_alive():
            lease_lost.set()
        if lease_lost.is_set():
            return {"error": "task lease was lost or could not be renewed; delivery rejected"}
        if self.require_git:
            self._validate_git_workspace()
        if not isinstance(result, dict):
            return {"error": "specialist response was not a JSON object"}
        return result

    @staticmethod
    def _contract(spec: NorthstarTaskSpec) -> dict[str, Any]:
        return {
            "objective": spec.objective,
            "relevant_paths": list(spec.relevant_paths),
            "acceptance_criteria": list(spec.acceptance_criteria),
            "required_evidence": list(spec.required_evidence),
            "allowed_operations": list(spec.allowed_operations),
            "prohibited_operations": list(spec.prohibited_operations),
            "depends_on": list(spec.depends_on),
        }

    @staticmethod
    def _json_bytes(value: dict[str, Any]) -> bytes:
        return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")
