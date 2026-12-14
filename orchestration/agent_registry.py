"""Fail-closed registry boundary for specialist agents.

The registry stores declared adapters, not model credentials or reasoning traces.
A manifest entry alone never makes an agent dispatchable.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol, Mapping, Any

from orchestration.stack_manifest import AgentSpec, manifest_by_key


class AgentUnavailable(RuntimeError):
    pass


class AgentContractError(RuntimeError):
    pass


@dataclass(frozen=True)
class SpecialistRequest:
    work_order_id: str
    agent_key: str
    capability: str
    input_artifact_hashes: tuple[str, ...]
    expected_contract: str


@dataclass(frozen=True)
class SpecialistDelivery:
    agent_key: str
    agent_version: str
    artifact_hashes: tuple[str, ...]
    contract_id: str
    metadata: Mapping[str, Any]


class SpecialistAdapter(Protocol):
    """Adapter boundary. Implementations return artifact references only."""

    @property
    def version(self) -> str: ...

    def dispatch(self, request: SpecialistRequest) -> SpecialistDelivery: ...


class SpecialistRegistry:
    def __init__(self) -> None:
        self._manifest = manifest_by_key()
        self._adapters: dict[str, SpecialistAdapter] = {}

    def register(self, agent_key: str, adapter: SpecialistAdapter) -> None:
        spec = self._manifest.get(agent_key)
        if spec is None:
            raise AgentContractError(f"agent is not in the pinned manifest: {agent_key}")
        if spec.repository is None:
            raise AgentUnavailable(f"repository identity unresolved for {agent_key}")
        if agent_key in self._adapters:
            raise AgentContractError(f"adapter already registered: {agent_key}")
        if not adapter.version or not adapter.version.strip():
            raise AgentContractError("adapter version must be pinned and non-empty")
        self._adapters[agent_key] = adapter

    def available(self) -> tuple[str, ...]:
        return tuple(sorted(self._adapters))

    def dispatch(self, request: SpecialistRequest) -> SpecialistDelivery:
        spec = self._manifest.get(request.agent_key)
        if spec is None:
            raise AgentUnavailable(f"unknown manifest agent: {request.agent_key}")
        if request.capability not in spec.declared_capabilities:
            raise AgentContractError(
                f"{request.capability} is not declared for {request.agent_key}"
            )
        adapter = self._adapters.get(request.agent_key)
        if adapter is None:
            raise AgentUnavailable(f"no verified adapter registered for {request.agent_key}")
        delivery = adapter.dispatch(request)
        if delivery.agent_key != request.agent_key:
            raise AgentContractError("adapter returned a different agent identity")
        if delivery.agent_version != adapter.version:
            raise AgentContractError("delivery version does not match pinned adapter version")
        if delivery.contract_id != request.expected_contract:
            raise AgentContractError("delivery contract does not match work-order contract")
        if not delivery.artifact_hashes:
            raise AgentContractError("specialist must return content-addressed artifacts")
        return delivery
