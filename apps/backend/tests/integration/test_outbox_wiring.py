"""Despachante da outbox na composição: desligado por padrão e seguro quando ligado (ADR-0015)."""

import time
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session, sessionmaker

from tests.support import BACKEND_DIR, FixedClock
from verity.main import create_app
from verity.shared.config import Settings
from verity.shared.infrastructure.db import OutboxRow, create_db_engine, session_factory
from verity.shared.infrastructure.outbox import add_to_outbox
from verity.shared.kernel.events import integration_event
from verity.shared.kernel.ids import new_id
from verity.trust.infrastructure.incident_events import SqlActiveIncidentStore

INCIDENT = "0f6c1d4e-5b7a-4c2d-8e3f-9a1b2c3d4e5f"
DECLARED = "2026-11-28T12:00:00.000000Z"


@pytest.fixture
def database(tmp_path: Path) -> Iterator[tuple[str, sessionmaker[Session]]]:
    url = f"sqlite:///{tmp_path / 'wiring.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")
    engine = create_db_engine(url)
    yield url, session_factory(engine)
    engine.dispose()


def _app(url: str, **overrides: Any) -> Any:
    settings = Settings(app_env="test", database_url=url, **overrides)
    return create_app(settings, FixedClock())


def _publish(sessions: sessionmaker[Session], event_type: str, payload: dict[str, Any]) -> str:
    event_id = new_id()
    with sessions.begin() as session:
        add_to_outbox(session, integration_event(
            event_id=event_id, event_type=event_type, event_version=1,
            occurred_at=DECLARED, payload=payload,
        ))
    return event_id


def test_the_dispatcher_is_off_by_default(database: tuple[str, sessionmaker[Session]]) -> None:
    url, sessions = database
    app = _app(url)
    event_id = _publish(sessions, "IncidentDeclared", {"incident_id": INCIDENT})

    assert app.state.outbox_runner is None
    with TestClient(app):
        time.sleep(0.3)
    with sessions() as session:
        row = session.get(OutboxRow, event_id)
        assert row is not None
        assert row.dispatched_at is None
        assert row.attempts == 0


def test_the_runner_follows_the_application_lifespan(
    database: tuple[str, sessionmaker[Session]],
) -> None:
    url, _ = database
    app = _app(url, outbox_dispatcher_enabled=True, outbox_dispatch_interval_seconds=1)
    runner = app.state.outbox_runner
    assert runner is not None
    assert not runner.running

    with TestClient(app):
        assert runner.running

    assert not runner.running


def test_events_published_before_startup_feed_the_projection_and_others_stay_pending(
    database: tuple[str, sessionmaker[Session]],
) -> None:
    url, sessions = database
    declared = _publish(sessions, "IncidentDeclared", {
        "incident_id": INCIDENT, "aggregate_version": 1, "declared_at": DECLARED,
        "severity": "HIGH", "priority": "P2", "category": "TEST", "source": "OPERATOR",
    })
    unconsumed = _publish(sessions, "RollbackDetected", {"registry_id": "r", "trust_epoch": 1})
    app = _app(url, outbox_dispatcher_enabled=True, outbox_dispatch_interval_seconds=1)

    with TestClient(app):
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline:
            with sessions() as session:
                if SqlActiveIncidentStore(session).get(INCIDENT) is not None:
                    break
            time.sleep(0.1)

    with sessions() as session:
        state = SqlActiveIncidentStore(session).get(INCIDENT)
        assert state is not None
        assert state.is_active
        delivered = session.get(OutboxRow, declared)
        other = session.get(OutboxRow, unconsumed)
        assert delivered is not None and delivered.dispatched_at is not None
        # Sem consumidor, o evento não é marcado como entregue nem conta como falha.
        assert other is not None
        assert other.dispatched_at is None
        assert other.attempts == 0
        assert session.scalars(select(OutboxRow.event_id).where(
            OutboxRow.dispatched_at.is_(None))).all() == [unconsumed]
