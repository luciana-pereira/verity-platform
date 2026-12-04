"""Projeção local de incidentes ativos: contrato dos eventos e regras de versão (ADR-0017)."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from tests.support import FixedClock
from verity.shared.kernel.events import EventEnvelope, integration_event
from verity.trust.application.incident_projection import ProjectIncidentLifecycle
from verity.trust.domain.incident_projection import (
    ActiveIncident,
    IncidentLifecycleEvent,
    InvalidIncidentEventError,
    ProjectionOutcome,
    apply_lifecycle_event,
    parse_lifecycle_event,
)

INCIDENT = "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f"
DECLARED_AT = datetime(2026, 12, 1, 12, 0, tzinfo=UTC)
CLOSED_AT = DECLARED_AT + timedelta(minutes=30)
APPLIED_AT = DECLARED_AT + timedelta(hours=1)
STAMP = "2026-12-01T12:00:00.000000Z"
CLOSED_STAMP = "2026-12-01T12:30:00.000000Z"


def declared_payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "incident_id": INCIDENT, "aggregate_version": 1, "declared_at": STAMP,
        "severity": "HIGH", "priority": "P2", "category": "TEST", "source": "OPERATOR",
    }
    return {**payload, **changes}


def closed_payload(**changes: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "incident_id": INCIDENT, "aggregate_version": 4, "declared_at": STAMP,
        "closed_at": CLOSED_STAMP, "duration_seconds": 1800,
    }
    return {**payload, **changes}


def declared(version: int = 1, event_id: str = "e-declared") -> IncidentLifecycleEvent:
    return IncidentLifecycleEvent(
        event_id, "IncidentDeclared", INCIDENT, version, DECLARED_AT,
        declared_at=DECLARED_AT, severity="HIGH",
    )


def closed(version: int = 4, event_id: str = "e-closed") -> IncidentLifecycleEvent:
    return IncidentLifecycleEvent(
        event_id, "IncidentClosed", INCIDENT, version, CLOSED_AT,
        declared_at=DECLARED_AT, closed_at=CLOSED_AT,
    )


def apply(
    current: ActiveIncident | None, event: IncidentLifecycleEvent,
) -> tuple[ActiveIncident | None, ProjectionOutcome]:
    return apply_lifecycle_event(current, event, APPLIED_AT)


# --------------------------------------------------------------------------- contrato

def test_parses_a_declaration() -> None:
    event = parse_lifecycle_event(
        event_id="e1", event_type="IncidentDeclared", event_version=1, occurred_at=STAMP,
        payload=declared_payload(),
    )

    assert (event.incident_id, event.aggregate_version, event.severity) == (INCIDENT, 1, "HIGH")
    assert event.declared_at == DECLARED_AT
    assert event.closed_at is None


def test_parses_a_closure() -> None:
    event = parse_lifecycle_event(
        event_id="e2", event_type="IncidentClosed", event_version=1, occurred_at=CLOSED_STAMP,
        payload=closed_payload(),
    )

    assert event.aggregate_version == 4
    assert event.closed_at == CLOSED_AT
    assert event.severity is None


@pytest.mark.parametrize(
    ("event_type", "event_version", "payload"),
    [
        ("RollbackDetected", 1, declared_payload()),
        ("IncidentDeclared", 2, declared_payload()),  # schema desconhecido
        ("IncidentDeclared", 1, ["not", "an", "object"]),
        ("IncidentDeclared", 1, declared_payload(incident_id="not-a-uuid")),
        ("IncidentDeclared", 1, declared_payload(incident_id=None)),
        ("IncidentDeclared", 1, {k: v for k, v in declared_payload().items()
                                 if k != "aggregate_version"}),
        ("IncidentDeclared", 1, declared_payload(aggregate_version=0)),
        ("IncidentDeclared", 1, declared_payload(aggregate_version=True)),
        ("IncidentDeclared", 1, declared_payload(aggregate_version="1")),
        ("IncidentDeclared", 1, declared_payload(aggregate_version=1.0)),
        ("IncidentDeclared", 1, declared_payload(declared_at="2026-12-01T12:00:00")),
        ("IncidentDeclared", 1, declared_payload(declared_at="yesterday")),
        ("IncidentDeclared", 1, declared_payload(declared_at=None)),
        ("IncidentDeclared", 1, declared_payload(severity="high")),
        ("IncidentDeclared", 1, declared_payload(severity=None)),
        ("IncidentClosed", 1, closed_payload(duration_seconds=-1)),
        ("IncidentClosed", 1, closed_payload(duration_seconds=True)),
        ("IncidentClosed", 1, closed_payload(duration_seconds=1.5)),
        ("IncidentClosed", 1, closed_payload(closed_at=None)),
        ("IncidentClosed", 1, closed_payload(closed_at="2026-12-01T11:00:00.000000Z")),
    ],
)
def test_rejects_events_outside_the_contract(
    event_type: str, event_version: int, payload: object,
) -> None:
    with pytest.raises(InvalidIncidentEventError):
        parse_lifecycle_event(
            event_id="e", event_type=event_type, event_version=event_version,
            occurred_at=STAMP, payload=payload,
        )


def test_rejects_an_invalid_occurred_at() -> None:
    with pytest.raises(InvalidIncidentEventError):
        parse_lifecycle_event(
            event_id="e", event_type="IncidentDeclared", event_version=1,
            occurred_at="not-a-date", payload=declared_payload(),
        )


def test_event_version_and_aggregate_version_are_independent() -> None:
    event = parse_lifecycle_event(
        event_id="e", event_type="IncidentClosed", event_version=1, occurred_at=CLOSED_STAMP,
        payload=closed_payload(aggregate_version=9),
    )

    assert event.aggregate_version == 9  # a ordem do agregado, não a versão do schema


# --------------------------------------------------------------------------- regras

def test_a_declaration_creates_an_active_incident() -> None:
    state, outcome = apply(None, declared())

    assert outcome == ProjectionOutcome.APPLIED
    assert state is not None
    assert state.is_active
    assert (state.severity, state.last_aggregate_version, state.last_event_id) == (
        "HIGH", 1, "e-declared")
    assert state.applied_at == APPLIED_AT


def test_a_repeated_declaration_changes_nothing() -> None:
    active, _ = apply(None, declared())

    assert apply(active, declared(event_id="e-other-id")) == (
        None, ProjectionOutcome.IGNORED_STALE)


def test_a_closure_ends_the_active_incident() -> None:
    active, _ = apply(None, declared())

    state, outcome = apply(active, closed())

    assert outcome == ProjectionOutcome.APPLIED
    assert state is not None
    assert not state.is_active
    assert state.closed_at == CLOSED_AT
    assert state.severity == "HIGH"
    assert (state.last_aggregate_version, state.last_event_id) == (4, "e-closed")


def test_a_closure_that_is_not_newer_than_the_applied_version_is_ignored() -> None:
    active, _ = apply(None, declared(version=3))

    assert apply(active, closed(version=3)) == (None, ProjectionOutcome.IGNORED_STALE)
    assert apply(active, closed(version=2)) == (None, ProjectionOutcome.IGNORED_STALE)


def test_version_gaps_are_accepted() -> None:
    active, _ = apply(None, declared(version=1))

    state, outcome = apply(active, closed(version=9))

    assert outcome == ProjectionOutcome.APPLIED
    assert state is not None
    assert state.last_aggregate_version == 9


def test_a_late_declaration_never_reopens_a_closed_incident() -> None:
    active, _ = apply(None, declared())
    ended, _ = apply(active, closed())

    assert apply(ended, declared()) == (None, ProjectionOutcome.IGNORED_AFTER_CLOSE)
    assert apply(ended, declared(version=99, event_id="new")) == (
        None, ProjectionOutcome.IGNORED_AFTER_CLOSE)


def test_a_closure_before_the_declaration_leaves_a_tombstone() -> None:
    tombstone, outcome = apply(None, closed())

    assert outcome == ProjectionOutcome.APPLIED
    assert tombstone is not None
    assert not tombstone.is_active
    assert tombstone.severity is None
    assert tombstone.closed_at == CLOSED_AT


def test_a_late_declaration_only_completes_the_tombstone() -> None:
    tombstone, _ = apply(None, closed())

    completed, outcome = apply(tombstone, declared())

    assert outcome == ProjectionOutcome.METADATA_COMPLETED
    assert completed is not None
    assert completed.severity == "HIGH"
    assert completed.closed_at == CLOSED_AT
    assert not completed.is_active
    assert completed.last_aggregate_version == 4  # a versão não volta atrás
    assert apply(completed, declared(event_id="again")) == (
        None, ProjectionOutcome.IGNORED_AFTER_CLOSE)


def test_a_second_closure_is_ignored() -> None:
    ended, _ = apply(None, closed())

    assert apply(ended, closed(version=7, event_id="e-again")) == (
        None, ProjectionOutcome.IGNORED_AFTER_CLOSE)


# --------------------------------------------------------------------------- caso de uso

class FakeStore:
    def __init__(self) -> None:
        self.rows: dict[str, ActiveIncident] = {}
        self.saves: list[tuple[ActiveIncident, ActiveIncident | None]] = []

    def get(self, incident_id: str) -> ActiveIncident | None:
        return self.rows.get(incident_id)

    def save(self, incident: ActiveIncident, previous: ActiveIncident | None) -> None:
        self.saves.append((incident, previous))
        self.rows[incident.incident_id] = incident


def envelope(event_type: str, payload: dict[str, Any], event_id: str = "e") -> EventEnvelope:
    return integration_event(
        event_id=event_id, event_type=event_type, event_version=1, occurred_at=STAMP,
        payload=payload,
    )


def test_use_case_saves_only_when_the_state_changes() -> None:
    store = FakeStore()
    use_case = ProjectIncidentLifecycle(store, FixedClock(APPLIED_AT))

    first = use_case.execute(envelope("IncidentDeclared", declared_payload(), "e1"))
    repeated = use_case.execute(envelope("IncidentDeclared", declared_payload(), "e2"))
    ended = use_case.execute(envelope("IncidentClosed", closed_payload(), "e3"))
    late = use_case.execute(envelope("IncidentDeclared", declared_payload(), "e4"))

    assert [first, repeated, ended, late] == [
        ProjectionOutcome.APPLIED, ProjectionOutcome.IGNORED_STALE, ProjectionOutcome.APPLIED,
        ProjectionOutcome.IGNORED_AFTER_CLOSE,
    ]
    assert len(store.saves) == 2
    assert store.saves[0][1] is None  # inserção
    assert store.saves[1][1] is not None  # atualização condicionada à linha lida
    assert store.rows[INCIDENT].closed_at == CLOSED_AT


def test_use_case_does_not_touch_the_store_for_an_invalid_event() -> None:
    store = FakeStore()
    use_case = ProjectIncidentLifecycle(store, FixedClock(APPLIED_AT))

    with pytest.raises(InvalidIncidentEventError):
        use_case.execute(envelope("IncidentDeclared", declared_payload(aggregate_version=0)))

    assert store.saves == []
    assert store.rows == {}


# ------------------------------------------------- compatibilidade de campos novos (ADR-0019)

@pytest.mark.parametrize("extra", [
    {"closure_outcome": "RESOLVED"}, {"closure_outcome": "FALSE_ALARM"},
    {"related_incident_id": "1a2b3c4d-5e6f-4a7b-8c9d-0e1f2a3b4c5d"},
])
def test_unknown_optional_fields_are_ignored_and_do_not_change_the_projection(
        extra: dict[str, Any]) -> None:
    # Verificação de compatibilidade antes de transportar `closure_outcome` ou o vínculo: o
    # consumidor atual aceita e ignora campos desconhecidos com `event_version` 1, e o envelope
    # do Shared Kernel aceita a chave. O produtor ainda NÃO publica esses campos.
    for kind, payload in (("IncidentClosed", closed_payload(**extra)),
                          ("IncidentDeclared", declared_payload(**extra))):
        envelope = integration_event(event_id="11111111-2222-4333-8444-555555555555",
                                     event_type=kind, event_version=1,
                                     occurred_at=CLOSED_STAMP, payload=payload)
        with_extra = parse_lifecycle_event(
            event_id="e", event_type=kind, event_version=1, occurred_at=CLOSED_STAMP,
            payload=dict(envelope.payload))
        without = parse_lifecycle_event(
            event_id="e", event_type=kind, event_version=1, occurred_at=CLOSED_STAMP,
            payload={k: v for k, v in payload.items() if k not in extra})
        assert with_extra == without
