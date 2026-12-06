"""Schema v1 do documento de registro e das âncoras (specs/trust-verification/design.md §4, §5).

Análise estrutural estrita: campos desconhecidos, tipos errados, floats e datas fora do
formato são recusados. A coerência entre entradas é verificada à parte (§6, passo 12).
"""

import re
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

from trust_core import EnvelopeError, b64url_decode, is_key_id, key_id

from verity.trust.domain.model import (
    AnchorKey,
    ChannelType,
    EntryStatus,
    KeyStatus,
    RegistryEntry,
    RegistryPayload,
    SignedDocument,
    TrustAnchors,
)
from verity.trust.domain.normalization import NormalizationError, normalize_reference_code
from verity.trust.domain.reason_codes import ReasonCode

SCHEMA_VERSION: Final = "1"
_CODE_PREFIX: Final = re.compile(r"[A-Z0-9]{1,32}")
MAX_ENTRIES: Final = 10_000
_TIMESTAMP: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
_IDENTIFIER: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_WALLET_VALUE: Final = re.compile(r"0x[0-9a-f]{40}")
_PAYLOAD_FIELDS: Final = frozenset({
    "schema_version", "registry_id", "trust_epoch", "sequence", "issued_at", "not_before",
    "expires_at", "key_id", "previous_document_hash", "code_prefixes", "entries",
})
_ENTRY_REQUIRED: Final = frozenset({
    "entry_id", "channel_type", "normalized_value", "status", "not_before", "expires_at",
    "display_label",
})


class SchemaError(ValueError):
    pass


def _mapping(value: object, name: str) -> Mapping[str, object]:
    if not isinstance(value, Mapping):
        raise SchemaError(f"{name} must be an object")
    return value


def _list(value: object, name: str, max_items: int = MAX_ENTRIES) -> list[object]:
    if not isinstance(value, list) or len(value) > max_items:
        raise SchemaError(f"{name} must be a list")
    return value


def _string(value: object, name: str, max_length: int = 512) -> str:
    if not isinstance(value, str) or not 0 < len(value) <= max_length:
        raise SchemaError(f"{name} must be a non-empty string")
    return value


def _identifier(value: object, name: str) -> str:
    text = _string(value, name, 128)
    if not _IDENTIFIER.fullmatch(text):
        raise SchemaError(f"invalid {name}")
    return text


def _positive_int(value: object, name: str) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < 1:
        raise SchemaError(f"{name} must be an integer >= 1")
    return value


def _member[E: (ChannelType, EntryStatus, KeyStatus)](enum: type[E], value: object) -> E:
    if not isinstance(value, str) or value not in enum.__members__:
        raise SchemaError(f"unknown {enum.__name__}")
    return enum(value)


def parse_timestamp(value: object, name: str = "timestamp") -> datetime:
    """RFC 3339 UTC em segundos, sufixo Z (D-F2-2)."""
    text = _string(value, name, 20)
    if not _TIMESTAMP.fullmatch(text):
        raise SchemaError(f"{name} must be YYYY-MM-DDTHH:MM:SSZ")
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as error:
        raise SchemaError(f"{name} is not a valid date") from error


def _string_list(value: object, name: str) -> tuple[str, ...]:
    return tuple(_string(item, name, 128) for item in _list(value, name, 1000))


def _entry(raw: object) -> RegistryEntry:
    data = _mapping(raw, "entry")
    if not set(data).issuperset(_ENTRY_REQUIRED):
        raise SchemaError("entry is missing required fields")
    channel_type = _member(ChannelType, data["channel_type"])
    allowed = set(_ENTRY_REQUIRED)
    if channel_type is ChannelType.INSTITUTION_REFERENCE_CODE:
        allowed.add("bound_channels")
    if channel_type is ChannelType.WALLET:
        allowed.add("chain_id")
    if not set(data) <= allowed:
        raise SchemaError("entry has unexpected fields")
    not_before = parse_timestamp(data["not_before"], "entry.not_before")
    expires_at = parse_timestamp(data["expires_at"], "entry.expires_at")
    if expires_at <= not_before:
        raise SchemaError("entry not_before must precede expires_at")
    chain_id = data.get("chain_id")
    if channel_type is ChannelType.WALLET:
        # D-2B-7 (revisada): carteira só vale numa rede; o valor é o endereço normalizado
        # (minúsculo), igual ao que o normalizador produz depois de conferir o EIP-55.
        if chain_id is None:
            raise SchemaError("WALLET entry requires chain_id")
        value = data["normalized_value"]
        if not isinstance(value, str) or not _WALLET_VALUE.fullmatch(value):
            raise SchemaError("WALLET normalized_value must be a lowercase 0x address")
    return RegistryEntry(
        entry_id=_identifier(data["entry_id"], "entry_id"),
        channel_type=channel_type,
        normalized_value=_string(data["normalized_value"], "normalized_value", 2048),
        status=_member(EntryStatus, data["status"]),
        not_before=not_before,
        expires_at=expires_at,
        display_label=_string(data["display_label"], "display_label", 256),
        bound_channels=_string_list(data.get("bound_channels", []), "bound_channels"),
        chain_id=None if chain_id is None else _positive_int(chain_id, "chain_id"),
    )


