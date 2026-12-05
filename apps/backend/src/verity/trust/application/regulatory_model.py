"""Modelo da ingestão regulatória (ADR-0022): resultados, execuções e erros de etapa.

Os contratos (portas) ficam em `ports.py`; os casos de uso, em `regulatory.py`.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date, datetime
from enum import StrEnum

from verity.trust.domain.regulatory import Dataset, IngestionError, RegulatoryRecord

LEASE_SECONDS = 30 * 60
DEFAULT_STALE_AFTER_DAYS = 3


class RunStatus(StrEnum):
    PUBLISHED = "PUBLISHED"
    UNCHANGED = "UNCHANGED"
    FAILED = "FAILED"
    SKIPPED_LOCKED = "SKIPPED_LOCKED"


class RegulatoryError(Exception):
    """Falha de uma etapa, com código estável e sem valores da fonte."""

    def __init__(self, code: IngestionError) -> None:
        super().__init__(code.value)
        self.code = code


@dataclass(frozen=True)
class FetchedDataset:
    content: bytes
    source_updated_at: datetime | None
    reference_date: date | None


@dataclass(frozen=True)
class ParsedDataset:
    records: tuple[RegulatoryRecord, ...]
    read: int
    rejections: Mapping[str, int]
    reference_date: date | None = None


@dataclass(frozen=True)
class PublishedState:
    run_id: str | None
    file_sha256: str | None
    record_count: int
    published_at: str | None


@dataclass
class RunSummary:
    run_id: str
    dataset: Dataset
    status: RunStatus
    trigger: str
    started_at: datetime
    finished_at: datetime | None = None
    collected_at: datetime | None = None
    file_sha256: str | None = None
    source_updated_at: datetime | None = None
    reference_date: date | None = None
    records_read: int = 0
    records_valid: int = 0
    rejected: int = 0
    rejection_summary: dict[str, int] = field(default_factory=dict)
    inserted: int = 0
    updated: int = 0
    removed: int = 0
    unchanged: int = 0
    error_code: str | None = None


@dataclass(frozen=True)
class PublishCounts:
    inserted: int
    updated: int
    removed: int
    unchanged: int


# conjunto, fonte, data de referência, atualização da fonte, publicação, último sucesso
DatasetRow = tuple[str, str, str | None, str | None, str | None, str | None]


@dataclass(frozen=True)
class DatasetSnapshot:
    """Versão publicada de um conjunto, para o manifesto da base derivada (ODbL 4.6)."""

    dataset: str
    file_sha256: str | None
    source_updated_at: str | None
    reference_date: str | None
    published_at: str | None
    record_count: int
    # Execução publicada: só invalida o cache. Não entra no manifesto nem em `version.id`,
    # porque muda a cada publicação mesmo com conteúdo idêntico.
    run_id: str | None = None


@dataclass(frozen=True)
class GeneratorInfo:
    """Versão do código que gera a base derivada. `commit` é "unknown" quando o ambiente não
    informa a revisão; nunca é inventado."""

    project: str
    project_version: str
    commit: str
    commit_source: str
    # SHA-256 do conteúdo dos arquivos que geram a base (`GENERATOR_SOURCES`), lidos da árvore
    # que está rodando. Distingue árvores diferentes mesmo sem commit. "unknown" se faltar arquivo.
    code_sha256: str = "unknown"
    code_files: int = 0
    # A aplicação nunca confere se a árvore corresponde ao commit; a conferência é feita fora,
    # por scripts/odbl-generator-identity.py. Por isso o valor em execução é sempre este.
    tree_state: str = "not_verified"
