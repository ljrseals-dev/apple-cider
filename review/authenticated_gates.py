"""Authenticated, independent M1 review attestations.

Cryptographic verification is injected. No role string or caller-supplied boolean
can authorize a gate. Production use must provide a trusted Ed25519 verifier and
distinct pinned public keys for the two reviewers.
"""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
from typing import Callable, Mapping

GATE_ROLES = ("review_falsifier", "review_attack_validator")


class GateAuthenticationError(PermissionError):
    pass


@dataclass(frozen=True)
class GateStatement:
    work_order_id: str
    reviewer: str
    verdict: str
    evidence_hashes: tuple[str, ...]
    nonce: str
    reason: str = ""

    def canonical_bytes(self) -> bytes:
        body = {
            "work_order_id": self.work_order_id, "reviewer": self.reviewer,
            "verdict": self.verdict, "evidence_hashes": list(self.evidence_hashes),
            "nonce": self.nonce, "reason": self.reason,
        }
        return json.dumps(body, sort_keys=True, separators=(",", ":")).encode()


@dataclass(frozen=True)
class SignedGateAttestation:
    statement: GateStatement
    signature_hex: str


class AuthenticatedGateVerifier:
    def __init__(
        self,
        pinned_public_keys: Mapping[str, bytes],
        verify_signature: Callable[[bytes, bytes, bytes], bool] | None,
        evidence_exists: Callable[[str], bool],
    ):
        if set(pinned_public_keys) != set(GATE_ROLES):
            raise ValueError("exactly the two mandatory gate identities must be pinned")
        keys = dict(pinned_public_keys)
        if not all(isinstance(v, bytes) and v for v in keys.values()):
            raise ValueError("each gate requires a non-empty pinned public key")
        if keys[GATE_ROLES[0]] == keys[GATE_ROLES[1]]:
            raise ValueError("independent gates must use distinct public keys")
        self._keys = keys
        self._verify = verify_signature
        self._evidence_exists = evidence_exists
        self._seen: set[tuple[str, str]] = set()

    def verify(self, attestation: SignedGateAttestation) -> str:
        statement = attestation.statement
        if statement.reviewer not in GATE_ROLES:
            raise GateAuthenticationError("unrecognized gate identity")
        if statement.verdict not in {"PASS", "FAIL", "UNVERIFIED"}:
            raise GateAuthenticationError("invalid gate verdict")
        if not statement.work_order_id or not statement.nonce:
            raise GateAuthenticationError("work-order ID and nonce are required")
        if not statement.evidence_hashes:
            raise GateAuthenticationError("gate must cite evidence")
        for digest in statement.evidence_hashes:
            if len(digest) != 64 or any(c not in "0123456789abcdef" for c in digest):
                raise GateAuthenticationError("malformed SHA-256 evidence reference")
            if not self._evidence_exists(digest):
                raise GateAuthenticationError("attestation references unavailable evidence")
        replay_key = (statement.reviewer, statement.nonce)
        if replay_key in self._seen:
            raise GateAuthenticationError("replayed gate attestation")
        if self._verify is None:
            raise GateAuthenticationError("no trusted signature verifier configured")
        try:
            signature = bytes.fromhex(attestation.signature_hex)
        except ValueError as exc:
            raise GateAuthenticationError("signature must be hexadecimal") from exc
        valid = self._verify(self._keys[statement.reviewer], statement.canonical_bytes(), signature)
        if not valid:
            raise GateAuthenticationError("gate signature verification failed")
        self._seen.add(replay_key)
        return hashlib.sha256(statement.canonical_bytes()).hexdigest()