def parse_signed_document(raw: object) -> SignedDocument:
    data = _mapping(raw, "document")
    if set(data) != {"payload", "signature", "key_id"}:
        raise SchemaError("document fields do not match {payload, signature, key_id}")
    return SignedDocument(
        payload=_mapping(data["payload"], "payload"),
        signature=_string(data["signature"], "signature", 128),
        key_id=_string(data["key_id"], "key_id", 64),
    )


def parse_payload(raw: Mapping[str, object]) -> RegistryPayload:
    if set(raw) != _PAYLOAD_FIELDS:
        raise SchemaError("payload fields do not match schema v1")
    if raw["schema_version"] != SCHEMA_VERSION:
        raise SchemaError("unknown schema_version")
    payload_key_id = _string(raw["key_id"], "key_id", 64)
    if not is_key_id(payload_key_id):
        raise SchemaError("invalid key_id")
    previous = raw["previous_document_hash"]
    if not isinstance(previous, str) or (previous and not _HEX64.fullmatch(previous)):
        raise SchemaError("invalid previous_document_hash")
    not_before = parse_timestamp(raw["not_before"], "not_before")
    expires_at = parse_timestamp(raw["expires_at"], "expires_at")
    if expires_at <= not_before:
        raise SchemaError("not_before must precede expires_at")
    return RegistryPayload(
        schema_version=SCHEMA_VERSION,
        registry_id=_identifier(raw["registry_id"], "registry_id"),
        trust_epoch=_positive_int(raw["trust_epoch"], "trust_epoch"),
        sequence=_positive_int(raw["sequence"], "sequence"),
        issued_at=parse_timestamp(raw["issued_at"], "issued_at"),
        not_before=not_before,
        expires_at=expires_at,
        key_id=payload_key_id,
        previous_document_hash=previous,
        code_prefixes=_string_list(raw["code_prefixes"], "code_prefixes"),
        entries=tuple(_entry(item) for item in _list(raw["entries"], "entries")),
    )


def _code_problem(payload: RegistryPayload, types: Mapping[str, ChannelType]) -> bool:
    """D-2B-9: código normalizado, com prefixo declarado, vinculado só a canais."""
    prefixes = payload.code_prefixes
    if any(not _CODE_PREFIX.fullmatch(prefix) for prefix in prefixes):
        return True
    for entry in payload.entries:
        if entry.channel_type is not ChannelType.INSTITUTION_REFERENCE_CODE:
            continue
        try:
            normalized = normalize_reference_code(entry.normalized_value)
        except NormalizationError:
            return True
        if normalized != entry.normalized_value or not normalized.startswith(prefixes):
            return True
        if any(types[bound] is ChannelType.INSTITUTION_REFERENCE_CODE
               for bound in entry.bound_channels):
            return True
    return False


def consistency_problem(payload: RegistryPayload) -> ReasonCode | None:
    """Passo 12: ids únicos, `bound_channels` existentes, códigos coerentes (D-2B-9), sem
    duplicata ACTIVE."""
    ids = [entry.entry_id for entry in payload.entries]
    if len(ids) != len(set(ids)):
        return ReasonCode.SCHEMA_INVALID
    types = {entry.entry_id: entry.channel_type for entry in payload.entries}
    if any(bound not in types for entry in payload.entries for bound in entry.bound_channels):
        return ReasonCode.SCHEMA_INVALID
    if _code_problem(payload, types):
        return ReasonCode.SCHEMA_INVALID
    # A mesma carteira pode estar ativa em redes diferentes: a rede faz parte da chave.
    active = [(e.channel_type, e.normalized_value, e.chain_id) for e in payload.entries
              if e.status is EntryStatus.ACTIVE]
    if len(active) != len(set(active)):
        return ReasonCode.REVOCATION_STATE_INCONSISTENT
    return None


def parse_anchors(raw: object) -> TrustAnchors:
    """Âncoras: `{registry_id, trust_epoch, keys: [{key_id, public_key, status}]}`.

    `public_key` em base64url sem padding; `key_id` precisa ser o derivado da chave.
    """
    data = _mapping(raw, "anchors")
    if set(data) != {"registry_id", "trust_epoch", "keys"}:
        raise SchemaError("anchors fields invalid")
    keys: dict[str, AnchorKey] = {}
    for item in _list(data["keys"], "keys", 100):
        key = _mapping(item, "key")
        if set(key) != {"key_id", "public_key", "status"}:
            raise SchemaError("anchor key fields invalid")
        try:
            public_key = b64url_decode(_string(key["public_key"], "public_key", 64))
            derived = key_id(public_key)
        except EnvelopeError as error:
            raise SchemaError("invalid anchor public key") from error
        if key["key_id"] != derived or derived in keys:
            raise SchemaError("anchor key_id does not match its public key or is duplicated")
        keys[derived] = AnchorKey(derived, public_key, _member(KeyStatus, key["status"]))
    if not keys:
        raise SchemaError("anchors need at least one key")
    return TrustAnchors(
        registry_id=_identifier(data["registry_id"], "registry_id"),
        trust_epoch=_positive_int(data["trust_epoch"], "trust_epoch"),
        keys=keys,
    )
