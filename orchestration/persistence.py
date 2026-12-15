"""Durable SQLite persistence for typed Apple Cider work orders.

The current-state table is a restart snapshot. The event table is append-only:
each save records a canonical JSON snapshot and its SHA-256 digest. Raw
specialist payloads are not stored here; evidence remains in EvidenceStore.
"""
from __future__ import annotations

import hashlib
import json
import sqlite3
import time
from pathlib import Path
from typing import Iterable

from .work_order import WorkOrder


class WorkOrderStore:
    """Persist work-order snapshots and an append-only, hash-addressed journal."""

    def __init__(self, db_path: str = "apple_cider_state.sqlite3") -> None:
        if db_path != ":memory:":
            Path(db_path).expanduser().resolve().parent.mkdir(parents=True, exist_ok=True)
        self.connection = sqlite3.connect(db_path, check_same_thread=False)
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS work_orders (
                wo_id TEXT PRIMARY KEY,
                payload_json TEXT NOT NULL,
                updated_at REAL NOT NULL
            )"""
        )
        self.connection.execute(
            """CREATE TABLE IF NOT EXISTS work_order_events (
                sequence INTEGER PRIMARY KEY AUTOINCREMENT,
                wo_id TEXT NOT NULL,
                payload_json TEXT NOT NULL,
                sha256 TEXT NOT NULL,
                recorded_at REAL NOT NULL
            )"""
        )
        self.connection.commit()

    def save(self, work_order: WorkOrder) -> str:
        payload = json.dumps(
            work_order.to_dict(), sort_keys=True, separators=(",", ":")
        )
        digest = hashlib.sha256(payload.encode("utf-8")).hexdigest()
        now = time.time()
        with self.connection:
            self.connection.execute(
                """INSERT INTO work_orders (wo_id, payload_json, updated_at)
                   VALUES (?, ?, ?)
                   ON CONFLICT(wo_id) DO UPDATE SET
                     payload_json=excluded.payload_json,
                     updated_at=excluded.updated_at""",
                (work_order.wo_id, payload, now),
            )
            self.connection.execute(
                """INSERT INTO work_order_events
                   (wo_id, payload_json, sha256, recorded_at)
                   VALUES (?, ?, ?, ?)""",
                (work_order.wo_id, payload, digest, now),
            )
        return digest

    def load_all(self) -> list[WorkOrder]:
        rows = self.connection.execute(
            "SELECT payload_json FROM work_orders ORDER BY updated_at, wo_id"
        ).fetchall()
        return [WorkOrder.from_dict(json.loads(row[0])) for row in rows]

    def event_manifest(self) -> list[dict[str, object]]:
        rows = self.connection.execute(
            """SELECT sequence, wo_id, sha256, recorded_at
               FROM work_order_events ORDER BY sequence"""
        ).fetchall()
        return [
            {"sequence": row[0], "wo_id": row[1], "sha256": row[2], "recorded_at": row[3]}
            for row in rows
        ]

    def close(self) -> None:
        self.connection.close()
