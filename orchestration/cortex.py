"""Explicit bridge from Cortex evidence to Apple Cider work orders.

This module stages a CREATED work order only. It never dispatches work, invokes
specialists, changes review state, or promotes sensory evidence to verified fact.
"""
from __future__ import annotations

from typing import Optional

from .conductor import Conductor
from .registry import get_specialist
from .work_order import WorkOrder

CORTEX_ARTIFACT_TYPE = "cortex.sensory-event/v1"


def stage_cortex_work_order(
    conductor: Conductor,
    specialist: str,
    evidence_ids: list[str],
    *,
    issue_reason: Optional[str] = None,
) -> WorkOrder:
    """Register a CREATED work order linked to existing Cortex event evidence.

    The specialist and stage come from Apple Cider's registry, not caller input.
    Every evidence ID must already exist and identify a Cortex event envelope.
    Dispatch remains a separate, explicit call to conductor.dispatch.
    """
    if not isinstance(evidence_ids, list) or not evidence_ids:
        raise ValueError("evidence_ids must be a non-empty list")
    if any(not isinstance(item, str) or not item.strip() for item in evidence_ids):
        raise ValueError("evidence IDs must be non-empty strings")
    if len(set(evidence_ids)) != len(evidence_ids):
        raise ValueError("evidence_ids must not contain duplicates")

    spec = get_specialist(specialist)
    conductor.scope.assert_specialist_allowed(specialist)
    manifest = conductor.evidence.manifest()

    missing = [item for item in evidence_ids if item not in manifest]
    if missing:
        raise ValueError(f"unknown evidence IDs: {', '.join(missing)}")

    non_cortex = [
        item for item in evidence_ids
        if manifest[item]["artifact_type"] != CORTEX_ARTIFACT_TYPE
    ]
    if non_cortex:
        raise ValueError(
            "evidence IDs must reference Cortex sensory-event envelopes: "
            + ", ".join(non_cortex)
        )

    work_order = WorkOrder.create(
        specialist=spec.name,
        research_stage=spec.research_stage,
        issue_reason=issue_reason or "explicit Cortex evidence follow-up",
    )
    work_order.evidence_refs = list(evidence_ids)
    # Registration is the only state mutation. The state remains CREATED.
    conductor.work_orders[work_order.wo_id] = work_order
    return work_order
