import logging

import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from verity.shared.infrastructure.db import OutboxRow, ProcessedEventRow
from verity.shared.infrastructure.outbox import (
    DispatcherConfigurationError,
    OutboxDispatcher,
    add_to_outbox,
    process_once,
)
from verity.shared.kernel.events import EventEnvelope, integration_event
from verity.shared.kernel.ids import new_id


def _publish(sessions: sessionmaker[Session], event_type: str = "SigningKeyRevoked") -> str:
    event_id = new_id()
    with sessions.begin() as session:
        add_to_outbox(session, integration_event(
            event_id=event_id, event_type=event_type, event_version=1,
            occurred_at="2026-11-28T12:00:00.000000Z", payload={"key_id": "k-1"},
        ))
    return event_id


def test_dispatcher_delivers_and_marks_event(sessions: sessionmaker[Session],
                                             clock: FixedClock) -> None:
    received: list[EventEnvelope] = []
    event_id = _publish(sessions)
    dispatcher = OutboxDispatcher(
        sessions, {"SigningKeyRevoked": [lambda _s, env: received.append(env)]}, clock,
    )
    assert dispatcher.dispatch_pending().delivered == 1
    assert [env.event_id for env in received] == [event_id]
    assert dict(received[0].payload) == {"key_id": "k-1"}
    assert dispatcher.dispatch_pending().delivered == 0  # já despachado


def test_failed_handler_keeps_event_pending_and_retries(sessions: sessionmaker[Session],
                                                         clock: FixedClock) -> None:
    calls: list[str] = []

    def flaky(_session: Session, envelope: EventEnvelope) -> None:
        calls.append(envelope.event_id)
        if len(calls) == 1:
            raise RuntimeError("consumer unavailable")

    event_id = _publish(sessions)
    dispatcher = OutboxDispatcher(sessions, {"SigningKeyRevoked": [flaky]}, clock)
    first = dispatcher.dispatch_pending()
    assert (first.delivered, first.failed) == (0, 1)
    with sessions() as session:
        row = session.get(OutboxRow, event_id)
        assert row is not None
        assert (row.dispatched_at, row.attempts) == (None, 1)
    assert dispatcher.dispatch_pending().delivered == 1
    assert calls == [event_id, event_id]  # pelo menos uma vez: houve reentrega


def test_idempotent_consumer_applies_effect_once_under_redelivery(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    effects: list[str] = []

    def consumer(session: Session, envelope: EventEnvelope) -> None:
        process_once(session, "trust.incident_projection", envelope, clock,
                     lambda: effects.append(envelope.event_id))

    event_id = _publish(sessions, "IncidentDeclared")
    with sessions() as session:
        row = session.get(OutboxRow, event_id)
        assert row is not None
        envelope = integration_event(event_id=row.event_id, event_type=row.event_type,
                                     event_version=row.event_version,
                                     occurred_at=row.occurred_at, payload={})
    # Simula reentrega: o mesmo evento chega duas vezes ao consumidor.
    for _ in range(2):
        with sessions.begin() as session:
            consumer(session, envelope)
    assert effects == [event_id]
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProcessedEventRow)) == 1

def _row(sessions: sessionmaker[Session], event_id: str) -> OutboxRow:
    with sessions() as session:
        row = session.get(OutboxRow, event_id)
        assert row is not None
        return row


def test_event_without_a_handler_is_not_marked_as_delivered(
    sessions: sessionmaker[Session], clock: FixedClock, caplog: pytest.LogCaptureFixture,
) -> None:
    event_id = _publish(sessions, "SigningKeyRevoked")
    dispatcher = OutboxDispatcher(sessions, {}, clock)

    with caplog.at_level(logging.ERROR, logger="verity.shared.infrastructure.outbox"):
        report = dispatcher.dispatch_pending()

    assert (report.delivered, report.failed) == (0, 1)
    row = _row(sessions, event_id)
    assert row.dispatched_at is None
    assert row.attempts == 1
    assert any("no handler registered" in record.getMessage() for record in caplog.records)
    assert any(getattr(record, "event_id", None) == event_id for record in caplog.records)


