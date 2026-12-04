"""Persistência de Incident Response: atomicidade, auditoria, outbox e timeline somente inserção.

Roda em SQLite e, com `VERITY_TEST_POSTGRES_URL`, também em PostgreSQL (fixture `database_url`).
"""

import json
from datetime import timedelta
from typing import Any

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from verity.incident_response.application.commands import (
    CreateIncident,
    IncidentNotFoundError,
    TransitionIncident,
)
from verity.incident_response.application.ports import IncidentStoreUnavailableError
from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.errors import (
    IncidentConcurrencyError,
    InvalidIncidentError,
    InvalidIncidentTransitionError,
)
from verity.incident_response.domain.model import Incident, IncidentEvent
from verity.incident_response.infrastructure.orm import IncidentEventRow, IncidentRow
from verity.incident_response.infrastructure.repository import (
    SYSTEM_ACTOR,
    SqlIncidentRepository,
)
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import (
    OutboxRow,
    create_db_engine,
    session_factory,
)
from verity.shared.kernel.clock import to_rfc3339
from verity.shared.kernel.ids import new_id

UNREACHABLE = "postgresql://verity:secret-pw@127.0.0.1:1/verity"


@pytest.fixture
def repository(sessions: sessionmaker[Session], clock: FixedClock) -> SqlIncidentRepository:
    return SqlIncidentRepository(sessions, clock)


def _create(
    repository: SqlIncidentRepository,
    clock: FixedClock,
    *,
    title: str = "Suspicious transaction",
    severity: IncidentSeverity = IncidentSeverity.HIGH,
    priority: IncidentPriority = IncidentPriority.P2,
    category: str = "TRANSACTION_SECURITY",
) -> Incident:
    return CreateIncident(repository, clock).execute(
        title=title,
        description="Synthetic incident",
        severity=severity,
        priority=priority,
        category=category,
        source="OPERATOR",
    )


def _move(
    repository: SqlIncidentRepository,
    clock: FixedClock,
    incident: Incident,
    *statuses: IncidentStatus,
) -> None:
    use_case = TransitionIncident(repository, clock)
    for status in statuses:
        clock.advance(60)
        use_case.execute(incident_id=incident.id, new_status=status)


def _count(sessions: sessionmaker[Session], model: Any) -> int:
    with sessions() as session:
        return int(session.scalar(select(func.count()).select_from(model)) or 0)


