"""Falsification gate tests."""

from orchestration.work_order import WorkOrder
from review.falsifier import ReviewFalsifier, ReviewAttackValidator


def test_falsifier_pass():
    wo = WorkOrder.create("poc_author", "poc:author")
    delivery = {
        "evidence_refs": ["ev-abc"],
        "reproducer": {"target": "x", "inputs": {}, "expected_observation": "y"},
    }
    manifest = {"ev-abc": {"sha256": "deadbeef"}}
    result = ReviewFalsifier().review(wo, delivery, manifest)
    assert result["verdict"] == "PASS"
    assert wo.falsification["review_falsifier"] == "PASS"


def test_falsifier_fail_missing_evidence():
    wo = WorkOrder.create("poc_author", "poc:author")
    delivery = {"evidence_refs": ["ev-missing"], "reproducer": {}}
    result = ReviewFalsifier().review(wo, delivery, {})
    assert result["verdict"] == "FAIL"


def test_validator_structural():
    wo = WorkOrder.create("poc_author", "poc:author")
    repro = {
        "target": "lab-1",
        "inputs": {"cmd": "true"},
        "expected_observation": "exit 0",
    }
    result = ReviewAttackValidator().validate(wo, repro, {"scope": "lab-1"})
    assert result["verdict"] == "PASS"
