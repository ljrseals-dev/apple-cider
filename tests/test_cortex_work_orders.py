"""Tests for explicit Cortex-to-work-order staging."""
from __future__ import annotations

import pytest

from evidence.cortex import ingest_cortex_event
from evidence.store import EvidenceStore
from orchestration.conductor import Conductor
from orchestration.cortex import stage_cortex_work_order
from orchestration.scope import Scope
from orchestration.work_order import WOState


def _event(event_id: str = "ears-003") -> dict:
    return {
        "schema_version": "cortex.sensory-event/v1",
        "event_id": event_id,
        "modality": "audio",
        "observed_at": "2026-12-14T12:00:00Z",
        "source": "local-file:sample.wav",
        "producer": "musicnn/1",
        "truth_status": "UNKNOWN",
        "confidence": None,
        "content_sha256": "b" * 64,
        "payload_ref": "audio/sample.wav",
        "features": {"candidate_tags": [{"label": "speech", "probability": 0.7}]},
    }


def _conductor(allowed: set[str] | None = None) -> tuple[Conductor, str]:
    store = EvidenceStore()
    item = ingest_cortex_event(
        store, _event(), evidence_payload_ref="evidence/cortex/ears-003.json"
    )
    return Conductor(store, Scope(allowed_specialists=allowed or set())), item.evidence_id


def test_stages_created_work_order_with_existing_cortex_evidence() -> None:
    conductor, evidence_id = _conductor({"report_writer"})
    work_order = stage_cortex_work_order(
        conductor, "report_writer", [evidence_id], issue_reason="summarize observation"
    )

    assert work_order.state is WOState.CREATED
    assert work_order.evidence_refs == [evidence_id]
    assert work_order.research_stage == "report:technical"
    assert conductor.work_orders[work_order.wo_id] is work_order


def test_staging_does_not_dispatch_or_invoke_specialist() -> None:
    conductor, evidence_id = _conductor({"report_writer"})
    work_order = stage_cortex_work_order(conductor, "report_writer", [evidence_id])

    assert work_order.state is WOState.CREATED
    assert work_order.wo_id in conductor.work_orders


def test_rejects_missing_or_empty_evidence() -> None:
    conductor, _ = _conductor({"report_writer"})
    with pytest.raises(ValueError, match="non-empty"):
        stage_cortex_work_order(conductor, "report_writer", [])
    with pytest.raises(ValueError, match="unknown evidence"):
        stage_cortex_work_order(conductor, "report_writer", ["ev-missing"])


def test_rejects_non_cortex_evidence() -> None:
    store = EvidenceStore()
    item = store.ingest(b"ordinary artifact", "local-file:test", "text/plain", "evidence/test.txt")
    conductor = Conductor(store, Scope(allowed_specialists={"report_writer"}))
    with pytest.raises(ValueError, match="Cortex sensory-event"):
        stage_cortex_work_order(conductor, "report_writer", [item.evidence_id])


def test_scope_and_registry_are_enforced() -> None:
    conductor, evidence_id = _conductor({"review_falsifier"})
    with pytest.raises(PermissionError):
        stage_cortex_work_order(conductor, "report_writer", [evidence_id])
    with pytest.raises(KeyError, match="unknown specialist"):
        stage_cortex_work_order(conductor, "not_registered", [evidence_id])


def test_duplicate_evidence_ids_are_rejected() -> None:
    conductor, evidence_id = _conductor({"report_writer"})
    with pytest.raises(ValueError, match="duplicates"):
        stage_cortex_work_order(
            conductor, "report_writer", [evidence_id, evidence_id]
        )
