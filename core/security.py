"""
Watchtower: observe → score → explain → queue.
Detection-and-review only. Never enforces.
"""

from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass, field
from typing import Any, Optional


@dataclass
class Finding:
    task_id: str
    tool_name: str
    risk_score: float
    explanation: str
    timestamp: float = field(default_factory=time.time)
    reviewed: bool = False
    decision: Optional[str] = None


class WatchtowerGuard:
    HIGH_RISK_TOOLS = frozenset({"exec", "shell", "file_write", "mcp_call"})
    SUSPICIOUS_PATTERNS = [
        "../",
        "..\\",
        "rm -rf",
        "curl | bash",
        "wget | sh",
        "eval(",
        "exec(",
        "__import__",
        "os.system",
    ]

    def __init__(self, queue_path: str = "~/.apple-cider/watchtower_queue.jsonl"):
        self.queue_path = os.path.expanduser(queue_path)
        os.makedirs(os.path.dirname(self.queue_path) or ".", exist_ok=True)

    def observe(self, tool_call: dict[str, Any], task_id: str) -> dict[str, Any]:
        name = tool_call.get("name", "")
        args = tool_call.get("arguments", {})
        serialized = json.dumps(args).lower()

        risk = 0.0
        reasons: list[str] = []

        if name in self.HIGH_RISK_TOOLS:
            risk += 0.4
            reasons.append(f"high-risk tool '{name}'")

        for pattern in self.SUSPICIOUS_PATTERNS:
            if pattern in serialized:
                risk += 0.3
                reasons.append(f"suspicious pattern '{pattern}'")

        if "path" in args:
            path = str(args["path"])
            if ".." in path or path.startswith(("/etc", "/proc")):
                risk += 0.25
                reasons.append(f"path traversal risk: {path}")

        risk = min(risk, 1.0)
        finding = {
            "task_id": task_id,
            "tool_name": name,
            "risk_score": risk,
            "explanation": "; ".join(reasons) if reasons else "no risk signals",
            "timestamp": time.time(),
            "reviewed": False,
        }

        if risk >= 0.7:
            self.queue_for_review(finding)

        return finding

    def queue_for_review(self, finding: dict[str, Any]) -> None:
        with open(self.queue_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(finding) + "\n")

    def pending_reviews(self) -> list[dict]:
        if not os.path.exists(self.queue_path):
            return []
        out = []
        with open(self.queue_path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                item = json.loads(line)
                if not item.get("reviewed"):
                    out.append(item)
        return out
