"""Append-only, content-addressed evidence store."""

from __future__ import annotations

import hashlib
import sqlite3
import time
from dataclasses import dataclass


@dataclass(frozen=True)
class EvidenceItem:
    evidence_id: str
    sha256: str
    source_host: str
    captured_at: float
    artifact_type: str
    payload_ref: str  # path or blob ref; raw payload never stored in the index


class EvidenceStore:
    def __init__(self, db_path: str = ":memory:", table_name: str = "evidence"):
        if table_name not in {"evidence", "evidence_index"}:
            raise ValueError("unsupported evidence table name")
        self.table_name = table_name
        self.conn = sqlite3.connect(db_path, check_same_thread=False)
        self.conn.execute(
            f"""
            CREATE TABLE IF NOT EXISTS {self.table_name} (
                evidence_id TEXT PRIMARY KEY,
                sha256 TEXT NOT NULL,
                source_host TEXT NOT NULL,
                captured_at REAL NOT NULL,
                artifact_type TEXT NOT NULL,
                payload_ref TEXT NOT NULL
            )
            """
        )
        self.conn.executescript(f"""
        CREATE TRIGGER IF NOT EXISTS {self.table_name}_no_update BEFORE UPDATE ON {self.table_name}
          BEGIN SELECT RAISE(ABORT, 'evidence index is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS {self.table_name}_no_delete BEFORE DELETE ON {self.table_name}
          BEGIN SELECT RAISE(ABORT, 'evidence index is append-only'); END;
        """)
        self.conn.commit()

    def ingest(
        self,
        payload: bytes,
        source_host: str,
        artifact_type: str,
        payload_ref: str,
    ) -> EvidenceItem:
        sha = hashlib.sha256(payload).hexdigest()
        eid = f"ev-{sha[:16]}"
        now = time.time()
        self.conn.execute(
            f"INSERT OR IGNORE INTO {self.table_name} VALUES (?, ?, ?, ?, ?, ?)",
            (eid, sha, source_host, now, artifact_type, payload_ref),
        )
        self.conn.commit()
        return EvidenceItem(
            evidence_id=eid,
            sha256=sha,
            source_host=source_host,
            captured_at=now,
            artifact_type=artifact_type,
            payload_ref=payload_ref,
        )

    def exists(self, evidence_id: str) -> bool:
        row = self.conn.execute(
            f"SELECT 1 FROM {self.table_name} WHERE evidence_id = ?", (evidence_id,)
        ).fetchone()
        return row is not None

    def manifest(self) -> dict:
        rows = self.conn.execute(
            f"SELECT evidence_id, sha256, source_host, captured_at, artifact_type, payload_ref FROM {self.table_name}"
        ).fetchall()
        return {
            r[0]: {
                "sha256": r[1],
                "source_host": r[2],
                "captured_at": r[3],
                "artifact_type": r[4],
                "payload_ref": r[5],
            }
            for r in rows
        }
