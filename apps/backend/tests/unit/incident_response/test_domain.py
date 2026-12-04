from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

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
from verity.incident_response.domain.model import ALLOWED_TRANSITIONS, Incident

UTC = UTC
NOW = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)


def create_incident() -> Incident:
    return Incident.open(
        title="Suspicious transaction detected",
        description="Synthetic transaction used for incident response testing.",
        severity=IncidentSeverity.HIGH,
        priority=IncidentPriority.P2,
        category="TRANSACTION_SECURITY",
        source="TRANSACTION_INTELLIGENCE",
        occurred_at=NOW,
    )


def test_open_incident_with_valid_data() -> None:
    incident = create_incident()

    assert incident.id
    assert incident.status == IncidentStatus.OPEN
    assert incident.severity == IncidentSeverity.HIGH
    assert incident.priority == IncidentPriority.P2
    assert incident.created_at == NOW
    assert incident.updated_at == NOW
    assert incident.closed_at is None
    assert incident.version == 1


def test_open_incident_rejects_empty_title() -> None:
    with pytest.raises(InvalidIncidentError, match="title is required"):
        Incident.open(
            title=" ",
            description="Test",
            severity=IncidentSeverity.HIGH,
            priority=IncidentPriority.P2,
            category="SECURITY",
            source="TEST",
            occurred_at=NOW,
        )


def test_open_incident_rejects_title_over_160_characters() -> None:
    with pytest.raises(InvalidIncidentError, match="160 characters"):
        Incident.open(
            title="A" * 161,
            description="Test",
            severity=IncidentSeverity.HIGH,
            priority=IncidentPriority.P2,
            category="SECURITY",
            source="TEST",
            occurred_at=NOW,
        )


def test_open_incident_rejects_naive_datetime() -> None:
    with pytest.raises(InvalidIncidentError, match="timezone-aware"):
        Incident.open(
            title="Test incident",
            description="Test",
            severity=IncidentSeverity.MEDIUM,
            priority=IncidentPriority.P3,
            category="SECURITY",
            source="TEST",
            occurred_at=datetime(2026, 12, 1, 12, 0),
        )


def test_transition_from_open_to_investigating() -> None:
    incident = create_incident()
    transition_time = NOW + timedelta(minutes=5)

    event = incident.transition(
        new_status=IncidentStatus.INVESTIGATING,
        occurred_at=transition_time,
        reason="Investigation started",
    )

    assert incident.status == IncidentStatus.INVESTIGATING
    assert incident.updated_at == transition_time
    assert incident.version == 2
    assert incident.closed_at is None

    assert event.incident_id == incident.id
    assert event.event_type == IncidentEventType.STATUS_CHANGED
    assert event.previous_status == IncidentStatus.OPEN
    assert event.new_status == IncidentStatus.INVESTIGATING
    assert event.description == "Investigation started"


def test_invalid_transition_is_rejected() -> None:
    incident = create_incident()

    with pytest.raises(InvalidIncidentTransitionError):
        incident.transition(
            new_status=IncidentStatus.CLOSED,
            occurred_at=NOW + timedelta(minutes=5),
        )

    assert incident.status == IncidentStatus.OPEN
    assert incident.version == 1


def close_incident(incident: Incident) -> None:
    for step, status in enumerate(
        (IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED, IncidentStatus.CLOSED),
        start=1,
    ):
        incident.transition(
            new_status=status,
            occurred_at=NOW + timedelta(minutes=5 * step),
        )


def test_incident_can_be_closed() -> None:
    incident = create_incident()

    close_incident(incident)

    assert incident.status == IncidentStatus.CLOSED
    assert incident.closed_at == NOW + timedelta(minutes=15)
    assert incident.version == 4
    assert incident.allowed_transitions == ()


@pytest.mark.parametrize("target", list(IncidentStatus))
def test_closed_is_terminal_and_a_rejected_attempt_changes_nothing(
    target: IncidentStatus,
) -> None:
    incident = create_incident()
    close_incident(incident)
    snapshot = (incident.status, incident.version, incident.closed_at, incident.updated_at)

    with pytest.raises(InvalidIncidentTransitionError):
        incident.transition(
            new_status=target,
            occurred_at=NOW + timedelta(hours=1),
            reason="Reopen attempt",
        )

    assert (incident.status, incident.version, incident.closed_at, incident.updated_at) == snapshot
    assert incident.closed_at is not None