def test_create_persists_the_incident_and_its_first_event(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    incident = _create(repository, clock)

    assert repository.get(incident.id) == incident
    events = repository.list_events(incident.id)
    assert [event.event_type for event in events] == [IncidentEventType.CREATED]
    assert events[0].new_status == IncidentStatus.OPEN
    assert events[0].previous_status is None


def test_get_returns_none_for_an_unknown_incident(repository: SqlIncidentRepository) -> None:
    assert repository.get(new_id()) is None
    assert repository.list_events(new_id()) == []


def test_create_writes_audit_and_outbox_in_the_same_transaction(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)

    with sessions() as session:
        log = SqlAuditLog(session, clock)
        entries = log.entries()
        assert [entry.action for entry in entries] == ["INCIDENT_DECLARED"]
        assert entries[0].actor == SYSTEM_ACTOR
        assert entries[0].target == incident.id
        assert entries[0].context == "incident:severity-HIGH:priority-P2"
        assert log.verify().valid
        outbox = session.scalars(select(OutboxRow)).all()
    assert [row.event_type for row in outbox] == ["IncidentDeclared"]
    payload = json.loads(outbox[0].payload_json)
    assert payload == {
        "incident_id": incident.id,
        "aggregate_version": 1,
        "declared_at": to_rfc3339(incident.created_at),
        "severity": "HIGH",
        "priority": "P2",
        "category": "TRANSACTION_SECURITY",
        "source": "OPERATOR",
    }
    # `event_version` é o schema do payload; `aggregate_version` é a versão do agregado.
    assert outbox[0].event_version == 1
    assert outbox[0].occurred_at == to_rfc3339(incident.created_at)
    # Nada de texto livre na integração: nem título nem descrição saem do contexto.
    assert "Suspicious" not in outbox[0].payload_json
    assert "Synthetic" not in outbox[0].payload_json


def test_failed_create_leaves_no_incident_audit_or_event(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = Incident.open(
        title="Orphan event", description="", severity=IncidentSeverity.LOW,
        priority=IncidentPriority.P4, category="TEST", source="TEST", occurred_at=clock.now(),
    )
    foreign_event = IncidentEvent(
        id=new_id(), incident_id=new_id(),  # aponta para outro incidente: viola a FK
        event_type=IncidentEventType.CREATED, occurred_at=clock.now(),
        new_status=IncidentStatus.OPEN,
    )

    with pytest.raises(IncidentStoreUnavailableError):
        repository.create(incident, foreign_event)

    assert _count(sessions, IncidentRow) == 0
    assert _count(sessions, IncidentEventRow) == 0
    assert _count(sessions, OutboxRow) == 0
    with sessions() as session:
        assert SqlAuditLog(session, clock).entries() == []


def test_failure_after_the_writes_rolls_the_whole_create_back(
    repository: SqlIncidentRepository,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("outbox failed")

    monkeypatch.setattr(SqlIncidentRepository, "_publish", broken)

    with pytest.raises(RuntimeError):
        _create(repository, clock)

    assert _count(sessions, IncidentRow) == 0
    assert _count(sessions, IncidentEventRow) == 0
    with sessions() as session:
        assert SqlAuditLog(session, clock).entries() == []


def test_transition_updates_the_incident_and_appends_event_and_audit(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)
    clock.advance(120)

    TransitionIncident(repository, clock).execute(
        incident_id=incident.id,
        new_status=IncidentStatus.INVESTIGATING,
        reason="Triage started",
    )

    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.status == IncidentStatus.INVESTIGATING
    assert stored.version == 2
    assert stored.updated_at == clock.now()
    events = repository.list_events(incident.id)
    assert [event.event_type for event in events] == [
        IncidentEventType.CREATED,
        IncidentEventType.STATUS_CHANGED,
    ]
    assert events[1].previous_status == IncidentStatus.OPEN
    assert events[1].new_status == IncidentStatus.INVESTIGATING
    assert events[1].description == "Triage started"
    with sessions() as session:
        log = SqlAuditLog(session, clock)
        entries = log.entries()
        assert [entry.action for entry in entries] == [
            "INCIDENT_DECLARED",
            "INCIDENT_STATUS_CHANGED",
        ]
        assert entries[1].context == "incident:OPEN->INVESTIGATING:version-2"
        assert log.verify().valid
        # Mudança comum de status não é fato de integração.
        assert session.scalars(select(OutboxRow.event_type)).all() == ["IncidentDeclared"]


def test_failed_transition_changes_nothing(
    repository: SqlIncidentRepository,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    incident = _create(repository, clock)
    _move(repository, clock, incident, IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED)
    audit_before = _audit_actions(sessions, clock)

    def broken(*_args: object, **_kwargs: object) -> None:
        raise RuntimeError("outbox failed")

    monkeypatch.setattr(SqlIncidentRepository, "_publish", broken)
    with pytest.raises(RuntimeError):
        _move(repository, clock, incident, IncidentStatus.CLOSED)  # fecha: publica na outbox

    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.status == IncidentStatus.RESOLVED
    assert stored.closed_at is None
    assert stored.version == 3
    assert len(repository.list_events(incident.id)) == 3
    assert _audit_actions(sessions, clock) == audit_before


def _audit_actions(sessions: sessionmaker[Session], clock: FixedClock) -> list[str]:
    with sessions() as session:
        return [entry.action for entry in SqlAuditLog(session, clock).entries()]


def test_concurrent_transitions_never_overwrite_each_other(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    incident = _create(repository, clock)
    _move(repository, clock, incident, IncidentStatus.INVESTIGATING)
    first = repository.get(incident.id)
    second = repository.get(incident.id)
    assert first is not None
    assert second is not None
    first_event = first.transition(new_status=IncidentStatus.CONTAINMENT, occurred_at=clock.now())
    second_event = second.transition(new_status=IncidentStatus.RESOLVED, occurred_at=clock.now())

    repository.transition(first, first_event)
    with pytest.raises(IncidentConcurrencyError):
        repository.transition(second, second_event)

    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.status == IncidentStatus.CONTAINMENT
    assert stored.version == 3
    assert [event.new_status for event in repository.list_events(incident.id)] == [
        IncidentStatus.OPEN,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.CONTAINMENT,
    ]


def test_transition_of_an_unknown_incident_is_not_found(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    ghost = Incident.open(
        title="Never saved", description="", severity=IncidentSeverity.LOW,
        priority=IncidentPriority.P4, category="TEST", source="TEST", occurred_at=clock.now(),
    )
    event = ghost.transition(new_status=IncidentStatus.INVESTIGATING, occurred_at=clock.now())

    with pytest.raises(IncidentNotFoundError):
        repository.transition(ghost, event)


def test_closing_publishes_incident_closed_with_the_aggregate_version(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)
    declared_at = clock.now()
    _move(repository, clock, incident, IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED)
    with sessions() as session:
        assert session.scalars(select(OutboxRow.event_type)).all() == ["IncidentDeclared"]

    _move(repository, clock, incident, IncidentStatus.CLOSED)

    closed = repository.get(incident.id)
    assert closed is not None
    assert closed.closed_at is not None
    assert closed.version == 4
    with sessions() as session:
        rows = session.scalars(select(OutboxRow).order_by(OutboxRow.occurred_at)).all()
    assert [row.event_type for row in rows] == ["IncidentDeclared", "IncidentClosed"]
    closed_row = rows[1]
    assert json.loads(closed_row.payload_json) == {
        "incident_id": incident.id,
        "aggregate_version": 4,
        "declared_at": to_rfc3339(declared_at),
        "closed_at": to_rfc3339(closed.closed_at),
        "duration_seconds": 180,
    }
    assert closed_row.event_version == 1
    assert closed_row.occurred_at == to_rfc3339(closed.closed_at)


def test_closed_is_terminal_in_the_repository_and_nothing_is_published_again(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)
    _move(
        repository, clock, incident,
        IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED,
    )
    before = repository.get(incident.id)
    outbox_before = _count(sessions, OutboxRow)
    events_before = len(repository.list_events(incident.id))

    with pytest.raises(InvalidIncidentTransitionError):
        _move(repository, clock, incident, IncidentStatus.INVESTIGATING)

    assert repository.get(incident.id) == before
    assert _count(sessions, OutboxRow) == outbox_before
    assert len(repository.list_events(incident.id)) == events_before


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ir_incidents SET status = 'INVESTIGATING', closed_at = NULL",
        "UPDATE ir_incidents SET description = 'rewritten'",
        "UPDATE ir_incidents SET version = version + 1",
    ],
)
def test_the_database_refuses_to_change_a_closed_incident(
    repository: SqlIncidentRepository,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    statement: str,
) -> None:
    incident = _create(repository, clock)
    _move(
        repository, clock, incident,
        IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED,
    )

    with sessions() as session, pytest.raises(IntegrityError, match="terminal"):
        session.execute(text(statement))

    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.status == IncidentStatus.CLOSED
    assert stored.closed_at is not None


def test_the_terminal_trigger_does_not_block_open_incidents(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)

    with sessions.begin() as session:
        session.execute(text("UPDATE ir_incidents SET description = 'edited while open'"))

    stored = repository.get(incident.id)
    assert stored is not None
    assert stored.description == "edited while open"

def test_timeline_keeps_insertion_order_when_timestamps_are_equal(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    incident = _create(repository, clock)
    use_case = TransitionIncident(repository, clock)
    for status in (IncidentStatus.INVESTIGATING, IncidentStatus.CONTAINMENT,
                   IncidentStatus.RESOLVED):
        use_case.execute(incident_id=incident.id, new_status=status)  # mesmo instante

    events = repository.list_events(incident.id)

    assert [event.new_status for event in events] == [
        IncidentStatus.OPEN,
        IncidentStatus.INVESTIGATING,
        IncidentStatus.CONTAINMENT,
        IncidentStatus.RESOLVED,
    ]
    assert len({event.occurred_at for event in events}) == 1


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ir_incident_events SET description = 'tampered'",
        "DELETE FROM ir_incident_events",
    ],
)
def test_timeline_is_append_only(
    repository: SqlIncidentRepository,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    statement: str,
) -> None:
    incident = _create(repository, clock)

    with sessions() as session, pytest.raises(IntegrityError, match="append-only"):
        session.execute(text(statement))

    assert len(repository.list_events(incident.id)) == 1


def test_an_incident_with_a_timeline_cannot_be_deleted(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    _create(repository, clock)

    with sessions() as session, pytest.raises(IntegrityError):
        session.execute(text("DELETE FROM ir_incidents"))
        session.flush()


@pytest.mark.parametrize(
    "statement",
    [
        "UPDATE ir_incidents SET status = 'ARCHIVED'",
        "UPDATE ir_incidents SET severity = 'SEVERE'",
        "UPDATE ir_incidents SET priority = 'P9'",
        "UPDATE ir_incidents SET title = '   '",
        "UPDATE ir_incidents SET version = 0",
        "UPDATE ir_incidents SET status = 'CLOSED', closed_at = NULL",
        "UPDATE ir_incidents SET closed_at = '2026-11-28T12:00:00.000000Z'",
    ],
)
def test_database_constraints_reject_invalid_incidents(
    repository: SqlIncidentRepository,
    sessions: sessionmaker[Session],
    clock: FixedClock,
    statement: str,
) -> None:
    _create(repository, clock)

    with sessions() as session, pytest.raises(IntegrityError):
        session.execute(text(statement))
        session.flush()


def test_event_position_is_unique_per_incident(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    incident = _create(repository, clock)

    with sessions() as session, pytest.raises(IntegrityError):
        session.add(IncidentEventRow(
            id=new_id(), incident_id=incident.id, position=1, event_type="CREATED",
            occurred_at="2026-11-28T12:00:00.000000Z",
        ))
        session.flush()


def test_list_orders_newest_first_and_paginates(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    titles = ["first", "second", "third"]
    for title in titles:
        _create(repository, clock, title=title)
        clock.advance(10)

    page = repository.list(limit=2, offset=0)
    rest = repository.list(limit=2, offset=2)

    assert [incident.title for incident in page] == ["third", "second"]
    assert [incident.title for incident in rest] == ["first"]
    assert repository.count() == 3


def test_list_and_count_apply_filters(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    low = _create(repository, clock, title="Low one", severity=IncidentSeverity.LOW,
                  priority=IncidentPriority.P4)
    _create(repository, clock, title="Critical one", severity=IncidentSeverity.CRITICAL,
            priority=IncidentPriority.P1, category="KEY_MANAGEMENT")
    _move(repository, clock, low, IncidentStatus.INVESTIGATING)

    assert repository.count(status=IncidentStatus.INVESTIGATING) == 1
    assert repository.count(status=IncidentStatus.OPEN) == 1
    assert [i.title for i in repository.list(severity=IncidentSeverity.CRITICAL)] == [
        "Critical one"
    ]
    assert [i.title for i in repository.list(priority=IncidentPriority.P4)] == ["Low one"]
    assert repository.count(search="CRITICAL") == 1  # sem diferenciar maiúsculas
    assert repository.count(search="key_man") == 1  # categoria
    assert repository.count(search=low.id[:8]) == 1  # trecho do identificador
    assert repository.count(severity=IncidentSeverity.LOW, priority=IncidentPriority.P1) == 0


def test_search_treats_like_wildcards_literally(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    _create(repository, clock, title="100% sure")
    _create(repository, clock, title="plain title", category="SECURITY")

    assert repository.count(search="%") == 1
    assert repository.count(search="_") == 1  # só a categoria com sublinhado
    assert repository.count(search="' OR 1=1 --") == 0


def test_summary_counts_by_status_and_active_critical(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    assert repository.summary().total == 0
    _create(repository, clock, severity=IncidentSeverity.CRITICAL)
    done = _create(repository, clock, severity=IncidentSeverity.CRITICAL)
    investigating = _create(repository, clock)
    _move(
        repository, clock, done,
        IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED,
    )
    _move(repository, clock, investigating, IncidentStatus.INVESTIGATING)

    summary = repository.summary()

    assert (summary.total, summary.open, summary.investigating) == (3, 1, 1)
    assert (summary.containment, summary.resolved, summary.closed) == (0, 0, 1)
    assert summary.critical_active == 1


def test_stored_timestamps_keep_microseconds_and_timezone(
    repository: SqlIncidentRepository, clock: FixedClock
) -> None:
    clock.current = clock.current + timedelta(microseconds=123456)
    incident = _create(repository, clock)

    stored = repository.get(incident.id)

    assert stored is not None
    assert stored.created_at == clock.now()
    assert stored.created_at.utcoffset() == timedelta(0)


def test_database_failures_become_a_generic_unavailable_error(clock: FixedClock) -> None:
    engine = create_db_engine(UNREACHABLE)
    repository = SqlIncidentRepository(session_factory(engine), clock)
    try:
        with pytest.raises(IncidentStoreUnavailableError) as error:
            repository.get(new_id())
        with pytest.raises(IncidentStoreUnavailableError):
            repository.summary()
        assert "secret-pw" not in str(error.value)
    finally:
        engine.dispose()


# ------------------------------------------------- referência a incidente anterior (ADR-0019)

def _related(repository: SqlIncidentRepository, clock: FixedClock,
             related_incident_id: str) -> Incident:
    return CreateIncident(repository, clock).execute(
        title="Nova ocorrência", description="Synthetic", severity=IncidentSeverity.MEDIUM,
        priority=IncidentPriority.P3, category="TRANSACTION_SECURITY", source="OPERATOR",
        related_incident_id=related_incident_id)


def _closed(repository: SqlIncidentRepository, clock: FixedClock) -> Incident:
    incident = _create(repository, clock)
    _move(repository, clock, incident,
          IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED)
    return incident


def test_a_new_occurrence_can_reference_a_closed_incident_without_changing_it(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    original = _closed(repository, clock)
    before = repository.get(original.id)
    events_before = _count(sessions, OutboxRow)
    clock.advance(60)
    new = _related(repository, clock, original.id)
    stored = repository.get(new.id)
    assert stored is not None and stored.related_incident_id == original.id
    after = repository.get(original.id)
    assert after == before  # status, versão e datas do original intactos
    # Só a declaração da nova ocorrência vai para a outbox; o original não gera evento.
    assert _count(sessions, OutboxRow) == events_before + 1


@pytest.mark.parametrize("target", ["open", "unknown", "malformed"])
def test_only_an_existing_closed_incident_can_be_referenced(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock,
    target: str,
) -> None:
    open_incident = _create(repository, clock)
    reference = {"open": open_incident.id, "unknown": new_id(), "malformed": "x"}[target]
    count = _count(sessions, IncidentRow)
    with pytest.raises(InvalidIncidentError):
        _related(repository, clock, reference)
    assert _count(sessions, IncidentRow) == count


def test_the_database_refuses_invalid_or_self_references(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    open_incident = _create(repository, clock)
    stamp = to_rfc3339(clock.now())
    insert = text(
        "INSERT INTO ir_incidents (id, title, description, severity, priority, status, "
        "category, source, created_at, updated_at, closed_at, version, related_incident_id) "
        "VALUES (:id, 't', '', 'LOW', 'P4', 'OPEN', 'C', 'S', :at, :at, NULL, 1, :related)")
    own = new_id()
    for related in (open_incident.id, new_id(), own):  # aberto, inexistente, ele mesmo
        with sessions() as session, pytest.raises(IntegrityError, match="related"):
            session.execute(insert, {"id": own, "at": stamp, "related": related})


def test_the_reference_is_immutable_in_the_database(
    repository: SqlIncidentRepository, sessions: sessionmaker[Session], clock: FixedClock
) -> None:
    first, second = _closed(repository, clock), _closed(repository, clock)
    clock.advance(60)
    new = _related(repository, clock, first.id)
    for value in (second.id, None):
        with sessions() as session, pytest.raises(IntegrityError, match="immutable"):
            session.execute(text("UPDATE ir_incidents SET related_incident_id = :v WHERE id = :id"),
                            {"v": value, "id": new.id})
    stored = repository.get(new.id)
    assert stored is not None and stored.related_incident_id == first.id
    # A nova ocorrência segue o próprio ciclo normalmente.
    _move(repository, clock, new, IncidentStatus.INVESTIGATING)
    moved = repository.get(new.id)
    assert moved is not None and moved.status is IncidentStatus.INVESTIGATING
