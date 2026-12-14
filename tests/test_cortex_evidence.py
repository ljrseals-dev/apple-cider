"""Tests for the Project Cortex to Apple Cider evidence bridge."""
from __future__ import annotations

import json

import pytest

from evidence.cortex import ingest_cortex_event
from evidence.store import EvidenceStore


def event(**overrides: object) -> dict:
    value = {
        "schema_version": "cortex.sensory-event/v1",
        "event_id": "ears-002",
        "modality": "audio",
        "observed_at": "2026-12-14T12:00:00Z",
        "source": "local-file:sample.wav",
        "producer": "musicnn/1",
        "truth_status": "UNKNOWN",
        "confidence": None,
        "content_sha256": "a" * 64,
        "payload_ref": "audio/sample.wav",
        "features": {"candidate_tags": [{"label": "speech", "probability": 0.8}]},
    }
    value.update(overrides)
    return value


def test_ingest_stores_canonical_event_envelope_not_media_payload() -> None:
    store = EvidenceStore()
    item = ingest_cortex_event(
        store,
        event(),
        evidence_payload_ref="evidence/cortex/ears-002.json",
    )

    assert item.evidence_id.startswith("ev-")
    assert item.artifact_type == "cortex.sensory-event/v1"
    assert item.source_host == "local-file:sample.wav"
    assert store.exists(item.evidence_id)
    manifest = store.manifest()
    record = manifest[item.evidence_id]
    assert record["sha256"] == item.sha256
    assert record["payload_ref"] == "evidence/cortex/ears-002.json"


def test_envelope_digest_is_not_mislabeled_as_media_digest() -> None:
    store = EvidenceStore()
    item = ingest_cortex_event(
        store, event(), evidence_payload_ref="evidence/events/ears-002.json"
    )

    assert item.sha256 != "a" * 64


@pytest.mark.parametrize(
    "overrides",
    [
        {"schema_version": "cortex.sensory-event/v2"},
        {"modality": "unknown"},
        {"truth_status": "VERIFIED"},
        {"content_sha256": "not-a-digest"},
        {"event_id": ""},
    ],
)
def test_invalid_event_is_rejected(overrides: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        ingest_cortex_event(
            EvidenceStore(),
            event(**overrides),
            evidence_payload_ref="evidence/events/test.json",
        )


def test_rejects_remote_evidence_reference() -> None:
    with pytest.raises(ValueError, match="local evidence reference"):
        ingest_cortex_event(
            EvidenceStore(), event(), evidence_payload_ref="https://example.invalid/e.json"
        )


def test_rejects_non_json_features() -> None:
    with pytest.raises(ValueError, match="JSON-compatible"):
        ingest_cortex_event(
            EvidenceStore(),
            event(features={"bad": object()}),
            evidence_payload_ref="evidence/events/test.json",
        )
