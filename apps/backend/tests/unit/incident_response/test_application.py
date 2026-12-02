from __future__ import annotations

import builtins
from datetime import UTC, datetime

import pytest

from verity.incident_response.application.commands import (
    CreateIncident,
    IncidentNotFoundError,
    TransitionIncident,
)
from verity.incident_response.application.queries import (
    GetIncident,
    GetIncidentSummary,
    ListIncidentEvents,
    ListIncidents,
)
from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.incident_response.domain.errors import (
    IncidentConcurrencyError,
    InvalidIncidentError,
    InvalidIncidentTransitionError,
)
from verity.incident_response.domain.model import (
    Incident,
    IncidentEvent,
    IncidentSummary,
)

NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


class FakeClock:
    def now(self) -> datetime:
        return NOW


class FakeIncidentRepository:
    def __init__(self) -> None:
        self.incidents: dict[str, Incident] = {}
        self.events: list[IncidentEvent] = []

    def create(self, incident: Incident, event: IncidentEvent) -> None:
        self.incidents[incident.id] = incident
        self.events.append(event)

    def get(self, incident_id: str) -> Incident | None:
        return self.incidents.get(incident_id)

    def transition(self, incident: Incident, event: IncidentEvent) -> None:
        self.incidents[incident.id] = incident
        self.events.append(event)

    def _filtered(
        self,
        status: IncidentStatus | None,
        severity: IncidentSeverity | None,
        priority: IncidentPriority | None,
        search: str | None,
    ) -> list[Incident]:
        items = list(self.incidents.values())
        if status is not None:
            items = [item for item in items if item.status == status]
        if severity is not None:
            items = [item for item in items if item.severity == severity]
        if priority is not None:
            items = [item for item in items if item.priority == priority]
        if search:
            items = [item for item in items if search.lower() in item.title.lower()]
        return items

    def list(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> list[Incident]:
        items = self._filtered(status, severity, priority, search)
        return items[offset : offset + limit]

    def count(
        self,
        *,
        status: IncidentStatus | None = None,
        severity: IncidentSeverity | None = None,
        priority: IncidentPriority | None = None,
        search: str | None = None,
    ) -> int:
        return len(self._filtered(status, severity, priority, search))

    def summary(self) -> IncidentSummary:
        items = list(self.incidents.values())

        def count(status: IncidentStatus) -> int:
            return sum(1 for item in items if item.status == status)

        return IncidentSummary(
            total=len(items),
            open=count(IncidentStatus.OPEN),
            investigating=count(IncidentStatus.INVESTIGATING),
            containment=count(IncidentStatus.CONTAINMENT),
            resolved=count(IncidentStatus.RESOLVED),
            closed=count(IncidentStatus.CLOSED),
            critical_active=sum(
                1
                for item in items
                if item.severity == IncidentSeverity.CRITICAL
                and item.status != IncidentStatus.CLOSED
            ),
        )

    def list_events(self, incident_id: str) -> builtins.list[IncidentEvent]:
        return [event for event in self.events if event.incident_id == incident_id]


def create_use_case(repository: FakeIncidentRepository) -> CreateIncident:
    return CreateIncident(repository, FakeClock())


def make_incident(
    repository: FakeIncidentRepository,
    *,
    title: str = "Suspicious transaction",
    severity: IncidentSeverity = IncidentSeverity.HIGH,
    priority: IncidentPriority = IncidentPriority.P2,
) -> Incident:
    return create_use_case(repository).execute(
        title=title,
        description="Synthetic test incident",
        severity=severity,
        priority=priority,
        category="TRANSACTION_SECURITY",
        source="TRANSACTION_INTELLIGENCE",
    )


def test_create_incident() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)

    assert incident.status == IncidentStatus.OPEN
    assert repository.get(incident.id) == incident
    assert len(repository.events) == 1
    assert repository.events[0].event_type == IncidentEventType.CREATED
    assert repository.events[0].incident_id == incident.id


def test_create_incident_rejects_invalid_data() -> None:
    repository = FakeIncidentRepository()

    with pytest.raises(InvalidIncidentError):
        make_incident(repository, title="   ")

    assert repository.incidents == {}
    assert repository.events == []


def test_transition_incident_records_event() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)

    use_case = TransitionIncident(repository, FakeClock())
    result = use_case.execute(
        incident_id=incident.id,
        new_status=IncidentStatus.INVESTIGATING,
        reason="Investigation started",
    )

    assert result.status == IncidentStatus.INVESTIGATING
    assert len(repository.events) == 2
    assert repository.events[1].event_type == IncidentEventType.STATUS_CHANGED
    assert repository.events[1].incident_id == incident.id
    assert repository.events[1].description == "Investigation started"


def test_transition_trims_reason_and_drops_a_blank_one() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)
    use_case = TransitionIncident(repository, FakeClock())

    use_case.execute(
        incident_id=incident.id,
        new_status=IncidentStatus.INVESTIGATING,
        reason="   ",
    )

    assert repository.events[-1].description is None


def test_transition_unknown_incident_raises_not_found() -> None:
    repository = FakeIncidentRepository()
    use_case = TransitionIncident(repository, FakeClock())

    with pytest.raises(IncidentNotFoundError):
        use_case.execute(
            incident_id="missing",
            new_status=IncidentStatus.INVESTIGATING,
        )


