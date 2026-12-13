"""
Responses-API adapter.
Requires protocol == "responses". Chat Completions endpoints are rejected.
Specialist work is executed externally; this module only transports envelopes.
"""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from typing import Any, Optional


@dataclass
class ResponsesProvider:
    protocol: str = "responses"
    base_url: str = ""
    model: str = ""
    api_key_env: str = "APPLE_CIDER_MODEL_API_KEY"

    def __post_init__(self) -> None:
        if self.protocol != "responses":
            raise ValueError("protocol must be 'responses'")


class CodexAdapter:
    def __init__(
        self,
        provider: ResponsesProvider,
        codex_binary: str = "codex",
    ):
        self.provider = provider
        self.codex_binary = codex_binary

    def build_config_toml(self, path: str) -> None:
        content = f"""
[model_providers.apple_cider]
name = "apple-cider Responses provider"
base_url = "{self.provider.base_url}"
env_key = "{self.provider.api_key_env}"
wire_api = "responses"

model = "{self.provider.model}"
model_provider = "apple_cider"
"""
        with open(path, "w", encoding="utf-8") as f:
            f.write(content.strip() + "\n")

    def dispatch_specialist(
        self,
        specialist: str,
        work_order: dict[str, Any],
        workspace: str,
        dry_run: bool = True,
    ) -> dict[str, Any]:
        """
        Dispatch one specialist session.
        When dry_run=True (default for unit tests) returns a structural envelope
        without invoking an external process.
        """
        if dry_run:
            return {
                "specialist": specialist,
                "wo_id": work_order.get("wo_id"),
                "accepted": False,
                "evidence_refs": [],
                "reproducer": None,
                "note": "dry_run — no external session executed",
            }

        env = os.environ.copy()
        env["APPLE_CIDER_TRANSPORT"] = "app-server"
        cmd = [
            self.codex_binary,
            "exec",
            "--workspace",
            workspace,
            "--json",
            json.dumps({"specialist": specialist, "work_order": work_order}),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, env=env, timeout=600)
        if proc.returncode != 0:
            return {"error": proc.stderr, "specialist": specialist}
        return json.loads(proc.stdout)
