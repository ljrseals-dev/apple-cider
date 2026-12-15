"""
Conductor: reads state, identifies gaps, issues typed work orders.
Never performs research work. Never receives full specialist reasoning traces.
"""

from __future__ import annotations

from typing import Optional

from .work_order import WorkOrder, WOState
from .registry import get_specialist, SPECIALISTS, list_by_class
from .scope import Scope
from .persistence import WorkOrderStore
from evidence.store import EvidenceStore


class Conductor:
    def __init__(
        self,
        evidence: EvidenceStore,
        scope: Scope,
        state_store: Optional[WorkOrderStore] = None,
    ):
        self.evidence = evidence
        self.scope = scope
        self.state_store = state_store
        self.work_orders: dict[str, WorkOrder] = {
            wo.wo_id: wo for wo in (state_store.load_all() if state_store else [])
        }

    def persist(self, work_order: WorkOrder) -> None:
        """Persist the latest state snapshot when durable storage is configured."""
        if self.state_store is not None:
            self.state_store.save(work_order)

    def plan_software_build(self, task_id: str, goal: str) -> list[WorkOrder]:
        """Issue staged, bounded software-build work orders without doing research.

        Architecture is the first gate. Domain specialists fan out only after the
        architecture work order is VERIFIED. Verification is staged only after
        all domain work orders are VERIFIED by the two independent review roles.
        """
        prefix = f"build:{task_id}:"
        stages = {
            "architecture": "architecture_integrator",
            "classical_neural": "classical_neural_specialist",
            "associative_memory": "associative_memory_specialist",
            "expert_systems": "expert_systems_specialist",
            "language": "language_model_specialist",
            "archive_retrieval": "archive_retrieval_specialist",
            "sensory": "sensory_systems_specialist",
            "multimodal": "multimodal_representation_specialist",
            "security_privacy": "security_privacy_specialist",
            "verification": "verification_specialist",
        }

        def find(key: str) -> Optional[WorkOrder]:
            stage = prefix + key
            return next(
                (wo for wo in self.work_orders.values() if wo.research_stage == stage),
                None,
            )

        def issue(key: str, specialist: str, dependencies: list[str]) -> WorkOrder:
            wo = self._issue(
                specialist,
                prefix + key,
                depends_on=dependencies,
                reason=f"{task_id}: {goal}",
            )
            return wo

        architecture = find("architecture")
        if architecture is None:
            return [issue("architecture", stages["architecture"], [])]
        if architecture.state != WOState.VERIFIED:
            return []

        domain_keys = [
            "classical_neural", "associative_memory", "expert_systems",
            "language", "archive_retrieval", "sensory", "multimodal",
            "security_privacy",
        ]
        domain_orders = [find(key) for key in domain_keys]
        if any(order is None for order in domain_orders):
            dependency_ids = [architecture.wo_id]
            return [
                issue(key, stages[key], dependency_ids)
                for key, order in zip(domain_keys, domain_orders)
                if order is None
            ]
        if any(order.state != WOState.VERIFIED for order in domain_orders if order):
            return []

        verification = find("verification")
        if verification is None:
            return [
                issue(
                    "verification",
                    stages["verification"],
                    [order.wo_id for order in domain_orders if order is not None],
                )
            ]
        return []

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
        self.persist(wo)
        return wo

    def dispatch(self, wo_id: str) -> WorkOrder:
        wo = self.work_orders[wo_id]
        self.scope.assert_specialist_allowed(wo.specialist)
        missing_dependencies = [
            dependency_id
            for dependency_id in wo.depends_on
            if dependency_id not in self.work_orders
            or self.work_orders[dependency_id].state != WOState.VERIFIED
        ]
        if missing_dependencies:
            raise PermissionError(
                "work-order dependencies are not verified: "
                + ", ".join(missing_dependencies)
            )
        wo.transition(WOState.DISPATCHED, actor_role="conductor")
        self.persist(wo)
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
