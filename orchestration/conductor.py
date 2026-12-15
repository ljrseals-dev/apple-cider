"""
Conductor: reads state, identifies gaps, issues typed work orders.
Never performs research work. Never receives full specialist reasoning traces.
"""

from __future__ import annotations

from typing import Optional

from .work_order import WorkOrder, WOState
from .registry import get_specialist, SPECIALISTS, list_by_class
from .scope import Scope
from evidence.store import EvidenceStore


class Conductor:
    def __init__(self, evidence: EvidenceStore, scope: Scope):
        self.evidence = evidence
        self.scope = scope
        self.work_orders: dict[str, WorkOrder] = {}

    def plan(self, task_id: str, goal: str) -> list[WorkOrder]:
        """
        Deterministic gap-driven planner.
        Adaptive / model-assisted planning can replace this method later
        without changing the state machine, evidence store, or falsification gates.
        """
        issued: list[WorkOrder] = []

        # Stage 1 — deployment first
        if not self._has_stage("lab:environment:deployment"):
            issued.append(
                self._issue(
                    "deployment_engineer",
                    "lab:environment:deployment",
                    depends_on=[],
                    reason="no lab deployment evidence",
                )
            )

        # Stage 2 — extraction depends on verified deployment
        if self._stage_verified("lab:environment:deployment") and not self._has_stage(
            "lab:artifact:extraction"
        ):
            issued.append(
                self._issue(
                    "extractor",
                    "lab:artifact:extraction",
                    depends_on=[self._last_wo_id("lab:environment:deployment")],
                    reason="lab ready, no artifact extraction",
                )
            )

        # Stage 3 — restoration depends on extraction
        if self._stage_verified("lab:artifact:extraction") and not self._has_stage(
            "lab:artifact:restoration"
        ):
            issued.append(
                self._issue(
                    "code_restorer",
                    "lab:artifact:restoration",
                    depends_on=[self._last_wo_id("lab:artifact:extraction")],
                    reason="artifacts extracted, no restored source",
                )
            )

        # Stage 4 — surface mapping
        if self._stage_verified("lab:artifact:restoration") and not self._has_stage(
            "surface:api:inventory"
        ):
            issued.append(
                self._issue(
                    "api_extractor",
                    "surface:api:inventory",
                    depends_on=[self._last_wo_id("lab:artifact:restoration")],
                    reason="source restored, no API surface inventory",
                )
            )

        # Stage 5 — static auditors fan-out once surface exists
        if self._stage_verified("surface:api:inventory"):
            for spec in list_by_class("static"):
                if not self._has_specialist_wo(spec.name):
                    issued.append(
                        self._issue(
                            spec.name,
                            spec.research_stage,
                            depends_on=[self._last_wo_id("surface:api:inventory")],
                            reason="surface inventory ready, static class not audited",
                        )
                    )

        # Stage 6 — dynamic verification of accepted static candidates
        for cand in self._accepted_candidates(class_="static"):
            if not self._has_followup(cand.wo_id, "dynamic_prober"):
                issued.append(
                    self._issue(
                        "dynamic_prober",
                        "verify:dynamic:probe",
                        depends_on=[cand.wo_id],
                        reason=f"static candidate {cand.wo_id} needs live verification",
                    )
                )

        return issued

    def _issue(
        self,
        specialist: str,
        stage: str,
        depends_on: list[str],
        reason: str,
    ) -> WorkOrder:
        get_specialist(specialist)  # raises if unknown
        wo = WorkOrder.create(
            specialist=specialist,
            research_stage=stage,
            depends_on=depends_on,
            issue_reason=reason,
        )
        self.work_orders[wo.wo_id] = wo
        return wo

    def issue_typed_work_order(
        self,
        specialist: str,
        stage: str,
        depends_on: list[str],
        reason: str,
    ) -> WorkOrder:
        """Issue one deterministic typed work order for an external persistent scheduler."""
        get_specialist(specialist)
        wo = WorkOrder.create(
            specialist=specialist,
            research_stage=stage,
            depends_on=depends_on,
            issue_reason=reason,
        )
        self.work_orders[wo.wo_id] = wo
        return wo

    def dispatch(self, wo_id: str) -> WorkOrder:
        wo = self.work_orders[wo_id]
        self.scope.assert_specialist_allowed(wo.specialist)
        wo.transition(WOState.DISPATCHED, actor_role="conductor")
        return wo

    # ----- read-only state helpers -----

    def _has_stage(self, stage: str) -> bool:
        return any(wo.research_stage == stage for wo in self.work_orders.values())

    def _stage_verified(self, stage: str) -> bool:
        return any(
            wo.research_stage == stage and wo.state == WOState.VERIFIED
            for wo in self.work_orders.values()
        )

    def _has_specialist_wo(self, specialist: str) -> bool:
        return any(wo.specialist == specialist for wo in self.work_orders.values())

    def _last_wo_id(self, stage: str) -> str:
        matches = [wo for wo in self.work_orders.values() if wo.research_stage == stage]
        return matches[-1].wo_id if matches else ""

    def _accepted_candidates(self, class_: str) -> list[WorkOrder]:
        return [
            wo
            for wo in self.work_orders.values()
            if wo.state == WOState.ACCEPTED
            and get_specialist(wo.specialist).specialist_class == class_
        ]

    def _has_followup(self, wo_id: str, specialist: str) -> bool:
        return any(
            wo.specialist == specialist and wo_id in wo.depends_on
            for wo in self.work_orders.values()
        )
