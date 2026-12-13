# apple-cider architecture

## Topology

1 conductor + specialist registry. The conductor issues typed work orders; specialists return delivery envelopes only. Full reasoning traces stay in `expert-trace/v1` and are never injected into the conductor context.

## Work-order lifecycle

```
created → dispatched → in_progress → delivered → accepted | rejected
accepted → verified | falsified | rework_required
rejected → rework_required | falsified
```

Only `review_falsifier` and `review_attack_validator` may move a work order to `verified`, and only after both gates return `PASS`.

## Evidence

Append-only, content-addressed (SHA-256). No finding may reference missing evidence.

## Memory

Pinecone-backed (optional). Content-hash IDs, near-dupe detection, soft deletes, token budgets. In-memory fallback for offline tests.

## Observation

Watchtower observes tool calls, scores risk, explains, and queues high-risk findings. It never auto-enforces.

## Boundary

This package implements orchestration, evidence, state, review gates, and memory. It does **not** implement vulnerability-class detection, exploit chains, or PoC generation. Specialist “work” is supplied by external sessions via the Responses adapter.
