# Stack orchestration contract v1

This contract adds the user-facing typed work-order schema to apple-cider without
silently replacing the existing lab-audit workflow.

## Work-order fields

- `wo_id`: UUID generated at staging.
- `type`: `solve_equation | verify_trace | align_stack | enumerate | review`.
- `scope`: non-empty, unique explicit allow-list. Empty scope is rejected.
- `input`: caller-supplied input object; no inferred domain mappings.
- `expected_contract`: `v3_show_your_work | stack_align_report | brute_genius_rank`.
- `reviewers`: pinned to `review_falsifier` and `review_attack_validator`.
- `status`: `STAGED | IN_REVIEW | VERIFIED | REJECTED | UNVERIFIED`.

## Evidence and review

Specialist delivery is represented by one or more lowercase SHA-256 hashes.
The conductor receives artifact references and structured delivery metadata, not
specialist reasoning traces. Gate attestations are append-only and each reviewer
may attest only once. PASS and FAIL attestations must cite SHA-256 evidence.

Only a declared review role may finalize a work order. VERIFIED requires PASS
from both independent gates. A missing gate or an UNVERIFIED gate fails closed;
a FAIL from either gate rejects the work order.

## Dispatch boundary

This module defines the typed contract and gate-state boundary. It does not claim
that llm-models dispatch, Pinecone memory, StackAlign execution, or Watchtower
observation has been integrated. Those require separately reviewed contracts and
repository-scoped implementation work.

## Explicit non-goals

- No automatic repository writes or cross-repository changes.
- No telemetry.
- No reasoning-trace ingestion by the conductor.
- No automatic enforcement.
- No inferred project associations.
- No claim that tests have run until CI or a local test run provides evidence.
