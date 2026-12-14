"""Typed, fail-closed work orders for the stack orchestration contract.

This module is deliberately separate from the legacy lab-audit workflow in
work_order.py. It models orchestration metadata and gate attestations only;
it never executes specialist work or stores reasoning traces.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
import re
import uuid
from typing import Any, Mapping
from types import MappingProxyType


class WorkType(str, Enum):
    SOLVE_EQUATION = "solve_equation"
    VERIFY_TRACE = "verify_trace"
    ALIGN_STACK = "align_stack"
    ENUMERATE = "enumerate"
    REVIEW = "review"


class ExpectedContract(str, Enum):
    SHOW_YOUR_WORK_V3 = "v3_show_your_work"
    STACK_ALIGN_REPORT = "stack_align_report"
    BRUTE_GENIUS_RANK = "brute_genius_rank"


class WorkStatus(str, Enum):
    STAGED = "STAGED"
    IN_REVIEW = "IN_REVIEW"
    VERIFIED = "VERIFIED"
    REJECTED = "REJECTED"
    UNVERIFIED = "UNVERIFIED"


class GateVerdict(str, Enum):
    PASS = "PASS"
    FAIL = "FAIL"
    UNVERIFIED = "UNVERIFIED"


REVIEWERS = ("review_falsifier", "review_attack_validator")
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


@dataclass(frozen=True)
class GateAttestation:
    reviewer: str
    verdict: GateVerdict
    evidence_hashes: tuple[str, ...]
    reason: str = ""

    @property
    def status(self) -> WorkStatus:
        return self._status

    @property
    def artifact_hashes(self) -> tuple[str, ...]:
        return self._artifact_hashes

    @property
    def gate_attestations(self) -> Mapping[str, GateAttestation]:
        return MappingProxyType(self._gate_attestations)

    def __post_init__(self) -> None:
        if self.reviewer not in REVIEWERS:
            raise PermissionError(f"unauthorized review role: {self.reviewer}")
        if self.verdict in (GateVerdict.PASS, GateVerdict.FAIL) and not self.evidence_hashes:
            raise ValueError("PASS/FAIL gate attestations require evidence hashes")
        if any(not _SHA256_RE.fullmatch(value) for value in self.evidence_hashes):
            raise ValueError("gate evidence references must be lowercase SHA-256 hashes")


@dataclass
class StackWorkOrder:
    """A typed work order whose VERIFIED state is gate-controlled."""

    type: WorkType
    scope: tuple[str, ...]
    input: Mapping[str, Any]
    expected_contract: ExpectedContract
    wo_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    reviewers: tuple[str, str] = REVIEWERS
    _status: WorkStatus = field(default=WorkStatus.STAGED, init=False, repr=False)
    _artifact_hashes: tuple[str, ...] = field(default=(), init=False, repr=False)
    _gate_attestations: dict[str, GateAttestation] = field(default_factory=dict, init=False, repr=False)
    verdict_reason: str = ""

    def __post_init__(self) -> None:
        if not self.scope or any(not item.strip() for item in self.scope):
            raise ValueError("scope must be a non-empty explicit allow-list")
        if len(set(self.scope)) != len(self.scope):
            raise ValueError("scope entries must be unique")
        if tuple(self.reviewers) != REVIEWERS:
            raise ValueError("both independent reviewers are mandatory and pinned")
        if not self.wo_id.strip():
            raise ValueError("wo_id must be non-empty")
        if any(not _SHA256_RE.fullmatch(value) for value in self.artifact_hashes):
            raise ValueError("artifact references must be lowercase SHA-256 hashes")

    @classmethod
    def stage(
        cls,
        *,
        type: WorkType,
        scope: list[str] | tuple[str, ...],
        input: Mapping[str, Any],
        expected_contract: ExpectedContract,
    ) -> "StackWorkOrder":
        return cls(
            type=type,
            scope=tuple(scope),
            input=dict(input),
            expected_contract=expected_contract,
        )

    def attach_delivery(self, artifact_hashes: list[str] | tuple[str, ...]) -> None:
        if self.status is not WorkStatus.STAGED:
            raise ValueError("delivery can only be attached to a STAGED work order")
        hashes = tuple(artifact_hashes)
        if not hashes or any(not _SHA256_RE.fullmatch(value) for value in hashes):
            raise ValueError("delivery requires one or more valid SHA-256 artifact hashes")
        if len(set(hashes)) != len(hashes):
            raise ValueError("delivery artifact hashes must be unique")
        self._artifact_hashes = hashes
        self._status = WorkStatus.IN_REVIEW

    def record_gate(self, attestation: GateAttestation) -> None:
        if self.status is not WorkStatus.IN_REVIEW:
            raise ValueError("gate attestations require IN_REVIEW status")
        if attestation.reviewer not in self.reviewers:
            raise PermissionError("reviewer is not declared on this work order")
        if attestation.reviewer in self.gate_attestations:
            raise ValueError("gate attestations are immutable and append-only")
        self._gate_attestations[attestation.reviewer] = attestation

    def finalize(self, actor_role: str) -> WorkStatus:
        if actor_role not in self.reviewers:
            raise PermissionError("only a declared review gate may finalize a work order")
        if self.status is not WorkStatus.IN_REVIEW:
            raise ValueError("only IN_REVIEW work orders can be finalized")
        missing = [role for role in self.reviewers if role not in self._gate_attestations]
        if missing:
            self._status = WorkStatus.UNVERIFIED
            self.verdict_reason = "missing independent gate(s): " + ", ".join(missing)
            return self.status

        verdicts = [self._gate_attestations[role].verdict for role in self.reviewers]
        if all(value is GateVerdict.PASS for value in verdicts):
            self._status = WorkStatus.VERIFIED
            self.verdict_reason = "both independent falsification gates passed"
        elif any(value is GateVerdict.FAIL for value in verdicts):
            self._status = WorkStatus.REJECTED
            self.verdict_reason = "at least one independent falsification gate failed"
        else:
            self._status = WorkStatus.UNVERIFIED
            self.verdict_reason = "one or more gates returned UNVERIFIED"
        return self.status

    def to_dict(self) -> dict[str, Any]:
        return {
            "wo_id": self.wo_id,
            "type": self.type.value,
            "scope": list(self.scope),
            "input": dict(self.input),
            "expected_contract": self.expected_contract.value,
            "reviewers": list(self.reviewers),
            "status": self.status.value,
            "artifact_hashes": list(self.artifact_hashes),
            "gate_attestations": {
                role: {
                    "reviewer": item.reviewer,
                    "verdict": item.verdict.value,
                    "evidence_hashes": list(item.evidence_hashes),
                    "reason": item.reason,
                }
                for role, item in self._gate_attestations.items()
            },
            "verdict_reason": self.verdict_reason,
        }
