"""Fail-closed M1 review runner.

This coordinates interfaces only. It never invokes an unregistered external agent,
and it cannot mark a work order VERIFIED unless every component has an explicit
association result, both signed gates authenticate, and StackAlign completes.
"""
from __future__ import annotations

from typing import Any, Mapping

from evidence.content_store import ContentAddressedStore
from orchestration.report import build_alignment_report
from orchestration.stackalign_adapter import StackAlignAdapter, require_complete_alignment
from review.authenticated_gates import (
    AuthenticatedGateVerifier, SignedGateAttestation, GATE_ROLES,
)


class VerificationRunner:
    def __init__(
        self, *, evidence: ContentAddressedStore,
        gate_verifier: AuthenticatedGateVerifier,
        stackalign: StackAlignAdapter | None,
    ):
        self.evidence = evidence
        self.gate_verifier = gate_verifier
        self.stackalign = stackalign

    def review(
        self, *, work_order_id: str, manifest: Mapping[str, Any],
        component_results: Mapping[str, Mapping[str, Any]],
        artifact_hashes: tuple[str, ...],
        attestations: tuple[SignedGateAttestation, ...],
    ) -> dict[str, Any]:
        if len(attestations) != 2:
            raise ValueError("exactly two independent gate attestations are required")
        verdicts: dict[str, str] = {}
        attestation_hashes: list[str] = []
        for attestation in attestations:
            statement = attestation.statement
            if statement.work_order_id != work_order_id:
                raise ValueError("gate attestation belongs to another work order")
            if not set(statement.evidence_hashes).issubset(set(artifact_hashes)):
                raise ValueError("gate attestation evidence is not bound to this work order")
            self.gate_verifier.verify(attestation)
            signed_record = statement.canonical_bytes() + b"\\n" + attestation.signature_hex.encode("ascii")
            attestation_hashes.append(self.evidence.put(
                signed_record, artifact_type="signed_gate_attestation",
                source=statement.reviewer,
            ))
            if statement.reviewer in verdicts:
                raise ValueError("duplicate reviewer attestation")
            verdicts[statement.reviewer] = statement.verdict
        if set(verdicts) != set(GATE_ROLES):
            raise ValueError("both distinct mandatory gate identities are required")
        for digest in artifact_hashes:
            if not self.evidence.contains(digest):
                raise ValueError("work-order evidence is missing or fails SHA-256 verification")
        alignment = None
        try:
            alignment = require_complete_alignment(self.stackalign, manifest)
        except Exception:
            # Missing, failed, or incomplete StackAlign is UNVERIFIED, never a pass.
            alignment = None
        report = build_alignment_report(
            work_order_id=work_order_id,
            component_results=component_results,
            evidence_hashes=tuple(artifact_hashes) + tuple(attestation_hashes),
            gate_verdicts=verdicts,
            stackalign_result=alignment,
        )
        # A full ten-component work order cannot pass on documentation-only gaps.
        unresolved = [
            item["component"] for item in report["agent_alignment_matrix"]
            if item["association"] == "cannot_verify"
        ]
        if unresolved:
            report["verified"] = False
            report["status"] = "UNVERIFIED"
            report["reasons"].append(
                "component associations remain unverified: " + ", ".join(unresolved)
            )
        return report
