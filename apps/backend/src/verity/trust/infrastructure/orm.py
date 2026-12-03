"""Tabelas `trust_*` (prefixo por contexto, ADR-0004). Modelos ORM ficam aqui (DR-05)."""

from sqlalchemy import CheckConstraint, Index, Integer, String, Text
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

class TrustRegDatasetRow(Base):
    """Versão publicada de cada conjunto regulatório e arrendamento de execução (ADR-0022)."""

    __tablename__ = "trust_reg_datasets"

    dataset: Mapped[str] = mapped_column(String(40), primary_key=True)
    current_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    published_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    record_count: Mapped[int] = mapped_column(Integer, default=0)
    last_success_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    lease_run_id: Mapped[str | None] = mapped_column(String(36), nullable=True)
    lease_expires_at: Mapped[str | None] = mapped_column(String(40), nullable=True)

    __table_args__ = (CheckConstraint("record_count >= 0", name="ck_trust_reg_dataset_count"),)


class TrustRegRunRow(Base):
    """Uma execução de ingestão: hash do arquivo, contagens, resultado e código de erro."""

    __tablename__ = "trust_reg_runs"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(40))
    source: Mapped[str] = mapped_column(String(8))
    trigger: Mapped[str] = mapped_column(String(16))
    status: Mapped[str] = mapped_column(String(16))
    started_at: Mapped[str] = mapped_column(String(40))
    finished_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    collected_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    file_sha256: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    records_read: Mapped[int] = mapped_column(Integer, default=0)
    records_valid: Mapped[int] = mapped_column(Integer, default=0)
    rejected: Mapped[int] = mapped_column(Integer, default=0)
    rejection_summary: Mapped[str] = mapped_column(Text, default="{}")
    inserted: Mapped[int] = mapped_column(Integer, default=0)
    updated: Mapped[int] = mapped_column(Integer, default=0)
    removed: Mapped[int] = mapped_column(Integer, default=0)
    unchanged: Mapped[int] = mapped_column(Integer, default=0)
    error_code: Mapped[str | None] = mapped_column(String(40), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "status IN ('RUNNING', 'PUBLISHED', 'UNCHANGED', 'FAILED')",
            name="ck_trust_reg_run_status",
        ),
        CheckConstraint("trigger IN ('SCHEDULE', 'MANUAL')", name="ck_trust_reg_run_trigger"),
        Index("ix_trust_reg_runs_dataset_started", "dataset", "started_at"),
    )


class _RegulatoryRecordColumns:
    """Colunas do registro cadastral, comuns à tabela publicada e ao staging."""

    source_record_key: Mapped[str] = mapped_column(String(120), primary_key=True)
    cnpj_root: Mapped[str] = mapped_column(String(8))
    # Nulo nas fontes que só informam a raiz (BCB): nunca é completado nem inferido.
    cnpj_full: Mapped[str | None] = mapped_column(String(14), nullable=True)
    source: Mapped[str] = mapped_column(String(8))
    legal_name: Mapped[str] = mapped_column(String(300))
    trade_name: Mapped[str | None] = mapped_column(String(300), nullable=True)
    institution_type: Mapped[str] = mapped_column(String(40))
    regulatory_category: Mapped[str | None] = mapped_column(String(120), nullable=True)
    regulatory_status_raw: Mapped[str | None] = mapped_column(String(120), nullable=True)
    secondary_status_raw: Mapped[str | None] = mapped_column(String(120), nullable=True)
    valid_from: Mapped[str | None] = mapped_column(String(10), nullable=True)
    valid_until: Mapped[str | None] = mapped_column(String(10), nullable=True)
    content_hash: Mapped[str] = mapped_column(String(64))


class TrustRegEntityRow(_RegulatoryRecordColumns, Base):
    """Registro cadastral publicado. Identidade: conjunto + chave do registro na origem.

    O CNPJ completo é um atributo (e índice), não a identidade: a mesma empresa pode aparecer em
    vários conjuntos e a raiz é só um índice de agrupamento. Registro que some da fonte recebe
    `absent_since` e permanece (histórico); consultas correntes ignoram os ausentes.
    """

    __tablename__ = "trust_reg_entities"

    dataset: Mapped[str] = mapped_column(String(40), primary_key=True)
    source_updated_at: Mapped[str | None] = mapped_column(String(40), nullable=True)
    reference_date: Mapped[str | None] = mapped_column(String(10), nullable=True)
    ingested_at: Mapped[str] = mapped_column(String(40))
    first_seen_run_id: Mapped[str] = mapped_column(String(36))
    last_seen_run_id: Mapped[str] = mapped_column(String(36))
    absent_since: Mapped[str | None] = mapped_column(String(40), nullable=True)

    __table_args__ = (
        CheckConstraint(
            "cnpj_full IS NULL OR substr(cnpj_full, 1, 8) = cnpj_root",
            name="ck_trust_reg_entity_root_matches_full",
        ),
        Index("ix_trust_reg_entities_cnpj_full", "cnpj_full"),
        Index("ix_trust_reg_entities_cnpj_root", "cnpj_root"),
        Index("ix_trust_reg_entities_source_status", "source", "regulatory_status_raw"),
    )


class TrustRegStagingRow(_RegulatoryRecordColumns, Base):
    """Carga em andamento; esvaziada ao fim de cada execução, com sucesso ou falha."""

    __tablename__ = "trust_reg_staging"

    run_id: Mapped[str] = mapped_column(String(36), primary_key=True)
    dataset: Mapped[str] = mapped_column(String(40))
