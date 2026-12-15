# NORTHSTAR build runner

Apple Cider exposes `apple-cider-northstar`, a guarded entry point that uses
its existing `CodingAgentAdapter` Research / Builder / Critic team against
the user's separate `ljrseals-dev/Northstar` checkout.

## Local prerequisites

- A clean Git checkout of `ljrseals-dev/Northstar`.
- The independent Coding-agent repository built so its `cma` executable is
  available on PATH.
- A user-started local OpenAI-compatible inference server. Apple Cider does
  not download weights or start a model server.

## Dry-run (default)

```sh
apple-cider-northstar --workspace ../Northstar
```

This validates the exact `origin` remote, clean checkout, branch and HEAD,
then prints the Research / Builder / Critic dry-run plan. It launches no model.

## Execute

```sh
CMA_LOCAL_BASE=http://127.0.0.1:8080 \
CMA_LOCAL_MODEL=qwen2.5-coder \
apple-cider-northstar --workspace ../Northstar --execute
```

Builder runs in Coding-agent's isolated Git worktree. Research reads the
original checkout; Critic reviews the Builder's worktree after Builder exits.
The command never applies the patch, commits, merges, or deploys. Review the
reported isolated branch and diff separately before any integration.

The default goal is deliberately host-only: `make clean`, `make all`,
`make test`. The task prompt explicitly instructs agents not to install packages,
fetch dependencies, access the network, modify upstream sources, touch firmware,
ESP or disks, change boot configuration, or make unsupported PureDarwin/EFI claims.
These are agent instructions, not OS-enforced restrictions; use a disposable
container/VM with network and device access disabled. A missing compiler or other
prerequisite is reported as a blocker rather than silently installed. The result
includes SHA-256 hashes of captured role-result envelopes; output caps mean those
hashes do not cover uncaptured process output.

## Important boundary

Coding-agent's command policy is not an OS sandbox. Use a disposable container
or VM for live agent execution. This integration does not provide an execution
environment, model server, or CI result by itself. Its offline unit tests must
pass before relying on the entry point.
