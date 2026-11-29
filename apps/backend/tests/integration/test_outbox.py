from sqlalchemy import func, select
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from verity.shared.infrastructure.db import OutboxRow, ProcessedEventRow
from verity.shared.infrastructure.outbox import OutboxDispatcher, add_to_outbox, process_once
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
