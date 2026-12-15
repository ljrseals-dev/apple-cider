"""Bounded Codex CLI transport for Apple Cider specialist work orders.

The adapter transports typed prompts; it does not decide whether a delivery is
verified. Build runners select a sandbox and validate the specialist envelope.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any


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
    def __init__(self, provider: ResponsesProvider, codex_binary: str = "codex"):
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
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content.strip() + "\n")

    @staticmethod
    def _extract_agent_message(stdout: str) -> str:
        messages: list[str] = []
        for line in stdout.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            item = event.get("item", {})
            if (
                event.get("type") == "item.completed"
                and item.get("type") == "agent_message"
                and isinstance(item.get("text"), str)
            ):
                messages.append(item["text"])
        if messages:
            return messages[-1]
        # Test doubles and compatible runners may return a single JSON object.
        try:
            value = json.loads(stdout)
        except json.JSONDecodeError as exc:
            raise ValueError("Codex returned no structured agent_message") from exc
        if isinstance(value, dict):
            return json.dumps(value)
        raise ValueError("Codex returned an unexpected output envelope")

    def dispatch_specialist(
        self,
        specialist: str,
        work_order: dict[str, Any],
        workspace: str,
        dry_run: bool = True,
        sandbox_mode: str = "read-only",
        timeout_seconds: int = 1800,
    ) -> dict[str, Any]:
        if sandbox_mode not in {"read-only", "workspace-write"}:
            raise ValueError("unsupported Codex sandbox mode")
        prompt = work_order.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            prompt = (
                "Execute the bounded specialist work order below. Return a single "
                "JSON object as your final answer.\n"
                + json.dumps(
                    {"specialist": specialist, "work_order": work_order},
                    sort_keys=True,
                )
            )
        if dry_run:
            return {
                "specialist": specialist,
                "wo_id": work_order.get("wo_id"),
                "accepted": False,
                "evidence_refs": [],
                "reproducer": None,
                "note": "dry_run — no external session executed",
            }

        binary = shutil.which(self.codex_binary)
        if binary is None:
            raise FileNotFoundError(f"Codex CLI not found: {self.codex_binary}")
        env = os.environ.copy()
        env["APPLE_CIDER_TRANSPORT"] = "app-server"
        command = [
            binary,
            "exec",
            "--json",
            "--cd",
            os.path.abspath(workspace),
            "--sandbox",
            sandbox_mode,
            "--ask-for-approval",
            "never",
            prompt,
        ]
        try:
            proc = subprocess.run(
                command,
                capture_output=True,
                text=True,
                env=env,
                timeout=timeout_seconds,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(
                f"Codex specialist timed out after {timeout_seconds}s"
            ) from exc
        if proc.returncode != 0:
            raise RuntimeError(
                f"Codex specialist failed with exit {proc.returncode}: "
                f"{proc.stderr[-4000:]}"
            )
        message = self._extract_agent_message(proc.stdout)
        try:
            delivery = json.loads(message)
        except json.JSONDecodeError as exc:
            raise ValueError(
                "specialist final message must be a JSON object"
            ) from exc
        if not isinstance(delivery, dict):
            raise ValueError("specialist delivery must be a JSON object")
        delivery.setdefault("specialist", specialist)
        delivery.setdefault("wo_id", work_order.get("wo_id"))
        delivery["transport"] = "codex-cli"
        delivery["exit_code"] = proc.returncode
        delivery["stderr"] = proc.stderr[-4000:]
        return delivery
