"""Consumidor da projeção de incidentes ativos: handlers da outbox, repositório e reconstrução.

Os handlers rodam na sessão do despachante. A escrita na projeção, a linha de
`shared_processed_events` (`process_once`) e a marca `dispatched_at` da outbox entram na mesma
transação: falha em qualquer ponto desfaz as três e o evento é reentregue (ADR-0015, ADR-0017).
"""

import json
import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session, sessionmaker

from verity.shared.infrastructure.db import OutboxRow
from verity.shared.infrastructure.metrics_store import increment
from verity.shared.infrastructure.outbox import Handler, process_once
from verity.shared.kernel.clock import ClockPort, to_rfc3339
from verity.shared.kernel.events import EventEnvelope, integration_event
from verity.trust.application.incident_projection import ProjectIncidentLifecycle
from verity.trust.application.ports import ProjectionConflictError
from verity.trust.domain.incident_projection import (
    INCIDENT_CLOSED,
    INCIDENT_DECLARED,
    ActiveIncident,
    InvalidIncidentEventError,
    ProjectionOutcome,
)
from verity.trust.infrastructure.orm import TrustActiveIncidentRow

logger = logging.getLogger(__name__)

# Nome gravado em `shared_processed_events.consumer`. Mudá-lo faz todos os eventos serem
# reaplicados (a projeção é idempotente por versão), então só deve mudar de forma deliberada.
CONSUMER_NAME = "trust.incident_projection"
REQUIRED_EVENT_TYPES = (INCIDENT_DECLARED, INCIDENT_CLOSED)


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _to_domain(row: TrustActiveIncidentRow) -> ActiveIncident:
    return ActiveIncident(
        incident_id=row.incident_id, severity=row.severity, declared_at=_parse(row.declared_at),
        closed_at=None if row.closed_at is None else _parse(row.closed_at),
        applied_at=_parse(row.applied_at), last_event_id=row.last_event_id,
        last_aggregate_version=row.last_aggregate_version,
    )


class SqlActiveIncidentStore:
    """Repositório da projeção, preso à sessão (e à transação) do chamador."""

    def __init__(self, session: Session) -> None:
        self._session = session

    def get(self, incident_id: str) -> ActiveIncident | None:
        row = self._session.get(TrustActiveIncidentRow, incident_id)
        return None if row is None else _to_domain(row)

    def save(self, incident: ActiveIncident, previous: ActiveIncident | None) -> None:
        values = {
            "severity": incident.severity,
            "declared_at": to_rfc3339(incident.declared_at),
            "closed_at": None if incident.closed_at is None else to_rfc3339(incident.closed_at),
            "applied_at": to_rfc3339(incident.applied_at),
            "last_event_id": incident.last_event_id,
            "last_aggregate_version": incident.last_aggregate_version,
        }
        if previous is None:
            # Outra transação que crie a mesma linha faz o flush falhar na chave primária.
            self._session.add(TrustActiveIncidentRow(incident_id=incident.incident_id, **values))
            self._session.flush()
            return
        result = cast(CursorResult[Any], self._session.execute(
            update(TrustActiveIncidentRow)
            .where(TrustActiveIncidentRow.incident_id == incident.incident_id,
                   TrustActiveIncidentRow.last_event_id == previous.last_event_id)
            .values(**values)
        ))
        if result.rowcount != 1:
            raise ProjectionConflictError(incident.incident_id)


def incident_lifecycle_handlers(clock: ClockPort) -> dict[str, list[Handler]]:
    """Um handler por tipo de evento obrigatório, prontos para o `OutboxDispatcher`."""

    def handle(session: Session, envelope: EventEnvelope) -> None:
        def apply() -> None:
            outcome = ProjectIncidentLifecycle(SqlActiveIncidentStore(session), clock).execute(
                envelope)
            increment(session, clock, "incident_projection", {"outcome": outcome.value})
            lag = int((clock.now() - _parse(envelope.occurred_at)).total_seconds())
            logger.info("incident event applied to projection", extra={
                "event_id": envelope.event_id, "event_type": envelope.event_type,
                "outcome": outcome.value, "lag_seconds": lag})

        process_once(session, CONSUMER_NAME, envelope, clock, apply)

    return {event_type: [handle] for event_type in REQUIRED_EVENT_TYPES}


@dataclass(frozen=True)
class RebuildReport:
    events_read: int
    applied: int
    ignored: int
    invalid: int


def rebuild_active_incidents(
    sessions: sessionmaker[Session], clock: ClockPort, *, reset: bool = False,
) -> RebuildReport:
    """Reaplica à projeção todos os eventos de incidente guardados na outbox (ADR-0017).

    Não toca em `shared_processed_events` nem em `dispatched_at`: a deduplicação do consumidor
    continua valendo para entregas futuras. A reaplicação é idempotente (regra de versão), então
    repetir o procedimento não muda o resultado. Com `reset`, a projeção (dado derivado, de
    Trust) é esvaziada antes, na mesma transação. Evento fora do contrato é contado e registrado
    no log, sem interromper a reconstrução. Uma única transação: tudo ou nada.
    """
    applied = ignored = invalid = 0
    with sessions.begin() as session:
        if reset:
            for stale in session.scalars(select(TrustActiveIncidentRow)):
                session.delete(stale)
            session.flush()
        rows = session.scalars(
            select(OutboxRow)
            .where(OutboxRow.event_type.in_(REQUIRED_EVENT_TYPES))
            .order_by(OutboxRow.occurred_at, OutboxRow.event_id)
        ).all()
        projector = ProjectIncidentLifecycle(SqlActiveIncidentStore(session), clock)
        for row in rows:
            try:
                envelope = integration_event(
                    event_id=row.event_id, event_type=row.event_type,
                    event_version=row.event_version, occurred_at=row.occurred_at,
                    payload=_payload(row), correlation_id=row.correlation_id)
                outcome = projector.execute(envelope)
            except ValueError:  # inclui InvalidIncidentEventError e o contrato do envelope
                logger.error("incident projection rebuild skipped an invalid event",
                             extra={"event_id": row.event_id, "event_type": row.event_type})
                invalid += 1
                continue
            if outcome in (ProjectionOutcome.APPLIED, ProjectionOutcome.METADATA_COMPLETED):
                applied += 1
            else:
                ignored += 1
    return RebuildReport(len(rows), applied, ignored, invalid)


def _payload(row: OutboxRow) -> dict[str, object]:
    loaded = json.loads(row.payload_json)
    if not isinstance(loaded, dict):
        raise InvalidIncidentEventError("payload must be an object")
    return loaded
