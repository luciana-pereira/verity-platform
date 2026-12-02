"""Casos de uso de consulta do módulo Incident Response."""

from dataclasses import dataclass

from verity.incident_response.application.commands import IncidentNotFoundError
from verity.incident_response.application.ports import IncidentRepository
from verity.incident_response.domain.enums import (
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.model import (
    Incident,
    IncidentEvent,
    IncidentSummary,
)

MAX_PAGE_SIZE = 100
MAX_SEARCH_LENGTH = 100


@dataclass(frozen=True, slots=True)
class IncidentPage:
    items: list[Incident]
    total: int
    limit: int
    offset: int


class GetIncident:
    def __init__(self, repository: IncidentRepository) -> None:
        self._repository = repository

    def execute(self, incident_id: str) -> Incident:
        incident = self._repository.get(incident_id)
        if incident is None:
            raise IncidentNotFoundError(incident_id)
        return incident


class ListIncidents:
    def __init__(self, repository: IncidentRepository) -> None:
        self._repository = repository

    def execute(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> IncidentPage:
        if not 1 <= limit <= MAX_PAGE_SIZE:
            raise ValueError("limit must be between 1 and 100")
        if offset < 0:
            raise ValueError("offset cannot be negative")
        term = search.strip() if search is not None else None
        if term is not None and len(term) > MAX_SEARCH_LENGTH:
            raise ValueError("search exceeds 100 characters")
        term = term or None
        return IncidentPage(
            items=self._repository.list(
                status=status,
                severity=severity,
                priority=priority,
                search=term,
                limit=limit,
                offset=offset,
            ),
            total=self._repository.count(
                status=status,
                severity=severity,
                priority=priority,
                search=term,
            ),
            limit=limit,
            offset=offset,
        )


class ListIncidentEvents:
    def __init__(self, repository: IncidentRepository) -> None:
        self._repository = repository

    def execute(self, incident_id: str) -> list[IncidentEvent]:
        if self._repository.get(incident_id) is None:
            raise IncidentNotFoundError(incident_id)
        return self._repository.list_events(incident_id)


class GetIncidentSummary:
    def __init__(self, repository: IncidentRepository) -> None:
        self._repository = repository

    def execute(self) -> IncidentSummary:
        return self._repository.summary()
