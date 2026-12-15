"""Fail-closed StackAlign integration boundary."""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class StackAlignUnavailable(RuntimeError):
    pass


class StackAlignAdapter(Protocol):
    @property
    def version(self) -> str: ...
    def compare_manifest(self, manifest: Mapping[str, Any]) -> Mapping[str, Any]: ...


def require_complete_alignment(adapter: StackAlignAdapter | None, manifest: Mapping[str, Any]) -> Mapping[str, Any]:
    if adapter is None:
        raise StackAlignUnavailable("StackAlign adapter is not installed")
    result = adapter.compare_manifest(manifest)
    if not isinstance(result, Mapping) or result.get("complete") is not True:
        raise StackAlignUnavailable("StackAlign did not produce a complete alignment result")
    if not adapter.version:
        raise StackAlignUnavailable("StackAlign version is not pinned")
    return dict(result)
