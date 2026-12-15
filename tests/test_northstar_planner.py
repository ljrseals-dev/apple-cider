import pytest

from orchestration.northstar import NorthstarPlanner, TASKS
from orchestration.scope import Scope
from orchestration.work_order import WOState


def test_scope_is_deny_by_default():
    with pytest.raises(PermissionError):
        Scope().assert_specialist_allowed("northstar_c_systems")


def test_scope_allows_only_explicit_specialists():
    scope = Scope(allowed_specialists={"northstar_c_systems"})
    scope.assert_specialist_allowed("northstar_c_systems")
    with pytest.raises(PermissionError):
        scope.assert_specialist_allowed("northstar_efi_uefi")


def test_northstar_planner_starts_with_baseline_only():
    planner = NorthstarPlanner()
    issued = planner.plan_ready()
    assert len(issued) == 1
    assert issued[0].research_stage == "northstar:baseline"
    assert issued[0].specialist == "northstar_repository_architect"


def test_planner_waits_for_verified_dependency():
    planner = NorthstarPlanner()
    baseline = planner.plan_ready()[0]
    assert planner.plan_ready() == []
    baseline.state = WOState.VERIFIED
    issued = planner.plan_ready()
    assert [wo.research_stage for wo in issued] == ["northstar:c-core"]


def test_task_contract_has_safety_and_acceptance_fields():
    planner = NorthstarPlanner()
    contract = planner.task_contract("northstar:efi")
    assert contract.acceptance_criteria
    assert contract.required_evidence
    assert "write firmware, ESP, disks, or boot variables" in contract.prohibited_operations
    assert len(TASKS) >= 14
