"""Minimal Responses-API client (stdlib only). Stateless: caller resends the full input each turn."""

from __future__ import annotations

import json
import os
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Callable, Mapping, Optional

from .codex_adapter import ResponsesProvider

# (url, headers, body, timeout_s) -> (http_status, response_bytes)
Transport = Callable[[str, dict, bytes, float], "tuple[int, bytes]"]

_LOOPBACK = {"127.0.0.1", "localhost", "::1"}


class ProviderError(RuntimeError):
    """Provider/transport failure. Messages never contain the API key."""


def urllib_transport(url: str, headers: dict, body: bytes, timeout: float) -> "tuple[int, bytes]":
    """Purpose: default HTTP POST. In: url, headers, body, timeout. Out: (status, body bytes)."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310 (scheme checked by caller)
            return resp.status, resp.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (urllib.error.URLError, TimeoutError, OSError) as e:
        raise ProviderError(f"transport failure: {type(e).__name__}") from None


class ResponsesClient:
    def __init__(
        self,
        provider: ResponsesProvider,
        transport: Optional[Transport] = None,
        timeout: float = 120.0,
        environ: Optional[Mapping[str, str]] = None,
    ):
        """Purpose: bind provider config. In: provider, optional transport/environ (for tests).
        Out: client. Raises ValueError if base_url is plaintext http to a non-loopback host."""
        url = urllib.parse.urlparse(provider.base_url)
        if url.scheme == "https" or (url.scheme == "http" and url.hostname in _LOOPBACK):
            pass
        else:
            raise ValueError("base_url must be https (http allowed only for loopback)")
        self.provider = provider
        self.transport = transport or urllib_transport
        self.timeout = timeout
        self.environ = os.environ if environ is None else environ

    def create(self, input_items: list, tools: list, instructions: Optional[str] = None) -> dict[str, Any]:
        """Purpose: one POST /responses call. In: full input list, tool schemas, instructions.
        Out: parsed response dict. Raises ProviderError on HTTP/format/API errors."""
        key = self.environ.get(self.provider.api_key_env, "")
        if not key:
            raise ProviderError(f"environment variable {self.provider.api_key_env} is not set")
        payload: dict[str, Any] = {"model": self.provider.model, "input": input_items, "tools": tools}
        if instructions:
            payload["instructions"] = instructions
        headers = {"Content-Type": "application/json", "Authorization": f"Bearer {key}"}
        url = self.provider.base_url.rstrip("/") + "/responses"
        status, raw = self.transport(url, headers, json.dumps(payload).encode(), self.timeout)
        try:
            data = json.loads(raw)
        except ValueError:
            raise ProviderError(f"HTTP {status}: non-JSON response") from None
        if status >= 400 or (isinstance(data, dict) and data.get("error")):
            err = data.get("error") if isinstance(data, dict) else None
            msg = err.get("message") if isinstance(err, dict) else str(err)
            raise ProviderError(f"HTTP {status}: {str(msg)[:300]}".replace(key, "***"))
        if not isinstance(data, dict) or not isinstance(data.get("output"), list):
            raise ProviderError("response has no 'output' list")
        return data
