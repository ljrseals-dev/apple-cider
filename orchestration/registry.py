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
    # NORTHSTAR engineering specialists (capability declarations only)
    "northstar_repository_architect": SpecialistSpec("northstar_repository_architect", "engineering", "northstar:baseline", ("read_repository", "map_dependencies")),
    "northstar_c_systems": SpecialistSpec("northstar_c_systems", "engineering", "northstar:c-core", ("edit_c", "add_host_tests")),
    "northstar_efi_uefi": SpecialistSpec("northstar_efi_uefi", "engineering", "northstar:efi", ("edit_efi_adapter", "cross_compile")),
    "northstar_darwin": SpecialistSpec("northstar_darwin", "engineering", "northstar:darwin", ("review_darwin_interfaces", "add_platform_tests")),
    "northstar_arm64": SpecialistSpec("northstar_arm64", "engineering", "northstar:arm64", ("cross_compile_arm64", "validate_abi")),
    "northstar_x86_64": SpecialistSpec("northstar_x86_64", "engineering", "northstar:x86_64", ("cross_compile_x86_64", "validate_abi")),
    "northstar_storage": SpecialistSpec("northstar_storage", "engineering", "northstar:storage", ("edit_storage", "fault_injection")),
    "northstar_transaction": SpecialistSpec("northstar_transaction", "engineering", "northstar:transaction", ("edit_transaction", "recovery_tests")),
    "northstar_test_automation": SpecialistSpec("northstar_test_automation", "engineering", "northstar:tests", ("add_tests", "run_tests")),
    "northstar_security": SpecialistSpec("northstar_security", "engineering", "northstar:security", ("threat_model", "trust_validation")),
    "northstar_build_ci": SpecialistSpec("northstar_build_ci", "engineering", "northstar:ci", ("edit_ci", "build_matrix")),
    "northstar_documentation": SpecialistSpec("northstar_documentation", "engineering", "northstar:docs", ("edit_documentation", "provenance")),

}


def get_specialist(name: str) -> SpecialistSpec:
    if name not in SPECIALISTS:
        raise KeyError(f"unknown specialist: {name}")
    return SPECIALISTS[name]


def list_by_class(specialist_class: str) -> list[SpecialistSpec]:
    return [s for s in SPECIALISTS.values() if s.specialist_class == specialist_class]
