"""Contratos de persistência do módulo Incident Response."""

from __future__ import annotations

import builtins
from typing import Protocol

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


class IncidentStoreUnavailableError(Exception):
    """Falha de armazenamento (conexão, timeout, dado inconsistente).

    A mensagem original do banco não é repetida: ela pode conter host e nome do banco.
    """


class IncidentRepository(Protocol):
    def create(self, incident: Incident, event: IncidentEvent) -> None: ...

    def get(self, incident_id: str) -> Incident | None: ...

    def transition(self, incident: Incident, event: IncidentEvent) -> None: ...

    def list(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Incident]: ...

    def count(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
    ) -> int: ...

    def summary(self) -> IncidentSummary: ...

    # uiltins.list: dentro desta classe o nome list é o método acima.
    def list_events(self, incident_id: str) -> builtins.list[IncidentEvent]: ...
