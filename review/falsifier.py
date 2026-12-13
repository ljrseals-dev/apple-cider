"""
Independent falsification gates.
- review_falsifier: adversarial review of claim + evidence
- review_attack_validator: clean-room structural check of reproducer + scope
Neither path contains vulnerability techniques; both are structural / evidence gates.
"""

from __future__ import annotations

from typing import Any

from orchestration.work_order import WorkOrder


class ReviewFalsifier:
    """Adversarial review. Attempts to break the claim on structural grounds."""

    def review(
        self,
        wo: WorkOrder,
        delivery: dict[str, Any],
        evidence_manifest: dict[str, Any],
    ) -> dict[str, Any]:
        checks = {
            "evidence_refs_exist": all(
                eid in evidence_manifest for eid in delivery.get("evidence_refs", [])
            ),
            "sha256_present": all(
                evidence_manifest.get(eid, {}).get("sha256")
                for eid in delivery.get("evidence_refs", [])
                if eid in evidence_manifest
            ),
            "reproducer_present": bool(delivery.get("reproducer")),
        }
        passed = all(checks.values())
        result = {
            "reviewer": "review_falsifier",
            "verdict": "PASS" if passed else "FAIL",
            "checks": checks,
            "rejection_reason": None
            if passed
            else "; ".join(k for k, v in checks.items() if not v),
        }
        wo.falsification["review_falsifier"] = result["verdict"]
        return result


class ReviewAttackValidator:
    """
    Clean-room structural validation of a reproducer envelope.
    Receives only the reproducer + scope; never the originating specialist trace.
    """

    def validate(
        self,
        wo: WorkOrder,
        reproducer: dict[str, Any],
        scope: dict[str, Any],
    ) -> dict[str, Any]:
        checks = {
            "reproducer_has_target": bool(reproducer.get("target")),
            "reproducer_has_inputs": bool(reproducer.get("inputs")),
            "reproducer_has_expected_observation": bool(
                reproducer.get("expected_observation")
            ),
            "scope_matches": (
                not scope.get("scope")
                or reproducer.get("target") == scope.get("scope")
            ),
        }
        passed = all(checks.values())
        result = {
            "reviewer": "review_attack_validator",
            "verdict": "PASS" if passed else "FAIL",
            "checks": checks,
        }
        wo.falsification["review_attack_validator"] = result["verdict"]
        return result
