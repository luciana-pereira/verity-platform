"""Projeção local de incidentes ativos (ADR-0017). Regra pura, sem banco nem framework.

Trust não conhece o modelo de Incident Response: só o contrato dos eventos de integração
`IncidentDeclared` e `IncidentClosed` (`specs/incident-response/integration-events.md`).

Regras de aplicação (ADR-0019, proposta):
- `aggregate_version` ordena as mudanças do mesmo `incident_id`. Evento com versão menor ou
  igual à já aplicada é duplicata lógica ou atrasado e não altera nada.
- `closed_at` preenchido é terminal: nenhum evento reativa o incidente.
- `IncidentClosed` de incidente desconhecido grava uma lápide (encerrada, sem `severity`). Uma
  `IncidentDeclared` atrasada só completa a severidade da lápide e nunca a reativa.
- Lacunas de versão são aceitas: a versão só ordena, não precisa ser contígua.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from verity.shared.kernel.ids import is_valid_id

INCIDENT_DECLARED = "IncidentDeclared"
INCIDENT_CLOSED = "IncidentClosed"
SUPPORTED_EVENT_VERSION = 1
_SEVERITY = re.compile(r"[A-Z][A-Z0-9_]{0,15}")


class InvalidIncidentEventError(ValueError):
    """Evento fora do contrato: não é aplicado e permanece pendente na outbox."""


class ProjectionOutcome(StrEnum):
    APPLIED = "APPLIED"
    METADATA_COMPLETED = "METADATA_COMPLETED"
    IGNORED_STALE = "IGNORED_STALE"
    IGNORED_AFTER_CLOSE = "IGNORED_AFTER_CLOSE"


@dataclass(frozen=True, slots=True)
class IncidentLifecycleEvent:
    event_id: str
    event_type: str
    incident_id: str
    aggregate_version: int
    occurred_at: datetime
    declared_at: datetime
    closed_at: datetime | None = None
    severity: str | None = None


@dataclass(frozen=True, slots=True)
class ActiveIncident:
    incident_id: str
    severity: str | None  # ausente só na lápide, até a declaração atrasada chegar
    declared_at: datetime
    closed_at: datetime | None
    applied_at: datetime
    last_event_id: str
    last_aggregate_version: int

    @property
    def is_active(self) -> bool:
        return self.closed_at is None


def parse_timestamp(value: object, field: str) -> datetime:
    if not isinstance(value, str):
        raise InvalidIncidentEventError(f"{field} must be an RFC 3339 string")
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        raise InvalidIncidentEventError(f"{field} is not a valid timestamp") from None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise InvalidIncidentEventError(f"{field} must have a timezone")
    return parsed


def parse_lifecycle_event(
    *, event_id: str, event_type: str, event_version: int, occurred_at: str, payload: object,
) -> IncidentLifecycleEvent:
    """Valida o evento recebido e o converte; qualquer desvio do contrato é recusado."""
    if event_type not in (INCIDENT_DECLARED, INCIDENT_CLOSED):
        raise InvalidIncidentEventError("unsupported event type")
    if event_version != SUPPORTED_EVENT_VERSION:
        raise InvalidIncidentEventError("unsupported event_version")
    if not isinstance(payload, dict):
        raise InvalidIncidentEventError("payload must be an object")
    incident_id = payload.get("incident_id")
    if not isinstance(incident_id, str) or not is_valid_id(incident_id):
        raise InvalidIncidentEventError("incident_id must be a UUID v4")
    version = payload.get("aggregate_version")
    if isinstance(version, bool) or not isinstance(version, int) or version < 1:
        raise InvalidIncidentEventError("aggregate_version must be a positive integer")
    when = parse_timestamp(occurred_at, "occurred_at")
    declared_at = parse_timestamp(payload.get("declared_at"), "declared_at")
    if event_type == INCIDENT_DECLARED:
        severity = payload.get("severity")
        if not isinstance(severity, str) or not _SEVERITY.fullmatch(severity):
            raise InvalidIncidentEventError("severity must be an uppercase code")
        return IncidentLifecycleEvent(
            event_id, event_type, incident_id, version, when,
            declared_at=declared_at, severity=severity,
        )
    closed_at = parse_timestamp(payload.get("closed_at"), "closed_at")
    duration = payload.get("duration_seconds")
    if isinstance(duration, bool) or not isinstance(duration, int) or duration < 0:
        raise InvalidIncidentEventError("duration_seconds must be a non-negative integer")
    if closed_at < declared_at:
        raise InvalidIncidentEventError("closed_at precedes declared_at")
    return IncidentLifecycleEvent(
        event_id, event_type, incident_id, version, when,
        declared_at=declared_at, closed_at=closed_at,
    )


def apply_lifecycle_event(
    current: ActiveIncident | None, event: IncidentLifecycleEvent, applied_at: datetime,
) -> tuple[ActiveIncident | None, ProjectionOutcome]:
    """Devolve o novo estado (ou `None` se nada muda) e o que aconteceu com o evento."""
    if event.event_type == INCIDENT_DECLARED:
        return _apply_declared(current, event, applied_at)
    return _apply_closed(current, event, applied_at)


def _apply_declared(
    current: ActiveIncident | None, event: IncidentLifecycleEvent, applied_at: datetime,
) -> tuple[ActiveIncident | None, ProjectionOutcome]:
    if current is None:
        created = ActiveIncident(
            event.incident_id, event.severity, event.declared_at, None, applied_at,
            event.event_id, event.aggregate_version,
        )
        return created, ProjectionOutcome.APPLIED
    if current.closed_at is not None:
        # Encerrado é terminal. Só a lápide (sem severidade) recebe o dado que falta.
        if current.severity is None:
            completed = ActiveIncident(
                current.incident_id, event.severity, current.declared_at, current.closed_at,
                applied_at, event.event_id, current.last_aggregate_version,
            )
            return completed, ProjectionOutcome.METADATA_COMPLETED
        return None, ProjectionOutcome.IGNORED_AFTER_CLOSE
    # Linha ativa: declaração repetida ou mais antiga que a já aplicada.
    return None, ProjectionOutcome.IGNORED_STALE


def _apply_closed(
    current: ActiveIncident | None, event: IncidentLifecycleEvent, applied_at: datetime,
) -> tuple[ActiveIncident | None, ProjectionOutcome]:
    if current is None:
        tombstone = ActiveIncident(
            event.incident_id, None, event.declared_at, event.closed_at, applied_at,
            event.event_id, event.aggregate_version,
        )
        return tombstone, ProjectionOutcome.APPLIED
    if current.closed_at is not None:
        return None, ProjectionOutcome.IGNORED_AFTER_CLOSE
    if event.aggregate_version <= current.last_aggregate_version:
        return None, ProjectionOutcome.IGNORED_STALE
    closed = ActiveIncident(
        current.incident_id, current.severity, current.declared_at,
        event.closed_at, applied_at, event.event_id, event.aggregate_version,
    )
    return closed, ProjectionOutcome.APPLIED
