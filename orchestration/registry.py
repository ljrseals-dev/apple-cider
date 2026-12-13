"""Specialist registry — class + capability metadata only. No technique logic."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Optional


@dataclass(frozen=True)
class SpecialistSpec:
    name: str
    specialist_class: str  # lab | extraction | surface | static | dynamic | chain | review | report
    research_stage: str
    capabilities: tuple[str, ...]
    requires_evidence: bool = True


# Minimal registry. Expand with additional placeholders as needed.
# All entries are capability declarations only — no detection or exploit logic.
SPECIALISTS: dict[str, SpecialistSpec] = {
    # Lab
    "deployment_engineer": SpecialistSpec(
        name="deployment_engineer",
        specialist_class="lab",
        research_stage="lab:environment:deployment",
        capabilities=("deploy_container", "deploy_vm", "verify_ports", "verify_baseline_access"),
    ),
    # Extraction / restoration
    "extractor": SpecialistSpec(
        name="extractor",
        specialist_class="extraction",
        research_stage="lab:artifact:extraction",
        capabilities=("pull_runtime_artifacts", "pull_installer_artifacts"),
    ),
    "code_restorer": SpecialistSpec(
        name="code_restorer",
        specialist_class="extraction",
        research_stage="lab:artifact:restoration",
        capabilities=("restore_bytecode", "restore_binary"),
    ),
    # Surface
    "api_extractor": SpecialistSpec(
        name="api_extractor",
        specialist_class="surface",
        research_stage="surface:api:inventory",
        capabilities=("enumerate_protocols", "enumerate_endpoints"),
    ),
    # Static audit cluster (placeholders — one class per specialist)
    "free_auditor": SpecialistSpec(
        name="free_auditor",
        specialist_class="static",
        research_stage="audit:static:free",
        capabilities=("free_form_audit",),
    ),
    "vuln_code_exec": SpecialistSpec(
        name="vuln_code_exec",
        specialist_class="static",
        research_stage="audit:static:code_exec",
        capabilities=("static_code_exec",),
    ),
    "vuln_route_bypass": SpecialistSpec(
        name="vuln_route_bypass",
        specialist_class="static",
        research_stage="audit:static:route_bypass",
        capabilities=("static_route_bypass",),
    ),
    "vuln_deserialization": SpecialistSpec(
        name="vuln_deserialization",
        specialist_class="static",
        research_stage="audit:static:deserialization",
        capabilities=("static_deserialization",),
    ),
    "vuln_file_access": SpecialistSpec(
        name="vuln_file_access",
        specialist_class="static",
        research_stage="audit:static:file_access",
        capabilities=("static_file_access",),
    ),
    # Dynamic
    "dynamic_prober": SpecialistSpec(
        name="dynamic_prober",
        specialist_class="dynamic",
        research_stage="verify:dynamic:probe",
        capabilities=("live_probe", "capture_response_hash"),
    ),
    # Chain / PoC (orchestration only)
    "chain_analyst": SpecialistSpec(
        name="chain_analyst",
        specialist_class="chain",
        research_stage="chain:construct",
        capabilities=("build_chain", "validate_chain_dependencies"),
    ),
    "poc_author": SpecialistSpec(
        name="poc_author",
        specialist_class="chain",
        research_stage="poc:author",
        capabilities=("author_reproducer", "capture_poc_output"),
    ),
    # Review
    "review_falsifier": SpecialistSpec(
        name="review_falsifier",
        specialist_class="review",
        research_stage="review:falsify",
        capabilities=("adversarial_review", "reject_with_reason"),
        requires_evidence=True,
    ),
    "review_attack_validator": SpecialistSpec(
        name="review_attack_validator",
        specialist_class="review",
        research_stage="review:blind_replay",
        capabilities=("blind_replay", "accept_or_reject"),
        requires_evidence=True,
    ),
    # Report
    "report_writer": SpecialistSpec(
        name="report_writer",
        specialist_class="report",
        research_stage="report:technical",
        capabilities=("write_report",),
    ),
    "report_compliance": SpecialistSpec(
        name="report_compliance",
        specialist_class="report",
        research_stage="report:compliance",
        capabilities=("compliance_check",),
    ),
}


def get_specialist(name: str) -> SpecialistSpec:
    if name not in SPECIALISTS:
        raise KeyError(f"unknown specialist: {name}")
    return SPECIALISTS[name]


def list_by_class(specialist_class: str) -> list[SpecialistSpec]:
    return [s for s in SPECIALISTS.values() if s.specialist_class == specialist_class]
