"""Modelo da análise de transação (design §2 a §6). Quantidades sempre como `int`."""

from dataclasses import dataclass, field
from enum import StrEnum
from typing import TYPE_CHECKING

if TYPE_CHECKING:  # evita ciclo: effects e networks importam este módulo
    from verity.transaction_intelligence.domain.catalog import ProfileCheck
    from verity.transaction_intelligence.domain.effects import Effects
    from verity.transaction_intelligence.domain.networks import Network
    from verity.transaction_intelligence.domain.simulation import (
        SimulationEvidence,
        SimulationFailure,
    )

ALLOWED_CHAIN_ID = 31337  # ADR-0005: só Anvil local
UINT256_MAX = 2**256 - 1
UNLIMITED_ALLOWANCE_THRESHOLD = 2**255  # P-TX-09
MAX_CALLDATA_BYTES = 4096  # P-TX-02


class SemanticType(StrEnum):
    TOKEN_TRANSFER = "TOKEN_TRANSFER"  # noqa: S105 - tipo semântico, não credencial
    DELEGATED_TRANSFER = "DELEGATED_TRANSFER"
    ALLOWANCE_SET = "ALLOWANCE_SET"
    OPERATOR_APPROVAL = "OPERATOR_APPROVAL"
    NATIVE_TRANSFER = "NATIVE_TRANSFER"
    VALUE_CALL_TO_CONTRACT = "VALUE_CALL_TO_CONTRACT"


class DecodingStatus(StrEnum):
    DECODED = "DECODED"
    NO_OPERATION = "NO_OPERATION"
    NATIVE_VALUE = "NATIVE_VALUE"  # sem calldata e com valor: tipo do destino à parte (§4.1)
    UNKNOWN_FUNCTION = "UNKNOWN_FUNCTION"
    DECODING_FAILED = "DECODING_FAILED"
    NON_CANONICAL_ENCODING = "NON_CANONICAL_ENCODING"
    CALLDATA_TRAILING_BYTES = "CALLDATA_TRAILING_BYTES"


class RejectionReason(StrEnum):
    INPUT_INVALID = "INPUT_INVALID"
    CHAIN_NOT_ALLOWED = "CHAIN_NOT_ALLOWED"
    ADDRESS_CHECKSUM_INVALID = "ADDRESS_CHECKSUM_INVALID"


class Level(StrEnum):
    INFO = "INFO"
    CAUTION = "CAUTION"
    HIGH = "HIGH"
    UNDETERMINED = "UNDETERMINED"


class Outcome(StrEnum):
    TRIGGERED = "TRIGGERED"
    NOT_TRIGGERED = "NOT_TRIGGERED"
    NOT_EVALUATED = "NOT_EVALUATED"


class EvidenceSource(StrEnum):
    STATIC_DECODE = "STATIC_DECODE"
    STATE_READ_BEFORE = "STATE_READ_BEFORE"
    STATE_READ_AFTER = "STATE_READ_AFTER"
    SIMULATION_RECEIPT = "SIMULATION_RECEIPT"
    RECEIPT_LOG = "RECEIPT_LOG"
    RECOGNITION_LOOKUP = "RECOGNITION_LOOKUP"
    SIMULATOR = "SIMULATOR"


class AnalysisMode(StrEnum):
    STATIC = "STATIC"
    SIMULATED = "SIMULATED"


class SimulationStatus(StrEnum):
    NOT_REQUESTED = "NOT_REQUESTED"
    SIMULATION_UNAVAILABLE = "SIMULATION_UNAVAILABLE"
    # Simulação concluída no simulador isolado (ADR-0024, emenda D-TX-5): estado sintético
    # local, restaurado depois; nunca execução real nem observação de rede pública.
    COMPLETED = "COMPLETED"


