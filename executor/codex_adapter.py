"""Bounded Codex CLI transport for Apple Cider specialist work orders.

The adapter transports typed prompts; it does not decide whether a delivery is
accepted or verified. Project scope and repository identity are checked by the
runner before this adapter is called.
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


@dataclass
class ResponsesProvider:
    protocol: str = "responses"
    base_url: str = ""
    model: str = ""
    api_key_env: str | None = "APPLE_CIDER_MODEL_API_KEY"

    def __post_init__(self) -> None:
        if self.protocol != "responses":
            raise ValueError("protocol must be 'responses'")
        if self.base_url:
            parsed = urlparse(self.base_url)
            if parsed.scheme not in {"http", "https"} or not parsed.netloc:
                raise ValueError("base_url must be an absolute HTTP(S) URL")


class CodexAdapter:
    def __init__(self, provider: ResponsesProvider, codex_binary: str = "codex"):
        self.provider = provider
        self.codex_binary = codex_binary

    @staticmethod
    def _toml_string(value: str) -> str:
        # JSON string escaping is compatible with TOML basic strings.
        return json.dumps(value)

    def build_config_toml(self, path: str) -> None:
        """Write an explicit Codex provider config for managed deployments."""
        content = (
            "model = " + self._toml_string(self.provider.model) + "\\n"
            "model_provider = \"apple_cider\"\\n\\n"
            "[model_providers.apple_cider]\\n"
            "name = \"Apple Cider Responses provider\"\\n"
            "base_url = " + self._toml_string(self.provider.base_url) + "\\n"
            "wire_api = \"responses\"\\n"
        )
        if self.provider.api_key_env:
            content += "env_key = " + self._toml_string(self.provider.api_key_env) + "\\n"
        with open(path, "w", encoding="utf-8") as handle:
            handle.write(content)

    def _provider_config(self) -> list[str]:
        if not self.provider.base_url or not self.provider.model:
            raise ValueError(
                "execution requires APPLE_CIDER_BASE_URL and APPLE_CIDER_MODEL "
                "or explicit provider configuration"
            )
        config = [
            "model_provider=apple_cider",
            "model_providers.apple_cider.name="
            + self._toml_string("Apple Cider Responses provider"),
            "model_providers.apple_cider.base_url="
            + self._toml_string(self.provider.base_url),
            "model_providers.apple_cider.wire_api="
            + self._toml_string("responses"),
        ]
        if self.provider.api_key_env:
            if not os.environ.get(self.provider.api_key_env):
                raise EnvironmentError(
                    f"required provider credential environment variable is unset: "
                    f"{self.provider.api_key_env}"
                )
            config.append(
                "model_providers.apple_cider.env_key="
                + self._toml_string(self.provider.api_key_env)
            )
        return config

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
        if timeout_seconds < 1:
            raise ValueError("timeout_seconds must be positive")
        if dry_run:
            return {
                "specialist": specialist,
                "wo_id": work_order.get("wo_id"),
                "accepted": False,
                "evidence_refs": [],
                "reproducer": None,
                "transport": "codex-cli",
                "state": "NOT_EXECUTED",
                "note": "dry-run: no external Codex process was started",
            }

        binary = shutil.which(self.codex_binary)
        if binary is None:
            raise FileNotFoundError(f"Codex CLI not found: {self.codex_binary}")
        task_text = work_order.get("prompt")
        if not isinstance(task_text, str) or not task_text.strip():
            task_text = "Execute the bounded specialist work order."
        prompt = (
            task_text
            + "\\n\\nWork-order contract (authoritative):\\n"
            + json.dumps(
                {"specialist": specialist, "work_order": work_order},
                sort_keys=True,
            )
            + "\\nReturn one JSON object as your final answer. Do not merge, push, "
            "or modify main."
        )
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
        ]
        for setting in self._provider_config():
            command.extend(["--config", setting])
        command.extend(["--model", self.provider.model, prompt])
        env = os.environ.copy()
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
