"""Bridge Apple Cider to the independent C++20 Coding-agent runner.

The repositories remain separate. This adapter launches the installed/built `cma`
executable; it never imports or copies Coding-agent implementation code.
"""
from __future__ import annotations

import os
import re
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class CodingAgentConfig:
    binary: str = "cma"
    backend: str = "local"
    model: str | None = None
    local_url: str | None = None
    timeout_seconds: int = 1800
    max_steps: int = 30
    agents_dir: str = "agents"
    skills_dir: str = "skills"
    isolate_builder: bool = True


_ROLE_MODES = {
    "builder": "builder",
    "coding-agent": "builder",
    "coding_agent": "builder",
    "critic": "critic",
    "independent-critic": "critic",
    "independent_critic": "critic",
    "review": "critic",
    "research": "research",
    "researcher": "research",
    "mentor": "training",
    "training": "training",
}
_ATTEMPT = re.compile(r"isolated attempt: worktree=(.+?) branch=(\S+)")


class CodingAgentAdapter:
    """Launch Coding-agent roles as bounded subprocesses.

    Builder runs use Coding-agent's own throwaway git worktree by default.
    Critic and Research modes are read-only according to Coding-agent's mode
    policy. No shell is used to construct or execute the command.
    """

    def __init__(self, config: CodingAgentConfig | None = None):
        self.config = config or CodingAgentConfig()

    def _binary(self) -> str:
        candidate = self.config.binary
        found = shutil.which(candidate)
        if found:
            return found
        path = Path(candidate).expanduser()
        if path.is_file() and os.access(path, os.X_OK):
            return str(path.resolve())
        raise FileNotFoundError(f"Coding-agent executable not found: {candidate}")

    def dispatch_agent(
        self,
        role: str,
        task: str,
        workspace: str,
        *,
        dry_run: bool = False,
        isolate: bool | None = None,
        timeout_seconds: int | None = None,
    ) -> dict[str, Any]:
        mode = _ROLE_MODES.get(role)
        if mode is None:
            raise ValueError(f"unsupported Coding-agent role: {role}")
        if not isinstance(task, str) or not task.strip():
            raise ValueError("task must be a non-empty string")
        root = Path(workspace).expanduser().resolve()
        if not root.is_dir():
            raise ValueError(f"workspace is not a directory: {root}")

        use_isolation = (
            self.config.isolate_builder if isolate is None and mode == "builder"
            else bool(isolate) if isolate is not None else False
        )
        if use_isolation and mode != "builder":
            raise ValueError("git worktree isolation is supported only for Builder mode")

        base = {
            "role": role,
            "mode": mode,
            "workspace": str(root),
            "accepted": False,
            "exit_code": None,
            "worktree": None,
            "branch": None,
            "stdout": "",
            "stderr": "",
        }
        if dry_run:
            return {**base, "stop_reason": "dry_run", "note": "no Coding-agent process launched"}

        command = [
            self._binary(), "run", "--mode", mode, "--task", task,
            "--workdir", str(root), "--max-steps", str(self.config.max_steps),
            "--agents", self.config.agents_dir, "--skills", self.config.skills_dir,
            "--backend", self.config.backend,
        ]
        if self.config.model:
            command.extend(["--model", self.config.model])
        if self.config.local_url and self.config.backend == "local":
            command.extend(["--local-url", self.config.local_url])
        if use_isolation:
            command.append("--isolate")

        timeout = timeout_seconds or self.config.timeout_seconds
        try:
            proc = subprocess.run(
                command,
                cwd=str(root),
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
                shell=False,
            )
        except subprocess.TimeoutExpired as exc:
            return {
                **base,
                "stop_reason": "timeout",
                "rejection_reason": f"Coding-agent timed out after {timeout}s",
                "stdout": (exc.stdout or "")[-12000:] if isinstance(exc.stdout, str) else "",
                "stderr": (exc.stderr or "")[-4000:] if isinstance(exc.stderr, str) else "",
            }

        stdout, stderr = proc.stdout[-20000:], proc.stderr[-8000:]
        match = _ATTEMPT.search(stdout)
        worktree = str(Path(match.group(1)).expanduser().resolve()) if match else None
        branch = match.group(2) if match else None
        accepted = proc.returncode == 0 and "BLOCKED:" not in stdout
        return {
            **base,
            "accepted": accepted,
            "exit_code": proc.returncode,
            "stop_reason": "completed" if accepted else "runner_failed",
            "rejection_reason": None if accepted else f"Coding-agent exited {proc.returncode}",
            "worktree": worktree,
            "branch": branch,
            "stdout": stdout,
            "stderr": stderr,
        }

    def run_team(self, goal: str, workspace: str, *, dry_run: bool = False) -> dict[str, Any]:
        """Run Research and Builder concurrently, then Critic on Builder's worktree.

        Critic is deliberately not run against the original checkout: it must
        inspect the exact isolated tree produced by Builder.
        """
        if not isinstance(goal, str) or not goal.strip():
            raise ValueError("goal must be a non-empty string")
        root = str(Path(workspace).expanduser().resolve())
        with ThreadPoolExecutor(max_workers=2) as pool:
            research_future = pool.submit(
                self.dispatch_agent, "research",
                "Research this goal without modifying files. Gather relevant repository "
                "facts and report uncertainties.\nGoal: " + goal,
                root, dry_run=dry_run,
            )
            builder_future = pool.submit(
                self.dispatch_agent, "builder",
                "Implement the requested goal in this repository. Read before modifying, "
                "make a small verified change, and run relevant tests. Do not commit.\nGoal: " + goal,
                root, dry_run=dry_run,
            )
            research = research_future.result()
            builder = builder_future.result()

        critic: dict[str, Any]
        if dry_run:
            critic = self.dispatch_agent(
                "critic", "Independently review the Builder's proposed changes and test evidence.",
                root, dry_run=True,
            )
        elif builder.get("accepted") and builder.get("worktree"):
            critic = self.dispatch_agent(
                "critic",
                "Independently inspect the Builder's changes in this isolated worktree. "
                "Read the diff, rerun relevant tests, and report evidence-backed findings only.",
                builder["worktree"],
                dry_run=False,
            )
        else:
            critic = {
                "role": "critic", "mode": "critic", "accepted": False,
                "stop_reason": "skipped",
                "rejection_reason": "Builder did not produce an accepted isolated worktree",
            }
        return {"research": research, "builder": builder, "critic": critic}
