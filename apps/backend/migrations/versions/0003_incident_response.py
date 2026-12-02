"""Incident Response: incidentes e linha do tempo (somente inserção).

Revision ID: 0003_incident_response
Revises: 0002_trust_watermarks
"""

import sqlalchemy as sa
from alembic import op

revision = "0003_incident_response"
down_revision = "0002_trust_watermarks"
branch_labels = None
depends_on = None

# Valores copiados de propósito: migrations só importam o Shared Kernel (teste de arquitetura),
# e uma migration descreve o esquema daquele momento, não o código atual.
_SEVERITIES = ("LOW", "MEDIUM", "HIGH", "CRITICAL")
_PRIORITIES = ("P1", "P2", "P3", "P4")
_STATUSES = ("OPEN", "INVESTIGATING", "CONTAINMENT", "RESOLVED", "CLOSED")
_EVENT_TYPES = ("CREATED", "STATUS_CHANGED")

_EVENTS_TABLE = "ir_incident_events"
# Criada pela migration 0001 e usada também no PostgreSQL pelos triggers de auditoria.
_PG_REJECT_FUNCTION = "shared_reject_modification"


def _in_list(column: str, values: tuple[str, ...]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def _append_only_statements(dialect: str) -> tuple[str, ...]:
    if dialect == "sqlite":
        return tuple(
            f"CREATE TRIGGER {_EVENTS_TABLE}_no_{op_name.lower()} BEFORE {op_name} "
            f"ON {_EVENTS_TABLE} BEGIN SELECT RAISE(ABORT, "
            f"'{_EVENTS_TABLE} is append-only'); END;"
            for op_name in ("UPDATE", "DELETE")
        )
    if dialect == "postgresql":
        statements = [
            f"CREATE TRIGGER {_EVENTS_TABLE}_no_{op_name.lower()} BEFORE {op_name} "
            f"ON {_EVENTS_TABLE} FOR EACH ROW EXECUTE FUNCTION {_PG_REJECT_FUNCTION}()"
            for op_name in ("UPDATE", "DELETE")
        ]
        statements.append(
            f"CREATE TRIGGER {_EVENTS_TABLE}_no_truncate BEFORE TRUNCATE ON {_EVENTS_TABLE} "
            f"FOR EACH STATEMENT EXECUTE FUNCTION {_PG_REJECT_FUNCTION}()"
        )
        return tuple(statements)
    raise ValueError(f"unsupported database dialect: {dialect}")


def _drop_append_only_statements(dialect: str) -> tuple[str, ...]:
    if dialect == "sqlite":
        return tuple(
            f"DROP TRIGGER IF EXISTS {_EVENTS_TABLE}_no_{name}" for name in ("update", "delete")
        )
    if dialect == "postgresql":
        return tuple(
            f"DROP TRIGGER IF EXISTS {_EVENTS_TABLE}_no_{name} ON {_EVENTS_TABLE}"
            for name in ("update", "delete", "truncate")
        )
    raise ValueError(f"unsupported database dialect: {dialect}")


def upgrade() -> None:
    op.create_table(
        "ir_incidents",
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("description", sa.Text, nullable=False),
        sa.Column("severity", sa.String(16), nullable=False),
        sa.Column("priority", sa.String(4), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("category", sa.String(64), nullable=False),
        sa.Column("source", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.Column("closed_at", sa.String(40), nullable=True),
        sa.Column("version", sa.Integer, nullable=False),
        sa.CheckConstraint(_in_list("severity", _SEVERITIES), name="ck_ir_incident_severity"),
        sa.CheckConstraint(_in_list("priority", _PRIORITIES), name="ck_ir_incident_priority"),
        sa.CheckConstraint(_in_list("status", _STATUSES), name="ck_ir_incident_status"),
        sa.CheckConstraint("length(trim(title)) > 0", name="ck_ir_incident_title_required"),
        sa.CheckConstraint(
            "length(trim(category)) > 0", name="ck_ir_incident_category_required"
        ),
        sa.CheckConstraint("length(trim(source)) > 0", name="ck_ir_incident_source_required"),
        sa.CheckConstraint("version >= 1", name="ck_ir_incident_version_positive"),
        sa.CheckConstraint(
            "(status = 'CLOSED' AND closed_at IS NOT NULL) "
            "OR (status <> 'CLOSED' AND closed_at IS NULL)",
            name="ck_ir_incident_closed_at_matches_status",
        ),
    )
    op.create_index("ix_ir_incidents_status", "ir_incidents", ["status"])
    op.create_index("ix_ir_incidents_priority", "ir_incidents", ["priority"])
    op.create_index("ix_ir_incidents_created_at", "ir_incidents", ["created_at"])

    op.create_table(
        _EVENTS_TABLE,
        sa.Column("id", sa.String(36), primary_key=True),
        sa.Column(
            "incident_id",
            sa.String(36),
            sa.ForeignKey("ir_incidents.id", ondelete="RESTRICT"),
            nullable=False,
        ),
        sa.Column("position", sa.Integer, nullable=False),
        sa.Column("event_type", sa.String(32), nullable=False),
        sa.Column("occurred_at", sa.String(40), nullable=False),
        sa.Column("previous_status", sa.String(16), nullable=True),
        sa.Column("new_status", sa.String(16), nullable=True),
        sa.Column("description", sa.String(500), nullable=True),
        sa.CheckConstraint(_in_list("event_type", _EVENT_TYPES), name="ck_ir_event_type"),
        sa.CheckConstraint(
            "previous_status IS NULL OR " + _in_list("previous_status", _STATUSES),
            name="ck_ir_event_previous_status",
        ),
        sa.CheckConstraint(
            "new_status IS NULL OR " + _in_list("new_status", _STATUSES),
            name="ck_ir_event_new_status",
        ),
        sa.CheckConstraint("position >= 1", name="ck_ir_event_position_positive"),
        sa.UniqueConstraint("incident_id", "position", name="uq_ir_event_incident_position"),
    )

    for statement in _append_only_statements(op.get_bind().dialect.name):
        op.execute(statement)


def downgrade() -> None:
    for statement in _drop_append_only_statements(op.get_bind().dialect.name):
        op.execute(statement)
    op.drop_table(_EVENTS_TABLE)
    op.drop_index("ix_ir_incidents_created_at", table_name="ir_incidents")
    op.drop_index("ix_ir_incidents_priority", table_name="ir_incidents")
    op.drop_index("ix_ir_incidents_status", table_name="ir_incidents")
    op.drop_table("ir_incidents")
