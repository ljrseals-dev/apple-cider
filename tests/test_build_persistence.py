"""Persistence and staged repository-build planning tests."""
from __future__ import annotations

from evidence.store import EvidenceStore
import pytest
from orchestration.conductor import Conductor
from orchestration.persistence import WorkOrderStore
from orchestration.scope import Scope
from orchestration.work_order import WOState


def _verify(conductor: Conductor, work_order) -> None:
    conductor.dispatch(work_order.wo_id)
    work_order.transition(WOState.IN_PROGRESS, actor_role=work_order.specialist)
    conductor.persist(work_order)
    work_order.transition(WOState.DELIVERED, actor_role=work_order.specialist)
    conductor.persist(work_order)
    work_order.transition(WOState.ACCEPTED, actor_role="conductor")
    work_order.falsification = {
        "review_falsifier": "PASS",
        "review_attack_validator": "PASS",
    }
    conductor.persist(work_order)
    work_order.transition(WOState.VERIFIED, actor_role="review_falsifier")
    conductor.persist(work_order)


def test_work_order_store_recovers_latest_state_and_hash_journal(tmp_path) -> None:
    db_path = str(tmp_path / "state.sqlite3")
    store = WorkOrderStore(db_path)
    conductor = Conductor(EvidenceStore(), Scope(), state_store=store)
    work_order = conductor.plan_software_build("body-of-secrets", "build and verify")[0]
    assert work_order.state is WOState.CREATED
    conductor.dispatch(work_order.wo_id)
    assert len(store.event_manifest()) == 2
    store.close()

    reopened = WorkOrderStore(db_path)
    restored = Conductor(EvidenceStore(), Scope(), state_store=reopened)
    assert restored.work_orders[work_order.wo_id].state is WOState.DISPATCHED
    assert len(reopened.event_manifest()) == 2
    assert all(len(str(event["sha256"])) == 64 for event in reopened.event_manifest())
    reopened.close()


def test_build_plan_gates_domain_fanout_on_verified_architecture() -> None:
    store = WorkOrderStore(":memory:")
    conductor = Conductor(EvidenceStore(), Scope(), state_store=store)
    first = conductor.plan_software_build("body-of-secrets", "classical intelligence")
    assert len(first) == 1
    assert first[0].specialist == "architecture_integrator"
    assert conductor.plan_software_build("body-of-secrets", "classical intelligence") == []

    _verify(conductor, first[0])
    domain = conductor.plan_software_build("body-of-secrets", "classical intelligence")
    assert len(domain) == 8
    assert all(item.depends_on == [first[0].wo_id] for item in domain)
    assert conductor.plan_software_build("body-of-secrets", "classical intelligence") == []

    for item in domain:
        _verify(conductor, item)
    final = conductor.plan_software_build("body-of-secrets", "classical intelligence")
    assert len(final) == 1
    assert final[0].specialist == "verification_specialist"
    assert set(final[0].depends_on) == {item.wo_id for item in domain}
    store.close()


def test_dispatch_refuses_unverified_dependencies() -> None:
    from orchestration.work_order import WorkOrder

    conductor = Conductor(EvidenceStore(), Scope())
    prerequisite = WorkOrder.create("architecture_integrator", "build:prerequisite")
    dependent = WorkOrder.create(
        "classical_neural_specialist",
        "build:dependent",
        depends_on=[prerequisite.wo_id],
    )
    conductor.work_orders[prerequisite.wo_id] = prerequisite
    conductor.work_orders[dependent.wo_id] = dependent
    with pytest.raises(PermissionError, match="dependencies are not verified"):
        conductor.dispatch(dependent.wo_id)
