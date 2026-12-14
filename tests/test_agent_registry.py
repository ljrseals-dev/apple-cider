"""Manifest and registry fail-closed tests."""
import pytest

from orchestration.stack_manifest import AGENT_MANIFEST, REQUIRED_AGENT_KEYS
from orchestration.agent_registry import (
    AgentContractError, AgentUnavailable, SpecialistDelivery,
    SpecialistRegistry, SpecialistRequest,
)


class FakeAdapter:
    version = "1.2.3"

    def dispatch(self, request):
        return SpecialistDelivery(
            agent_key=request.agent_key,
            agent_version=self.version,
            artifact_hashes=("a" * 64,),
            contract_id=request.expected_contract,
            metadata={"exit_code": 0},
        )


def test_manifest_contains_exactly_ten_unique_agents():
    assert len(AGENT_MANIFEST) == 10
    assert len(set(REQUIRED_AGENT_KEYS)) == 10


def test_manifest_is_not_automatically_dispatchable():
    registry = SpecialistRegistry()
    with pytest.raises(AgentUnavailable):
        registry.dispatch(SpecialistRequest(
            "wo-1", "equation_solver_v2", "sympy_solve", (), "v3_show_your_work"
        ))


def test_unknown_silica_repository_fails_closed():
    registry = SpecialistRegistry()
    with pytest.raises(AgentUnavailable):
        registry.register("silica_toolkit", FakeAdapter())


def test_capability_allowlist_is_enforced():
    registry = SpecialistRegistry()
    registry.register("equation_solver_v2", FakeAdapter())
    with pytest.raises(AgentContractError):
        registry.dispatch(SpecialistRequest(
            "wo-1", "equation_solver_v2", "arbitrary_shell", (), "v3_show_your_work"
        ))


def test_delivery_identity_version_contract_and_hash_are_checked():
    registry = SpecialistRegistry()
    registry.register("equation_solver_v2", FakeAdapter())
    result = registry.dispatch(SpecialistRequest(
        "wo-1", "equation_solver_v2", "sympy_solve", (), "v3_show_your_work"
    ))
    assert result.agent_version == "1.2.3"
    assert result.artifact_hashes == ("a" * 64,)


def test_registry_rejects_duplicate_registration():
    registry = SpecialistRegistry()
    registry.register("equation_solver_v2", FakeAdapter())
    with pytest.raises(AgentContractError):
        registry.register("equation_solver_v2", FakeAdapter())
