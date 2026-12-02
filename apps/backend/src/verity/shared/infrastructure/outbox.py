"""Transactional outbox (ADR-0015) com entrega pelo menos uma vez e consumo idempotente."""

import json
import logging
from collections.abc import Callable, Collection, Mapping, Sequence
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from verity.shared.infrastructure.db import OutboxRow, ProcessedEventRow
from verity.shared.kernel.clock import ClockPort, to_rfc3339
from verity.shared.kernel.events import EventEnvelope, integration_event

logger = logging.getLogger(__name__)

Handler = Callable[[Session, EventEnvelope], None]


def add_to_outbox(session: Session, envelope: EventEnvelope) -> None:
    """Grava o evento na sessão do chamador, na mesma transação do agregado (CN-15)."""
    session.add(OutboxRow(
        event_id=envelope.event_id, event_type=envelope.event_type,
        event_version=envelope.event_version,
        payload_json=json.dumps(dict(envelope.payload), sort_keys=True, separators=(",", ":")),
        occurred_at=envelope.occurred_at, correlation_id=envelope.correlation_id, attempts=0,
    ))


def process_once(
    session: Session, consumer: str, envelope: EventEnvelope, clock: ClockPort,
    action: Callable[[], None],
) -> bool:
    """Executa `action` só se o par (consumer, event_id) ainda não foi processado."""
    seen = session.get(ProcessedEventRow, {"consumer": consumer, "event_id": envelope.event_id})
    if seen is not None:
        return False
    action()
    session.add(ProcessedEventRow(
        consumer=consumer, event_id=envelope.event_id, processed_at=to_rfc3339(clock.now()),
    ))
    return True


@dataclass(frozen=True)
class DispatchReport:
    delivered: int
    failed: int


class DispatcherConfigurationError(RuntimeError):
    """O despachante foi configurado para tipos de evento sem handler registrado."""


class OutboxDispatcher:
    """Entrega eventos pendentes aos handlers, pelo menos uma vez (ADR-0015).

    Um evento só é marcado como entregue depois que todos os handlers do seu tipo rodaram e a
    transação foi confirmada. Tipo sem handler registrado é falha de entrega: o evento continua
    pendente, a tentativa é contada e o erro é registrado no log. Nada é descartado em silêncio.

    `scope` limita o despachante a certos tipos de evento. Cada tipo do escopo precisa ter
    handler já na construção (`DispatcherConfigurationError` caso contrário), então um
    despachante mal configurado nem chega a existir. Os demais tipos continuam pendentes e
    intocados. Sem `scope`, todo evento pendente é considerado e os sem handler falham.
    """

    def __init__(
        self, sessions: sessionmaker[Session], handlers: Mapping[str, Sequence[Handler]],
        clock: ClockPort, scope: Collection[str] | None = None,
    ) -> None:
        self._scope = None if scope is None else frozenset(scope)
        if self._scope is not None:
            missing = sorted(name for name in self._scope if not handlers.get(name))
            if missing:
                raise DispatcherConfigurationError(
                    f"no handler registered for event types: {', '.join(missing)}")
        self._sessions = sessions
        self._handlers = handlers
        self._clock = clock

    def dispatch_pending(self, limit: int = 100) -> DispatchReport:
        statement = select(OutboxRow.event_id).where(OutboxRow.dispatched_at.is_(None))
        if self._scope is not None:
            statement = statement.where(OutboxRow.event_type.in_(sorted(self._scope)))
        statement = statement.order_by(OutboxRow.occurred_at, OutboxRow.event_id).limit(limit)
        with self._sessions() as session:
            pending = list(session.scalars(statement))
        delivered = failed = 0
        for event_id in pending:
            if self._deliver(event_id):
                delivered += 1
            else:
                failed += 1
        return DispatchReport(delivered, failed)

    def _deliver(self, event_id: str) -> bool:
        with self._sessions() as session:
            row = session.get(OutboxRow, event_id)
            if row is None or row.dispatched_at is not None:
                return True
            event_type = row.event_type  # lido antes de qualquer rollback
            handlers = self._handlers.get(event_type, ())
            if not handlers:
                logger.error("outbox delivery failed: no handler registered",
                             extra={"event_id": event_id, "event_type": event_type})
                session.rollback()
                self._record_failure(event_id)
                return False
            try:
                envelope = integration_event(
                    event_id=row.event_id, event_type=event_type,
                    event_version=row.event_version, occurred_at=row.occurred_at,
                    payload=json.loads(row.payload_json), correlation_id=row.correlation_id,
                )
                for handler in handlers:
                    handler(session, envelope)
                row.dispatched_at = to_rfc3339(self._clock.now())
                session.commit()
                return True
            except Exception:
                session.rollback()
                logger.exception("outbox delivery failed",
                                 extra={"event_id": event_id, "event_type": event_type})
                self._record_failure(event_id)
                return False

    def _record_failure(self, event_id: str) -> None:
        with self._sessions() as retry_session:
            retry_row = retry_session.get(OutboxRow, event_id)
            if retry_row is not None:
                retry_row.attempts += 1
                retry_session.commit()