class Limitation(StrEnum):
    """Limites que a resposta sempre declara (design §10)."""

    STATIC_ONLY = "STATIC_ONLY"
    # Simulação concluída: o resultado vale só para o estado sintético do Anvil do simulador.
    SIMULATED_LOCAL_STATE_ONLY = "SIMULATED_LOCAL_STATE_ONLY"
    # Desde 2026-12-06: o contrato chamado não tem perfil aplicado (sem perfil, código não lido,
    # código divergente ou revisão vencida). O nome foi mantido por compatibilidade.
    NO_CONTRACT_PROFILES = "NO_CONTRACT_PROFILES"
    # Há perfil para a rede e o endereço, mas o código não foi lido: o perfil não foi aplicado.
    PROFILE_CODE_NOT_CHECKED = "PROFILE_CODE_NOT_CHECKED"
    WALLET_RECOGNITION_NOT_AVAILABLE = "WALLET_RECOGNITION_NOT_AVAILABLE"
    OFF_CHAIN_SIGNATURES_NOT_ANALYZED = "OFF_CHAIN_SIGNATURES_NOT_ANALYZED"
    SIGNED_DATA_MAY_DIFFER = "SIGNED_DATA_MAY_DIFFER"


class RecognitionStatus(StrEnum):
    """Reconhecimento de contraparte (design §7). Vocabulário próprio de risco, traduzido pela ACL
    a partir do resultado de Trust: `UNKNOWN` quer dizer só "não consta do registro"."""

    KNOWN = "KNOWN"
    UNKNOWN = "UNKNOWN"
    REVOKED = "REVOKED"
    UNAVAILABLE = "UNAVAILABLE"


@dataclass(frozen=True)
class Recognition:
    status: RecognitionStatus
    # Texto assinado pela instituição; só existe com `KNOWN`. Nunca é inferido.
    label: str | None = None
    registry_version: tuple[int, int] | None = None  # (trust_epoch, sequence)

    def __post_init__(self) -> None:
        if self.label is not None and self.status is not RecognitionStatus.KNOWN:
            raise ValueError("label only with KNOWN")


@dataclass(frozen=True)
class CounterpartyRecognition:
    role: str  # "to", "spender" ou "operator", como em `counterparties`
    address: bytes
    recognition: Recognition


@dataclass(frozen=True)
class TransactionInput:
    """Transação já validada (design §4, passos 2 a 5)."""

    chain_id: int
    sender: bytes  # 20 bytes
    to: bytes  # 20 bytes
    value: int
    data: bytes


@dataclass(frozen=True)
class Param:
    name: str
    abi_type: str  # "address", "uint256" ou "bool"
    value: bytes | int | bool


@dataclass(frozen=True)
class DecodedCall:
    status: DecodingStatus
    function_id: str | None = None
    signature: str | None = None
    selector: bytes | None = None
    semantic_type: SemanticType | None = None
    params: tuple[Param, ...] = ()
    semantics_confirmed: bool = False  # só com ContractProfile (ADR-0016)
    profile_required: bool = False

    def param(self, name: str) -> bytes | int | bool:
        return next(p.value for p in self.params if p.name == name)


@dataclass(frozen=True)
class Evidence:
    source: EvidenceSource
    fields: tuple[tuple[str, str], ...] = ()  # nomes e valores em texto (inteiros em decimal)


@dataclass(frozen=True)
class RiskFinding:
    rule_id: str
    rule_version: str
    outcome: Outcome
    level: Level
    reason_code: str
    evidence: tuple[Evidence, ...] = ()


@dataclass(frozen=True)
class Summary:
    highest_level: str  # "INFO", "CAUTION", "HIGH" ou "NONE_TRIGGERED"; nunca "SAFE"
    undetermined: bool
    not_evaluated: tuple[str, ...]


@dataclass(frozen=True)
class Analysis:
    mode: AnalysisMode
    abi_catalog_version: str
    ruleset_version: str
    transaction: TransactionInput
    call: DecodedCall
    findings: tuple[RiskFinding, ...]
    summary: Summary
    simulation: SimulationStatus
    limitations: tuple[Limitation, ...] = field(default=())
    network: "Network | None" = None
    effects: "Effects | None" = None  # permissões e movimentações pedidas pela chamada
    # None: reconhecimento não consultado (porta não ligada), comportamento do RuleSet 1.0.0.
    counterparties: tuple[CounterpartyRecognition, ...] | None = None
    # Conferência do perfil técnico do contrato chamado (§2.5). None só em análises montadas
    # fora do caso de uso.
    profile_check: "ProfileCheck | None" = None
    # Evidência da simulação obtida pelo backend (D-TX-5); motivo quando pedida e não concluída.
    simulation_evidence: "SimulationEvidence | None" = None
    simulation_failure: "SimulationFailure | None" = None
