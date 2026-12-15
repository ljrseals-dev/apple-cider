# Apple Cider bounded runner

## Execution model

The CLI supports two modes:

- Legacy conductor planning via a positional goal.
- One explicitly supplied JSON work order via `--work-order-file`.

Dry-run is the default. A real Codex process is started only when the operator
passes `--execute`. Code-writing work should use `--sandbox-mode workspace-write`
only in a clean, dedicated feature-branch checkout.

## Provider configuration

Set these environment variables in the execution environment:

- `APPLE_CIDER_BASE_URL`: absolute HTTP(S) Responses API-compatible endpoint.
- `APPLE_CIDER_MODEL`: model identifier accepted by the configured endpoint.
- `APPLE_CIDER_MODEL_API_KEY`: provider credential, unless the provider is
  configured without an environment-key requirement.
- `CODEX_BIN`: optional path/name override for the Codex CLI.

The runner passes provider settings as per-invocation Codex configuration. It
does not write or overwrite the user's `CODEX_HOME/config.toml` and never stores
credentials in the repository.

## Work-order contract

A work-order JSON object must include:

- `wo_id`, `specialist`, `repository`, `branch`, and `prompt`.
- Non-empty `allowed_paths` and `acceptance_criteria` arrays.
- Optional `expected_head` to pin the exact checkout revision.

Before execution the runner checks:

- The checkout is a Git repository.
- The branch is not `main` or `master`.
- The current branch matches the work order.
- The worktree is clean.
- The origin remote matches the requested repository.
- The optional expected HEAD matches.
- The specialist is registered.
- Allowed paths are repository-relative and contain no parent traversal.

After execution it records changed paths and checks them against the allowed
path patterns. This is a post-execution scope check: Codex's
`workspace-write` sandbox grants write access to the workspace as a whole,
not individual path prefixes. Out-of-scope output is marked and must not be
accepted or integrated.

## Example

```bash
apple-cider --work-order-file work-order.json \
  --workspace /path/to/City-of-the-Eye

apple-cider --work-order-file work-order.json \
  --workspace /path/to/City-of-the-Eye \
  --execute --sandbox-mode workspace-write
```

A returned `DELIVERY_RECEIVED` means the Codex process returned a structured
delivery and the changed paths passed the post-check. It does not mean the
work order was accepted or verified. Independent review, tests, and human
integration remain separate gates.
