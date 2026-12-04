"""Repositório SQL de incidentes (SQLite e PostgreSQL).

Cada operação de escrita usa uma única transação: incidente, evento da timeline, auditoria
encadeada e, quando há fato de integração, a outbox. Falha em qualquer parte desfaz tudo.
"""

import builtins
import functools
from collections.abc import Callable
from datetime import datetime
from typing import Any, cast

from sqlalchemy import ColumnElement, CursorResult, func, or_, select, update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from verity.incident_response.application.commands import IncidentNotFoundError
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
)
from verity.incident_response.domain.model import (
    RELATED_INCIDENT_MESSAGE,
    Incident,
    IncidentEvent,
    IncidentSummary,
)
from verity.incident_response.infrastructure.orm import IncidentEventRow, IncidentRow
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.logging import request_id_var
from verity.shared.infrastructure.outbox import add_to_outbox
from verity.shared.kernel.clock import ClockPort, to_rfc3339
from verity.shared.kernel.events import integration_event
from verity.shared.kernel.ids import new_id

# Ator técnico: o projeto ainda não tem autenticação, então não existe usuário a registrar.
SYSTEM_ACTOR = "system:incident-response"
# `event_version` é a versão do schema do payload; `aggregate_version` (no payload) é a versão do
# agregado que originou o evento (ADR-0019). Os dois são independentes.
EVENT_SCHEMA_VERSION = 1
_WRITE_ATTEMPTS = 3  # conflito na sequência da auditoria entre escritas simultâneas


