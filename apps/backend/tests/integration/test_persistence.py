import pytest
from sqlalchemy import Engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import AuditLogRow, MetricCounterRow, OutboxRow
from verity.shared.infrastructure.metrics_store import increment
from verity.shared.infrastructure.outbox import add_to_outbox
from verity.shared.kernel.events import integration_event
from verity.shared.kernel.ids import new_id
from verity.shared.kernel.metrics import MetricValidationError

SHARED_TABLES = {
    "shared_audit_log", "shared_audit_checkpoints", "shared_outbox",
    "shared_processed_events", "shared_metric_counters",
}


def _append(sessions: sessionmaker[Session], clock: FixedClock, count: int) -> None:
    with sessions.begin() as session:
        log = SqlAuditLog(session, clock)
        for index in range(count):
            log.append(actor="admin-1", action="CHANNEL_REVOKED", target=f"ch-{index}",
                       context="trust")


def test_migrations_create_only_expected_tables(engine: Engine) -> None:
    tables = set(inspect(engine).get_table_names()) - {"alembic_version"}
    assert tables == SHARED_TABLES | {
        "trust_watermarks", "trust_active_incidents", "ir_incidents", "ir_incident_events",
        "trust_reg_datasets", "trust_reg_runs", "trust_reg_entities", "trust_reg_staging",
    }


def test_audit_chain_persists_and_verifies(sessions: sessionmaker[Session],
                                           clock: FixedClock) -> None:
    _append(sessions, clock, 3)
    with sessions.begin() as session:
        log = SqlAuditLog(session, clock)
        assert log.record_checkpoint() is not None
        assert [entry.sequence for entry in log.entries()] == [1, 2, 3]
        assert log.verify().valid


@pytest.mark.parametrize(
    "statement",
    ["UPDATE shared_audit_log SET actor = 'attacker' WHERE sequence = 1",
     "DELETE FROM shared_audit_log WHERE sequence = 2",
     "UPDATE shared_audit_checkpoints SET entry_hash = 'x'",
     "DELETE FROM shared_audit_checkpoints"],
)
def test_audit_tables_are_append_only(sessions: sessionmaker[Session], clock: FixedClock,
                                      statement: str) -> None:
    _append(sessions, clock, 2)
    with sessions.begin() as session:
        SqlAuditLog(session, clock).record_checkpoint()
    with sessions() as session, pytest.raises(IntegrityError, match="append-only"):
        session.execute(text(statement))
    with sessions() as session:
        assert SqlAuditLog(session, clock).verify().valid


def test_outbox_check_rejects_non_integration_type(sessions: sessionmaker[Session]) -> None:
    with sessions() as session, pytest.raises(IntegrityError, match="ck_outbox_integration_only"):
        session.add(OutboxRow(event_id=new_id(), event_type="AuditRecorded", event_version=1,
                              payload_json="{}", occurred_at="2026-11-28T12:00:00Z", attempts=0))
        session.flush()


def test_audit_and_outbox_roll_back_with_the_business_transaction(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    with pytest.raises(RuntimeError), sessions.begin() as session:
        SqlAuditLog(session, clock).append(actor="admin-1", action="CHANNEL_REVOKED",
                                           target="ch-1", context="trust")
        add_to_outbox(session, integration_event(
            event_id=new_id(), event_type="ChannelRevoked", event_version=1,
            occurred_at="2026-11-28T12:00:00Z", payload={"channel_id": "ch-1"},
        ))
        raise RuntimeError("business rule failed after writes")
    with sessions() as session:
        assert session.query(AuditLogRow).count() == 0
        assert session.query(OutboxRow).count() == 0


def test_counters_aggregate_by_label_and_day(sessions: sessionmaker[Session],
                                             clock: FixedClock) -> None:
    labels = {"state": "RECOGNIZED", "reason_code": "OK"}
    with sessions.begin() as session:
        increment(session, clock, "verification_completed", labels)
        assert increment(session, clock, "verification_completed", labels) == 2
        clock.advance(86_400)
        assert increment(session, clock, "verification_completed", labels) == 1
    with sessions() as session:
        rows = session.query(MetricCounterRow).all()
        assert {(row.label_key, row.day, row.count) for row in rows} == {
            ("reason_code=OK,state=RECOGNIZED", "2026-11-28", 2),
            ("reason_code=OK,state=RECOGNIZED", "2026-11-29", 1),
        }
        with pytest.raises(MetricValidationError):
            increment(session, clock, "verification_completed", {"state": "user@example.com"})
