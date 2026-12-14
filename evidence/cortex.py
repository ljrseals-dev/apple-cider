"""Project Cortex sensory-event bridge into Apple Cider's evidence store.

The bridge stores the serialized event envelope as an evidence artifact. It does
not dereference payload_ref or ingest the referenced media bytes.
"""
from __future__ import annotations

import json
import re
from typing import Any, Mapping

from .store import EvidenceItem, EvidenceStore

SCHEMA_VERSION = "cortex.sensory-event/v1"
_MODALITIES = {"vision", "audio", "text", "touch", "proprioception", "vestibular"}
_TRUTH = {"OFFICIAL", "CONSENSUS", "PLAUSIBLE", "SPECULATIVE", "UNKNOWN"}
_SHA256 = re.compile(r"^[0-9a-f]{64}$")
_REQUIRED = {"event_id", "modality", "observed_at", "source", "producer"}


def ingest_cortex_event(
    store: EvidenceStore,
    event: Mapping[str, Any],
    *,
    evidence_payload_ref: str,
) -> EvidenceItem:
    """Validate and append one event envelope to Apple Cider evidence.

    The EvidenceStore computes a new SHA-256 over the canonical JSON event
    envelope. This digest identifies the envelope, not the original media.
    The event's content_sha256, when present, remains embedded in the envelope.
    """
    if not isinstance(event, Mapping):
        raise ValueError("event must be a mapping")
    missing = _REQUIRED - set(event)
    if missing:
        raise ValueError(f"missing event fields: {', '.join(sorted(missing))}")
    if event.get("schema_version") != SCHEMA_VERSION:
        raise ValueError("unsupported Cortex schema version")
    if event.get("modality") not in _MODALITIES:
        raise ValueError("unsupported modality")
    if event.get("truth_status", "UNKNOWN") not in _TRUTH:
        raise ValueError("unsupported truth status")

    for field in ("event_id", "observed_at", "source", "producer"):
        value = event.get(field)
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"{field} must be a non-empty string")

    digest = event.get("content_sha256")
    if digest is not None and (not isinstance(digest, str) or not _SHA256.fullmatch(digest)):
        raise ValueError("content_sha256 must be a lowercase SHA-256 digest")

    if not isinstance(evidence_payload_ref, str) or not evidence_payload_ref.strip():
        raise ValueError("evidence_payload_ref must be a non-empty reference")
    if "://" in evidence_payload_ref:
        raise ValueError("evidence_payload_ref must be a local evidence reference")

    try:
        envelope = json.dumps(
            dict(event),
            sort_keys=True,
            separators=(",", ":"),
            ensure_ascii=False,
            allow_nan=False,
        ).encode("utf-8")
    except (TypeError, ValueError) as exc:
        raise ValueError("event must contain finite JSON-compatible values") from exc

    return store.ingest(
        payload=envelope,
        source_host=event["source"],
        artifact_type=SCHEMA_VERSION,
        payload_ref=evidence_payload_ref,
    )
