# Persistent NORTHSTAR execution

## Scope

The runner turns the Northstar task graph into durable, dependency-gated work orders. It stores task state, attempts, leases, append-only event records, specialist deliveries, review outputs, and SHA-256 evidence in SQLite. The database uses WAL and FULL synchronous mode on disk-backed databases.

The runner never writes firmware, disks, EFI System Partitions, or boot variables. It must operate on an isolated, initially clean Northstar Git checkout on a named feature branch. The first execution pins repository root, branch, and HEAD in the external state database; every specialist session is checked against that pin, and a branch or HEAD change halts the run. It does not change `main`, push branches, or create/merge pull requests.

## Modes

Planning is the default and does not invoke Codex:

```bash
apple-cider-northstar --workspace /absolute/path/to/Northstar
```

This creates the initial baseline work order in `~/.local/state/apple-cider/northstar.sqlite3` and prints the persisted state. The state database is outside the target checkout so specialist sessions cannot overwrite their own execution ledger.

Execution requires an explicit opt-in, a configured Responses API provider, both independent reviewer roles, and an explicit allow-list for at least one engineering specialist:

```bash
export APPLE_CIDER_BASE_URL='https://api.openai.com/v1'
export APPLE_CIDER_MODEL='<model available to this provider>'
read -rs APPLE_CIDER_MODEL_API_KEY
export APPLE_CIDER_MODEL_API_KEY

apple-cider-northstar \
  --workspace /absolute/path/to/Northstar \
  --execute \
  --max-tasks 1 \
  --allow-specialist northstar_repository_architect \
  --allow-specialist review_falsifier \
  --allow-specialist review_attack_validator
```

The key is read from the environment and is never written to the database or provider config. Use `--allow-specialist` again for each additional engineering role you intend to authorize. A stage whose specialist is not explicitly authorized is not scheduled or claimed.

## State and recovery

- Work-order contracts are immutable after insertion.
- Claims are atomic SQLite transactions with worker identity and a bounded lease.
- A process restart recovers expired leases. Attempts are capped (1–10, default 3); exhausted tasks become `blocked`.
- Specialist delivery bytes, reviewer responses, and expert-trace exports are stored as content-addressed evidence with SHA-256 hashes. The Apple Cider EvidenceStore indexes these artifacts in the same durable database.
- A task remains `accepted` until both reviewer roles have returned a verdict for the same attempt.
- A process restart resumes any missing review role from the persisted specialist-delivery evidence.
- The built-in falsification and attack-validator preflights check evidence references, hashes, changed-path scope, and symlink escapes before the separate Codex review sessions run. Both reviewer sessions must PASS for the same attempt before `verified`; any FAIL causes bounded rework or `blocked` at the attempt limit.
- Dependent stages are not created until their prerequisite stage is `verified`.

## Codex execution boundary

The adapter uses `codex exec` with `--cd`, `--ignore-user-config`, `--sandbox workspace-write`, `--ask-for-approval never`, an explicit model, and a named Responses API provider. The runner rejects a project `.codex/config.toml` that declares MCP servers. The Codex CLI options and sandbox behavior follow the published command reference. <https://learn.chatgpt.com/docs/cli/reference> This is unattended local execution; only use it inside a disposable/isolated checkout. Review the target repository's Codex project configuration and MCP server declarations before trusting the workspace: project-defined MCP servers can have capabilities outside the shell sandbox. The runner does not automatically certify those project integrations as safe.

The provider must implement the OpenAI Responses API. The configured base URL is the API root (not a `/responses` URL). Codex appends the Responses route.

## Evidence limitations

A specialist's `accepted=true` and a reviewer's `verdict=PASS` are machine-generated claims, not by themselves proof that a command ran or a test passed. The review roles are separate Codex sessions but share the configured provider and repository checkout. They are not cryptographically independent, and the blind-replay role is not yet isolated in a separate clean checkout. Human/CI evidence must still be inspected before merging or calling a Northstar milestone verified.

Host tests, EFI compile/link, QEMU/OVMF, and PureDarwin x86_64/ARM64 remain separate acceptance environments. This runner does not imply any of those tests have run.
