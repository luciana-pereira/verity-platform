"""Trust: base cadastral regulatória local, CVM e Banco Central (ADR-0022).

Revision ID: 0006_regulatory_registry
Revises: 0005_trust_active_incidents

Só pessoas jurídicas. `cnpj_full` é nulo nos registros de fontes que informam só a raiz (BCB).
`trust_reg_entities` guarda a versão publicada de cada conjunto (registros
que somem da fonte ficam com `absent_since`, sem apagar); `trust_reg_staging` guarda a carga em
andamento e é esvaziada ao fim de cada execução; `trust_reg_runs` registra cada execução; e
`trust_reg_datasets` aponta a versão publicada e controla a concorrência por arrendamento
(`lease_*`), que funciona igual em SQLite e PostgreSQL.
"""

import sqlalchemy as sa
from alembic import op

revision = "0006_regulatory_registry"
down_revision = "0005_trust_active_incidents"
branch_labels = None
depends_on = None

_RECORD_COLUMNS = (
    ("cnpj_root", sa.String(8), False),
    ("cnpj_full", sa.String(14), True),
    ("source", sa.String(8), False),
    ("legal_name", sa.String(300), False),
    ("trade_name", sa.String(300), True),
    ("institution_type", sa.String(40), False),
    ("regulatory_category", sa.String(120), True),
    ("regulatory_status_raw", sa.String(120), True),
    ("secondary_status_raw", sa.String(120), True),
    ("valid_from", sa.String(10), True),
    ("valid_until", sa.String(10), True),
    ("content_hash", sa.String(64), False),
)


def _record_columns() -> list[sa.Column[object]]:
    return [sa.Column(name, kind, nullable=nullable) for name, kind, nullable in _RECORD_COLUMNS]


def upgrade() -> None:
    op.create_table(
        "trust_reg_datasets",
        sa.Column("dataset", sa.String(40), primary_key=True),
        sa.Column("current_run_id", sa.String(36), nullable=True),
        sa.Column("published_at", sa.String(40), nullable=True),
        sa.Column("file_sha256", sa.String(64), nullable=True),
        sa.Column("source_updated_at", sa.String(40), nullable=True),
        sa.Column("reference_date", sa.String(10), nullable=True),
        sa.Column("record_count", sa.Integer, nullable=False, server_default="0"),
        sa.Column("last_success_at", sa.String(40), nullable=True),
        sa.Column("lease_run_id", sa.String(36), nullable=True),
        sa.Column("lease_expires_at", sa.String(40), nullable=True),
        sa.CheckConstraint("record_count >= 0", name="ck_trust_reg_dataset_count"),
    )
    op.create_table(
        "trust_reg_runs",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("dataset", sa.String(40), nullable=False),
        sa.Column("source", sa.String(8), nullable=False),
        sa.Column("trigger", sa.String(16), nullable=False),
        sa.Column("status", sa.String(16), nullable=False),
        sa.Column("started_at", sa.String(40), nullable=False),
        sa.Column("finished_at", sa.String(40), nullable=True),
        sa.Column("collected_at", sa.String(40), nullable=True),
        sa.Column("file_sha256", sa.String(64), nullable=True),
        sa.Column("source_updated_at", sa.String(40), nullable=True),
        sa.Column("reference_date", sa.String(10), nullable=True),
        sa.Column("records_read", sa.Integer, nullable=False, server_default="0"),
        sa.Column("records_valid", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rejected", sa.Integer, nullable=False, server_default="0"),
        sa.Column("rejection_summary", sa.Text, nullable=False, server_default="{}"),
        sa.Column("inserted", sa.Integer, nullable=False, server_default="0"),
        sa.Column("updated", sa.Integer, nullable=False, server_default="0"),
        sa.Column("removed", sa.Integer, nullable=False, server_default="0"),
        sa.Column("unchanged", sa.Integer, nullable=False, server_default="0"),
        sa.Column("error_code", sa.String(40), nullable=True),
        sa.CheckConstraint(
            "status IN ('RUNNING', 'PUBLISHED', 'UNCHANGED', 'FAILED')",
            name="ck_trust_reg_run_status",
        ),
        sa.CheckConstraint("trigger IN ('SCHEDULE', 'MANUAL')", name="ck_trust_reg_run_trigger"),
    )
    op.create_index(
        "ix_trust_reg_runs_dataset_started", "trust_reg_runs", ["dataset", "started_at"]
    )
    op.create_table(
        "trust_reg_entities",
        sa.Column("dataset", sa.String(40), primary_key=True),
        sa.Column("source_record_key", sa.String(120), primary_key=True),
        *_record_columns(),
        sa.Column("source_updated_at", sa.String(40), nullable=True),
        sa.Column("reference_date", sa.String(10), nullable=True),
        sa.Column("ingested_at", sa.String(40), nullable=False),
        sa.Column("first_seen_run_id", sa.String(36), nullable=False),
        sa.Column("last_seen_run_id", sa.String(36), nullable=False),
        sa.Column("absent_since", sa.String(40), nullable=True),
        sa.CheckConstraint(
            "cnpj_full IS NULL OR substr(cnpj_full, 1, 8) = cnpj_root",
            name="ck_trust_reg_entity_root_matches_full",
        ),
    )
    op.create_index("ix_trust_reg_entities_cnpj_full", "trust_reg_entities", ["cnpj_full"])
    op.create_index("ix_trust_reg_entities_cnpj_root", "trust_reg_entities", ["cnpj_root"])
    op.create_index(
        "ix_trust_reg_entities_source_status",
        "trust_reg_entities",
        ["source", "regulatory_status_raw"],
    )
    op.create_table(
        "trust_reg_staging",
        sa.Column("run_id", sa.String(36), primary_key=True),
        sa.Column("source_record_key", sa.String(120), primary_key=True),
        sa.Column("dataset", sa.String(40), nullable=False),
        *_record_columns(),
    )


def downgrade() -> None:
    op.drop_table("trust_reg_staging")
    op.drop_index("ix_trust_reg_entities_source_status", table_name="trust_reg_entities")
    op.drop_index("ix_trust_reg_entities_cnpj_root", table_name="trust_reg_entities")
    op.drop_index("ix_trust_reg_entities_cnpj_full", table_name="trust_reg_entities")
    op.drop_table("trust_reg_entities")
    op.drop_index("ix_trust_reg_runs_dataset_started", table_name="trust_reg_runs")
    op.drop_table("trust_reg_runs")
    op.drop_table("trust_reg_datasets")
