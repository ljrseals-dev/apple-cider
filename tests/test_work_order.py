"""Unit tests for the work-order state machine."""

import pytest

from orchestration.work_order import WorkOrder, WOState, REVIEW_ROLES


def test_create_and_dispatch():
    wo = WorkOrder.create("deployment_engineer", "lab:environment:deployment")
    assert wo.state == WOState.CREATED
    wo.transition(WOState.DISPATCHED, actor_role="conductor")
    assert wo.state == WOState.DISPATCHED


def test_illegal_transition_raises():
    wo = WorkOrder.create("extractor", "lab:artifact:extraction")
    with pytest.raises(ValueError, match="illegal transition"):
        wo.transition(WOState.VERIFIED, actor_role="review_falsifier")


def test_only_review_roles_can_verify():
    wo = WorkOrder.create("poc_author", "poc:author")
    wo.transition(WOState.DISPATCHED, "conductor")
    wo.transition(WOState.IN_PROGRESS, "poc_author")
    wo.transition(WOState.DELIVERED, "poc_author")
    wo.transition(WOState.ACCEPTED, "conductor")
    wo.falsification = {
        "review_falsifier": "PASS",
        "review_attack_validator": "PASS",
    }
    with pytest.raises(PermissionError):
        wo.transition(WOState.VERIFIED, actor_role="conductor")
    wo.transition(WOState.VERIFIED, actor_role="review_falsifier")
    assert wo.state == WOState.VERIFIED


def test_both_pass_required_for_verify():
    wo = WorkOrder.create("poc_author", "poc:author")
    wo.transition(WOState.DISPATCHED, "conductor")
    wo.transition(WOState.IN_PROGRESS, "poc_author")
    wo.transition(WOState.DELIVERED, "poc_author")
    wo.transition(WOState.ACCEPTED, "conductor")
    wo.falsification = {"review_falsifier": "PASS"}  # missing validator
    with pytest.raises(ValueError, match="both falsification"):
        wo.transition(WOState.VERIFIED, actor_role="review_falsifier")


def test_rework_increments():
    wo = WorkOrder.create("extractor", "lab:artifact:extraction")
    wo.transition(WOState.DISPATCHED, "conductor")
    wo.transition(WOState.IN_PROGRESS, "extractor")
    wo.transition(WOState.REWORK_REQUIRED, "extractor", reason="incomplete")
    assert wo.rework_count == 1
    assert wo.rejection_reason == "incomplete"


def test_blocked_is_terminal():
    wo = WorkOrder.create("northstar_c_systems", "northstar:c-core")
    wo.transition(WOState.DISPATCHED, "conductor")
    wo.transition(WOState.IN_PROGRESS, "northstar_c_systems")
    wo.transition(WOState.BLOCKED, "conductor", reason="retry limit")
    assert wo.state == WOState.BLOCKED
    with pytest.raises(ValueError, match="illegal transition"):
        wo.transition(WOState.DISPATCHED, "conductor")
