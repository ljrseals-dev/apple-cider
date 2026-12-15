"""plumb.json-style config loading (JSON only; stdlib)."""

from __future__ import annotations

import json
from typing import Any, Optional

from executor.codex_adapter import ResponsesProvider
from orchestration.scope import Scope


def load_config(path: str) -> dict[str, Any]:
    """Purpose: read config. In: path. Out: dict. Raises ValueError on unreadable/invalid JSON."""
    try:
        with open(path, encoding="utf-8") as f:
            cfg = json.load(f)
    except (OSError, ValueError) as e:
        raise ValueError(f"cannot load config {path}: {type(e).__name__}") from None
    if not isinstance(cfg, dict):
        raise ValueError("config root must be an object")
    return cfg


def provider_from_config(cfg: dict, name: Optional[str] = None) -> ResponsesProvider:
    """Purpose: build provider. In: cfg, optional provider name (default models.default).
    Out: ResponsesProvider (protocol must be 'responses'). Raises ValueError/KeyError on bad config."""
    models = cfg["models"]
    p = models["providers"][name or models["default"]]
    return ResponsesProvider(protocol=p.get("protocol", "responses"), base_url=p["base_url"],
                             model=p["model"], api_key_env=p.get("api_key_env", "APPLE_CIDER_MODEL_API_KEY"))


def scope_from_config(cfg: dict) -> Scope:
    """Purpose: build Scope from compute nodes + research.read_roots. In: cfg. Out: Scope."""
    hosts = [n["host"] for n in cfg.get("compute", {}).get("nodes", {}).values() if "host" in n]
    return Scope(lab_hosts=hosts, read_roots=list(cfg.get("research", {}).get("read_roots", [])))
