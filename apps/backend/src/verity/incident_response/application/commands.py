"""Casos de uso de escrita do módulo Incident Response."""

from verity.incident_response.application.ports import IncidentRepository
from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.errors import IncidentConcurrencyError
from verity.incident_response.domain.model import Incident, IncidentEvent
from verity.shared.kernel.clock import ClockPort
from verity.shared.kernel.ids import new_id


class IncidentNotFoundError(Exception):
    """Raised when the requested incident does not exist."""


class CreateIncident:
    def __init__(
        self,
        repository: IncidentRepository,
        clock: ClockPort,
    ) -> None:
        self._repository = repository
        self._clock = clock

    def execute(
        self,
        *,
        title: str,
        description: str,
        severity: IncidentSeverity,
        priority: IncidentPriority,
        category: str,
        source: str,
    ) -> Incident:
        now = self._clock.now()
        incident = Incident.open(
            title=title,
            description=description,
            severity=severity,
            priority=priority,
            category=category,
            source=source,
            occurred_at=now,
        )
        event = IncidentEvent(
            id=new_id(),
            incident_id=incident.id,
            event_type=IncidentEventType.CREATED,
            occurred_at=now,
            new_status=IncidentStatus.OPEN,
            description="Incident created",
        )
        self._repository.create(incident, event)
        return incident


class TransitionIncident:
    def __init__(
        self,
        repository: IncidentRepository,
        clock: ClockPort,
    ) -> None:
        self._repository = repository
        self._clock = clock

    def execute(
        self,
        *,
        incident_id: str,
        new_status: IncidentStatus,
        reason: str | None = None,
        expected_version: int | None = None,
    ) -> Incident:
        incident = self._repository.get(incident_id)
        if incident is None:
            raise IncidentNotFoundError(incident_id)
        if expected_version is not None and incident.version != expected_version:
            raise IncidentConcurrencyError("Incident was changed by another request.")

        cleaned_reason = reason.strip() if reason is not None else None
        event = incident.transition(
            new_status=new_status,
            occurred_at=self._clock.now(),
            reason=cleaned_reason or None,
        )
        self._repository.transition(incident, event)
        return incident
