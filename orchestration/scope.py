"""Explicit scope allow-lists. Expansion requires a new declaration."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class Scope:
    lab_hosts: list[str] = field(default_factory=list)
    read_roots: list[str] = field(default_factory=list)
    allowed_specialists: set[str] = field(default_factory=set)
    allowed_deployment_modes: list[str] = field(
        default_factory=lambda: ["container", "emulation"]
    )

    def assert_specialist_allowed(self, specialist: str) -> None:
        if self.allowed_specialists and specialist not in self.allowed_specialists:
            raise PermissionError(
                f"specialist '{specialist}' is not in the declared scope"
            )

    def assert_host_allowed(self, host: str) -> None:
        if self.lab_hosts and host not in self.lab_hosts:
            raise PermissionError(f"host '{host}' is not in the declared lab scope")

    def assert_read_root_allowed(self, path: str) -> None:
        if not self.read_roots:
            return
        if not any(path.startswith(root) for root in self.read_roots):
            raise PermissionError(f"path '{path}' is outside declared read_roots")
