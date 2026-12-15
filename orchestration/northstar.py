"""Deterministic, dependency-gated NORTHSTAR engineering planner.

Planning only: this module never executes commands or writes to the target repository.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from orchestration.registry import get_specialist
from orchestration.work_order import WorkOrder, WOState


@dataclass(frozen=True)
class NorthstarTaskSpec:
    stage: str
    specialist: str
    objective: str
    relevant_paths: tuple[str, ...]
    acceptance_criteria: tuple[str, ...]
    required_evidence: tuple[str, ...]
    allowed_operations: tuple[str, ...]
    prohibited_operations: tuple[str, ...]
    depends_on: tuple[str, ...] = ()


COMMON_PROHIBITIONS = (
    "modify main directly", "force-push", "delete branches",
    "write firmware, ESP, disks, or boot variables",
    "modify upstream PureDarwin or xnu-loader",
    "claim tests or target execution that were not performed",
)

TASKS: tuple[NorthstarTaskSpec, ...] = (
    NorthstarTaskSpec(
        "northstar:baseline", "northstar_repository_architect",
        "Inventory the pinned Northstar source, interfaces, build targets, PRs and provenance.",
        ("README.md", "Makefile", "docs/", "src/", "include/"),
        ("Exact base SHA recorded", "Existing components and gaps mapped"),
        ("commit inventory", "file manifest", "SHA-256 evidence manifest"),
        ("read-only repository inspection",), COMMON_PROHIBITIONS,
    ),
    NorthstarTaskSpec(
        "northstar:c-core", "northstar_c_systems",
        "Implement bounded C-core improvements without replacing validated components.",
        ("src/", "include/"),
        ("Strict compiler checks pass", "boundary and corruption tests pass"),
        ("patch", "compiler output", "test output"),
        ("feature-branch source edits", "host tests"), COMMON_PROHIBITIONS,
        ("northstar:baseline",),
    ),
    NorthstarTaskSpec(
        "northstar:transaction", "northstar_transaction",
        "Harden transaction, retry, rollback and interrupted-write behavior.",
        ("src/", "include/", "tests/"),
        ("state transitions tested", "interruption recovery tested"),
        ("patch", "fault-injection logs", "test output"),
        ("feature-branch source edits", "host fault-injection tests"), COMMON_PROHIBITIONS,
        ("northstar:c-core",),
    ),
    NorthstarTaskSpec(
        "northstar:storage", "northstar_storage",
        "Harden POSIX and EFI storage adapters and volume/path handling.",
        ("src/", "include/", "tests/"),
        ("partial writes and missing volumes covered", "no target writes"),
        ("patch", "adapter tests", "fault-injection output"),
        ("feature-branch source edits", "host adapter tests"), COMMON_PROHIBITIONS,
        ("northstar:transaction",),
    ),
    NorthstarTaskSpec(
        "northstar:efi", "northstar_efi_uefi",
        "Complete EFI adapter integration and reproducible cross-compilation/link checks.",
        ("src/", "include/", "Makefile", ".github/workflows/"),
        ("EFI compile and link evidence recorded", "firmware execution remains separately gated"),
        ("toolchain versions", "compile/link logs", "artifact hashes"),
        ("feature-branch source edits", "cross-compilation", "link checks"), COMMON_PROHIBITIONS,
        ("northstar:storage",),
    ),
    NorthstarTaskSpec(
        "northstar:darwin", "northstar_darwin",
        "Map and implement supported Darwin/xnu-loader interfaces without modifying upstream.",
        ("src/", "include/", "docs/"),
        ("interface mapping is evidence-backed", "unsupported integration clearly marked"),
        ("interface matrix", "source references", "host/platform logs"),
        ("feature-branch Northstar edits", "read-only upstream inspection"), COMMON_PROHIBITIONS,
        ("northstar:efi",),
    ),
    NorthstarTaskSpec(
        "northstar:arm64", "northstar_arm64",
        "Establish ARM64 build and ABI validation independently.",
        ("Makefile", ".github/workflows/", "src/", "include/"),
        ("ARM64 compile results recorded", "no inferred PureDarwin boot pass"),
        ("compiler identity", "build logs", "binary hashes"),
        ("cross-compilation", "feature-branch CI edits"), COMMON_PROHIBITIONS,
        ("northstar:darwin",),
    ),
    NorthstarTaskSpec(
        "northstar:x86_64", "northstar_x86_64",
        "Establish x86_64 build and ABI validation independently.",
        ("Makefile", ".github/workflows/", "src/", "include/"),
        ("x86_64 compile results recorded", "no inferred PureDarwin boot pass"),
        ("compiler identity", "build logs", "binary hashes"),
        ("cross-compilation", "feature-branch CI edits"), COMMON_PROHIBITIONS,
        ("northstar:darwin",),
    ),
    NorthstarTaskSpec(
        "northstar:security", "northstar_security",
        "Review marker authenticity, trust boundaries and boot-state threat model.",
        ("src/", "include/", "docs/"),
        ("CRC is not misrepresented as authenticity", "trust gaps documented"),
        ("threat model", "review findings", "reproducer hashes"),
        ("read-only review", "tests on host fixtures"), COMMON_PROHIBITIONS,
        ("northstar:darwin",),
    ),
    NorthstarTaskSpec(
        "northstar:tests", "northstar_test_automation",
        "Add and run host, boundary, recovery and fault-injection test coverage.",
        ("tests/", "Makefile", ".github/workflows/"),
        ("make clean/all/test results captured exactly", "NOT RUN used when unavailable"),
        ("commands", "full logs", "CI run IDs"),
        ("feature-branch test and CI edits", "host test execution"), COMMON_PROHIBITIONS,
        ("northstar:security", "northstar:arm64", "northstar:x86_64"),
    ),
    NorthstarTaskSpec(
        "northstar:ci", "northstar_build_ci",
        "Add reproducible host and cross-platform CI jobs where toolchains exist.",
        (".github/workflows/", "Makefile"),
        ("jobs scoped by platform", "failed checks are not bypassed"),
        ("workflow diff", "CI run IDs", "job logs"),
        ("feature-branch CI edits", "GitHub Actions runs"), COMMON_PROHIBITIONS,
        ("northstar:tests",),
    ),
    NorthstarTaskSpec(
        "northstar:docs", "northstar_documentation",
        "Update interfaces, build instructions, provenance and truthful status labels.",
        ("README.md", "docs/"),
        ("claims map to evidence", "limitations and NOT RUN states explicit"),
        ("documentation diff", "evidence references"),
        ("feature-branch documentation edits",), COMMON_PROHIBITIONS,
        ("northstar:ci",),
    ),
    NorthstarTaskSpec(
        "northstar:review:falsify", "review_falsifier",
        "Independently attempt to falsify each material implementation and test claim.",
        ("all changed files", "evidence/"),
        ("findings tied to exact commit and evidence" ,),
        ("review report", "reproducer hashes"),
        ("read-only adversarial review",), COMMON_PROHIBITIONS,
        ("northstar:docs",),
    ),
    NorthstarTaskSpec(
        "northstar:review:blind-replay", "review_attack_validator",
        "Blindly replay documented acceptance checks from sanitized evidence.",
        ("tests/", "evidence/", "docs/"),
        ("independent replay result recorded", "scope match established"),
        ("replay commands", "full output", "artifact hashes"),
        ("read-only replay of authorized host tests",), COMMON_PROHIBITIONS,
        ("northstar:docs",),
    ),
)


class NorthstarPlanner:
    """Issues only tasks whose dependencies have independently reached VERIFIED."""

    def __init__(self) -> None:
        self.work_orders: dict[str, WorkOrder] = {}
        self.spec_by_stage = {task.stage: task for task in TASKS}

    def plan_ready(self) -> list[WorkOrder]:
        issued: list[WorkOrder] = []
        for spec in TASKS:
            existing = [wo for wo in self.work_orders.values() if wo.research_stage == spec.stage]
            if existing:
                continue
            if not all(self._stage_verified(dep) for dep in spec.depends_on):
                continue
            get_specialist(spec.specialist)
            wo = WorkOrder.create(
                specialist=spec.specialist,
                research_stage=spec.stage,
                depends_on=[self._verified_id(dep) for dep in spec.depends_on],
                issue_reason=spec.objective,
            )
            self.work_orders[wo.wo_id] = wo
            issued.append(wo)
        return issued

    def ready_to_dispatch(self, wo_id: str) -> bool:
        wo = self.work_orders[wo_id]
        return all(
            self.work_orders[dep].state == WOState.VERIFIED
            for dep in wo.depends_on
        )

    def task_contract(self, stage: str) -> NorthstarTaskSpec:
        return self.spec_by_stage[stage]

    def _stage_verified(self, stage: str) -> bool:
        return any(
            wo.research_stage == stage and wo.state == WOState.VERIFIED
            for wo in self.work_orders.values()
        )

    def _verified_id(self, stage: str) -> str:
        for wo in self.work_orders.values():
            if wo.research_stage == stage and wo.state == WOState.VERIFIED:
                return wo.wo_id
        raise ValueError(f"dependency stage is not verified: {stage}")
