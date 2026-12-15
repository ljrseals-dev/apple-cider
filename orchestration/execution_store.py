"""Crash-safe SQLite persistence for autonomous engineering work orders.

The database stores task state, leases, append-only events, review verdicts and
content-addressed evidence. It never executes commands or grants filesystem access.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import time
from pathlib import Path
from typing import Any

from orchestration.work_order import WorkOrder, WOState

REVIEW_ROLES = {"review_falsifier", "review_attack_validator"}


class PersistentExecutionStore:
    def __init__(self, path: str | Path, *, busy_timeout_ms: int = 10000) -> None:
        self.path = str(path)
        if self.path != ":memory:":
            db_path = Path(self.path)
            db_path.parent.mkdir(parents=True, exist_ok=True)
            if not db_path.exists():
                fd = os.open(db_path, os.O_CREAT | os.O_RDWR, 0o600)
                os.close(fd)
            os.chmod(db_path, 0o600)
        self.conn = sqlite3.connect(self.path, timeout=busy_timeout_ms / 1000, isolation_level=None)
        self.conn.row_factory = sqlite3.Row
        self.conn.execute(f"PRAGMA busy_timeout={int(busy_timeout_ms)}")
        self.conn.execute("PRAGMA foreign_keys=ON")
        if self.path != ":memory:":
            self.conn.execute("PRAGMA journal_mode=WAL")
            self.conn.execute("PRAGMA synchronous=FULL")
        self.conn.executescript("""
        CREATE TABLE IF NOT EXISTS execution_context (
            context_key TEXT PRIMARY KEY,
            context_value TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS tasks (
            wo_id TEXT PRIMARY KEY,
            stage TEXT NOT NULL UNIQUE,
            specialist TEXT NOT NULL,
            objective TEXT NOT NULL,
            contract_json TEXT NOT NULL,
            depends_json TEXT NOT NULL,
            state TEXT NOT NULL CHECK(state IN
              ('created','dispatched','in_progress','delivered','accepted','rejected',
               'rework_required','verified','falsified','blocked')),
            attempts INTEGER NOT NULL DEFAULT 0,
            max_attempts INTEGER NOT NULL,
            lease_owner TEXT,
            lease_until REAL,
            evidence_refs_json TEXT NOT NULL DEFAULT '[]',
            last_error TEXT,
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS events (
            event_id INTEGER PRIMARY KEY AUTOINCREMENT,
            wo_id TEXT NOT NULL REFERENCES tasks(wo_id),
            at REAL NOT NULL,
            actor TEXT NOT NULL,
            event TEXT NOT NULL,
            payload_json TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS evidence (
            evidence_id TEXT PRIMARY KEY,
            sha256 TEXT NOT NULL,
            wo_id TEXT NOT NULL REFERENCES tasks(wo_id),
            attempt INTEGER NOT NULL,
            kind TEXT NOT NULL,
            media_type TEXT NOT NULL,
            payload BLOB NOT NULL,
            created_at REAL NOT NULL
        );
        CREATE TABLE IF NOT EXISTS reviews (
            wo_id TEXT NOT NULL REFERENCES tasks(wo_id),
            attempt INTEGER NOT NULL,
            role TEXT NOT NULL,
            verdict TEXT NOT NULL CHECK(verdict IN ('PASS','FAIL')),
            evidence_id TEXT NOT NULL REFERENCES evidence(evidence_id),
            created_at REAL NOT NULL,
            PRIMARY KEY(wo_id, attempt, role)
        );
        CREATE INDEX IF NOT EXISTS tasks_state_idx ON tasks(state, created_at);
        CREATE INDEX IF NOT EXISTS events_task_idx ON events(wo_id, event_id);
        CREATE TRIGGER IF NOT EXISTS events_no_update BEFORE UPDATE ON events
          BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS events_no_delete BEFORE DELETE ON events
          BEGIN SELECT RAISE(ABORT, 'events are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS evidence_no_update BEFORE UPDATE ON evidence
          BEGIN SELECT RAISE(ABORT, 'evidence is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS evidence_no_delete BEFORE DELETE ON evidence
          BEGIN SELECT RAISE(ABORT, 'evidence is append-only'); END;
        CREATE TRIGGER IF NOT EXISTS reviews_no_update BEFORE UPDATE ON reviews
          BEGIN SELECT RAISE(ABORT, 'reviews are append-only'); END;
        CREATE TRIGGER IF NOT EXISTS reviews_no_delete BEFORE DELETE ON reviews
          BEGIN SELECT RAISE(ABORT, 'reviews are append-only'); END;
        """)

    def get_context(self) -> dict[str, str]:
        rows = self.conn.execute("SELECT context_key,context_value FROM execution_context").fetchall()
        return {row[0]: row[1] for row in rows}

    def set_context_once(self, values: dict[str, str]) -> None:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            existing = self.get_context()
            if existing and existing != values:
                raise ValueError("execution context is already pinned and cannot be changed")
            for key, value in values.items():
                self.conn.execute("INSERT OR IGNORE INTO execution_context VALUES (?,?)", (key, value))
            self.conn.execute("COMMIT")
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def close(self) -> None:
        self.conn.close()

    def renew_lease(self, wo_id: str, worker: str, *, lease_seconds: int,
                    now: float | None = None) -> bool:
        """Extend only the live lease owned by this worker."""
        if not worker or lease_seconds < 10 or lease_seconds > 86400:
            raise ValueError("invalid worker or lease duration")
        now = time.time() if now is None else now
        cursor = self.conn.execute(
            """UPDATE tasks SET lease_until=?,updated_at=?
               WHERE wo_id=? AND state='in_progress' AND lease_owner=?""",
            (now + lease_seconds, now, wo_id, worker),
        )
        return cursor.rowcount == 1


    def enqueue(self, *, wo_id: str, stage: str, specialist: str, objective: str,
                contract: dict[str, Any], depends_on: list[str], max_attempts: int = 3) -> bool:
        if max_attempts < 1 or max_attempts > 10:
            raise ValueError("max_attempts must be between 1 and 10")
        now = time.time()
        payload = json.dumps(contract, sort_keys=True)
        deps = json.dumps(depends_on)
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            existing = self.conn.execute("SELECT wo_id, contract_json, depends_json FROM tasks WHERE stage=?", (stage,)).fetchone()
            if existing:
                if existing[1] != payload or existing[2] != deps:
                    raise ValueError(f"immutable task contract changed for stage {stage}")
                self.conn.execute("COMMIT")
                return False
            self.conn.execute("""INSERT INTO tasks
              (wo_id,stage,specialist,objective,contract_json,depends_json,state,max_attempts,created_at,updated_at)
              VALUES (?,?,?,?,?,?,'created',?,?,?)""",
              (wo_id, stage, specialist, objective, payload, deps, max_attempts, now, now))
            self._event(wo_id, "conductor", "created", {"stage": stage, "dependencies": depends_on})
            self.conn.execute("COMMIT")
            return True
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def recover_expired(self, now: float | None = None) -> int:
        now = time.time() if now is None else now
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            rows = self.conn.execute(
                "SELECT wo_id,specialist,stage,attempts,max_attempts FROM tasks WHERE state='in_progress' AND lease_until < ?",
                (now,),
            ).fetchall()
            for row in rows:
                wo = WorkOrder(row[0], row[1], row[2], state=WOState.IN_PROGRESS)
                target = WOState.BLOCKED if row[3] >= row[4] else WOState.REWORK_REQUIRED
                wo.transition(target, actor_role="conductor", reason="execution lease expired")
                self.conn.execute(
                    "UPDATE tasks SET state=?,lease_owner=NULL,lease_until=NULL,last_error=?,updated_at=? WHERE wo_id=?",
                    (wo.state.value, "execution lease expired; recovered after restart", now, row[0]),
                )
                self._event(row[0], "recovery", "transition", {
                    "from": WOState.IN_PROGRESS.value, "to": wo.state.value,
                    "attempts": row[3], "reason": "execution lease expired",
                })
            self.conn.execute("COMMIT")
            return len(rows)
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def claim_next(self, worker: str, *, lease_seconds: int = 900,
                   allowed_specialists: set[str] | None = None) -> dict[str, Any] | None:
        if not worker or lease_seconds < 10 or lease_seconds > 86400:
            raise ValueError("invalid worker or lease duration")
        self.recover_expired()
        now = time.time()
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            rows = self.conn.execute(
                "SELECT * FROM tasks WHERE state IN ('created','rework_required') AND attempts < max_attempts ORDER BY created_at,stage"
            ).fetchall()
            chosen = None
            for row in rows:
                if allowed_specialists is not None and row["specialist"] not in allowed_specialists:
                    continue
                deps = json.loads(row["depends_json"])
                if not deps:
                    chosen = row
                    break
                marks = ",".join("?" for _ in deps)
                states = self.conn.execute(
                    f"SELECT stage,state FROM tasks WHERE stage IN ({marks})", deps
                ).fetchall()
                if len(states) == len(deps) and all(x["state"] == "verified" for x in states):
                    chosen = row
                    break
            if chosen is None:
                self.conn.execute("COMMIT")
                return None
            wo = WorkOrder(
                chosen["wo_id"], chosen["specialist"], chosen["stage"],
                state=WOState(chosen["state"]),
            )
            wo.transition(WOState.DISPATCHED, actor_role="conductor")
            self._event(chosen["wo_id"], "conductor", "transition", {
                "from": chosen["state"], "to": WOState.DISPATCHED.value,
            })
            wo.transition(WOState.IN_PROGRESS, actor_role=chosen["specialist"])
            attempt = chosen["attempts"] + 1
            self.conn.execute(
                "UPDATE tasks SET state=?,attempts=?,lease_owner=?,lease_until=?,updated_at=? WHERE wo_id=?",
                (wo.state.value, attempt, worker, now + lease_seconds, now, chosen["wo_id"]),
            )
            self._event(chosen["wo_id"], worker, "transition", {
                "from": WOState.DISPATCHED.value, "to": WOState.IN_PROGRESS.value,
                "attempt": attempt, "lease_until": now + lease_seconds,
            })
            self.conn.execute("COMMIT")
            return self.get_task(chosen["wo_id"])
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def add_evidence(self, wo_id: str, attempt: int, kind: str, payload: bytes,
                     media_type: str = "application/json") -> dict[str, str]:
        sha = hashlib.sha256(payload).hexdigest()
        scope_tag = hashlib.sha256(f"{wo_id}:{attempt}:{kind}".encode()).hexdigest()[:8]
        evidence_id = f"ev-{sha[:16]}-{scope_tag}"
        self.conn.execute("INSERT OR IGNORE INTO evidence VALUES (?,?,?,?,?,?,?,?)",
                          (evidence_id, sha, wo_id, attempt, kind, media_type, sqlite3.Binary(payload), time.time()))
        stored = self.conn.execute(
            "SELECT evidence_id FROM evidence WHERE evidence_id=?", (evidence_id,)
        ).fetchone()
        if stored is None:
            # Compatibility with an earlier schema that uniquely indexed sha256.
            stored = self.conn.execute(
                "SELECT evidence_id FROM evidence WHERE sha256=? ORDER BY created_at LIMIT 1",
                (sha,),
            ).fetchone()
        if stored is None:
            raise RuntimeError("evidence insert was ignored without a retrievable content hash")
        return {"evidence_id": stored[0], "sha256": sha}

    def record_delivery(self, wo_id: str, worker: str, payload: bytes, *, accepted: bool,
                        error: str | None = None) -> dict[str, str]:
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute(
                "SELECT state,attempts,max_attempts,lease_owner,specialist,stage FROM tasks WHERE wo_id=?",
                (wo_id,),
            ).fetchone()
            if row is None or row[0] != "in_progress" or row[3] != worker:
                raise PermissionError("delivery does not own an active task lease")
            wo = WorkOrder(wo_id, row[4], row[5], state=WOState(row[0]))
            wo.transition(WOState.DELIVERED, actor_role=worker)
            self._event(wo_id, worker, "transition", {
                "from": WOState.IN_PROGRESS.value, "to": WOState.DELIVERED.value,
            })
            ev = self.add_evidence(wo_id, row[1], "specialist_delivery", payload)
            refs = self.conn.execute(
                "SELECT evidence_refs_json FROM tasks WHERE wo_id=?", (wo_id,)
            ).fetchone()[0]
            evidence_refs = json.loads(refs) + [ev["evidence_id"]]
            if accepted:
                wo.transition(WOState.ACCEPTED, actor_role="conductor")
                self._event(wo_id, "conductor", "transition", {
                    "from": WOState.DELIVERED.value, "to": WOState.ACCEPTED.value,
                })
                last_error = None
            else:
                wo.transition(WOState.REJECTED, actor_role="conductor")
                self._event(wo_id, "conductor", "transition", {
                    "from": WOState.DELIVERED.value, "to": WOState.REJECTED.value,
                })
                target = WOState.BLOCKED if row[1] >= row[2] else WOState.REWORK_REQUIRED
                wo.transition(target, actor_role="conductor", reason=error or "delivery rejected")
                self._event(wo_id, "conductor", "transition", {
                    "from": WOState.REJECTED.value, "to": wo.state.value,
                    "reason": error or "delivery rejected",
                })
                last_error = error or "specialist rejected delivery"
            self.conn.execute(
                "UPDATE tasks SET state=?,lease_owner=NULL,lease_until=NULL,evidence_refs_json=?,last_error=?,updated_at=? WHERE wo_id=?",
                (wo.state.value, json.dumps(evidence_refs), last_error, time.time(), wo_id),
            )
            self._event(wo_id, "conductor", "delivery_evidence", {
                "state": wo.state.value, "evidence": ev, "error": last_error,
            })
            self.conn.execute("COMMIT")
            return ev
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def record_review(self, wo_id: str, role: str, verdict: str, payload: bytes) -> dict[str, str]:
        if role not in REVIEW_ROLES or verdict not in {"PASS", "FAIL"}:
            raise ValueError("review role or verdict is invalid")
        self.conn.execute("BEGIN IMMEDIATE")
        try:
            row = self.conn.execute(
                "SELECT state,attempts,max_attempts,specialist,stage FROM tasks WHERE wo_id=?",
                (wo_id,),
            ).fetchone()
            if row is None or row[0] != "accepted":
                raise ValueError("review requires an accepted specialist delivery")
            ev = self.add_evidence(wo_id, row[1], f"{role}_review", payload)
            self.conn.execute(
                "INSERT INTO reviews VALUES (?,?,?,?,?,?)",
                (wo_id, row[1], role, verdict, ev["evidence_id"], time.time()),
            )
            reviews = self.conn.execute(
                "SELECT role,verdict FROM reviews WHERE wo_id=? AND attempt=?",
                (wo_id, row[1]),
            ).fetchall()
            verdicts = {item["role"]: item["verdict"] for item in reviews}
            wo = WorkOrder(wo_id, row[3], row[4], state=WOState.ACCEPTED)
            if all(review_role in verdicts for review_role in REVIEW_ROLES):
                if all(verdicts.get(review_role) == "PASS" for review_role in REVIEW_ROLES):
                    wo.falsification = verdicts
                    wo.transition(WOState.VERIFIED, actor_role=role)
                else:
                    target = WOState.BLOCKED if row[1] >= row[2] else WOState.REWORK_REQUIRED
                    wo.transition(target, actor_role="conductor", reason="independent review failed")
            self.conn.execute(
                "UPDATE tasks SET state=?,updated_at=?,last_error=? WHERE wo_id=?",
                (wo.state.value, time.time(),
                 "independent review failed" if "FAIL" in verdicts.values() else None, wo_id),
            )
            self._event(wo_id, role, "review", {
                "verdict": verdict, "state": wo.state.value, "evidence": ev,
                "review_verdicts": verdicts,
            })
            self.conn.execute("COMMIT")
            return {**ev, "state": wo.state.value}
        except Exception:
            self.conn.execute("ROLLBACK")
            raise

    def accepted_tasks(self) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT wo_id FROM tasks WHERE state='accepted' ORDER BY created_at").fetchall()
        return [self.get_task(row[0]) for row in rows]

    def reviews_for_attempt(self, wo_id: str, attempt: int) -> dict[str, str]:
        rows = self.conn.execute("SELECT role,verdict FROM reviews WHERE wo_id=? AND attempt=?", (wo_id, attempt)).fetchall()
        return {row[0]: row[1] for row in rows}

    def evidence_payload(self, evidence_id: str) -> bytes:
        row = self.conn.execute("SELECT payload FROM evidence WHERE evidence_id=?", (evidence_id,)).fetchone()
        if row is None:
            raise KeyError(f"unknown evidence id: {evidence_id}")
        return bytes(row[0])

    def get_task(self, wo_id: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT * FROM tasks WHERE wo_id=?", (wo_id,)).fetchone()
        if row is None:
            return None
        item = dict(row)
        item["contract"] = json.loads(item.pop("contract_json"))
        item["depends_on"] = json.loads(item.pop("depends_json"))
        item["evidence_refs"] = json.loads(item.pop("evidence_refs_json"))
        return item

    def task_for_stage(self, stage: str) -> dict[str, Any] | None:
        row = self.conn.execute("SELECT wo_id FROM tasks WHERE stage=?", (stage,)).fetchone()
        return self.get_task(row[0]) if row else None

    def event_log(self, wo_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT event_id,at,actor,event,payload_json FROM events WHERE wo_id=? ORDER BY event_id", (wo_id,)).fetchall()
        return [{"event_id": r[0], "at": r[1], "actor": r[2], "event": r[3], "payload": json.loads(r[4])} for r in rows]

    def evidence_manifest(self, wo_id: str) -> list[dict[str, Any]]:
        rows = self.conn.execute("SELECT evidence_id,sha256,attempt,kind,media_type,created_at FROM evidence WHERE wo_id=? ORDER BY created_at", (wo_id,)).fetchall()
        return [dict(r) for r in rows]

    def _event(self, wo_id: str, actor: str, event: str, payload: dict[str, Any]) -> None:
        self.conn.execute("INSERT INTO events(wo_id,at,actor,event,payload_json) VALUES (?,?,?,?,?)",
                          (wo_id, time.time(), actor, event, json.dumps(payload, sort_keys=True)))
