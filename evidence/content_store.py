"""Write-once SHA-256 artifact storage for M1.

This store persists artifact bytes, not just references. It is a local integrity
primitive, not a remote WORM service: filesystem permissions and backups remain
deployment responsibilities.
"""
from __future__ import annotations

import hashlib
import json
import os
import time
from pathlib import Path
from typing import Any


class EvidenceIntegrityError(RuntimeError):
    pass


class ContentAddressedStore:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.objects = self.root / "objects"
        self.log = self.root / "evidence.jsonl"
        self.objects.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def digest(payload: bytes) -> str:
        return hashlib.sha256(payload).hexdigest()

    def put(self, payload: bytes, *, artifact_type: str, source: str) -> str:
        if not isinstance(payload, bytes) or not payload:
            raise ValueError("artifact payload must be non-empty bytes")
        if not artifact_type.strip() or not source.strip():
            raise ValueError("artifact_type and source are required")
        sha = self.digest(payload)
        target = self.objects / sha[:2] / sha[2:]
        target.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o444)
        except FileExistsError:
            if self.digest(target.read_bytes()) != sha:
                raise EvidenceIntegrityError("existing content-addressed object is corrupt")
        else:
            with os.fdopen(fd, "wb") as stream:
                stream.write(payload)
                stream.flush()
                os.fsync(stream.fileno())
        record = {
            "sha256": sha, "artifact_type": artifact_type, "source": source,
            "captured_at": time.time(), "size": len(payload),
        }
        # Append-only log. A duplicate object may have multiple provenance records.
        with self.log.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n")
            stream.flush()
            os.fsync(stream.fileno())
        return sha

    def get(self, sha256: str) -> bytes:
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256):
            raise ValueError("expected lowercase SHA-256")
        target = self.objects / sha256[:2] / sha256[2:]
        payload = target.read_bytes()
        if self.digest(payload) != sha256:
            raise EvidenceIntegrityError("artifact bytes do not match requested SHA-256")
        return payload

    def contains(self, sha256: str) -> bool:
        try:
            self.get(sha256)
            return True
        except FileNotFoundError:
            return False
