"""Declared interfaces for the ten stack components.

Protocols describe integration boundaries; they do not imply an implementation
is installed. A component is dispatchable only after a concrete, version-pinned
adapter is registered in the dispatcher.
"""
from __future__ import annotations

from typing import Any, Mapping, Protocol, runtime_checkable


@runtime_checkable
class ComponentAdapter(Protocol):
    @property
    def component_key(self) -> str: ...
    @property
    def version(self) -> str: ...
    def execute(self, *, capability: str, payload: Mapping[str, Any]) -> Mapping[str, Any]: ...


COMPONENT_KEYS = (
    "equation_solver_v2", "apple_cider", "pinecone_neural", "watchtower_pattern",
    "silica_toolkit", "prompt_playbook_pro", "redesigned_fiesta", "hermes_agent",
    "llm_models", "stackalign",
)

# Explicitly non-dispatchable until the relevant identity/permissions are resolved.
REGISTRY_ONLY = frozenset({"silica_toolkit", "redesigned_fiesta"})
