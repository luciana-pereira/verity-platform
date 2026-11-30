"""Modelos ORM e engine do Shared Kernel (docs/architecture/data-model.md, tabelas shared_*)."""

from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Engine,
    Integer,
    LargeBinary,
    String,
    Text,
    create_engine,
    event,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from verity.shared.kernel.events import INTEGRATION_EVENT_TYPES

_OUTBOX_TYPES_SQL = ", ".join(f"'{name}'" for name in sorted(INTEGRATION_EVENT_TYPES))

# Defesa adicional no banco: auditoria e checkpoints somente inserção (CN-11, ADR-0012 F.2).
APPEND_ONLY_TRIGGERS: tuple[str, ...] = tuple(
    f"CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table} "
    f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;"
    for table in ("shared_audit_log", "shared_audit_checkpoints")
    for op in ("UPDATE", "DELETE")
)


class Base(DeclarativeBase):
    pass


class AuditLogRow(Base):
    __tablename__ = "shared_audit_log"
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    prev_hash: Mapped[str] = mapped_column(String(64))
    entry_hash: Mapped[str] = mapped_column(String(64), unique=True)
    actor: Mapped[str] = mapped_column(String(256))
    action: Mapped[str] = mapped_column(String(256))
    target: Mapped[str] = mapped_column(String(256))
    context: Mapped[str] = mapped_column(String(256))
    occurred_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (CheckConstraint("sequence >= 1", name="ck_audit_sequence_positive"),)


class AuditCheckpointRow(Base):
    __tablename__ = "shared_audit_checkpoints"
    sequence: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=False)
    entry_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    # Assinatura do Offline Signer (perfil de auditoria): ainda não implementada.
    audit_key_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    signature: Mapped[bytes | None] = mapped_column(LargeBinary, nullable=True)


class OutboxRow(Base):
    __tablename__ = "shared_outbox"
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    event_type: Mapped[str] = mapped_column(String(64))
    event_version: Mapped[int] = mapped_column(Integer)
    payload_json: Mapped[str] = mapped_column(Text)
    occurred_at: Mapped[str] = mapped_column(String(40))
    correlation_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    dispatched_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        CheckConstraint(f"event_type IN ({_OUTBOX_TYPES_SQL})", name="ck_outbox_integration_only"),
    )


class ProcessedEventRow(Base):
    __tablename__ = "shared_processed_events"
    consumer: Mapped[str] = mapped_column(String(128), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    processed_at: Mapped[str] = mapped_column(String(40))


class MetricCounterRow(Base):
    __tablename__ = "shared_metric_counters"
    metric: Mapped[str] = mapped_column(String(64), primary_key=True)
    label_key: Mapped[str] = mapped_column(String(512), primary_key=True)
    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=0)


def create_sqlite_engine(url: str) -> Engine:
    engine = create_engine(url)

    @event.listens_for(engine, "connect")
    def _pragmas(dbapi_connection: Any, _record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    return engine


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
