"""Tabelas `trust_*` (prefixo por contexto, ADR-0004). Modelos ORM ficam aqui (DR-05)."""

from sqlalchemy import CheckConstraint, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from verity.shared.infrastructure.db import Base


class TrustWatermarkRow(Base):
    """Marca d'água por (`registry_id`, `trust_epoch`); só aumenta (I-TR-09, I-TR-19)."""

    __tablename__ = "trust_watermarks"
    registry_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    trust_epoch: Mapped[int] = mapped_column(Integer, primary_key=True)
    sequence: Mapped[int] = mapped_column(Integer)
    document_hash: Mapped[str] = mapped_column(String(64))
    updated_at: Mapped[str] = mapped_column(String(40))
    __table_args__ = (CheckConstraint("sequence >= 1", name="ck_trust_watermark_sequence"),)
