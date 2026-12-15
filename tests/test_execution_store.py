def test_lease_renewal_requires_current_owner_and_in_progress_state(tmp_path):
    import time

    from orchestration.execution_store import PersistentExecutionStore

    store = PersistentExecutionStore(tmp_path / "lease.sqlite3")
    store.enqueue(
        wo_id="wo-lease", stage="stage-lease", specialist="northstar_repository_architect",
        objective="test lease", contract={"objective": "test lease"},
        depends_on=[], max_attempts=2,
    )
    claimed = store.claim_next("worker-a", lease_seconds=10)
    assert claimed is not None
    now = time.time()
    assert store.renew_lease("wo-lease", "worker-a", lease_seconds=30, now=now)
    row = store.get_task("wo-lease")
    assert row["lease_until"] >= now + 29
    assert not store.renew_lease("wo-lease", "worker-b", lease_seconds=30, now=now)
    store.close()


import sqlite3

import pytest

from orchestration.execution_store import PersistentExecutionStore


def _enqueue(store, *, deps=None, max_attempts=2):
    store.enqueue(wo_id="wo-1", stage="stage-1", specialist="northstar_c_systems",
                  objective="test objective", contract={"acceptance": ["pass"]},
                  depends_on=deps or [], max_attempts=max_attempts)


def test_state_and_evidence_survive_reopen(tmp_path):
    path = tmp_path / "state.sqlite3"
    store = PersistentExecutionStore(path)
    _enqueue(store)
    claimed = store.claim_next("worker-a")
    assert claimed["state"] == "in_progress"
    ev = store.record_delivery("wo-1", "worker-a", b'{"accepted":true}', accepted=True)
    store.record_review("wo-1", "review_falsifier", "PASS", b'{"verdict":"PASS"}')
    assert store.get_task("wo-1")["state"] == "accepted"
    store.record_review("wo-1", "review_attack_validator", "PASS", b'{"verdict":"PASS"}')
    assert store.get_task("wo-1")["state"] == "verified"
    store.close()
    reopened = PersistentExecutionStore(path)
    assert reopened.get_task("wo-1")["state"] == "verified"
    assert ev["sha256"] in [x["sha256"] for x in reopened.evidence_manifest("wo-1")]
    assert len(reopened.event_log("wo-1")) >= 4


def test_dependency_blocks_claim_until_verified():
    store = PersistentExecutionStore(":memory:")
    _enqueue(store)
    store.enqueue(wo_id="wo-2", stage="stage-2", specialist="northstar_efi_uefi",
                  objective="dependent", contract={}, depends_on=["stage-1"])
    first = store.claim_next("worker")
    assert first["wo_id"] == "wo-1"
    assert store.claim_next("worker") is None


def test_lease_expiry_recovers_and_retry_is_bounded():
    store = PersistentExecutionStore(":memory:")
    _enqueue(store, max_attempts=1)
    store.claim_next("worker", lease_seconds=10)
    assert store.recover_expired(now=10**12) == 1
    assert store.get_task("wo-1")["state"] == "blocked"
    assert store.claim_next("worker") is None


def test_only_two_independent_passes_verify():
    store = PersistentExecutionStore(":memory:")
    _enqueue(store)
    store.claim_next("worker")
    store.record_delivery("wo-1", "worker", b'{}', accepted=True)
    with pytest.raises(ValueError):
        store.record_review("wo-1", "unknown", "PASS", b'{}')
    store.record_review("wo-1", "review_falsifier", "PASS", b'{}')
    assert store.get_task("wo-1")["state"] == "accepted"
    store.record_review("wo-1", "review_attack_validator", "PASS", b'{}')
    assert store.get_task("wo-1")["state"] == "verified"


def test_failed_review_requires_rework_or_blocks_at_limit():
    store = PersistentExecutionStore(":memory:")
    _enqueue(store, max_attempts=1)
    store.claim_next("worker")
    store.record_delivery("wo-1", "worker", b'{}', accepted=True)
    result = store.record_review("wo-1", "review_falsifier", "FAIL", b'{"verdict":"FAIL"}')
    assert result["state"] == "accepted"
    result = store.record_review("wo-1", "review_attack_validator", "PASS", b'{"verdict":"PASS"}')
    assert result["state"] == "blocked"


def test_evidence_and_event_ledger_are_append_only():
    store = PersistentExecutionStore(":memory:")
    _enqueue(store)
    store.claim_next("worker")
    ev = store.record_delivery("wo-1", "worker", b'{"accepted":true}', accepted=True)
    event_id = store.event_log("wo-1")[0]["event_id"]
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.conn.execute("DELETE FROM evidence WHERE evidence_id=?", (ev["evidence_id"],))
    with pytest.raises(sqlite3.IntegrityError, match="append-only"):
        store.conn.execute("UPDATE events SET actor='tampered' WHERE event_id=?", (event_id,))
