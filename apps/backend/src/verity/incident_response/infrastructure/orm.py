"""Tabelas `ir_*` (prefixo por contexto, ADR-0004). Modelos ORM ficam aqui (DR-05).

Datas são texto RFC 3339 UTC com microssegundos e sufixo Z, como no restante do projeto:
funciona igual em SQLite e PostgreSQL e a ordem lexicográfica é a ordem cronológica.
"""

from enum import StrEnum

from sqlalchemy import CheckConstraint, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from verity.incident_response.domain.enums import (
    IncidentEventType,
    IncidentPriority,
    IncidentSeverity,
    IncidentStatus,
)
from verity.shared.infrastructure.db import Base


def _in_list(column: str, values: type[StrEnum]) -> str:
    return f"{column} IN ({', '.join(repr(member.value) for member in values)})"


class IncidentRow(Base):
    __tablename__ = "ir_incidents"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    title: Mapped[str] = mapped_column(String(160))
    description: Mapped[str] = mapped_column(Text)
    severity: Mapped[str] = mapped_column(String(16))
    priority: Mapped[str] = mapped_column(String(4))
    status: Mapped[str] = mapped_column(String(16))
    category: Mapped[str] = mapped_column(String(64))
    source: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[str] = mapped_column(String(40))
    updated_at: Mapped[str] = mapped_column(String(40))
    closed_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    version: Mapped[int] = mapped_column(Integer)
    # ADR-0019 (migration 0007): incidente anterior encerrado; imutável e conferido por trigger.
    related_incident_id: Mapped[str | None] = mapped_column(String(36), nullable=True)

    # `lazy="raise"`: o repositório consulta eventos explicitamente, sem carga implícita.
    events: Mapped[list["IncidentEventRow"]] = relationship(
        back_populates="incident",
        order_by="IncidentEventRow.position",
        lazy="raise",
        passive_deletes="all",
    )

    __table_args__ = (
        CheckConstraint(_in_list("severity", IncidentSeverity), name="ck_ir_incident_severity"),
        CheckConstraint(_in_list("priority", IncidentPriority), name="ck_ir_incident_priority"),
        CheckConstraint(_in_list("status", IncidentStatus), name="ck_ir_incident_status"),
        CheckConstraint("length(trim(title)) > 0", name="ck_ir_incident_title_required"),
        CheckConstraint("length(trim(category)) > 0", name="ck_ir_incident_category_required"),
        CheckConstraint("length(trim(source)) > 0", name="ck_ir_incident_source_required"),
        CheckConstraint("version >= 1", name="ck_ir_incident_version_positive"),
        CheckConstraint(
            "(status = 'CLOSED' AND closed_at IS NOT NULL) "
            "OR (status <> 'CLOSED' AND closed_at IS NULL)",
            name="ck_ir_incident_closed_at_matches_status",
        ),
        Index("ix_ir_incidents_status", "status"),
        Index("ix_ir_incidents_priority", "priority"),
        Index("ix_ir_incidents_created_at", "created_at"),
    )


class IncidentEventRow(Base):
    """Linha da timeline. Somente inserção: triggers do banco recusam UPDATE e DELETE."""

    __tablename__ = "ir_incident_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    incident_id: Mapped[str] = mapped_column(
        String(36), ForeignKey("ir_incidents.id", ondelete="RESTRICT")
    )
    # Ordem de inserção dentro do incidente: desempata eventos com o mesmo `occurred_at`.
    position: Mapped[int] = mapped_column(Integer)
    event_type: Mapped[str] = mapped_column(String(32))
    occurred_at: Mapped[str] = mapped_column(String(40))
    previous_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(16), nullable=True)
    description: Mapped[str | None] = mapped_column(String(500), nullable=True)

    incident: Mapped[IncidentRow] = relationship(back_populates="events", lazy="raise")

    __table_args__ = (
        CheckConstraint(
            _in_list("event_type", IncidentEventType), name="ck_ir_event_type"
        ),
        CheckConstraint(
            "previous_status IS NULL OR "
            + _in_list("previous_status", IncidentStatus),
            name="ck_ir_event_previous_status",
        ),
        CheckConstraint(
            "new_status IS NULL OR " + _in_list("new_status", IncidentStatus),
            name="ck_ir_event_new_status",
        ),
        CheckConstraint("position >= 1", name="ck_ir_event_position_positive"),
        # A restrição única também é o índice do histórico por incidente, em ordem.
        UniqueConstraint("incident_id", "position", name="uq_ir_event_incident_position"),
    )
