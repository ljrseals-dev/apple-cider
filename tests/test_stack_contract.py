"""Tests for the typed stack work-order contract."""
import pytest

from orchestration.stack_contract import (
    ExpectedContract,
    GateAttestation,
    GateVerdict,
    StackWorkOrder,
    WorkStatus,
    WorkType,
)

HASH_A = "a" * 64
HASH_B = "b" * 64


def staged():
    return StackWorkOrder.stage(
        type=WorkType.ALIGN_STACK,
        scope=["apple-cider", "StackAlign"],
        input={"manifest": "pinned"},
        expected_contract=ExpectedContract.STACK_ALIGN_REPORT,
    )


def test_stage_serializes_user_contract():
    wo = staged()
    payload = wo.to_dict()
    assert payload["status"] == "STAGED"
    assert payload["type"] == "align_stack"
    assert payload["reviewers"] == ["review_falsifier", "review_attack_validator"]


def test_scope_must_be_explicit_and_unique():
    with pytest.raises(ValueError, match="non-empty explicit allow-list"):
        StackWorkOrder.stage(
            type=WorkType.REVIEW,
            scope=[],
            input={},
            expected_contract=ExpectedContract.STACK_ALIGN_REPORT,
        )
    with pytest.raises(ValueError, match="unique"):
        StackWorkOrder.stage(
            type=WorkType.REVIEW,
            scope=["apple-cider", "apple-cider"],
            input={},
            expected_contract=ExpectedContract.STACK_ALIGN_REPORT,
        )


def test_both_independent_gates_required_for_verified():
    wo = staged()
    wo.attach_delivery([HASH_A])
    wo.record_gate(GateAttestation("review_falsifier", GateVerdict.PASS, (HASH_A,)))
    wo.record_gate(GateAttestation("review_attack_validator", GateVerdict.PASS, (HASH_B,)))
    assert wo.finalize("review_falsifier") is WorkStatus.VERIFIED


def test_missing_gate_fails_closed_to_unverified():
    wo = staged()
    wo.attach_delivery([HASH_A])
    wo.record_gate(GateAttestation("review_falsifier", GateVerdict.PASS, (HASH_A,)))
    assert wo.finalize("review_falsifier") is WorkStatus.UNVERIFIED


def test_any_failed_gate_rejects():
    wo = staged()
    wo.attach_delivery([HASH_A])
    wo.record_gate(GateAttestation("review_falsifier", GateVerdict.PASS, (HASH_A,)))
    wo.record_gate(GateAttestation("review_attack_validator", GateVerdict.FAIL, (HASH_B,), "replay mismatch"))
    assert wo.finalize("review_attack_validator") is WorkStatus.REJECTED


def test_conductor_cannot_submit_gate_or_finalize():
    wo = staged()
    wo.attach_delivery([HASH_A])
    with pytest.raises(PermissionError):
        GateAttestation("conductor", GateVerdict.PASS, (HASH_A,))
    with pytest.raises(PermissionError):
        wo.finalize("conductor")


def test_gate_attestations_are_immutable_and_hashes_are_validated():
    wo = staged()
    wo.attach_delivery([HASH_A])
    attestation = GateAttestation("review_falsifier", GateVerdict.PASS, (HASH_A,))
    wo.record_gate(attestation)
    with pytest.raises(ValueError, match="immutable"):
        wo.record_gate(attestation)
    with pytest.raises(ValueError, match="SHA-256"):
        GateAttestation("review_attack_validator", GateVerdict.PASS, ("not-a-hash",))



def test_work_order_state_is_not_a_constructor_argument():
    with pytest.raises(TypeError):
        StackWorkOrder(
            type=WorkType.REVIEW,
            scope=("apple-cider",),
            input={},
            expected_contract=ExpectedContract.STACK_ALIGN_REPORT,
            status=WorkStatus.VERIFIED,
        )


def test_gate_attestation_view_is_read_only():
    wo = staged()
    wo.attach_delivery([HASH_A])
    wo.record_gate(GateAttestation("review_falsifier", GateVerdict.PASS, (HASH_A,)))
    with pytest.raises(TypeError):
        wo.gate_attestations["review_attack_validator"] = GateAttestation(
            "review_attack_validator", GateVerdict.PASS, (HASH_B,)
        )


def test_status_property_has_no_public_setter():
    wo = staged()
    with pytest.raises(AttributeError):
        wo.status = WorkStatus.VERIFIED
