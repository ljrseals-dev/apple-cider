"""Codex-style agent loop: model -> tool calls -> sandbox -> results -> model, until a final message.

Stateless Responses usage: the full item list (including model output items) is resent each turn.
Not yet exercised against a live provider (tests use a scripted transport).
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from typing import Any, Callable, Optional

from .responses_client import ProviderError, ResponsesClient
from .sandbox import TOOL_SCHEMAS, Sandbox

DEFAULT_INSTRUCTIONS = (
    "You are a specialist working inside a sandboxed workspace. Use the provided tools to inspect and "
    "modify files and, if enabled, run commands. Tool errors are final: do not try to bypass the sandbox. "
    "When finished, reply with a concise delivery summary and no further tool calls."
)
_WATCH_NAME = {"run_command": "exec", "write_file": "file_write"}  # map to Watchtower's tool vocabulary


@dataclass
class RunLimits:
    max_turns: int = 20
    max_tool_calls: int = 100
    wall_clock_s: float = 900.0


def _preview(s: str, n: int = 2000) -> str:
    """Purpose: bound text stored in traces. In: s, n. Out: s cut to n chars."""
    return s if len(s) <= n else s[:n] + "...[cut]"


class ModelRunner:
    def __init__(
        self,
        client: ResponsesClient,
        sandbox: Sandbox,
        trace: Any,
        evidence: Any,
        watchtower: Optional[Any] = None,
        limits: Optional[RunLimits] = None,
        instructions: str = DEFAULT_INSTRUCTIONS,
        clock: Callable[[], float] = time.monotonic,
    ):
        """Purpose: wire the loop. In: client, sandbox, ExpertTrace, EvidenceStore, optional Watchtower
        (observe-only), limits, instructions, clock. Out: runner."""
        self.client, self.sandbox, self.trace, self.evidence = client, sandbox, trace, evidence
        self.watchtower, self.limits, self.instructions, self.clock = watchtower, limits or RunLimits(), instructions, clock

    def run(self, wo_id: str, specialist: str, task: str, task_id: str = "adhoc") -> dict[str, Any]:
        """Purpose: execute one agent session. In: work-order id, specialist name, task text, task id.
        Out: result dict {specialist, wo_id, accepted, stop_reason, final_message, evidence_refs,
        turns, tool_calls, reproducer, rejection_reason?}. Never raises for provider/model faults."""
        items: list[Any] = [{"role": "user", "content": task}]
        transcript: list[dict] = []
        deadline = self.clock() + self.limits.wall_clock_s
        calls = turns = 0
        final_text, stop = "", "max_turns"
        while turns < self.limits.max_turns:
            if self.clock() >= deadline:
                stop = "timeout"; break
            turns += 1
            try:
                resp = self.client.create(items, TOOL_SCHEMAS, self.instructions)
            except ProviderError as e:
                self.trace.record("transition", wo_id, specialist, {"event": "provider_error", "error": str(e)})
                stop = "provider_error"; break
            output = resp["output"]
            items.extend(output)
            text_parts, fcalls = [], []
            for it in output:
                t = it.get("type") if isinstance(it, dict) else None
                if t == "function_call":
                    fcalls.append(it)
                elif t == "message":
                    for c in it.get("content") or []:
                        if isinstance(c, dict) and isinstance(c.get("text"), str):
                            text_parts.append(c["text"])
                elif t == "reasoning":
                    self.trace.record("reasoning", wo_id, specialist, {"turn": turns})
            if not fcalls:
                final_text = "\n".join(text_parts).strip()
                stop = "completed" if final_text else "empty_response"
                break
            over = False
            for fc in fcalls:
                if calls >= self.limits.max_tool_calls:
                    over = True; break
                calls += 1
                name, call_id = fc.get("name", ""), fc.get("call_id", "")
                try:
                    args = json.loads(fc.get("arguments") or "{}")
                    if not isinstance(args, dict):
                        raise ValueError
                    ok, out = self.sandbox.execute(name, args)
                except ValueError:
                    args, ok, out = {}, False, "ERROR: arguments must be a JSON object"
                finding = None
                if self.watchtower is not None:
                    finding = self.watchtower.observe(
                        {"name": _WATCH_NAME.get(name, name), "arguments": args}, task_id)
                self.trace.record("tool_call", wo_id, specialist,
                                  {"name": name, "arguments": _preview(json.dumps(args)),
                                   "risk": finding["risk_score"] if finding else None})
                self.trace.record("tool_result", wo_id, specialist, {"name": name, "ok": ok, "result": _preview(out)})
                transcript.append({"turn": turns, "name": name, "arguments": args, "ok": ok, "result": _preview(out, 4000)})
                items.append({"type": "function_call_output", "call_id": call_id, "output": out})
            if over:
                stop = "max_tool_calls"; break
        refs: list[str] = []
        if transcript or final_text:
            blob = json.dumps({"wo_id": wo_id, "stop_reason": stop, "transcript": transcript}, sort_keys=True).encode()
            refs.append(self.evidence.ingest(blob, "model-runner", "run-transcript", f"trace:{wo_id}").evidence_id)
        if final_text:
            refs.append(self.evidence.ingest(final_text.encode(), "model-runner", "final-message", f"trace:{wo_id}").evidence_id)
        result = {
            "specialist": specialist, "wo_id": wo_id, "accepted": stop == "completed",
            "stop_reason": stop, "final_message": final_text, "evidence_refs": refs,
            "turns": turns, "tool_calls": calls, "reproducer": None,
        }
        if stop != "completed":
            result["rejection_reason"] = f"run ended: {stop}"
        self.trace.record("delivery", wo_id, specialist, {"accepted": result["accepted"], "stop_reason": stop})
        return result