def test_invalid_transition_changes_nothing() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)
    use_case = TransitionIncident(repository, FakeClock())

    with pytest.raises(InvalidIncidentTransitionError):
        use_case.execute(incident_id=incident.id, new_status=IncidentStatus.CLOSED)

    assert len(repository.events) == 1
    assert repository.incidents[incident.id].status == IncidentStatus.OPEN


def test_transition_with_stale_expected_version_is_a_conflict() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)
    use_case = TransitionIncident(repository, FakeClock())
    use_case.execute(
        incident_id=incident.id,
        new_status=IncidentStatus.INVESTIGATING,
        expected_version=1,
    )

    with pytest.raises(IncidentConcurrencyError):
        use_case.execute(
            incident_id=incident.id,
            new_status=IncidentStatus.CONTAINMENT,
            expected_version=1,
        )

    assert repository.incidents[incident.id].status == IncidentStatus.INVESTIGATING
    assert len(repository.events) == 2


def test_closed_incident_cannot_be_reopened_through_the_use_case() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)
    use_case = TransitionIncident(repository, FakeClock())
    for status in (
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
        IncidentStatus.CLOSED,
    ):
        use_case.execute(incident_id=incident.id, new_status=status)
    closed = repository.incidents[incident.id]
    assert closed.closed_at == NOW
    version, events = closed.version, len(repository.events)

    with pytest.raises(InvalidIncidentTransitionError):
        use_case.execute(
            incident_id=incident.id,
            new_status=IncidentStatus.INVESTIGATING,
            reason="Reopen attempt",
        )

    unchanged = repository.incidents[incident.id]
    assert unchanged.status == IncidentStatus.CLOSED
    assert unchanged.closed_at == NOW
    assert unchanged.version == version
    assert len(repository.events) == events
    assert unchanged.allowed_transitions == ()

def test_get_incident() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository, title="Test incident")

    assert GetIncident(repository).execute(incident.id) == incident


def test_get_unknown_incident_raises_not_found() -> None:
    with pytest.raises(IncidentNotFoundError):
        GetIncident(FakeIncidentRepository()).execute("missing")


def test_list_incidents_with_pagination() -> None:
    repository = FakeIncidentRepository()
    for index in range(3):
        make_incident(repository, title=f"Incident {index}")

    page = ListIncidents(repository).execute(limit=2, offset=1)

    assert len(page.items) == 2
    assert page.total == 3
    assert (page.limit, page.offset) == (2, 1)


def test_list_incidents_filters() -> None:
    repository = FakeIncidentRepository()
    make_incident(repository, title="Phishing report", severity=IncidentSeverity.LOW)
    make_incident(repository, title="Registry rollback", severity=IncidentSeverity.CRITICAL)
    investigated = make_incident(repository, title="Key review")
    TransitionIncident(repository, FakeClock()).execute(
        incident_id=investigated.id,
        new_status=IncidentStatus.INVESTIGATING,
    )
    use_case = ListIncidents(repository)

    assert use_case.execute(status=IncidentStatus.INVESTIGATING).total == 1
    assert use_case.execute(severity=IncidentSeverity.CRITICAL).total == 1
    assert use_case.execute(priority=IncidentPriority.P2).total == 3
    assert use_case.execute(priority=IncidentPriority.P4).total == 0
    assert use_case.execute(search="  phishing  ").total == 1
    assert use_case.execute(search="   ").total == 3


def test_list_incidents_rejects_invalid_limit() -> None:
    repository = FakeIncidentRepository()

    with pytest.raises(ValueError, match="limit"):
        ListIncidents(repository).execute(limit=101)
    with pytest.raises(ValueError, match="limit"):
        ListIncidents(repository).execute(limit=0)


def test_list_incidents_rejects_negative_offset() -> None:
    repository = FakeIncidentRepository()

    with pytest.raises(ValueError, match="offset"):
        ListIncidents(repository).execute(offset=-1)


def test_list_incidents_rejects_long_search() -> None:
    with pytest.raises(ValueError, match="search"):
        ListIncidents(FakeIncidentRepository()).execute(search="x" * 101)


def test_list_incident_events_in_order() -> None:
    repository = FakeIncidentRepository()
    incident = make_incident(repository)
    TransitionIncident(repository, FakeClock()).execute(
        incident_id=incident.id,
        new_status=IncidentStatus.INVESTIGATING,
    )

    events = ListIncidentEvents(repository).execute(incident.id)

    assert [event.event_type for event in events] == [
        IncidentEventType.CREATED,
        IncidentEventType.STATUS_CHANGED,
    ]


def test_list_events_of_unknown_incident_raises_not_found() -> None:
    with pytest.raises(IncidentNotFoundError):
        ListIncidentEvents(FakeIncidentRepository()).execute("missing")


def test_summary_counts_by_status_and_active_critical() -> None:
    repository = FakeIncidentRepository()
    make_incident(repository, severity=IncidentSeverity.CRITICAL)
    other = make_incident(repository, severity=IncidentSeverity.CRITICAL)
    use_case = TransitionIncident(repository, FakeClock())
    for status in (
        IncidentStatus.INVESTIGATING,
        IncidentStatus.RESOLVED,
        IncidentStatus.CLOSED,
    ):
        use_case.execute(incident_id=other.id, new_status=status)

    summary = GetIncidentSummary(repository).execute()

    assert summary.total == 2
    assert summary.open == 1
    assert summary.closed == 1
    assert summary.critical_active == 1
