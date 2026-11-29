"""Trust: marca d'água por (registry_id, trust_epoch) (Fatia 2A).

Revision ID: 0002_trust_watermarks
Revises: 0001_shared_kernel
"""

import sqlalchemy as sa
from alembic import op

revision = "0002_trust_watermarks"
down_revision = "0001_shared_kernel"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "trust_watermarks",
        sa.Column("registry_id", sa.String(128), primary_key=True),
        sa.Column("trust_epoch", sa.Integer, primary_key=True),
        sa.Column("sequence", sa.Integer, nullable=False),
        sa.Column("document_hash", sa.String(64), nullable=False),
        sa.Column("updated_at", sa.String(40), nullable=False),
        sa.CheckConstraint("sequence >= 1", name="ck_trust_watermark_sequence"),
    )


def downgrade() -> None:
    op.drop_table("trust_watermarks")
