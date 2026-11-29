import json

from sqlalchemy.orm import Session, sessionmaker

from tests.support import FixedClock
from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.db import OutboxRow
from verity.trust.domain.model import Watermark
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.infrastructure.sql_trust_state import SqlTrustStateStore

HASH_A, HASH_B = "a" * 64, "b" * 64


def test_watermark_only_increases(sessions: sessionmaker[Session], clock: FixedClock) -> None:
    store = SqlTrustStateStore(sessions, clock)
    assert store.watermark("verity-demo", 1) is None
    assert store.advance(Watermark("verity-demo", 1, 5, HASH_A))
    assert store.advance(Watermark("verity-demo", 1, 5, HASH_A))  # mesmo documento
    assert not store.advance(Watermark("verity-demo", 1, 5, HASH_B))  # equivocação
    assert not store.advance(Watermark("verity-demo", 1, 4, HASH_B))  # rollback
    assert store.advance(Watermark("verity-demo", 1, 9, HASH_B))
    assert store.watermark("verity-demo", 1) == Watermark("verity-demo", 1, 9, HASH_B)
    assert store.advance(Watermark("verity-demo", 2, 1, HASH_A))  # época nova, marca própria
    assert store.watermark("verity-demo", 1) == Watermark("verity-demo", 1, 9, HASH_B)


def test_rollback_report_writes_audit_and_event_together(
    sessions: sessionmaker[Session], clock: FixedClock,
) -> None:
    store = SqlTrustStateStore(sessions, clock)
    store.report_rejection(ReasonCode.ROLLBACK_DETECTED, "verity-demo", 1, 6, 7)
    store.report_rejection(ReasonCode.SEQUENCE_CONFLICT, "verity-demo", 1, 7, 7)
    with sessions() as session:
        log = SqlAuditLog(session, clock)
        entries = log.entries()
        assert [e.action for e in entries] == ["REGISTRY_DOCUMENT_REJECTED"] * 2
        assert entries[0].context == "trust:ROLLBACK_DETECTED:high_water_mark-7"
        assert log.verify().valid
        events = session.query(OutboxRow).all()
        assert [e.event_type for e in events] == ["RollbackDetected"]
        assert json.loads(events[0].payload_json) == {
            "high_water_mark": 7, "presented_sequence": 6, "registry_id": "verity-demo",
            "trust_epoch": 1,
        }
