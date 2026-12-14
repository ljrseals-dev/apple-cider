# Project Cortex evidence bridge

`evidence.cortex.ingest_cortex_event()` appends a canonical JSON representation
of one `cortex.sensory-event/v1` envelope to Apple Cider's existing
content-addressed evidence store.

## Digest semantics

Apple Cider computes SHA-256 over the serialized event envelope. That evidence
digest identifies the event record. It is distinct from the optional
`content_sha256` inside the event, which identifies the original sensory
payload if the producer already computed it.

## Boundaries

- The bridge stores the event envelope, not the referenced media bytes.
- It never opens, fetches, hashes, or decodes `payload_ref`.
- The caller supplies a local `evidence_payload_ref` for the stored envelope.
- Event truth status is preserved; `VERIFIED` is not an allowed sensory truth
  status.
- The bridge does not create a work order, dispatch a specialist, or change
  Apple Cider review gates.
- Only existing review roles may verify work orders after both independent
  falsification paths pass.

This is an evidence-ingestion bridge, not an end-to-end orchestration adapter.
