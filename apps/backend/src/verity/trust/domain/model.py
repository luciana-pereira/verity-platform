"""Entidades e value objects do caminho de verificação (docs/domain/trust-identity.md §3)."""

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum

from verity.trust.domain.reason_codes import ReasonCode, VerificationState


class ChannelType(StrEnum):
    URL_ORIGIN = "URL_ORIGIN"
    DOMAIN = "DOMAIN"
    EMAIL = "EMAIL"
    PHONE_TEST = "PHONE_TEST"
    WALLET = "WALLET"
    INSTITUTION_REFERENCE_CODE = "INSTITUTION_REFERENCE_CODE"


# Tipos de entrada verificáveis na Fatia 2A (D-F2-1). O schema aceita todos os tipos.
SUPPORTED_INPUT_TYPES: frozenset[ChannelType] = frozenset(
    {ChannelType.URL_ORIGIN, ChannelType.DOMAIN, ChannelType.EMAIL, ChannelType.PHONE_TEST}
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
    """Só construído pelo normalizador (ADR-0010)."""

    channel_type: ChannelType
    value: str


@dataclass(frozen=True)
class RegistryVersion:
    trust_epoch: int
    sequence: int


@dataclass(frozen=True)
class VerificationResult:
    state: VerificationState
    reason_codes: tuple[ReasonCode, ...]
    registry_version: RegistryVersion | None
    checked_at: datetime
    next_safe_action: str