def test_no_status_other_than_closed_is_terminal() -> None:
    assert ALLOWED_TRANSITIONS[IncidentStatus.CLOSED] == set()
    for status in IncidentStatus:
        if status != IncidentStatus.CLOSED:
            assert ALLOWED_TRANSITIONS[status], status

@pytest.mark.parametrize(
    ("category", "source"),
    [("A" * 65, "TEST"), ("SECURITY", "A" * 65)],
)
def test_open_incident_rejects_category_and_source_over_64_characters(
    category: str, source: str
) -> None:
    with pytest.raises(InvalidIncidentError, match="64 characters"):
        Incident.open(
            title="Test incident",
            description="Test",
            severity=IncidentSeverity.LOW,
            priority=IncidentPriority.P4,
            category=category,
            source=source,
            occurred_at=NOW,
        )


def test_transition_rejects_reason_over_500_characters_without_changing_state() -> None:
    incident = create_incident()

    with pytest.raises(InvalidIncidentError, match="500 characters"):
        incident.transition(
            new_status=IncidentStatus.INVESTIGATING,
            occurred_at=NOW + timedelta(minutes=1),
            reason="A" * 501,
        )

    assert incident.status == IncidentStatus.OPEN
    assert incident.version == 1


def test_allowed_transitions_follow_the_current_status() -> None:
    incident = create_incident()
    initial: tuple[IncidentStatus, ...] = incident.allowed_transitions
    assert initial == (IncidentStatus.INVESTIGATING,)

    incident.transition(
        new_status=IncidentStatus.INVESTIGATING,
        occurred_at=NOW + timedelta(minutes=1),
    )
    investigating: tuple[IncidentStatus, ...] = incident.allowed_transitions
    assert investigating == (
        IncidentStatus.CONTAINMENT,
        IncidentStatus.RESOLVED,
    )


@pytest.mark.parametrize(
    ("current", "target"),
    [
        (IncidentStatus.OPEN, IncidentStatus.RESOLVED),
        (IncidentStatus.OPEN, IncidentStatus.CLOSED),
        (IncidentStatus.INVESTIGATING, IncidentStatus.OPEN),
        (IncidentStatus.CONTAINMENT, IncidentStatus.CLOSED),
        (IncidentStatus.RESOLVED, IncidentStatus.CONTAINMENT),
        (IncidentStatus.CLOSED, IncidentStatus.RESOLVED),
        (IncidentStatus.CLOSED, IncidentStatus.INVESTIGATING),
    ],
)
def test_transitions_outside_the_table_are_rejected(
    current: IncidentStatus, target: IncidentStatus
) -> None:
    path = {
        IncidentStatus.OPEN: [],
        IncidentStatus.INVESTIGATING: [IncidentStatus.INVESTIGATING],
        IncidentStatus.CONTAINMENT: [IncidentStatus.INVESTIGATING, IncidentStatus.CONTAINMENT],
        IncidentStatus.RESOLVED: [IncidentStatus.INVESTIGATING, IncidentStatus.RESOLVED],
        IncidentStatus.CLOSED: [
            IncidentStatus.INVESTIGATING,
            IncidentStatus.RESOLVED,
            IncidentStatus.CLOSED,
        ],
    }[current]
    incident = create_incident()
    for step, status in enumerate(path, start=1):
        incident.transition(new_status=status, occurred_at=NOW + timedelta(minutes=step))

    with pytest.raises(InvalidIncidentTransitionError):
        incident.transition(new_status=target, occurred_at=NOW + timedelta(hours=1))

    assert incident.status == current


def test_related_incident_reference_must_be_a_valid_id_and_not_itself() -> None:
    from verity.incident_response.domain.errors import InvalidIncidentError
    from verity.shared.kernel.ids import new_id

    kwargs: dict[str, Any] = {
        "title": "t", "description": "", "severity": IncidentSeverity.LOW,
        "priority": IncidentPriority.P4, "category": "C", "source": "S",
        "occurred_at": datetime(2026, 12, 4, tzinfo=UTC)}
    assert Incident.open(**kwargs, related_incident_id=None).related_incident_id is None
    related = new_id()
    assert Incident.open(**kwargs, related_incident_id=related).related_incident_id == related
    with pytest.raises(InvalidIncidentError):
        Incident.open(**kwargs, related_incident_id="not-a-uuid")
    incident = Incident.open(**kwargs)
    with pytest.raises(InvalidIncidentError):
        incident.related_incident_id = incident.id
        incident._validate()
