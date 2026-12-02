"""Trust: projeção local de incidentes ativos (ADR-0017, CN-30).

Revision ID: 0005_trust_active_incidents
Revises: 0004_incident_closed_terminal

A tabela é escrita só pelo consumidor de eventos de Incident Response (`IncidentDeclared` e
`IncidentClosed`, entregues pela outbox). `closed_at` nulo significa incidente ativo. Uma linha
encerrada e sem `severity` é uma lápide: o encerramento chegou antes da declaração.
"""

import sqlalchemy as sa
from alembic import op

revision = "0005_trust_active_incidents"
down_revision = "0004_incident_closed_terminal"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trust_active_incidents",
        sa.Column("incident_id", sa.String(36), primary_key=True),
        sa.Column("severity", sa.String(16), nullable=True),
        sa.Column("declared_at", sa.String(40), nullable=False),
        sa.Column("closed_at", sa.String(40), nullable=True),
        sa.Column("applied_at", sa.String(40), nullable=False),
        sa.Column("last_event_id", sa.String(36), nullable=False),
        sa.Column("last_aggregate_version", sa.Integer, nullable=False),
        sa.CheckConstraint(
            "last_aggregate_version >= 1", name="ck_trust_active_incident_version_positive"
        ),
        sa.CheckConstraint(
            "closed_at IS NOT NULL OR severity IS NOT NULL",
            name="ck_trust_active_incident_active_has_severity",
        ),
    )
    op.create_index(
        "ix_trust_active_incidents_closed_at", "trust_active_incidents", ["closed_at"]
    )


def downgrade() -> None:
    op.drop_index("ix_trust_active_incidents_closed_at", table_name="trust_active_incidents")
    op.drop_table("trust_active_incidents")
