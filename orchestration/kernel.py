"""Top-level kernel that wires conductor, evidence, trace, and adapter."""

from __future__ import annotations

from typing import Any, Optional

from .conductor import Conductor
from .scope import Scope
from .persistence import WorkOrderStore
from .work_order import WOState
from evidence.store import EvidenceStore
from trace.expert_trace import ExpertTrace
from executor.codex_adapter import CodexAdapter


class AppleCiderKernel:
    def __init__(
        self,
        scope: Scope,
        evidence: EvidenceStore,
        trace: ExpertTrace,
        adapter: CodexAdapter,
        workspace: str = ".",
        state_store: WorkOrderStore | None = None,
    ):
        self.scope = scope
        self.evidence = evidence
        self.trace = trace
        self.adapter = adapter
        self.workspace = workspace
        self.conductor = Conductor(evidence, scope, state_store=state_store)

    def plan_software_build(self, task_id: str, goal: str) -> dict[str, Any]:
        """Stage the next eligible build work orders; does not execute specialists."""
        work_orders = self.conductor.plan_software_build(task_id, goal)
        return {
            "task_id": task_id,
            "staged_work_orders": [
                {
                    "wo_id": wo.wo_id,
                    "specialist": wo.specialist,
                    "stage": wo.research_stage,
                    "depends_on": list(wo.depends_on),
                    "state": wo.state.value,
                }
                for wo in work_orders
            ],
        }

    def run(
        self,
        task_id: str,
        goal: str,
        max_iterations: int = 10,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        for _ in range(max_iterations):
            work_orders = self.conductor.plan(task_id, goal)
            if not work_orders:
                break
            for wo in work_orders:
                self.conductor.dispatch(wo.wo_id)
                self.trace.record(
                    "transition",
                    wo.wo_id,
                    wo.specialist,
                    {"from": "created", "to": "dispatched"},
                )
                wo.transition(WOState.IN_PROGRESS, actor_role=wo.specialist)
                self.conductor.persist(wo)
                self.trace.record(
                    "transition",
                    wo.wo_id,
                    wo.specialist,
                    {"from": "dispatched", "to": "in_progress"},
                )
                delivery = self.adapter.dispatch_specialist(
                    wo.specialist,
                    {
                        "wo_id": wo.wo_id,
                        "stage": wo.research_stage,
                        "goal": goal,
                    },
                    workspace=self.workspace,
                    dry_run=dry_run,
                )
                wo.transition(WOState.DELIVERED, actor_role=wo.specialist)
                self.conductor.persist(wo)
                self.trace.record(
                    "delivery",
                    wo.wo_id,
                    wo.specialist,
                    {"accepted": delivery.get("accepted", False)},
                )
                if delivery.get("accepted"):
                    wo.transition(WOState.ACCEPTED, actor_role="conductor")
                    self.conductor.persist(wo)
                else:
                    wo.transition(WOState.REJECTED, actor_role="conductor")
                    wo.transition(
                        WOState.REWORK_REQUIRED,
                        actor_role="conductor",
                        reason=delivery.get("rejection_reason", "delivery rejected"),
                    )
                    self.conductor.persist(wo)

        return {
            "task_id": task_id,
            "work_orders": {
                wid: {
                    "specialist": wo.specialist,
                    "stage": wo.research_stage,
                    "state": wo.state.value,
                    "rework_count": wo.rework_count,
                }
                for wid, wo in self.conductor.work_orders.items()
            },
            "trace": self.trace.export(),
        }
