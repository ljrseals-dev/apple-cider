"""Codex CLI adapter using the documented non-interactive Responses API path."""
from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse


@dataclass
class ResponsesProvider:
    protocol: str = "responses"
    base_url: str = ""
    model: str = ""
    api_key_env: str = "APPLE_CIDER_MODEL_API_KEY"

    def __post_init__(self) -> None:
        if self.protocol != "responses":
            raise ValueError("protocol must be 'responses'")
        if not self.base_url and not self.model:
            return
        if not self.base_url or not self.model:
            raise ValueError("provider base_url and model must be supplied together")
        parsed = urlparse(self.base_url)
        local_http = parsed.scheme == "http" and parsed.hostname in {"localhost", "127.0.0.1", "::1"}
        if parsed.scheme != "https" and not local_http:
            raise ValueError("provider URL must use HTTPS (HTTP is allowed only for loopback)")
        if not parsed.netloc or parsed.username or parsed.password or parsed.query or parsed.fragment or any(ch in self.base_url for ch in ('"', "'", "\n", "\r", "\\")):
            raise ValueError("provider base_url must be a clean API root URL")
        if parsed.hostname in {"example.com", "api.example.com"}:
            raise ValueError("placeholder provider endpoints are forbidden")
        if self.model.strip().lower() in {"placeholder", "your-model", "model-name"}:
            raise ValueError("placeholder model identifiers are forbidden")
        if any(ch in self.model for ch in ("\n", "\r", '"')):
            raise ValueError("model identifier contains invalid characters")
        if self.api_key_env != "APPLE_CIDER_MODEL_API_KEY":
            raise ValueError("only the documented Apple Cider API-key environment variable is accepted")


class CodexAdapter:
    def __init__(self, provider: ResponsesProvider, codex_binary: str = "codex", timeout: int = 1800):
        self.provider = provider
        self.codex_binary = codex_binary
        self.timeout = timeout

    def build_config_toml(self, path: str) -> None:
        if not self.provider.base_url or not self.provider.model:
            raise ValueError("provider base_url and model are required to build Codex config")
        # The secret value is never written; Codex reads it from env_key.
        content = (
            f'model = "{self.provider.model}"\n'
            'model_provider = "apple_cider"\n\n'
            '[model_providers.apple_cider]\n'
            'name = "Apple Cider Responses provider"\n'
            f'base_url = "{self.provider.base_url}"\n'
            f'env_key = "{self.provider.api_key_env}"\n'
            'wire_api = "responses"\n'
        )
        with open(path, "w", encoding="utf-8") as stream:
            stream.write(content)

    def dispatch_specialist(self, specialist: str, work_order: dict[str, Any],
                            workspace: str, dry_run: bool = True) -> dict[str, Any]:
        if dry_run:
            return {"specialist": specialist, "wo_id": work_order.get("wo_id"),
                    "accepted": False, "evidence_refs": [], "note": "dry_run — no external session executed"}
        if not self.provider.base_url or not self.provider.model:
            return {"specialist": specialist, "error": "execution requires an explicit provider base_url and model"}

        api_key = os.environ.get(self.provider.api_key_env, "")
        if not api_key:
            return {"specialist": specialist, "error": f"missing required environment variable {self.provider.api_key_env}"}
        prompt = json.dumps({"specialist": specialist, "work_order": work_order}, ensure_ascii=False)
        env = {
            key: os.environ[key]
            for key in ("PATH", "HOME", "LANG", "LC_ALL", "TERM", "TMPDIR", "TMP", "TEMP", "SYSTEMROOT")
            if key in os.environ
        }
        env[self.provider.api_key_env] = api_key
        cmd = [
            self.codex_binary, "exec", "--cd", workspace, "--ignore-user-config",
            "--sandbox", "workspace-write", "--ask-for-approval", "never",
            "--color", "never", "--model", self.provider.model,
            "--config", "model_provider=apple_cider",
            "--config", 'model_providers.apple_cider.name="Apple Cider Responses provider"',
            "--config", f'model_providers.apple_cider.base_url="{self.provider.base_url}"',
            "--config", f'model_providers.apple_cider.env_key="{self.provider.api_key_env}"',
            "--config", 'model_providers.apple_cider.wire_api="responses"',
            "-",
        ]
        try:
            with tempfile.TemporaryDirectory(prefix="apple-cider-codex-home-") as codex_home:
                isolated_env = dict(env)
                isolated_env["CODEX_HOME"] = codex_home
                proc = subprocess.run(cmd, input=prompt, capture_output=True, text=True, env=isolated_env,
                                      timeout=self.timeout, check=False)
        except subprocess.TimeoutExpired:
            return {"specialist": specialist, "error": f"Codex execution timed out after {self.timeout}s"}
        except OSError as exc:
            return {"specialist": specialist, "error": f"unable to start Codex executable: {exc}"}
        if proc.returncode != 0:
            return {"specialist": specialist, "error": proc.stderr[-12000:],
                    "exit_code": proc.returncode}
        try:
            result = json.loads(proc.stdout)
        except json.JSONDecodeError:
            return {"specialist": specialist, "error": "Codex final response was not valid JSON",
                    "stdout": proc.stdout[-12000:], "stderr": proc.stderr[-4000:]}
        if not isinstance(result, dict):
            return {"specialist": specialist, "error": "Codex final response must be a JSON object"}
        result.setdefault("specialist", specialist)
        result.setdefault("wo_id", work_order.get("wo_id"))
        return result
