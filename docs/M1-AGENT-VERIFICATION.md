# M1 — Agent Registry and Verification

## Scope and repository boundary
This milestone is implemented in `ljrseals-dev/apple-cider` only. It does not
modify StackAlign, llm-models, pinecone-neural, Hermes, Silica Toolkit, or any
other repository. Cross-repository work requires a separately accepted
`CONTRACT.md` diff and acceptance criteria.

## Components added
- `orchestration/component_adapters.py`: common typed adapter boundary and
  explicit registry-only classification.
- `orchestration/dispatch.py`: manifest capability allow-list, explicit adapter
  registration, pinned adapter version, and work-order scope checks.
- `evidence/content_store.py`: write-once SHA-256 object paths, byte verification
  on read, and append-only provenance records.
- `review/authenticated_gates.py`: two distinct pinned gate keys, injected
  cryptographic verification, evidence existence checks, and nonce replay guard.
- `orchestration/stackalign_adapter.py`: fail-closed complete-alignment boundary.
- `orchestration/watchtower_adapter.py`: advisory-only interface; rejects
  enforcement-shaped output.
- `orchestration/report.py` and `orchestration/runner.py`: evidence-backed
  report generation and fail-closed review coordination.

## Security limitations
The gate verifier intentionally has no built-in crypto implementation. A
deployment must inject a vetted Ed25519 verifier and separately provision
trusted public keys for each reviewer. Without that verifier, attestations fail
closed. The nonce replay cache is process-local; production deployment must
persist replay state transactionally. The local content store is write-once at
the API/filesystem-create level, not a remote WORM guarantee. Filesystem access,
backups, and audit-log protection remain operator responsibilities.

No concrete adapter is supplied for any external agent. Silica Toolkit remains
unavailable because its repository identity is unresolved. redesigned-fiesta
remains registry-only and is not modified. Hermes and Pinecone are not installed
or deployed. StackAlign and Watchtower are interfaces only until separately
reviewed adapters are connected. No TI-84 hardware test is claimed.

## Acceptance criteria
1. Missing adapters, unknown capabilities, out-of-scope requests, and unpinned
   versions are rejected.
2. Artifact bytes are stored by SHA-256 and rehashed on retrieval.
3. Both independent gate identities must authenticate signed statements that
   reference existing evidence; missing verifier, same keys, invalid signatures,
   duplicate reviewer, and replay are fail-closed.
4. StackAlign must return a complete result; otherwise the report is UNVERIFIED.
5. All ten component associations must be explicit; missing associations remain
   `cannot_verify`.
6. Watchtower cannot enforce or mutate hosts.
7. TI-84 hardware status remains UNTESTED until hardware evidence is supplied.

## Validation record
Tests are written. They have not been run in this write session. CI status and
workflow run IDs must be recorded after GitHub Actions executes.

## Advisory adapter boundary
The Watchtower adapter is an API contract, not a sandbox. A concrete implementation
must be separately reviewed and constrained so it cannot perform host writes or
automatic enforcement. Rejecting enforcement-shaped response fields is not a
substitute for process isolation or least-privilege credentials.
