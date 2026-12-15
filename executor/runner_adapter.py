"""Drop-in replacement for CodexAdapter that runs the in-repo ModelRunner (no external `codex` binary)."""

from __future__ import annotations

from typing import Any, Optional

from .responses_client import ResponsesClient
from .runner import ModelRunner, RunLimits
from .sandbox import Sandbox


class RunnerAdapter:
    def __init__(self, client: ResponsesClient, trace: Any, evidence: Any, scope: Any,
                 watchtower: Optional[Any] = None, limits: Optional[RunLimits] = None,
                 allow_exec: bool = False, allowed_executables: Optional[list] = None):
        """Purpose: configure the adapter. In: client, ExpertTrace, EvidenceStore, Scope (read_roots used),
        optional Watchtower, limits, exec policy. Out: adapter usable as AppleCiderKernel's `adapter`."""
        self.client, self.trace, self.evidence, self.scope = client, trace, evidence, scope
        self.watchtower, self.limits = watchtower, limits
        self.allow_exec, self.allowed_executables = allow_exec, allowed_executables

    def dispatch_specialist(self, specialist: str, work_order: dict, workspace: str, dry_run: bool = True) -> dict:
        """Purpose: same contract as CodexAdapter.dispatch_specialist. In: specialist, work order dict,
        workspace dir, dry_run. Out: delivery envelope WITHOUT the model's final text or reasoning
        (conductor must not receive them); the text lives in evidence."""
        wo_id = work_order.get("wo_id")
        if dry_run:
            return {"specialist": specialist, "wo_id": wo_id, "accepted": False, "evidence_refs": [],
                    "reproducer": None, "note": "dry_run — no model session executed"}
        sandbox = Sandbox(workspace, read_roots=self.scope.read_roots, allow_exec=self.allow_exec,
                          allowed_executables=self.allowed_executables)
        runner = ModelRunner(self.client, sandbox, self.trace, self.evidence, self.watchtower, self.limits)
        task = f"Goal: {work_order.get('goal', '')}\nStage: {work_order.get('stage', '')}\nWork order: {wo_id}"
        result = runner.run(wo_id or "wo-unknown", specialist, task)
        result.pop("final_message", None)
        return result
