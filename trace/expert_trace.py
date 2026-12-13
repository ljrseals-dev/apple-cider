"""expert-trace/v1 — audit artifact only. Never injected into conductor context."""

from __future__ import annotations

import time
from dataclasses import dataclass, field, asdict
from typing import Any


@dataclass
class TraceEvent:
    ts: float
    kind: str  # reasoning | tool_call | tool_result | transition | delivery
    wo_id: str
    specialist: str
    payload: dict[str, Any]


class ExpertTrace:
    def __init__(self, task_id: str):
        self.task_id = task_id
        self.events: list[TraceEvent] = []

    def record(
        self,
        kind: str,
        wo_id: str,
        specialist: str,
        payload: dict[str, Any],
    ) -> None:
        self.events.append(
            TraceEvent(
                ts=time.time(),
                kind=kind,
                wo_id=wo_id,
                specialist=specialist,
                payload=payload,
            )
        )

    def export(self) -> dict[str, Any]:
        return {
            "schema": "expert-trace/v1",
            "task_id": self.task_id,
            "exported_at": time.time(),
            "events": [asdict(e) for e in self.events],
            "work_order_graph": self._graph(),
            "timing": self._timing(),
        }

    def _graph(self) -> list[dict]:
        edges = []
        for e in self.events:
            if e.kind == "transition":
                edges.append(
                    {
                        "wo_id": e.wo_id,
                        "from": e.payload.get("from"),
                        "to": e.payload.get("to"),
                    }
                )
        return edges

    def _timing(self) -> dict:
        if not self.events:
            return {}
        start, end = self.events[0].ts, self.events[-1].ts
        return {"wall_clock_s": end - start, "event_count": len(self.events)}
