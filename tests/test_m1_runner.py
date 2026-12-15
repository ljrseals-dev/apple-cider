"""Runner-level binding tests for M1."""
import pytest

from evidence.content_store import ContentAddressedStore
from orchestration.runner import VerificationRunner
from review.authenticated_gates import (
    AuthenticatedGateVerifier, GateStatement, SignedGateAttestation,
)


class FakeStackAlign:
    version = "test-1"
    def compare_manifest(self, manifest):
        return {"complete": True, "manifest_version": "1.0.0"}


def test_runner_requires_gate_evidence_bound_to_work_order(tmp_path):
    store = ContentAddressedStore(tmp_path)
    digest = store.put(b"evidence", artifact_type="test", source="test")
    verifier = AuthenticatedGateVerifier(
        {"review_falsifier": b"key-a", "review_attack_validator": b"key-b"},
        lambda key, message, signature: signature == b"valid",
        store.contains,
    )
    runner = VerificationRunner(evidence=store, gate_verifier=verifier, stackalign=FakeStackAlign())
    attestations = tuple(
        SignedGateAttestation(
            GateStatement("wo-1", role, "PASS", ("f" * 64,), role + "-nonce"),
            "76616c6964",
        )
        for role in ("review_falsifier", "review_attack_validator")
    )
    results = {
        key: {"association": "none", "assessment": "No direct association established."}
        for key in (
            "equation_solver_v2", "apple_cider", "pinecone_neural", "watchtower_pattern",
            "silica_toolkit", "prompt_playbook_pro", "redesigned_fiesta", "hermes_agent",
            "llm_models", "stackalign",
        )
    }
    with pytest.raises(ValueError, match="not bound"):
        runner.review(
            work_order_id="wo-1", manifest={"version": "1.0.0"},
            component_results=results, artifact_hashes=(digest,), attestations=attestations,
        )
