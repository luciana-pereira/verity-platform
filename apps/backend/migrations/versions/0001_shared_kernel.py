"""Shared Kernel: auditoria encadeada, checkpoints, outbox, eventos processados e contadores.

Revision ID: 0001_shared_kernel
Revises:
"""

import sqlalchemy as sa
from alembic import op

from verity.shared.infrastructure.db import APPEND_ONLY_TRIGGERS
from verity.shared.kernel.events import INTEGRATION_EVENT_TYPES

revision = "0001_shared_kernel"
down_revision = None
branch_labels = None
depends_on = None

_TYPES = ", ".join(f"'{name}'" for name in sorted(INTEGRATION_EVENT_TYPES))


def upgrade() -> None:
    op.create_table(
        "shared_audit_log",
        sa.Column("sequence", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("prev_hash", sa.String(64), nullable=False),
        sa.Column("entry_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("actor", sa.String(256), nullable=False),
        sa.Column("action", sa.String(256), nullable=False),
        sa.Column("target", sa.String(256), nullable=False),
        sa.Column("context", sa.String(256), nullable=False),
        sa.Column("occurred_at", sa.String(40), nullable=False),
        sa.CheckConstraint("sequence >= 1", name="ck_audit_sequence_positive"),
    )
    op.create_table(
        "shared_audit_checkpoints",
        sa.Column("sequence", sa.Integer, primary_key=True, autoincrement=False),
        sa.Column("entry_hash", sa.String(64), nullable=False),
        sa.Column("created_at", sa.String(40), nullable=False),
        sa.Column("audit_key_id", sa.String(128), nullable=True),
        sa.Column("signature", sa.LargeBinary, nullable=True),
    )
    op.create_table(
        "shared_outbox",
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("event_type", sa.String(64), nullable=False),
        sa.Column("event_version", sa.Integer, nullable=False),
        sa.Column("payload_json", sa.Text, nullable=False),
        sa.Column("occurred_at", sa.String(40), nullable=False),
        sa.Column("correlation_id", sa.String(64), nullable=True),
        sa.Column("dispatched_at", sa.String(40), nullable=True),
        sa.Column("attempts", sa.Integer, nullable=False, server_default="0"),
        sa.CheckConstraint(f"event_type IN ({_TYPES})", name="ck_outbox_integration_only"),
    )
    op.create_table(
        "shared_processed_events",
        sa.Column("consumer", sa.String(128), primary_key=True),
        sa.Column("event_id", sa.String(36), primary_key=True),
        sa.Column("processed_at", sa.String(40), nullable=False),
    )
    op.create_table(
        "shared_metric_counters",
        sa.Column("metric", sa.String(64), primary_key=True),
        sa.Column("label_key", sa.String(512), primary_key=True),
        sa.Column("day", sa.String(10), primary_key=True),
        sa.Column("count", sa.Integer, nullable=False, server_default="0"),
    )
    for statement in APPEND_ONLY_TRIGGERS:
        op.execute(statement)


def downgrade() -> None:
    for table in ("shared_audit_log", "shared_audit_checkpoints"):
        for operation in ("update", "delete"):
            op.execute(f"DROP TRIGGER IF EXISTS {table}_no_{operation}")
    for table in ("shared_metric_counters", "shared_processed_events", "shared_outbox",
                  "shared_audit_checkpoints", "shared_audit_log"):
        op.drop_table(table)
