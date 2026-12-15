"""
Independent falsification gates.
- review_falsifier: adversarial review of claim + evidence
- review_attack_validator: clean-room structural check of reproducer + scope
Neither path contains vulnerability techniques; both are structural / evidence gates.
"""

from __future__ import annotations

from pathlib import Path, PurePosixPath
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


    def review_northstar(
        self,
        wo: WorkOrder,
        delivery: dict[str, Any],
        evidence_manifest: dict[str, Any],
    ) -> dict[str, Any]:
        refs = delivery.get("evidence_refs", [])
        checks = {
            "delivery_accepted": delivery.get("accepted") is True,
            "summary_present": bool(delivery.get("summary")),
            "evidence_refs_exist": bool(refs) and all(ref in evidence_manifest for ref in refs),
            "sha256_present": bool(refs) and all(
                evidence_manifest.get(ref, {}).get("sha256") for ref in refs
            ),
            "files_changed_well_formed": isinstance(delivery.get("files_changed", []), list),
            "commands_run_well_formed": isinstance(delivery.get("commands_run", []), list),
        }
        result = {
            "reviewer": "review_falsifier",
            "verdict": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
        }
        wo.falsification["review_falsifier"] = result["verdict"]
        return result


class ReviewAttackValidator:
    """
    Clean-room structural validation of a reproducer envelope.
    Receives only the reproducer + scope; never the originating specialist trace.
    """

    def validate_northstar(
        self,
        wo: WorkOrder,
        delivery: dict[str, Any],
        scope: dict[str, Any],
        allowed_paths: list[str],
    ) -> dict[str, Any]:
        files = delivery.get("files_changed", [])
        well_formed = isinstance(files, list) and all(isinstance(path, str) for path in files)
        def in_scope(path: str) -> bool:
            candidate = PurePosixPath(path)
            if candidate.is_absolute() or ".." in candidate.parts or "\\" in path:
                return False
            normalized = candidate.as_posix()
            workspace = Path(str(scope.get("workspace", ""))).resolve()
            resolved = (workspace / normalized).resolve()
            if resolved != workspace and workspace not in resolved.parents:
                return False
            for allowed in allowed_paths:
                root = allowed.rstrip("/")
                if normalized == root or normalized.startswith(root + "/"):
                    return True
            return False
        checks = {
            "scope_matches": bool(scope.get("scope")) and scope.get("scope") == scope.get("workspace"),
            "changed_paths_well_formed": well_formed,
            "changed_paths_within_scope": well_formed and all(in_scope(path) for path in files),
        }
        result = {
            "reviewer": "review_attack_validator",
            "verdict": "PASS" if all(checks.values()) else "FAIL",
            "checks": checks,
        }
        wo.falsification["review_attack_validator"] = result["verdict"]
        return result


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