def test_event_without_a_handler_keeps_failing_and_is_delivered_once_a_handler_exists(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    event_id = _publish(sessions, "SigningKeyRevoked")
    OutboxDispatcher(sessions, {}, clock).dispatch_pending()
    OutboxDispatcher(sessions, {}, clock).dispatch_pending()
    assert _row(sessions, event_id).attempts == 2
    received: list[str] = []
    dispatcher = OutboxDispatcher(
        sessions, {"SigningKeyRevoked": [lambda _s, env: received.append(env.event_id)]}, clock,
    )

    report = dispatcher.dispatch_pending()

    assert (report.delivered, report.failed) == (1, 0)
    assert received == [event_id]
    assert _row(sessions, event_id).dispatched_at is not None


def test_handled_events_are_delivered_while_unhandled_ones_stay_pending(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    handled = _publish(sessions, "SigningKeyRevoked")
    unhandled = _publish(sessions, "RollbackDetected")
    dispatcher = OutboxDispatcher(sessions, {"SigningKeyRevoked": [lambda _s, _e: None]}, clock)

    report = dispatcher.dispatch_pending()

    assert (report.delivered, report.failed) == (1, 1)
    assert _row(sessions, handled).dispatched_at is not None
    assert _row(sessions, unhandled).dispatched_at is None


def test_a_scoped_dispatcher_cannot_be_built_without_every_handler(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    handlers = {"IncidentDeclared": [lambda _s, _e: None]}

    with pytest.raises(DispatcherConfigurationError, match="IncidentClosed"):
        OutboxDispatcher(sessions, handlers, clock, scope=("IncidentDeclared", "IncidentClosed"))
    with pytest.raises(DispatcherConfigurationError):
        OutboxDispatcher(sessions, {"IncidentClosed": []}, clock, scope=("IncidentClosed",))


def test_a_scoped_dispatcher_leaves_other_event_types_untouched(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    in_scope = _publish(sessions, "IncidentDeclared")
    out_of_scope = _publish(sessions, "RollbackDetected")
    dispatcher = OutboxDispatcher(
        sessions, {"IncidentDeclared": [lambda _s, _e: None]}, clock, scope=("IncidentDeclared",),
    )

    report = dispatcher.dispatch_pending()

    assert (report.delivered, report.failed) == (1, 0)
    assert _row(sessions, in_scope).dispatched_at is not None
    pending = _row(sessions, out_of_scope)
    assert pending.dispatched_at is None
    assert pending.attempts == 0  # nem entregue, nem contada como falha: fora do escopo


def test_a_failing_handler_rolls_back_its_writes_and_the_processed_marker(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    event_id = _publish(sessions, "IncidentDeclared")
    attempts = {"count": 0}

    def handler(session: Session, envelope: EventEnvelope) -> None:
        def effect() -> None:
            attempts["count"] += 1
            if attempts["count"] == 1:
                raise RuntimeError("projection failed after reading")

        process_once(session, "test.consumer", envelope, clock, effect)

    dispatcher = OutboxDispatcher(sessions, {"IncidentDeclared": [handler]}, clock)

    first = dispatcher.dispatch_pending()
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProcessedEventRow)) == 0
    assert (first.delivered, first.failed) == (0, 1)
    assert _row(sessions, event_id).dispatched_at is None

    second = dispatcher.dispatch_pending()

    assert (second.delivered, second.failed) == (1, 0)
    assert attempts["count"] == 2
    with sessions() as session:
        assert session.scalar(select(func.count()).select_from(ProcessedEventRow)) == 1
    assert _row(sessions, event_id).dispatched_at is not None


def test_a_malformed_outbox_row_fails_the_delivery_instead_of_crashing_the_cycle(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    bad = new_id()
    with sessions.begin() as session:
        session.add(OutboxRow(event_id=bad, event_type="IncidentDeclared", event_version=1,
                              payload_json="{not json", occurred_at="2026-11-28T12:00:00.000000Z",
                              attempts=0))
    good = _publish(sessions, "IncidentDeclared")
    dispatcher = OutboxDispatcher(sessions, {"IncidentDeclared": [lambda _s, _e: None]}, clock)

    report = dispatcher.dispatch_pending()

    assert (report.delivered, report.failed) == (1, 1)
    assert _row(sessions, bad).dispatched_at is None
    assert _row(sessions, good).dispatched_at is not None
