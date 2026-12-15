"""Explicit allow-lists. Empty specialist scope denies every specialist."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Scope:
    lab_hosts: list[str] = field(default_factory=list)
    read_roots: list[str] = field(default_factory=list)
    allowed_specialists: set[str] = field(default_factory=set)
    allowed_deployment_modes: list[str] = field(
        default_factory=lambda: ["container", "emulation"]
    )

    def assert_specialist_allowed(self, specialist: str) -> None:
        if specialist not in self.allowed_specialists:
            raise PermissionError(
                f"specialist '{specialist}' is not in the declared scope"
            )

    def assert_host_allowed(self, host: str) -> None:
        if host not in self.lab_hosts:
            raise PermissionError(f"host '{host}' is not in the declared lab scope")

    def assert_read_root_allowed(self, path: str) -> None:
        candidate = Path(path).resolve()
        roots = [Path(root).resolve() for root in self.read_roots]
        if not any(candidate == root or root in candidate.parents for root in roots):
            raise PermissionError(f"path '{candidate}' is outside declared read_roots")
