"""Projeção de incidentes ativos em Trust, alimentada pela outbox (ADR-0015, ADR-0017).

Roda em SQLite e, com `VERITY_TEST_POSTGRES_URL`, também em PostgreSQL (fixture `database_url`).
"""

from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker
from tests.support import FixedClock

from verity.incident_response.application.commands import CreateIncident, TransitionIncident
from verity.incident_response.domain.enums import (
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.infrastructure.repository import SqlIncidentRepository
from verity.shared.infrastructure.db import MetricCounterRow, OutboxRow, ProcessedEventRow
from verity.shared.infrastructure.outbox import OutboxDispatcher, add_to_outbox
from verity.shared.kernel.events import integration_event
from verity.shared.kernel.ids import new_id
from verity.trust.application.ports import ProjectionConflictError
from verity.trust.domain.incident_projection import ActiveIncident
from verity.trust.infrastructure import incident_events
from verity.trust.infrastructure.incident_events import (
    CONSUMER_NAME,
    REQUIRED_EVENT_TYPES,
    SqlActiveIncidentStore,
    incident_lifecycle_handlers,
    rebuild_active_incidents,
)
from verity.trust.infrastructure.orm import TrustActiveIncidentRow

INCIDENT = "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f"
DECLARED = "2026-11-28T12:00:00.000000Z"
CLOSED = "2026-11-28T12:30:00.000000Z"


def declared_payload(incident_id: str = INCIDENT, **changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "incident_id": incident_id, "aggregate_version": 1, "declared_at": DECLARED,
        "severity": "HIGH", "priority": "P2", "category": "TEST", "source": "OPERATOR",
    }
    return {**payload, **changes}


def closed_payload(incident_id: str = INCIDENT, **changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "incident_id": incident_id, "aggregate_version": 4, "declared_at": DECLARED,
        "closed_at": CLOSED, "duration_seconds": 1800,
    }
    return {**payload, **changes}


def publish(
    sessions: sessionmaker[Session], event_type: str, payload: dict[str, Any],
    occurred_at: str = DECLARED,
) -> str:
    event_id = new_id()
    with sessions.begin() as session:
        add_to_outbox(session, integration_event(
            event_id=event_id, event_type=event_type, event_version=1,
            occurred_at=occurred_at, payload=payload,
        ))
    return event_id


def dispatcher(sessions: sessionmaker[Session], clock: FixedClock) -> OutboxDispatcher:
    return OutboxDispatcher(
        sessions, incident_lifecycle_handlers(clock), clock, scope=REQUIRED_EVENT_TYPES)


def projection(
    sessions: sessionmaker[Session], incident_id: str = INCIDENT,
) -> ActiveIncident | None:
    with sessions() as session:
        return SqlActiveIncidentStore(session).get(incident_id)


def count(sessions: sessionmaker[Session], model: Any) -> int:
    with sessions() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def outbox_row(sessions: sessionmaker[Session], event_id: str) -> OutboxRow:
    with sessions() as session:
        row = session.get(OutboxRow, event_id)
        assert row is not None
        return row


def outcomes(sessions: sessionmaker[Session]) -> dict[str, int]:
    with sessions() as session:
        rows = session.scalars(
            select(MetricCounterRow).where(MetricCounterRow.metric == "incident_projection"))
        return {row.label_key: row.count for row in rows}


def test_declaration_then_closure_drive_the_projection(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    declared_id = publish(sessions, "IncidentDeclared", declared_payload())

    report = dispatcher(sessions, clock).dispatch_pending()

    assert (report.delivered, report.failed) == (1, 0)
    active = projection(sessions)
    assert active is not None
    assert active.is_active
    assert (active.severity, active.last_aggregate_version) == ("HIGH", 1)
    assert active.last_event_id == declared_id
    assert outbox_row(sessions, declared_id).dispatched_at is not None

    closed_id = publish(sessions, "IncidentClosed", closed_payload(), occurred_at=CLOSED)
    dispatcher(sessions, clock).dispatch_pending()

    ended = projection(sessions)
    assert ended is not None
    assert not ended.is_active
    assert ended.last_event_id == closed_id
    assert ended.last_aggregate_version == 4
    assert outcomes(sessions) == {"outcome=APPLIED": 2}


def test_projection_write_and_processed_marker_share_the_delivery_transaction(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    event_id = publish(sessions, "IncidentDeclared", declared_payload())

    dispatcher(sessions, clock).dispatch_pending()

    with sessions() as session:
        marker = session.get(ProcessedEventRow, {"consumer": CONSUMER_NAME, "event_id": event_id})
        assert marker is not None
    assert count(sessions, TrustActiveIncidentRow) == 1
    assert outbox_row(sessions, event_id).dispatched_at is not None


def test_a_failure_inside_the_consumer_undoes_projection_marker_and_delivery(
    sessions: sessionmaker[Session], clock: FixedClock, monkeypatch: pytest.MonkeyPatch,
) -> None:
    event_id = publish(sessions, "IncidentDeclared", declared_payload())

    def broken(*_args: object, **_kwargs: object) -> int:
        raise RuntimeError("metric write failed after the projection was saved")

    monkeypatch.setattr(incident_events, "increment", broken)
    report = dispatcher(sessions, clock).dispatch_pending()

    assert (report.delivered, report.failed) == (0, 1)
    assert count(sessions, TrustActiveIncidentRow) == 0
    assert count(sessions, ProcessedEventRow) == 0
    row = outbox_row(sessions, event_id)
    assert row.dispatched_at is None
    assert row.attempts == 1

    monkeypatch.undo()
    retry = dispatcher(sessions, clock).dispatch_pending()

    assert (retry.delivered, retry.failed) == (1, 0)
    assert count(sessions, TrustActiveIncidentRow) == 1
    assert count(sessions, ProcessedEventRow) == 1


def test_redelivery_of_the_same_event_applies_it_once(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    event_id = publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()
    before = projection(sessions)
    with sessions.begin() as session:  # simula uma reentrega da mesma linha da outbox
        row = session.get(OutboxRow, event_id)
        assert row is not None
        row.dispatched_at = None

    report = dispatcher(sessions, clock).dispatch_pending()

    assert report.delivered == 1
    assert projection(sessions) == before
    assert count(sessions, ProcessedEventRow) == 1
    assert outcomes(sessions) == {"outcome=APPLIED": 1}  # a segunda entrega nem chegou a aplicar


def test_a_logical_duplicate_with_a_new_event_id_changes_nothing(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()
    before = projection(sessions)

    publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()

    assert projection(sessions) == before
    assert outcomes(sessions) == {"outcome=APPLIED": 1, "outcome=IGNORED_STALE": 1}
    assert count(sessions, ProcessedEventRow) == 2


def test_closure_before_declaration_never_leaves_the_incident_active(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentClosed", closed_payload(), occurred_at=CLOSED)
    dispatcher(sessions, clock).dispatch_pending()
    tombstone = projection(sessions)
    assert tombstone is not None
    assert not tombstone.is_active
    assert tombstone.severity is None

    publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()

    completed = projection(sessions)
    assert completed is not None
    assert not completed.is_active
    assert completed.severity == "HIGH"
    assert completed.last_aggregate_version == 4
    assert outcomes(sessions) == {"outcome=APPLIED": 1, "outcome=METADATA_COMPLETED": 1}


def test_a_late_declaration_after_the_closure_does_not_reopen_the_incident(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    publish(sessions, "IncidentClosed", closed_payload(), occurred_at=CLOSED)
    dispatcher(sessions, clock).dispatch_pending()
    before = projection(sessions)
    assert before is not None
    assert not before.is_active

    publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()

    assert projection(sessions) == before
    assert outcomes(sessions)["outcome=IGNORED_AFTER_CLOSE"] == 1


def test_events_delivered_in_any_order_converge_to_the_same_state(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    first = new_id()
    other = new_id()
    # Dois incidentes, cada um com declaração e encerramento, em ordem cruzada e invertida.
    for payload in (closed_payload(first), declared_payload(other),
                    declared_payload(first), closed_payload(other)):
        publish(sessions, "IncidentClosed" if "closed_at" in payload else "IncidentDeclared",
                payload)

    dispatcher(sessions, clock).dispatch_pending()

    for incident_id in (first, other):
        state = projection(sessions, incident_id)
        assert state is not None
        assert not state.is_active
        assert state.severity == "HIGH"


def test_an_invalid_event_stays_pending_and_is_not_projected(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    event_id = publish(sessions, "IncidentDeclared", declared_payload(aggregate_version=0))

    report = dispatcher(sessions, clock).dispatch_pending()

    assert (report.delivered, report.failed) == (0, 1)
    row = outbox_row(sessions, event_id)
    assert row.dispatched_at is None
    assert row.attempts == 1
    assert count(sessions, TrustActiveIncidentRow) == 0
    assert count(sessions, ProcessedEventRow) == 0


def test_the_incident_dispatcher_does_not_touch_other_event_types(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    other = publish(sessions, "RollbackDetected", {"registry_id": "r", "trust_epoch": 1})
    publish(sessions, "IncidentDeclared", declared_payload())

    report = dispatcher(sessions, clock).dispatch_pending()

    assert (report.delivered, report.failed) == (1, 0)
    pending = outbox_row(sessions, other)
    assert pending.dispatched_at is None
    assert pending.attempts == 0


def test_a_concurrent_change_to_the_row_is_a_conflict_not_a_lost_update(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    dispatcher(sessions, clock).dispatch_pending()
    stale = projection(sessions)
    assert stale is not None
    changed = ActiveIncident(
        stale.incident_id, stale.severity, stale.declared_at, None, stale.applied_at,
        "someone-else", 2,
    )
    with sessions.begin() as session:
        SqlActiveIncidentStore(session).save(changed, stale)  # outra escrita vence

    with sessions() as session, pytest.raises(ProjectionConflictError):
        SqlActiveIncidentStore(session).save(changed, stale)  # `stale` já não é a linha atual


def test_the_projection_table_rejects_inconsistent_rows(
    sessions: sessionmaker[Session],
) -> None:
    base = {"id": INCIDENT, "declared": DECLARED, "applied": DECLARED, "event": new_id()}
    for statement in (
        "INSERT INTO trust_active_incidents VALUES (:id, 'HIGH', :declared, NULL, :applied, "
        ":event, 0)",
        "INSERT INTO trust_active_incidents VALUES (:id, NULL, :declared, NULL, :applied, "
        ":event, 1)",
    ):
        with sessions() as session, pytest.raises(IntegrityError):
            session.execute(text(statement), base)
            session.flush()


# --------------------------------------------------------------------------- reconstrução

def test_rebuild_restores_the_projection_from_the_outbox_and_is_repeatable(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    publish(sessions, "IncidentClosed", closed_payload(), occurred_at=CLOSED)
    survivor = new_id()
    publish(sessions, "IncidentDeclared", declared_payload(survivor))
    dispatcher(sessions, clock).dispatch_pending()
    expected = {i: projection(sessions, i) for i in (INCIDENT, survivor)}
    processed_before = count(sessions, ProcessedEventRow)
    with sessions.begin() as session:
        session.execute(text("DELETE FROM trust_active_incidents"))

    first = rebuild_active_incidents(sessions, clock)
    second = rebuild_active_incidents(sessions, clock)

    assert (first.events_read, first.applied, first.ignored, first.invalid) == (3, 3, 0, 0)
    # Idempotente: reaplicar os mesmos eventos não muda nada.
    assert (second.events_read, second.applied, second.ignored, second.invalid) == (3, 0, 3, 0)
    for incident_id, state in expected.items():
        rebuilt = projection(sessions, incident_id)
        assert rebuilt is not None and state is not None
        assert (rebuilt.is_active, rebuilt.severity, rebuilt.last_aggregate_version) == (
            state.is_active, state.severity, state.last_aggregate_version)
    # A reconstrução não mexe na deduplicação nem na marca de entrega.
    assert count(sessions, ProcessedEventRow) == processed_before
    with sessions() as session:
        assert session.scalar(
            select(func.count()).select_from(OutboxRow).where(OutboxRow.dispatched_at.is_(None))
        ) == 0


def test_rebuild_with_reset_replaces_a_wrong_projection(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    publish(sessions, "IncidentClosed", closed_payload(), occurred_at=CLOSED)
    dispatcher(sessions, clock).dispatch_pending()
    ghost = new_id()
    with sessions.begin() as session:  # linha que nenhum evento justifica
        session.add(TrustActiveIncidentRow(
            incident_id=ghost, severity="LOW", declared_at=DECLARED, closed_at=None,
            applied_at=DECLARED, last_event_id=new_id(), last_aggregate_version=1))

    keep = rebuild_active_incidents(sessions, clock)
    assert projection(sessions, ghost) is not None  # sem `reset`, nada é removido
    assert keep.invalid == 0

    rebuild_active_incidents(sessions, clock, reset=True)

    assert projection(sessions, ghost) is None
    rebuilt = projection(sessions)
    assert rebuilt is not None
    assert not rebuilt.is_active


def test_rebuild_skips_and_counts_events_outside_the_contract(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    publish(sessions, "IncidentDeclared", declared_payload())
    publish(sessions, "IncidentDeclared", declared_payload(aggregate_version=0))

    report = rebuild_active_incidents(sessions, clock)

    assert (report.events_read, report.invalid) == (2, 1)
    state = projection(sessions)
    assert state is not None
    assert state.is_active


# --------------------------------------------------------------------------- produtor real

def test_events_published_by_incident_response_feed_the_projection(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    repository = SqlIncidentRepository(sessions, clock)
    incident = CreateIncident(repository, clock).execute(
        title="Synthetic", description="", severity=IncidentSeverity.HIGH,
        priority=IncidentPriority.P2, category="TEST", source="OPERATOR",
    )
    dispatcher(sessions, clock).dispatch_pending()
    active = projection(sessions, incident.id)
    assert active is not None
    assert active.is_active
    assert active.severity == "HIGH"
    assert active.last_aggregate_version == 1

    transition = TransitionIncident(repository, clock)
    for status in (IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED):
        clock.advance(60)
        transition.execute(incident_id=incident.id, new_status=status)
    dispatcher(sessions, clock).dispatch_pending()

    ended = projection(sessions, incident.id)
    assert ended is not None
    assert not ended.is_active
    assert ended.last_aggregate_version == 4  # a versão do agregado, não a do schema
    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.version == ended.last_aggregate_version
    assert outcomes(sessions) == {"outcome=APPLIED": 2}
