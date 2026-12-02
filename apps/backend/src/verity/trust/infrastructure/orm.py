"""Tabelas `trust_*` (prefixo por contexto, ADR-0004). Modelos ORM ficam aqui (DR-05)."""

from sqlalchemy import CheckConstraint, Index, Integer, String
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

class TrustActiveIncidentRow(Base):
    """Projeção local de incidentes (ADR-0017, CN-30). Só o consumidor de eventos escreve aqui.

    `closed_at` nulo é incidente ativo. Datas em RFC 3339 UTC, como no restante do projeto.
    """

    __tablename__ = "trust_active_incidents"

    incident_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    # Ausente só na lápide: encerramento recebido antes da declaração.
    severity: Mapped[str | None] = mapped_column(String(16), nullable=True)
    declared_at: Mapped[str] = mapped_column(String(40))
    closed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    applied_at: Mapped[str] = mapped_column(String(40))
    last_event_id: Mapped[str] = mapped_column(String(36))
    last_aggregate_version: Mapped[int] = mapped_column(Integer)

    __table_args__ = (
        CheckConstraint(
            "last_aggregate_version >= 1", name="ck_trust_active_incident_version_positive"
        ),
        CheckConstraint(
            "closed_at IS NOT NULL OR severity IS NOT NULL",
            name="ck_trust_active_incident_active_has_severity",
        ),
        Index("ix_trust_active_incidents_closed_at", "closed_at"),
    )
