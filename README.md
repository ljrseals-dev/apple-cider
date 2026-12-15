# apple-cider

**Conductor + specialist work-order harness** for authorized, isolated agent runs.

Hybrid architecture drawn from two design prompts:

- **Topology**: 1 conductor issues typed work orders to a registry of specialists. Only review roles may mark a work order verified. Dual independent falsification gates (adversarial review + clean-room blind replay).
- **Memory & skills**: Pinecone-backed durable memory (content-hash IDs, near-dupe detection, soft deletes, token budgets) + progressive-disclosure skills registry.
- **Observation**: Watchtower-style observe → score → explain → queue (never auto-enforce).
- **Provider**: OpenAI-compatible Responses API only (`wire_api = "responses"`). Model-agnostic.

This repository implements **orchestration, evidence, state, review gates, and memory**. It deliberately contains **no** vulnerability-class detection logic, exploit-chain construction, PoC content, or target-specific auditing heuristics.

## License

Apache-2.0

## Quick start (local, no network required for core tests)

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest -q
```

## Layout

```
apple-cider/
├── orchestration/     # conductor, work orders, registry, scope, scheduler
├── evidence/          # append-only content-addressed store
├── review/            # falsifier + attack_validator gates
├── trace/             # expert-trace/v1
├── core/              # Pinecone memory, skills, watchtower
├── executor/          # Responses-API adapter
├── entrypoints/       # CLI + FastAPI
├── config/            # plumb.json-style workspace config
├── tests/
└── docs/
```

## Design invariants (non-negotiable)

1. Conductor never performs research work and never receives full specialist reasoning traces.
2. Only `review_falsifier` / `review_attack_validator` may transition a work order to `VERIFIED`.
3. Both falsification paths must return `PASS` before verification is allowed.
4. Evidence is append-only and content-addressed (SHA-256).
5. Scope is an explicit allow-list; expansion requires a new declaration.
6. Zero telemetry.

## Status

v0.1.0 — orchestration kernel + unit tests. Specialist “work” is supplied by external sessions via the Responses adapter and is outside this package.

## Persistent NORTHSTAR execution

A durable, dependency-gated runner is available as `apple-cider-northstar`. Planning is the default; external Codex sessions require explicit `--execute`, per-specialist allow-lists, a configured Responses provider, and an isolated clean feature-branch checkout. SQLite stores work-order state, leases, append-only evidence, and dual review verdicts. See [docs/NORTHSTAR-PERSISTENT-EXECUTION.md](docs/NORTHSTAR-PERSISTENT-EXECUTION.md) for setup and safety boundaries.
