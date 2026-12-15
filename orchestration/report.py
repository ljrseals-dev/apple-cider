"""Evidence-backed M1 alignment report serialization."""
from __future__ import annotations

from typing import Any, Mapping
from orchestration.stack_manifest import AGENT_MANIFEST


def build_alignment_report(
    *, work_order_id: str, component_results: Mapping[str, Mapping[str, Any]],
    evidence_hashes: tuple[str, ...], gate_verdicts: Mapping[str, str],
    stackalign_result: Mapping[str, Any] | None,
) -> dict[str, Any]:
    matrix = []
    for spec in AGENT_MANIFEST:
        result = component_results.get(spec.key)
        if result is None:
            association, assessment = "cannot_verify", "No execution evidence supplied."
        else:
            association = result.get("association", "cannot_verify")
            if association not in {"direct", "indirect", "none", "cannot_verify"}:
                association = "cannot_verify"
            assessment = str(result.get("assessment", ""))
        matrix.append({
            "component": spec.display_name, "repository": spec.repository,
            "association": association, "assessment": assessment,
        })
    gates_complete = all(gate_verdicts.get(role) == "PASS" for role in (
        "review_falsifier", "review_attack_validator"
    ))
    align_complete = stackalign_result is not None and stackalign_result.get("complete") is True
    associations_complete = all(
        item["association"] != "cannot_verify" for item in matrix
    )
    verified = (
        gates_complete and align_complete and associations_complete
        and len(evidence_hashes) > 0
    )
    return {
        "work_order_id": work_order_id, "verified": verified,
        "status": "VERIFIED" if verified else "UNVERIFIED",
        "reasons": [] if verified else [
            reason for condition, reason in (
                (not gates_complete, "both authenticated independent gates have not passed"),
                (not align_complete, "complete StackAlign comparison is unavailable"),
                (not associations_complete, "one or more component associations remain unverified"),
                (not evidence_hashes, "no content-addressed evidence supplied"),
            ) if condition
        ],
        "evidence_sha256": list(evidence_hashes),
        "gate_verdicts": dict(gate_verdicts),
        "stackalign": dict(stackalign_result) if stackalign_result else None,
        "agent_alignment_matrix": matrix,
        "ti84_hardware_validation": "UNTESTED",
    }
