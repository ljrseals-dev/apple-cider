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

## Model runner (Codex-style, in-repo)

`apple-cider-run` runs one agent session without the external `codex` binary: it calls a Responses-API
model, executes its tool calls (`list_dir`, `read_file`, `write_file`, `run_command`) in a sandbox, and records
`expert-trace/v1` events and content-addressed evidence.

```bash
export APPLE_CIDER_MODEL_API_KEY=...
apple-cider-run "add a README section" --config config/plumb.json --workspace ./proj      # exec OFF
apple-cider-run "run the tests" --config config/plumb.json --workspace ./proj --allow-exec --allow-executable python3
```

`executor/runner_adapter.py` (`RunnerAdapter`) is a drop-in for `CodexAdapter` in `AppleCiderKernel`. Safety: writes only inside the workspace; reads also in `research.read_roots` (symlink-resolved); no shell;
scrubbed environment (API key never reaches commands); timeouts, output caps, turn/tool/wall-clock limits;
https required (http only on loopback); Watchtower observes but never enforces. **This is policy, not OS
isolation** — a permitted command can still touch anything the user can; use a container/VM for that.
Status: tested offline with a scripted provider and a loopback HTTP server; NOT tested against a live provider.

## Coding-agent multi-agent runner

Apple Cider can also launch the separate `ljrseals-dev/Coding-agent` C++20 runner through
`CodingAgentAdapter`. The repositories remain separate: Apple Cider coordinates; Coding-agent
executes the Builder, Critic, Research, and Mentor roles.

Build Coding-agent and configure a local OpenAI-compatible model server:

```bash
# In the separate Coding-agent checkout:
make
export CMA_LOCAL_BASE=http://127.0.0.1:8080
export CMA_LOCAL_MODEL=qwen2.5-coder
```

Run the team from an authorized Git workspace:

```bash
apple-cider-agents "Implement the requested feature and tests" --workspace ./project
apple-cider-agents "Implement the requested feature and tests" --workspace ./project --execute
```

Without `--execute`, the command is dry-run only. In execution mode, Research and Builder
start concurrently. Builder uses Coding-agent's isolated Git worktree by default. Critic
runs afterward against that exact worktree and cannot write. The bridge does not auto-apply
the Builder's patch, commit, or mark Apple Cider work orders VERIFIED. See
[`docs/CODING_AGENT_BRIDGE.md`](docs/CODING_AGENT_BRIDGE.md) for configuration and limits.

## NORTHSTAR host build runner

Apple Cider includes a guarded `apple-cider-northstar` entry point for the
separate `ljrseals-dev/Northstar` repository. It preflights the exact Git
remote, requires a clean checkout, records the starting branch and HEAD, and
uses the existing Research / Builder / Critic team. Builder runs in an isolated
Coding-agent worktree; the patch is never automatically applied, committed,
or merged.

```bash
# Dry-run only; no model process is launched.
apple-cider-northstar --workspace ../Northstar

# Explicit execution with a locally running inference server.
CMA_LOCAL_BASE=http://127.0.0.1:8080 \
CMA_LOCAL_MODEL=qwen2.5-coder \
apple-cider-northstar --workspace ../Northstar --execute
```

The default task runs only the NORTHSTAR host build commands `make clean`,
`make all`, and `make test`. Its task prompt instructs agents to avoid firmware,
ESP, disk, boot configuration, upstream PureDarwin/xnu-loader, and unsupported
target claims; these instructions are not OS-enforced. Live Coding-agent execution
still requires a disposable container/VM: the runner's command policy is not an
OS sandbox. Captured role-result envelopes receive SHA-256 hashes. See
`docs/NORTHSTAR_BUILD_RUNNER.md`.

## Layout

```
apple-cider/
├── orchestration/     # conductor, work orders, registry, scope, scheduler
├── evidence/          # append-only content-addressed store
├── review/            # falsifier + attack_validator gates
├── trace/             # expert-trace/v1
├── core/              # Pinecone memory, skills, watchtower
├── executor/          # Responses and Coding-agent adapters
├── entrypoints/       # CLI + FastAPI + agent team launcher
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

v0.1.0 — orchestration kernel + unit tests. Specialist “work” is supplied by external sessions via the Responses adapter or the separate Coding-agent runner.
