"""Authoritative, descriptive manifest for the ljrseals-dev agent stack.

Manifest presence is not proof of installation, availability, or integration.
Unknown repository identities remain None and must be resolved by an operator.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Final


@dataclass(frozen=True)
class AgentSpec:
    key: str
    display_name: str
    role: str
    repository: str | None
    declared_capabilities: tuple[str, ...]
    constraints: tuple[str, ...] = ()


AGENT_MANIFEST: Final[tuple[AgentSpec, ...]] = (
    AgentSpec(
        "equation_solver_v2", "Equation-Solver-v2", "symbolic_solver",
        "ljrseals-dev/Equation-Solver-v2",
        ("sympy_solve", "v3_show_your_work", "ti84_generate"),
        ("caller_supplied_domain_mappings_only", "ti84_hardware_test_required"),
    ),
    AgentSpec(
        "apple_cider", "apple-cider", "conductor_and_review_harness",
        "ljrseals-dev/apple-cider",
        ("stage_work_order", "dispatch", "evidence_index", "dual_gate_workflow"),
        ("conductor_never_receives_reasoning_traces",),
    ),
    AgentSpec(
        "pinecone_neural", "pinecone-neural", "agent_orchestration_and_memory",
        "ljrseals-dev/pinecone-neural",
        ("fastapi_agent_api", "pinecone_memory"),
        ("deployment_requires_reviewed_hardening", "no_host_control_authority"),
    ),
    AgentSpec(
        "watchtower_pattern", "watchtower-pattern", "human_review_observer",
        "ljrseals-dev/watchtower-pattern",
        ("observe", "score", "explain", "queue"),
        ("no_telemetry", "no_auto_enforcement"),
    ),
    AgentSpec(
        "silica_toolkit", "Silica Toolkit", "isolated_aarch64_llm_pipeline",
        None,
        ("aarch64_llm_pipeline",),
        ("repository_identity_unresolved", "must_remain_unverified"),
    ),
    AgentSpec(
        "prompt_playbook_pro", "prompt-playbook-pro", "prompting_companion",
        "ljrseals-dev/prompt-playbook-pro",
        ("prompt_templates", "prompt_evaluation"),
    ),
    AgentSpec(
        "redesigned_fiesta", "redesigned-fiesta", "brute_genius_enumerator",
        "ljrseals-dev/redesigned-fiesta",
        ("brute_genius_enumeration",),
        ("registry_objectives_only", "read_only_no_direct_modifications"),
    ),
    AgentSpec(
        "hermes_agent", "Hermes Agent", "general_agent_runtime",
        "NousResearch/hermes-agent",
        ("agent_runtime", "tool_execution", "subagents"),
        ("external_upstream_dependency", "integration_requires_explicit_adapter"),
    ),
    AgentSpec(
        "llm_models", "llm-models", "model_and_specialist_registry",
        "ljrseals-dev/llm-models",
        ("model_inventory", "artifact_provenance", "specialist_routing"),
        ("routing_capability_requires_runtime_evidence",),
    ),
    AgentSpec(
        "stackalign", "StackAlign", "manifest_alignment_checker",
        "ljrseals-dev/StackAlign",
        ("host_audit", "manifest_alignment"),
        ("host_changes_require_native_apply_gate",),
    ),
)

MANIFEST_VERSION: Final[str] = "1.0.0"
REQUIRED_AGENT_KEYS: Final[tuple[str, ...]] = tuple(spec.key for spec in AGENT_MANIFEST)


def manifest_by_key() -> dict[str, AgentSpec]:
    return {spec.key: spec for spec in AGENT_MANIFEST}
