"""M1 security-boundary acceptance tests."""
import hashlib
import pytest

from evidence.content_store import ContentAddressedStore, EvidenceIntegrityError
from orchestration.dispatch import ComponentDispatcher, DispatchError
from orchestration.report import build_alignment_report
from review.authenticated_gates import (
    AuthenticatedGateVerifier, GateStatement, SignedGateAttestation,
    GateAuthenticationError,
)


def test_content_store_round_trip_and_tamper_detection(tmp_path):
    store = ContentAddressedStore(tmp_path)
    payload = b"artifact"
    digest = store.put(payload, artifact_type="test", source="unit-test")
    assert digest == hashlib.sha256(payload).hexdigest()
    assert store.get(digest) == payload
    path = tmp_path / "objects" / digest[:2] / digest[2:]
    path.chmod(0o644)
    path.write_bytes(b"tampered")
    with pytest.raises(EvidenceIntegrityError):
        store.get(digest)


def test_missing_component_adapter_fails_closed():
    dispatcher = ComponentDispatcher()
    with pytest.raises(DispatchError, match="no explicitly registered"):
        dispatcher.dispatch(
            component_key="equation_solver_v2", capability="sympy_solve",
            scope=("equation_solver_v2",), payload={},
        )


def test_out_of_scope_and_unknown_capability_fail_closed():
    dispatcher = ComponentDispatcher()
    with pytest.raises(DispatchError, match="outside"):
        dispatcher.dispatch(
            component_key="equation_solver_v2", capability="sympy_solve",
            scope=("apple_cider",), payload={},
        )


def test_gate_keys_must_be_distinct():
    key = b"same-key"
    with pytest.raises(ValueError, match="distinct"):
        AuthenticatedGateVerifier(
            {"review_falsifier": key, "review_attack_validator": key},
            lambda *_: True, lambda _: True,
        )


def test_gate_without_crypto_verifier_fails_closed():
    verifier = AuthenticatedGateVerifier(
        {"review_falsifier": b"key-a", "review_attack_validator": b"key-b"},
        None, lambda _: True,
    )
    statement = GateStatement("wo-1", "review_falsifier", "PASS", ("a" * 64,), "nonce-1")
    with pytest.raises(GateAuthenticationError, match="no trusted"):
        verifier.verify(SignedGateAttestation(statement, "00"))


def test_missing_evidence_fails_closed_before_signature():
    verifier = AuthenticatedGateVerifier(
        {"review_falsifier": b"key-a", "review_attack_validator": b"key-b"},
        lambda *_: True, lambda _: False,
    )
    statement = GateStatement("wo-1", "review_falsifier", "PASS", ("a" * 64,), "nonce-1")
    with pytest.raises(GateAuthenticationError, match="unavailable evidence"):
        verifier.verify(SignedGateAttestation(statement, "00"))


def test_report_never_infers_missing_component_association():
    report = build_alignment_report(
        work_order_id="wo-1", component_results={},
        evidence_hashes=("a" * 64,),
        gate_verdicts={"review_falsifier": "PASS", "review_attack_validator": "PASS"},
        stackalign_result={"complete": True},
    )
    assert report["verified"] is False
    assert all(row["association"] == "cannot_verify" for row in report["agent_alignment_matrix"])
