"""Typed work-order state machine with guarded transitions."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Optional
import time
import uuid


class WOState(str, Enum):
    CREATED = "created"
    DISPATCHED = "dispatched"
    IN_PROGRESS = "in_progress"
    DELIVERED = "delivered"
    ACCEPTED = "accepted"
    REJECTED = "rejected"
    REWORK_REQUIRED = "rework_required"
    VERIFIED = "verified"
    FALSIFIED = "falsified"
    BLOCKED = "blocked"


ALLOWED_TRANSITIONS: dict[WOState, set[WOState]] = {
    WOState.CREATED: {WOState.DISPATCHED},
    WOState.DISPATCHED: {WOState.IN_PROGRESS},
    WOState.IN_PROGRESS: {WOState.DELIVERED, WOState.REWORK_REQUIRED, WOState.BLOCKED},
    WOState.DELIVERED: {WOState.ACCEPTED, WOState.REJECTED},
    WOState.ACCEPTED: {WOState.VERIFIED, WOState.FALSIFIED, WOState.REWORK_REQUIRED, WOState.BLOCKED},
    WOState.REJECTED: {WOState.REWORK_REQUIRED, WOState.FALSIFIED, WOState.BLOCKED},
    WOState.REWORK_REQUIRED: {WOState.DISPATCHED, WOState.BLOCKED},
    WOState.VERIFIED: set(),
    WOState.FALSIFIED: set(),
    WOState.BLOCKED: set(),
}

# Only these roles may transition ACCEPTED -> VERIFIED / FALSIFIED
REVIEW_ROLES = frozenset({"review_falsifier", "review_attack_validator"})


@dataclass
class WorkOrder:
    wo_id: str
    specialist: str
    research_stage: str
    depends_on: list[str] = field(default_factory=list)
    evidence_refs: list[str] = field(default_factory=list)
    state: WOState = WOState.CREATED
    rework_count: int = 0
    created_at: float = field(default_factory=time.time)
    rejection_reason: Optional[str] = None
    falsification: dict = field(default_factory=dict)  # {role: "PASS"|"FAIL"}
    issue_reason: Optional[str] = None

    @classmethod
    def create(
        cls,
        specialist: str,
        research_stage: str,
        depends_on: Optional[list[str]] = None,
        issue_reason: Optional[str] = None,
    ) -> "WorkOrder":
        return cls(
            wo_id=f"wo-{uuid.uuid4().hex[:12]}",
            specialist=specialist,
            research_stage=research_stage,
            depends_on=list(depends_on or []),
            issue_reason=issue_reason,
        )

    def transition(
        self,
        target: WOState,
        actor_role: str,
        reason: Optional[str] = None,
    ) -> None:
        if target not in ALLOWED_TRANSITIONS[self.state]:
            raise ValueError(f"illegal transition {self.state.value} -> {target.value}")

        if target in (WOState.VERIFIED, WOState.FALSIFIED):
            if actor_role not in REVIEW_ROLES:
                raise PermissionError(
                    "only review roles may verify or falsify a work order"
                )

        if target == WOState.VERIFIED:
            both = self.falsification
            if (
                both.get("review_falsifier") != "PASS"
                or both.get("review_attack_validator") != "PASS"
            ):
                raise ValueError(
                    "cannot verify without both falsification paths returning PASS"
                )

        self.state = target
        if target == WOState.REWORK_REQUIRED:
            self.rework_count += 1
            self.rejection_reason = reason
