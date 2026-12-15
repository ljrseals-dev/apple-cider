"""Tool sandbox for the model runner. Path containment + argv-only, env-scrubbed command execution.

LIMITS (read before trusting): this is a policy layer, NOT OS isolation. A permitted command is a normal
process and can read/write anything the user can. For real isolation run inside a container/VM
(config: research.deployment.allowed_modes) and keep exec disabled otherwise.
"""

from __future__ import annotations

import os
import signal
import subprocess
from typing import Any, Iterable, Optional

_ENV_KEEP = ("PATH", "LANG", "LC_ALL", "TERM")


class SandboxError(Exception):
    """A tool call was refused or failed; message is safe to show to the model."""


def _inside(path: str, root: str) -> bool:
    """Purpose: containment test on already-resolved paths. In: path, root. Out: True if path is root or below."""
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


TOOL_SCHEMAS: list[dict[str, Any]] = [
    {"type": "function", "name": "list_dir", "description": "List a directory (relative to the workspace).",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"type": "function", "name": "read_file", "description": "Read a UTF-8 text file.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}}, "required": ["path"]}},
    {"type": "function", "name": "write_file", "description": "Create/overwrite a file inside the workspace.",
     "parameters": {"type": "object", "properties": {"path": {"type": "string"}, "content": {"type": "string"}},
                    "required": ["path", "content"]}},
    {"type": "function", "name": "run_command",
     "description": "Run a program (argv list, no shell) in the workspace. May be disabled.",
     "parameters": {"type": "object", "properties": {"argv": {"type": "array", "items": {"type": "string"}}},
                    "required": ["argv"]}},
]


class Sandbox:
    def __init__(
        self,
        workspace: str,
        read_roots: Iterable[str] = (),
        allow_exec: bool = False,
        allowed_executables: Optional[Iterable[str]] = None,
        command_timeout: float = 60.0,
        max_output_bytes: int = 20_000,
        max_file_bytes: int = 1_000_000,
    ):
        """Purpose: configure limits. In: workspace dir (must exist), extra read-only roots, exec policy,
        caps. Out: Sandbox. Writes are only ever allowed inside the workspace."""
        self.workspace = os.path.realpath(workspace)
        if not os.path.isdir(self.workspace):
            raise ValueError(f"workspace is not a directory: {workspace}")
        self.read_roots = [os.path.realpath(r) for r in read_roots]
        self.allow_exec = allow_exec
        self.allowed_executables = set(allowed_executables) if allowed_executables else None
        self.command_timeout = command_timeout
        self.max_output_bytes = max_output_bytes
        self.max_file_bytes = max_file_bytes

    def _resolve(self, path: Any, write: bool) -> str:
        """Purpose: resolve a model-supplied path safely (symlinks followed, then contained).
        In: path, write flag. Out: absolute real path. Raises SandboxError if outside allowed roots."""
        if not isinstance(path, str) or not path or "\x00" in path:
            raise SandboxError("path must be a non-empty string")
        real = os.path.realpath(os.path.join(self.workspace, path))
        roots = [self.workspace] if write else [self.workspace, *self.read_roots]
        if not any(_inside(real, r) for r in roots):
            raise SandboxError("path is outside the permitted roots")
        return real

    def tool_list_dir(self, path: str) -> str:
        """Purpose: list directory. In: path. Out: newline-separated names (dirs end with '/')."""
        p = self._resolve(path, write=False)
        if not os.path.isdir(p):
            raise SandboxError("not a directory")
        names = sorted(n + ("/" if os.path.isdir(os.path.join(p, n)) else "") for n in os.listdir(p))
        return "\n".join(names[:500]) + ("\n[truncated]" if len(names) > 500 else "")

    def tool_read_file(self, path: str) -> str:
        """Purpose: read text. In: path. Out: contents (truncated at max_file_bytes)."""
        p = self._resolve(path, write=False)
        if not os.path.isfile(p):
            raise SandboxError("not a regular file")
        with open(p, "rb") as f:
            data = f.read(self.max_file_bytes + 1)
        note = "\n[truncated]" if len(data) > self.max_file_bytes else ""
        return data[: self.max_file_bytes].decode("utf-8", errors="replace") + note

    def tool_write_file(self, path: str, content: str) -> str:
        """Purpose: write text inside workspace. In: path, content. Out: confirmation string."""
        if not isinstance(content, str):
            raise SandboxError("content must be a string")
        data = content.encode("utf-8")
        if len(data) > self.max_file_bytes:
            raise SandboxError("content exceeds max_file_bytes")
        p = self._resolve(path, write=True)
        if os.path.isdir(p):
            raise SandboxError("target is a directory")
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as f:
            f.write(data)
        return f"wrote {len(data)} bytes to {os.path.relpath(p, self.workspace)}"

    def tool_run_command(self, argv: list) -> str:
        """Purpose: run argv (no shell) in workspace with scrubbed env, timeout, output cap, own process group.
        In: argv list[str]. Out: 'exit_code=N' + combined output. Raises SandboxError if disabled/refused."""
        if not self.allow_exec:
            raise SandboxError("command execution is disabled")
        if not (isinstance(argv, list) and argv and len(argv) <= 64 and all(isinstance(a, str) for a in argv)):
            raise SandboxError("argv must be a non-empty list of strings (max 64)")
        if self.allowed_executables is not None and os.path.basename(argv[0]) not in self.allowed_executables:
            raise SandboxError(f"executable '{os.path.basename(argv[0])}' is not allowed")
        env = {k: os.environ[k] for k in _ENV_KEEP if k in os.environ}
        env["HOME"] = self.workspace
        try:
            proc = subprocess.Popen(argv, cwd=self.workspace, env=env, stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.STDOUT, start_new_session=True)
        except OSError as e:
            raise SandboxError(f"cannot start command: {type(e).__name__}") from None
        timed_out = False
        try:
            out, _ = proc.communicate(timeout=self.command_timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(proc.pid, signal.SIGKILL)
            out, _ = proc.communicate()
        text = out[: self.max_output_bytes].decode("utf-8", errors="replace")
        if len(out) > self.max_output_bytes:
            text += "\n[output truncated]"
        head = f"TIMEOUT after {self.command_timeout}s (killed)" if timed_out else f"exit_code={proc.returncode}"
        return f"{head}\n{text}"

    def execute(self, name: str, args: dict) -> "tuple[bool, str]":
        """Purpose: dispatch one tool call; never raises for model mistakes. In: tool name, args dict.
        Out: (ok, text) where text is what the model sees."""
        fn = {"list_dir": self.tool_list_dir, "read_file": self.tool_read_file,
              "write_file": self.tool_write_file, "run_command": self.tool_run_command}.get(name)
        if fn is None:
            return False, f"ERROR: unknown tool '{name}'"
        try:
            return True, fn(**args)
        except SandboxError as e:
            return False, f"ERROR: {e}"
        except TypeError:
            return False, "ERROR: bad or missing arguments"
