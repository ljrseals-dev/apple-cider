"""Manifest-backed, allow-listed specialist dispatch."""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping

from orchestration.component_adapters import ComponentAdapter, REGISTRY_ONLY
from orchestration.stack_manifest import manifest_by_key


class DispatchError(RuntimeError):
    pass


@dataclass(frozen=True)
class DispatchReceipt:
    component_key: str
    adapter_version: str
    capability: str
    result: Mapping[str, Any]


class ComponentDispatcher:
    def __init__(self) -> None:
        self._manifest = manifest_by_key()
        self._adapters: dict[str, ComponentAdapter] = {}

    def register(self, adapter: ComponentAdapter, *, expected_version: str) -> None:
        key = adapter.component_key
        spec = self._manifest.get(key)
        if spec is None:
            raise DispatchError("component is not in canonical manifest")
        if key in REGISTRY_ONLY or spec.repository is None:
            raise DispatchError("component is registry-only or repository identity unresolved")
        if not expected_version or adapter.version != expected_version:
            raise DispatchError("adapter version does not match explicit pin")
        if key in self._adapters:
            raise DispatchError("component adapter already registered")
        self._adapters[key] = adapter

    def dispatch(
        self, *, component_key: str, capability: str,
        scope: tuple[str, ...], payload: Mapping[str, Any],
    ) -> DispatchReceipt:
        if component_key not in scope:
            raise DispatchError("component is outside the work-order scope")
        spec = self._manifest.get(component_key)
        if spec is None or capability not in spec.declared_capabilities:
            raise DispatchError("unknown component or undeclared capability")
        adapter = self._adapters.get(component_key)
        if adapter is None:
            raise DispatchError("no explicitly registered adapter")
        if adapter.component_key != component_key or not adapter.version:
            raise DispatchError("adapter identity/version invalid")
        result = adapter.execute(capability=capability, payload=dict(payload))
        if not isinstance(result, Mapping):
            raise DispatchError("adapter must return structured metadata/artifact references")
        return DispatchReceipt(component_key, adapter.version, capability, dict(result))
