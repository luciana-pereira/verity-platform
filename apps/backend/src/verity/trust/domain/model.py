"""Entidades e value objects do caminho de verificação (docs/domain/trust-identity.md §3)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from verity.trust.domain.phishing_model import PhishingAnalysis
from verity.trust.domain.reason_codes import ReasonCode, VerificationState


class ChannelType(StrEnum):
    URL_ORIGIN = "URL_ORIGIN"
    DOMAIN = "DOMAIN"
    EMAIL = "EMAIL"
    PHONE_TEST = "PHONE_TEST"
    WALLET = "WALLET"
    INSTITUTION_REFERENCE_CODE = "INSTITUTION_REFERENCE_CODE"


# Tipos de entrada verificáveis (D-F2-1, D-2B-1). WALLET (D-2B-7 revisada em 2026-12-06): exige
# EIP-55 válido e chain_id; o normalizador recebe a função Keccak-256 por porta.
SUPPORTED_INPUT_TYPES: frozenset[ChannelType] = frozenset(
    {ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL, ChannelType.PHONE_TEST,
     ChannelType.INSTITUTION_REFERENCE_CODE, ChannelType.WALLET}
)
HOST_TYPES: frozenset[ChannelType] = frozenset(
    {ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL}
)


class EntryStatus(StrEnum):
    ACTIVE = "ACTIVE"
    REVOKED = "REVOKED"


class KeyStatus(StrEnum):
    ACTIVE = "ACTIVE"
    RETIRED = "RETIRED"
    REVOKED = "REVOKED"


@dataclass(frozen=True)
class RegistryEntry:
    entry_id: str
    channel_type: ChannelType
    normalized_value: str
    status: EntryStatus
    not_before: datetime
    expires_at: datetime
    display_label: str
    bound_channels: tuple[str, ...] = ()
    chain_id: int | None = None


@dataclass(frozen=True)
class RegistryPayload:
    schema_version: str
    registry_id: str
    trust_epoch: int
    sequence: int
    issued_at: datetime
    not_before: datetime
    expires_at: datetime
    key_id: str
    previous_document_hash: str
    code_prefixes: tuple[str, ...]
    entries: tuple[RegistryEntry, ...]


@dataclass(frozen=True)
class SignedDocument:
    """Documento distribuído `{payload, signature, key_id}`, ainda não validado."""

    payload: Mapping[str, object]
    signature: str
    key_id: str


@dataclass(frozen=True)
class AnchorKey:
    key_id: str
    public_key: bytes
    status: KeyStatus


@dataclass(frozen=True)
class TrustAnchors:
    """Âncoras de confiança lidas da configuração, nunca de dados editáveis (§5)."""

    registry_id: str
    trust_epoch: int
    keys: Mapping[str, AnchorKey]


@dataclass(frozen=True)
class Watermark:
    registry_id: str
    trust_epoch: int
    sequence: int
    document_hash: str


@dataclass(frozen=True)
class AcceptedDocument:
    payload: RegistryPayload
    raw_payload: Mapping[str, object]
    signature: str
    document_hash: str


@dataclass(frozen=True)
class NormalizedIdentifier:
    """Construído pelo normalizador (ADR-0010) ou, para endereços já em bytes canônicos, pela
    consulta de reconhecimento."""

    channel_type: ChannelType
    value: str
    # Só para WALLET (D-2B-7 revisada): a carteira é reconhecida numa rede específica.
    chain_id: int | None = None


@dataclass(frozen=True)
class RegistryVersion:
    trust_epoch: int
    sequence: int


@dataclass(frozen=True)
class BoundChannel:
    """Canal vinculado a um código, com o próprio estado (D-2B-10)."""

    channel_type: ChannelType
    value: str
    display_label: str
    state: VerificationState
    reason: ReasonCode


@dataclass(frozen=True)
class ReferenceCodeDetails:
    """Só para código RECOGNIZED: não autentica a mensagem que o contém (I-TR-18)."""

    display_label: str
    bound_channels: tuple[BoundChannel, ...]


@dataclass(frozen=True)
class VerificationResult:
    state: VerificationState
    reason_codes: tuple[ReasonCode, ...]
    registry_version: RegistryVersion | None
    checked_at: datetime
    next_safe_action: str
    reference_code: ReferenceCodeDetails | None = None


@dataclass(frozen=True)
class MessageItem:
    """Resultado de um identificador extraído (D-2B-6). `value_normalized` é None quando
    a normalização falha ou o tipo não é suportado."""

    input_type: ChannelType
    value_normalized: str | None
    start: int
    end: int
    result: VerificationResult


@dataclass(frozen=True)
class MessageVerificationResult:
    """Sem estado agregado (I-TR-17). `state` só existe quando não há itens."""

    items: tuple[MessageItem, ...]
    notices: tuple[ReasonCode, ...]
    state: VerificationState | None
    checked_at: datetime
    next_safe_action: str
    # Análise heurística complementar (ADR-0023); não altera estados nem `next_safe_action`.
    analysis: PhishingAnalysis | None = None