def _unavailable_on_database_error[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """Falha do banco vira `IncidentStoreUnavailableError`, sem repetir a mensagem original."""

    @functools.wraps(method)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return method(*args, **kwargs)
        except SQLAlchemyError as error:
            raise IncidentStoreUnavailableError("incident store unavailable") from error

    return wrapper


def _retry_on_conflict[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """Repete a transação inteira quando a sequência da auditoria colide com outra escrita."""

    @functools.wraps(method)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        for attempt in range(_WRITE_ATTEMPTS):
            try:
                return method(*args, **kwargs)
            except IntegrityError:
                if attempt == _WRITE_ATTEMPTS - 1:
                    raise
        raise AssertionError("unreachable")  # pragma: no cover

    return wrapper


def _parse(value: str) -> datetime:
    return datetime.fromisoformat(value)


def _to_incident(row: IncidentRow) -> Incident:
    try:
        return Incident(
            id=row.id,
            title=row.title,
            description=row.description,
            severity=IncidentSeverity(row.severity),
            priority=IncidentPriority(row.priority),
            status=IncidentStatus(row.status),
            category=row.category,
            source=row.source,
            created_at=_parse(row.created_at),
            updated_at=_parse(row.updated_at),
            closed_at=None if row.closed_at is None else _parse(row.closed_at),
            version=row.version,
            related_incident_id=row.related_incident_id,
        )
    except (ValueError, InvalidIncidentError) as error:
        # Linha fora do contrato do domínio: não é tratada como incidente válido.
        raise IncidentStoreUnavailableError("inconsistent incident record") from error


def _to_event(row: IncidentEventRow) -> IncidentEvent:
    try:
        return IncidentEvent(
            id=row.id,
            incident_id=row.incident_id,
            event_type=IncidentEventType(row.event_type),
            occurred_at=_parse(row.occurred_at),
            previous_status=None if row.previous_status is None
            else IncidentStatus(row.previous_status),
            new_status=None if row.new_status is None else IncidentStatus(row.new_status),
            description=row.description,
        )
    except ValueError as error:
        raise IncidentStoreUnavailableError("inconsistent incident event") from error


def _like_pattern(term: str) -> str:
    escaped = term.lower().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    return f"%{escaped}%"


def _conditions(
    status: IncidentStatus | None,
    severity: IncidentSeverity | None,
    priority: IncidentPriority | None,
    search: str | None,
) -> builtins.list[ColumnElement[bool]]:
    conditions: builtins.list[ColumnElement[bool]] = []
    if status is not None:
        conditions.append(IncidentRow.status == status.value)
    if severity is not None:
        conditions.append(IncidentRow.severity == severity.value)
    if priority is not None:
        conditions.append(IncidentRow.priority == priority.value)
    if search:
        pattern = _like_pattern(search)
        conditions.append(or_(*(
            func.lower(column).like(pattern, escape="\\")
            for column in (IncidentRow.id, IncidentRow.title, IncidentRow.category,
                           IncidentRow.source)
        )))
    return conditions


def _event_row(event: IncidentEvent, position: int) -> IncidentEventRow:
    return IncidentEventRow(
        id=event.id,
        incident_id=event.incident_id,
        position=position,
        event_type=event.event_type.value,
        occurred_at=to_rfc3339(event.occurred_at),
        previous_status=None if event.previous_status is None else event.previous_status.value,
        new_status=None if event.new_status is None else event.new_status.value,
        description=event.description,
    )


class SqlIncidentRepository:
    def __init__(self, sessions: sessionmaker[Session], clock: ClockPort) -> None:
        self._sessions = sessions
        self._clock = clock

    def _publish(
        self, session: Session, event_type: str, payload: dict[str, Any], occurred_at: datetime,
    ) -> None:
        """Grava o evento de integração na outbox, na transação do chamador.

        `occurred_at` é o instante do fato no domínio (declaração ou encerramento), não o da
        gravação. O contrato dos payloads está em `specs/incident-response/integration-events.md`.
        """
        add_to_outbox(session, integration_event(
            event_id=new_id(), event_type=event_type, event_version=EVENT_SCHEMA_VERSION,
            occurred_at=to_rfc3339(occurred_at), payload=payload,
            correlation_id=request_id_var.get(),
        ))

    @_unavailable_on_database_error
    @_retry_on_conflict
    def create(self, incident: Incident, event: IncidentEvent) -> None:
        with self._sessions.begin() as session:
            if incident.related_incident_id is not None:
                related = session.get(IncidentRow, incident.related_incident_id)
                if related is None or related.status != IncidentStatus.CLOSED.value:
                    raise InvalidIncidentError(RELATED_INCIDENT_MESSAGE)
            session.add(IncidentRow(
                id=incident.id, title=incident.title, description=incident.description,
                severity=incident.severity.value, priority=incident.priority.value,
                status=incident.status.value, category=incident.category,
                source=incident.source, created_at=to_rfc3339(incident.created_at),
                updated_at=to_rfc3339(incident.updated_at),
                closed_at=None if incident.closed_at is None
                else to_rfc3339(incident.closed_at),
                version=incident.version,
                related_incident_id=incident.related_incident_id,
            ))
            session.flush()  # o incidente existe antes do evento que o referencia
            session.add(_event_row(event, position=1))
            SqlAuditLog(session, self._clock).append(
                actor=SYSTEM_ACTOR, action="INCIDENT_DECLARED", target=incident.id,
                context=f"incident:severity-{incident.severity.value}"
                        f":priority-{incident.priority.value}",
            )
            # Sem título nem descrição: só identificadores e classificação.
            self._publish(session, "IncidentDeclared", {
                "incident_id": incident.id, "aggregate_version": incident.version,
                "declared_at": to_rfc3339(incident.created_at),
                "severity": incident.severity.value, "priority": incident.priority.value,
                "category": incident.category, "source": incident.source,
            }, occurred_at=incident.created_at)

    @_unavailable_on_database_error
    def get(self, incident_id: str) -> Incident | None:
        with self._sessions() as session:
            row = session.get(IncidentRow, incident_id)
            return None if row is None else _to_incident(row)

    @_unavailable_on_database_error
    @_retry_on_conflict
    def transition(self, incident: Incident, event: IncidentEvent) -> None:
        """Grava a transição já aplicada ao agregado (versão nova = versão lida + 1).

        O UPDATE só acontece se a versão no banco ainda for a lida: duas transições
        concorrentes sobre a mesma versão nunca se sobrepõem, a segunda recebe conflito.
        """
        read_version = incident.version - 1
        with self._sessions.begin() as session:
            result = cast(CursorResult[Any], session.execute(
                update(IncidentRow)
                .where(IncidentRow.id == incident.id, IncidentRow.version == read_version)
                .values(
                    status=incident.status.value,
                    updated_at=to_rfc3339(incident.updated_at),
                    closed_at=None if incident.closed_at is None
                    else to_rfc3339(incident.closed_at),
                    version=incident.version,
                )
            ))
            if result.rowcount != 1:
                exists = session.scalar(
                    select(IncidentRow.id).where(IncidentRow.id == incident.id))
                if exists is None:
                    raise IncidentNotFoundError(incident.id)
                raise IncidentConcurrencyError("Incident was changed by another request.")
            last_position = session.scalar(
                select(func.max(IncidentEventRow.position))
                .where(IncidentEventRow.incident_id == incident.id)) or 0
            session.add(_event_row(event, position=last_position + 1))
            previous = "none" if event.previous_status is None else event.previous_status.value
            new = "none" if event.new_status is None else event.new_status.value
            SqlAuditLog(session, self._clock).append(
                actor=SYSTEM_ACTOR, action="INCIDENT_STATUS_CHANGED", target=incident.id,
                context=f"incident:{previous}->{new}:version-{incident.version}",
            )
            if incident.status is IncidentStatus.CLOSED and incident.closed_at is not None:
                duration = incident.closed_at - incident.created_at
                self._publish(session, "IncidentClosed", {
                    "incident_id": incident.id, "aggregate_version": incident.version,
                    "declared_at": to_rfc3339(incident.created_at),
                    "closed_at": to_rfc3339(incident.closed_at),
                    "duration_seconds": max(0, int(duration.total_seconds())),
                }, occurred_at=incident.closed_at)

    @_unavailable_on_database_error
    def list(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> builtins.list[Incident]:
        statement = (
            select(IncidentRow)
            .where(*_conditions(status, severity, priority, search))
            .order_by(IncidentRow.created_at.desc(), IncidentRow.id.desc())
            .limit(limit).offset(offset)
        )
        with self._sessions() as session:
            return [_to_incident(row) for row in session.scalars(statement)]

    @_unavailable_on_database_error
    def count(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
    ) -> int:
        statement = select(func.count()).select_from(IncidentRow).where(
            *_conditions(status, severity, priority, search))
        with self._sessions() as session:
            return int(session.scalar(statement) or 0)

    @_unavailable_on_database_error
    def summary(self) -> IncidentSummary:
        with self._sessions() as session:
            by_status = dict(session.execute(
                select(IncidentRow.status, func.count()).group_by(IncidentRow.status)
            ).tuples().all())
            critical_active = session.scalar(
                select(func.count()).select_from(IncidentRow).where(
                    IncidentRow.severity == IncidentSeverity.CRITICAL.value,
                    IncidentRow.status != IncidentStatus.CLOSED.value)) or 0
        return IncidentSummary(
            total=sum(by_status.values()),
            open=by_status.get(IncidentStatus.OPEN.value, 0),
            investigating=by_status.get(IncidentStatus.INVESTIGATING.value, 0),
            containment=by_status.get(IncidentStatus.CONTAINMENT.value, 0),
            resolved=by_status.get(IncidentStatus.RESOLVED.value, 0),
            closed=by_status.get(IncidentStatus.CLOSED.value, 0),
            critical_active=int(critical_active),
        )

    @_unavailable_on_database_error
    def list_events(self, incident_id: str) -> builtins.list[IncidentEvent]:
        statement = (
            select(IncidentEventRow)
            .where(IncidentEventRow.incident_id == incident_id)
            .order_by(IncidentEventRow.position)
        )
        with self._sessions() as session:
            return [_to_event(row) for row in session.scalars(statement)]
