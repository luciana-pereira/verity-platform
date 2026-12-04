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
from sqlalchemy.engine import make_url
from sqlalchemy.exc import ArgumentError
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from verity.shared.kernel.events import INTEGRATION_EVENT_TYPES

_OUTBOX_TYPES_SQL = ", ".join(f"'{name}'" for name in sorted(INTEGRATION_EVENT_TYPES))

# Defesa adicional no banco: auditoria e checkpoints somente inserção (CN-11, ADR-0012 F.2).
APPEND_ONLY_TABLES: tuple[str, ...] = ("shared_audit_log", "shared_audit_checkpoints")
APPEND_ONLY_TRIGGERS: tuple[str, ...] = tuple(  # SQLite
    f"CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table} "
    f"BEGIN SELECT RAISE(ABORT, '{table} is append-only'); END;"
    for table in APPEND_ONLY_TABLES
    for op in ("UPDATE", "DELETE")
)
_PG_REJECT_FUNCTION = "shared_reject_modification"
# Chave do lock consultivo do PostgreSQL: duas instâncias subindo juntas não migram ao mesmo tempo.
MIGRATION_LOCK_KEY = 7_340_105_221


def append_only_statements(dialect: str) -> tuple[str, ...]:
    """DDL dos triggers somente inserção para o dialeto (ADR-0018).

    PostgreSQL: a função usa o SQLSTATE 23000 (classe de integridade), o mesmo tipo de erro
    do `RAISE(ABORT)` do SQLite, e `TRUNCATE` também é bloqueado.
    """
    if dialect == "sqlite":
        return APPEND_ONLY_TRIGGERS
    if dialect == "postgresql":
        statements = [
            f"CREATE FUNCTION {_PG_REJECT_FUNCTION}() RETURNS trigger LANGUAGE plpgsql AS $$ "
            "BEGIN RAISE EXCEPTION USING MESSAGE = TG_TABLE_NAME || ' is append-only', "
            "ERRCODE = 'integrity_constraint_violation'; END; $$"
        ]
        for table in APPEND_ONLY_TABLES:
            for op in ("UPDATE", "DELETE"):
                statements.append(
                    f"CREATE TRIGGER {table}_no_{op.lower()} BEFORE {op} ON {table} "
                    f"FOR EACH ROW EXECUTE FUNCTION {_PG_REJECT_FUNCTION}()")
            statements.append(
                f"CREATE TRIGGER {table}_no_truncate BEFORE TRUNCATE ON {table} "
                f"FOR EACH STATEMENT EXECUTE FUNCTION {_PG_REJECT_FUNCTION}()")
        return tuple(statements)
    raise ValueError(f"unsupported database dialect: {dialect}")


def drop_append_only_statements(dialect: str) -> tuple[str, ...]:
    if dialect == "sqlite":
        return tuple(f"DROP TRIGGER IF EXISTS {table}_no_{op}"
                     for table in APPEND_ONLY_TABLES for op in ("update", "delete"))
    if dialect == "postgresql":
        drops = [f"DROP TRIGGER IF EXISTS {table}_no_{op} ON {table}"
                 for table in APPEND_ONLY_TABLES for op in ("update", "delete", "truncate")]
        return (*drops, f"DROP FUNCTION IF EXISTS {_PG_REJECT_FUNCTION}()")
    raise ValueError(f"unsupported database dialect: {dialect}")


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
    # Colunas reservadas. A tabela é somente inserção, então o checkpoint assinado pelo Offline
    # Signer (perfil AUDIT_CHECKPOINT) fica fora do banco e é verificado por
    # `audit_checkpoints.verify_signed_checkpoint`.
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


def create_db_engine(url: str, statement_timeout_ms: int = 15_000) -> Engine:
    """Engine para SQLite (desenvolvimento) ou PostgreSQL (publicado), ADR-0018.

    SQLite liga as chaves estrangeiras; PostgreSQL usa um pool pequeno, valida a conexão
    antes de usá-la e aplica timeouts de conexão e de comando (regra: timeout em todo I/O).
    """
    try:
        backend = make_url(url).get_backend_name()
    except ArgumentError:
        raise ValueError("invalid database URL") from None  # sem repetir a URL (credenciais)
    if backend == "sqlite":
        engine = create_engine(url)

        @event.listens_for(engine, "connect")
        def _pragmas(dbapi_connection: Any, _record: Any) -> None:
            cursor = dbapi_connection.cursor()
            cursor.execute("PRAGMA foreign_keys=ON")
            cursor.close()

        return engine
    if backend == "postgresql":
        return create_engine(
            url, pool_pre_ping=True, pool_size=5, max_overflow=5, pool_recycle=1800,
            connect_args={"connect_timeout": 10,
                          "options": f"-c statement_timeout={int(statement_timeout_ms)}"},
        )
    raise ValueError(f"unsupported database backend: {backend}")


def session_factory(engine: Engine) -> sessionmaker[Session]:
    return sessionmaker(bind=engine, expire_on_commit=False)
