"""Watchtower advisory-only interface; enforcement is deliberately impossible here."""
from __future__ import annotations

from typing import Any, Mapping, Protocol


class WatchtowerAdapter(Protocol):
    @property
    def version(self) -> str: ...
    def observe_score_explain_queue(self, report: Mapping[str, Any]) -> Mapping[str, Any]: ...


def advisory_report(adapter: WatchtowerAdapter | None, report: Mapping[str, Any]) -> Mapping[str, Any]:
    if adapter is None:
        return {"available": False, "mode": "advisory_only", "queued": False}
    result = adapter.observe_score_explain_queue(dict(report))
    if not isinstance(result, Mapping):
        raise TypeError("Watchtower must return advisory metadata")
    if any(key in result for key in ("enforced", "remediated", "host_changed")):
        raise ValueError("Watchtower adapter attempted to report enforcement")
    return {"available": True, "mode": "advisory_only", "result": dict(result)}
