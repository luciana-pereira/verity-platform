from dataclasses import dataclass
from datetime import datetime

from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.errors import (
    InvalidIncidentError,
    InvalidIncidentTransitionError,
)
from verity.shared.kernel.ids import is_valid_id, new_id

ALLOWED_TRANSITIONS = {
    IncidentStatus.OPEN: {
        IncidentStatus.INVESTIGATING,
    },
    IncidentStatus.INVESTIGATING: {
        IncidentStatus.CONTAINMENT,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.CONTAINMENT: {
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
    },
    IncidentStatus.RESOLVED: {
        IncidentStatus.INVESTIGATING,
        IncidentStatus.CLOSED,
    },
    # Estado terminal (ADR-0019, I-IR-08): um incidente encerrado nunca volta a outro estado.
    # Uma nova ocorrência é um novo incidente, com novo identificador.
    IncidentStatus.CLOSED: set(),
}


MAX_TEXT_CODE_LENGTH = 64
# Mesma mensagem para alvo inexistente, aberto ou inválido: não revela quais incidentes existem.
RELATED_INCIDENT_MESSAGE = "Related incident must be another existing closed incident."
MAX_REASON_LENGTH = 500


@dataclass(frozen=True, slots=True)
class IncidentSummary:
    """Contagens do painel. `critical_active`: severidade CRITICAL e status diferente de CLOSED."""

    total: int
    open: int
    investigating: int
    containment: int
    resolved: int
    closed: int
    critical_active: int


@dataclass(frozen=True, slots=True)
class IncidentEvent:
    id: str
    incident_id: str
    event_type: IncidentEventType
    occurred_at: datetime
    previous_status: IncidentStatus | None = None
    new_status: IncidentStatus | None = None
    description: str | None = None


@dataclass(slots=True)
class Incident:
    id: str
    title: str
    description: str
    severity: IncidentSeverity
    priority: IncidentPriority
    status: IncidentStatus
    category: str
    source: str
    created_at: datetime
    updated_at: datetime
    closed_at: datetime | None = None
    version: int = 1
    # ADR-0019: referência opcional a um incidente anterior encerrado. Só na criação; nunca
    # muda e nunca altera o incidente referenciado. Existência e encerramento do alvo são
    # conferidos pelo caso de uso, pelo repositório e pelo banco.
    related_incident_id: str | None = None

    def __post_init__(self) -> None:
        self._validate()

    @classmethod
    def open(
        cls,
        *,
        title: str,
        description: str,
        severity: IncidentSeverity,
        priority: IncidentPriority,
        category: str,
        source: str,
        occurred_at: datetime,
        related_incident_id: str | None = None,
    ) -> "Incident":
        incident = cls(
            id=new_id(),
            title=title,
            description=description,
            severity=severity,
            priority=priority,
            status=IncidentStatus.OPEN,
            category=category,
            source=source,
            created_at=occurred_at,
            updated_at=occurred_at,
            related_incident_id=related_incident_id,
        )
        return incident

    @property
    def allowed_transitions(self) -> tuple[IncidentStatus, ...]:
        allowed = ALLOWED_TRANSITIONS[self.status]
        return tuple(status for status in IncidentStatus if status in allowed)

    def transition(
        self,
        *,
        new_status: IncidentStatus,
        occurred_at: datetime,
        reason: str | None = None,
    ) -> IncidentEvent:
        if reason is not None and len(reason) > MAX_REASON_LENGTH:
            raise InvalidIncidentError(
                f"Transition reason exceeds {MAX_REASON_LENGTH} characters."
            )
        if new_status not in ALLOWED_TRANSITIONS[self.status]:
            raise InvalidIncidentTransitionError(
                f"Transition from {self.status.value} "
                f"to {new_status.value} is not allowed."
            )

        previous_status = self.status
        self.status = new_status
        self.updated_at = occurred_at
        self.closed_at = (
            occurred_at if new_status == IncidentStatus.CLOSED else None
        )
        self.version += 1

        return IncidentEvent(
            id=new_id(),
            incident_id=self.id,
            event_type=IncidentEventType.STATUS_CHANGED,
            occurred_at=occurred_at,
            previous_status=previous_status,
            new_status=new_status,
            description=reason,
        )

    def _validate(self) -> None:
        if not self.title or not self.title.strip():
            raise InvalidIncidentError("Incident title is required.")

        if len(self.title) > 160:
            raise InvalidIncidentError("Incident title exceeds 160 characters.")

        if len(self.description) > 5000:
            raise InvalidIncidentError(
                "Incident description exceeds 5000 characters."
            )

        if not self.category or not self.category.strip():
            raise InvalidIncidentError("Incident category is required.")

        if not self.source or not self.source.strip():
            raise InvalidIncidentError("Incident source is required.")
        if len(self.category) > MAX_TEXT_CODE_LENGTH:
            raise InvalidIncidentError("Incident category exceeds 64 characters.")
        if len(self.source) > MAX_TEXT_CODE_LENGTH:
            raise InvalidIncidentError("Incident source exceeds 64 characters.")

        timestamps = [self.created_at, self.updated_at]
        if self.closed_at is not None:
            timestamps.append(self.closed_at)

        if any(
            timestamp.tzinfo is None or timestamp.utcoffset() is None
            for timestamp in timestamps
        ):
            raise InvalidIncidentError(
                "Incident timestamps must be timezone-aware."
            )

        if self.updated_at < self.created_at:
            raise InvalidIncidentError(
                "Updated timestamp cannot precede creation timestamp."
            )

        if self.status == IncidentStatus.CLOSED and self.closed_at is None:
            raise InvalidIncidentError(
                "Closed incidents must have a closing timestamp."
            )

        if self.status != IncidentStatus.CLOSED and self.closed_at is not None:
            raise InvalidIncidentError(
                "Only closed incidents can have a closing timestamp."
            )

        if self.version < 1:
            raise InvalidIncidentError("Incident version must be positive.")

        if self.related_incident_id is not None and (
            not is_valid_id(self.related_incident_id) or self.related_incident_id == self.id
        ):
            raise InvalidIncidentError(RELATED_INCIDENT_MESSAGE)
