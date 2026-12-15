# Apple Cider ↔ Coding-agent runner bridge

Apple Cider remains the conductor and evidence/review system. The separate
`ljrseals-dev/Coding-agent` repository remains the C++20 execution runner.
This bridge launches its `cma` executable as a subprocess; it does not merge,
vendor, or modify Coding-agent.

## Configure

Build Coding-agent locally and make its `cma` executable available on PATH:

```sh
cd Coding-agent
make
export CMA_LOCAL_BASE=http://127.0.0.1:8080
export CMA_LOCAL_MODEL=qwen2.5-coder
```

Start a local OpenAI-compatible model server separately. Apple Cider does not
download model weights or start a model server.

## Run a team

```python
from executor.coding_agent_adapter import CodingAgentAdapter, CodingAgentConfig

runner = CodingAgentAdapter(CodingAgentConfig(
    binary="cma",
    backend="local",
    model="qwen2.5-coder",
    local_url="http://127.0.0.1:8080",
))
result = runner.run_team(
    "Add the requested feature and tests",
    workspace="/path/to/authorized/git/repository",
)
```

Research and Builder start concurrently. Builder uses Coding-agent's isolated
Git worktree by default; it does not commit or alter the original checkout.
Critic starts only after Builder succeeds and reviews that exact worktree.
Research and Critic use Coding-agent's read-only modes. The returned objects
include bounded stdout/stderr, exit status, worktree and branch when available.

## Safety and limitations

- The adapter uses argument arrays with `shell=False`; it never interpolates a
  shell command.
- Builder isolation depends on Coding-agent's `cma run --isolate` Git worktree
  implementation and requires the workspace to be a Git repository.
- Coding-agent's command policy is not an OS sandbox. Use a disposable
  container/VM for untrusted work.
- The adapter does not pass credentials as command-line arguments. Provider
  configuration is inherited from the runner process environment; keep secrets
  scoped to that process and use local inference where possible.
- No provider request is made in dry-run mode. A live run requires a built
  `cma` executable and a reachable local model server (or explicitly configured
  provider).
- The bridge does not mark work orders VERIFIED. Apple Cider's independent
  review/falsification gates remain authoritative.
