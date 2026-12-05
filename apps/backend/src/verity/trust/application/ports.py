"""Portas da aplicação Trust (DR-02). Implementações em `verity.trust.infrastructure`."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Protocol

from verity.trust.application.regulatory_model import (
    DatasetRow,
    DatasetSnapshot,
    FetchedDataset,
    ParsedDataset,
    PublishCounts,
    PublishedState,
    RunSummary,
)
from verity.trust.domain.cadastral_evidence import RegulatoryMatch
from verity.trust.domain.correlation import EvidenceItem
from verity.trust.domain.incident_projection import ActiveIncident
from verity.trust.domain.model import SignedDocument, TrustAnchors, Watermark
from verity.trust.domain.reason_codes import ReasonCode, VerificationState
from verity.trust.domain.regulatory import Dataset, RegulatoryRecord


class SourceUnavailableError(Exception):
    """Fonte de âncoras ou documento inacessível ou ilegível."""


class StateStoreUnavailableError(Exception):
    """Armazenamento da marca d'água inacessível (ex.: banco fora do ar).

    Sem ele não é possível garantir o anti-rollback; o registro passa a "indisponível".
    """


class TrustAnchorSource(Protocol):
    def load(self) -> TrustAnchors: ...


class RegistryDocumentSource(Protocol):
    def load(self) -> SignedDocument: ...


class TrustStateStore(Protocol):
    def watermark(self, registry_id: str, trust_epoch: int) -> Watermark | None: ...

    def advance(self, mark: Watermark) -> bool:
        """Grava a marca se for maior (ou igual com mesmo hash). False se outra for maior."""
        ...

    def report_rejection(self, reason: ReasonCode, registry_id: str, trust_epoch: int,
                         presented_sequence: int, high_water_mark: int) -> None:
        """Auditoria e, para rollback, evento `RollbackDetected`, na mesma transação."""
        ...


class VerificationCounter(Protocol):
    def record(self, state: VerificationState, primary_reason: ReasonCode) -> None: ...


class LatencyRecorder(Protocol):
    """Latência e falhas internas por tipo de entrada, sem o valor consultado."""

    def record(self, input_type: str, seconds: float) -> None: ...

    def record_error(self, input_type: str) -> None: ...


class ProjectionConflictError(Exception):
    """A linha da projeção mudou entre a leitura e a gravação (consumidor concorrente).

    A transação do consumidor é desfeita e o evento é reentregue.
    """


class ActiveIncidentStore(Protocol):
    """Projeção local de incidentes (ADR-0017). Escrita só pelo consumidor de eventos."""

    def get(self, incident_id: str) -> ActiveIncident | None: ...

    def save(self, incident: ActiveIncident, previous: ActiveIncident | None) -> None:
        """Insere (`previous` nulo) ou atualiza se a linha ainda for a que foi lida.

        Levanta `ProjectionConflictError` se outra escrita mudou a linha nesse intervalo.
        """
        ...


class RegulatoryFetcher(Protocol):
    def fetch(self, dataset: Dataset) -> FetchedDataset:
        """Baixa ou consulta a fonte oficial; levanta `RegulatoryError`."""
        ...


class RegulatoryParser(Protocol):
    def parse(self, dataset: Dataset, content: bytes) -> ParsedDataset:
        """Valida o formato e extrai só os campos aprovados; levanta `RegulatoryError`."""
        ...


class RegulatoryStore(Protocol):
    def acquire(self, dataset: Dataset, run_id: str, now: datetime, lease_seconds: int) -> bool: ...

    def release(self, dataset: Dataset, run_id: str) -> None: ...

    def published(self, dataset: Dataset) -> PublishedState | None: ...

    def start_run(self, run: RunSummary) -> None: ...

    def finish_run(self, run: RunSummary) -> None:
        """Grava o resultado da execução (e a auditoria) numa transação própria."""
        ...

    def stage(self, run: RunSummary, records: tuple[RegulatoryRecord, ...]) -> None: ...

    def publish(self, run: RunSummary) -> PublishCounts:
        """Aplica o staging à base publicada, move o ponteiro do conjunto, registra o
        resultado e a auditoria e esvazia o staging, tudo em uma transação."""
        ...

    def discard_staging(self, run_id: str) -> None: ...


class RegulatoryReadStore(Protocol):
    def lookup(self, cnpj_full: str, cnpj_root: str) -> tuple[
            tuple[RegulatoryMatch, ...], tuple[RegulatoryMatch, ...]]: ...

    def datasets(self) -> tuple[DatasetRow, ...]:
        """(conjunto, fonte, referência, atualização da fonte, publicação, último sucesso)."""
        ...


class DerivedDatabaseSource(Protocol):
    def datasets_snapshot(self) -> tuple[DatasetSnapshot, ...]:
        """Metadados publicados de cada conjunto (versão lógica da base)."""
        ...

    def snapshot(self) -> tuple[tuple[DatasetSnapshot, ...],
                                tuple[dict[str, str | None], ...]]:
        """Metadados de cada conjunto e todas as linhas da base derivada (ODbL 4.6)."""
        ...


# ------------------------------------------------ resumo opcional por IA (ADR-0008, emenda)

class ProviderFailure(StrEnum):
    AUTH_FAILED = "AUTH_FAILED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    TIMEOUT = "TIMEOUT"
    INVALID_RESPONSE = "INVALID_RESPONSE"


class SummaryProviderError(Exception):
    """Falha do provedor, já classificada. Nunca carrega corpo, chave nem mensagem externa."""

    def __init__(self, failure: ProviderFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure


@dataclass(frozen=True)
class SummaryPrompt:
    system_instruction: str
    payload_json: str  # só os códigos permitidos (EvidenceCodes.payload)
    prompt_version: str


class EvidenceSummaryPort(Protocol):
    """Gera o texto bruto do resumo. Deve respeitar `timeout_s` e nunca tentar de novo."""

    def generate(self, prompt: SummaryPrompt, timeout_s: float) -> str: ...


# ------------------------------------------- Roteador Unificado de Entidades (ADR-0028/0029/0030)
# Só domínio registrável, endereço e hash EVM chegam a estas portas (D-D7). Cada chamada devolve
# a evidência já classificada, com fonte, horário e resultado; nunca lança para o caso de uso.

class DomainRegistrationPort(Protocol):
    """RDAP pelo bootstrap da IANA. Dados de pessoa física já descartados pelo adaptador."""

    def lookup(self, registrable: str, timeout_s: float) -> EvidenceItem: ...


class DnsEvidencePort(Protocol):
    """DNS sobre HTTPS em resolvedor fixo. Devolve só fatos (existência, NS, MX, SPF, DMARC)."""

    def inspect(self, registrable: str, timeout_s: float) -> EvidenceItem: ...


class ThreatFeedPort(Protocol):
    """Feed comunitário baixado e consultado localmente; nada sai da VERITY."""

    def check(self, registrable: str) -> EvidenceItem: ...


class EvmEvidencePort(Protocol):
    """Leitura pública por RPC em allowlist e Sourcify (ADR-0020, ADR-0021)."""

    def address(self, chain_id: int, address: str, timeout_s: float
                ) -> tuple[EvidenceItem, ...]: ...

    def transaction(self, chain_id: int, tx_hash: str, timeout_s: float
                    ) -> tuple[EvidenceItem, ...]: ...
