"""Formato dos comunicados oficiais assinados (ADR-0034, Etapa 1): validação estrutural.

Valida o envelope `{payload, key_id, signature}`, o payload do feed `VERITY-ADVISORY-v1`, o payload
da autorização `VERITY-ADVISORY-KEY-AUTHORIZATION-v1` e o arquivo de âncoras de comunicados.

O que este módulo NÃO decide (etapas posteriores do ADR-0034):
- assinatura: o chamador usa `signing_input` e `trust_core.ed25519.verify`;
- política de ambiente: `PRODUCTION` é um valor de formato válido aqui, mas nenhum consumidor o
  aceita na v1 (signer na Etapa 2, backend na Etapa 4);
- validade máxima, janela de tempo, marca d'água, revisão contra o feed anterior e semântica da
  autorização (chave do registro nas âncoras, época, ambiente).

Texto (decisão D5): NFC obrigatório; sem controles C0/C1 (exceto LF em `summary`), sem controles
bidirecionais, sem U+2028, U+2029 e U+FEFF, sem pontos não atribuídos, de uso privado ou surrogates.
Limites contam pontos de código Unicode (`len` em Python). Em JavaScript, a contagem equivalente é
`[...s].length`, nunca `s.length` (unidades UTF-16). `<` e `>` são texto comum: a proteção contra
HTML é exibir sempre como texto.

Erros trazem código e caminho do campo, nunca o valor recebido nem nomes de campos desconhecidos.
Só biblioteca padrão: o domínio do backend pode importar este módulo sem `cryptography` (DR-01).
"""

import re
import unicodedata
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Final

from trust_core.envelope import EnvelopeError, b64url_decode, is_key_id, key_id
from trust_core.jcs import MAX_SAFE_INTEGER

# Códigos de motivo (decisão D8). A Etapa 1 só produz os dois primeiros; os outros nomeiam o
# resultado esperado dos vetores para as etapas seguintes.
SCHEMA_INVALID: Final = "ADVISORY_SCHEMA_INVALID"
SIGNATURE_INVALID: Final = "ADVISORY_SIGNATURE_INVALID"
KEY_UNKNOWN: Final = "ADVISORY_KEY_UNKNOWN"
KEY_NOT_ACTIVE: Final = "ADVISORY_KEY_NOT_ACTIVE"
AUTHORIZATION_INVALID: Final = "ADVISORY_AUTHORIZATION_INVALID"
ROLLBACK: Final = "ADVISORY_ROLLBACK"
EQUIVOCATION: Final = "ADVISORY_EQUIVOCATION"
CHAIN_BROKEN: Final = "ADVISORY_CHAIN_BROKEN"
ENVIRONMENT_MISMATCH: Final = "ADVISORY_ENVIRONMENT_MISMATCH"
SYNTHETIC_KEY: Final = "ADVISORY_SYNTHETIC_KEY"
REASON_CODES: Final = frozenset({
    SCHEMA_INVALID, SIGNATURE_INVALID, KEY_UNKNOWN, KEY_NOT_ACTIVE, AUTHORIZATION_INVALID,
    ROLLBACK, EQUIVOCATION, CHAIN_BROKEN, ENVIRONMENT_MISMATCH, SYNTHETIC_KEY,
})

SCHEMA_VERSION: Final = "1"
ENVIRONMENTS: Final = frozenset({"TEST", "HOMOLOGATION", "PRODUCTION"})
ADVISORY_STATUSES: Final = frozenset({"ACTIVE", "CONTAINED", "CLOSED"})
CATEGORIES: Final = frozenset({"INCIDENT", "FRAUD_CAMPAIGN", "SERVICE_UNAVAILABILITY",
                               "SECURITY_ALERT"})
SEVERITIES: Final = frozenset({"LOW", "MEDIUM", "HIGH", "CRITICAL"})
KEY_STATUSES: Final = frozenset({"ACTIVE", "RETIRED", "REVOKED"})
AUTHORIZATION_PURPOSE: Final = "ADVISORY_SIGNING"

MAX_ADVISORIES: Final = 50  # P-ADV-02
TITLE_MAX: Final = 160
SUMMARY_MAX: Final = 2000
GUIDANCE_MAX_ITEMS: Final = 10
GUIDANCE_MAX: Final = 300
NOTE_MAX: Final = 300
CHANNEL_REFS_MAX: Final = 10  # D6

FEED_FIELDS: Final = frozenset({
    "schema_version", "registry_id", "environment", "trust_epoch", "sequence",
    "previous_document_hash", "issued_at", "not_before", "expires_at", "key_id", "advisories",
})
ADVISORY_FIELDS: Final = frozenset({
    "advisory_id", "revision", "status", "category", "severity", "published_at", "updated_at",
    "title", "summary", "investor_guidance", "official_channel_refs", "history",
})
ADVISORY_OPTIONAL_FIELDS: Final = frozenset({"incident_ref"})
HISTORY_FIELDS: Final = frozenset({"revision", "updated_at", "status", "note"})
AUTHORIZATION_FIELDS: Final = frozenset({
    "schema_version", "registry_id", "environment", "key_id", "registry_trust_epoch",
    "advisory_trust_epoch", "advisory_key_id", "advisory_public_key", "purpose", "issued_at",
    "not_before",
})
ANCHORS_FIELDS: Final = frozenset({"registry_id", "environment", "trust_epoch", "keys",
                                   "authorizations"})
ANCHOR_KEY_FIELDS: Final = frozenset({"key_id", "public_key", "status"})
ENVELOPE_FIELDS: Final = frozenset({"payload", "key_id", "signature"})

_REGISTRY_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_ENTRY_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_ADVISORY_ID: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_INCIDENT_REF: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,63}")
_TIMESTAMP: Final = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z")
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
# Controles bidirecionais (ALM, LRM, RLM, embeddings, overrides e isolates), separadores de linha e
# parágrafo e BOM. Os demais caracteres de formato (ZWJ, ZWNJ) são aceitos.
FORBIDDEN_CHARACTERS: Final = frozenset(
    {"\u061c", "\u200e", "\u200f", "\u2028", "\u2029", "\ufeff"}
    | {chr(c) for c in range(0x202A, 0x202F)}
    | {chr(c) for c in range(0x2066, 0x206A)}
)
_FORBIDDEN_CATEGORIES: Final = frozenset({"Cc", "Cn", "Co", "Cs"})
PUBLIC_KEY_SIZE: Final = 32
SIGNATURE_SIZE: Final = 64


class AdvisoryFormatError(ValueError):
    """Documento fora do formato. `code` é um dos `REASON_CODES`; `path` aponta o campo."""

    def __init__(self, code: str, path: str) -> None:
        super().__init__(f"{code} at {path}")
        self.code = code
        self.path = path


def _fail(path: str, code: str = SCHEMA_INVALID) -> AdvisoryFormatError:
    return AdvisoryFormatError(code, path)


def _object(value: object, path: str, required: frozenset[str],
            optional: frozenset[str] = frozenset()) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or not all(isinstance(k, str) for k in value):
        raise _fail(path)
    keys = set(value)
    if not required <= keys or not keys <= required | optional:
        raise _fail(path)  # campo ausente ou não previsto; o nome nunca é ecoado
    return value


def _list(value: object, path: str, max_items: int | None = None) -> list[object]:
    if not isinstance(value, list) or (max_items is not None and len(value) > max_items):
        raise _fail(path)
    return value


def _positive_int(value: object, path: str) -> int:
    # bool é int em Python e 1.0 vira "1" no JCS: os dois são recusados pelo tipo.
    if type(value) is not int or not 1 <= value <= MAX_SAFE_INTEGER:
        raise _fail(path)
    return value


def _pattern(value: object, path: str, pattern: re.Pattern[str]) -> str:
    if not isinstance(value, str) or not pattern.fullmatch(value):
        raise _fail(path)
    return value


def _member(value: object, path: str, allowed: frozenset[str]) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise _fail(path)
    return value


def _timestamp(value: object, path: str) -> datetime:
    text = _pattern(value, path, _TIMESTAMP)
    try:
        return datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError as error:
        raise _fail(path) from error


def _key_id(value: object, path: str) -> str:
    if not isinstance(value, str) or not is_key_id(value):
        raise _fail(path)
    return value


def _public_key(value: object, path: str) -> bytes:
    if not isinstance(value, str):
        raise _fail(path)
    try:
        raw = b64url_decode(value)
    except EnvelopeError as error:
        raise _fail(path) from error
    if len(raw) != PUBLIC_KEY_SIZE:
        raise _fail(path)
    return raw


def text_problem(value: str, max_length: int, *, allow_newline: bool = False) -> bool:
    """True se o texto viola D5: tamanho em pontos de código, NFC e caracteres recusados."""
    if not 1 <= len(value) <= max_length:
        return True
    for char in value:
        if char == "\n" and allow_newline:
            continue
        if char in FORBIDDEN_CHARACTERS or unicodedata.category(char) in _FORBIDDEN_CATEGORIES:
            return True
    return not unicodedata.is_normalized("NFC", value)


def _text(value: object, path: str, max_length: int, *, allow_newline: bool = False) -> str:
    if not isinstance(value, str) or text_problem(value, max_length,
                                                  allow_newline=allow_newline):
        raise _fail(path)
    return value


def _history(value: object, path: str, revision: int) -> None:
    previous = 0
    for index, raw in enumerate(_list(value, path)):
        where = f"{path}[{index}]"
        item = _object(raw, where, HISTORY_FIELDS)
        number = _positive_int(item["revision"], f"{where}.revision")
        if number <= previous or number >= revision:
            raise _fail(f"{where}.revision")
        previous = number
        _timestamp(item["updated_at"], f"{where}.updated_at")
        _member(item["status"], f"{where}.status", ADVISORY_STATUSES)
        _text(item["note"], f"{where}.note", NOTE_MAX)


def _advisory(value: object, path: str) -> str:
    item = _object(value, path, ADVISORY_FIELDS, ADVISORY_OPTIONAL_FIELDS)
    advisory_id = _pattern(item["advisory_id"], f"{path}.advisory_id", _ADVISORY_ID)
    revision = _positive_int(item["revision"], f"{path}.revision")
    _member(item["status"], f"{path}.status", ADVISORY_STATUSES)
    _member(item["category"], f"{path}.category", CATEGORIES)
    _member(item["severity"], f"{path}.severity", SEVERITIES)
    published = _timestamp(item["published_at"], f"{path}.published_at")
    if _timestamp(item["updated_at"], f"{path}.updated_at") < published:
        raise _fail(f"{path}.updated_at")
    _text(item["title"], f"{path}.title", TITLE_MAX)
    _text(item["summary"], f"{path}.summary", SUMMARY_MAX, allow_newline=True)
    guidance = _list(item["investor_guidance"], f"{path}.investor_guidance",
                     GUIDANCE_MAX_ITEMS)
    for index, line in enumerate(guidance):
        _text(line, f"{path}.investor_guidance[{index}]", GUIDANCE_MAX)
    refs = _list(item["official_channel_refs"], f"{path}.official_channel_refs",
                 CHANNEL_REFS_MAX)
    for index, ref in enumerate(refs):
        _pattern(ref, f"{path}.official_channel_refs[{index}]", _ENTRY_ID)
    if "incident_ref" in item:
        _pattern(item["incident_ref"], f"{path}.incident_ref", _INCIDENT_REF)
    _history(item["history"], f"{path}.history", revision)
    return advisory_id


def validate_feed_payload(payload: object) -> None:
    """Payload do feed `VERITY-ADVISORY-v1` (ADR-0034 §3, D5, D6, D7). Levanta no primeiro erro."""
    data = _object(payload, "$", FEED_FIELDS)
    if data["schema_version"] != SCHEMA_VERSION:
        raise _fail("$.schema_version")
    _pattern(data["registry_id"], "$.registry_id", _REGISTRY_ID)
    _member(data["environment"], "$.environment", ENVIRONMENTS)
    _positive_int(data["trust_epoch"], "$.trust_epoch")
    sequence = _positive_int(data["sequence"], "$.sequence")
    previous = data["previous_document_hash"]
    # Vazio só na primeira sequência da época; depois, o hash do feed anterior.
    if not isinstance(previous, str) or (previous == "") != (sequence == 1) \
            or (previous and not _HEX64.fullmatch(previous)):
        raise _fail("$.previous_document_hash")
    _timestamp(data["issued_at"], "$.issued_at")
    start = _timestamp(data["not_before"], "$.not_before")
    if _timestamp(data["expires_at"], "$.expires_at") <= start:
        raise _fail("$.expires_at")
    _key_id(data["key_id"], "$.key_id")
    last = ""
    for index, raw in enumerate(_list(data["advisories"], "$.advisories", MAX_ADVISORIES)):
        advisory_id = _advisory(raw, f"$.advisories[{index}]")
        # D7: ordem estritamente crescente por advisory_id (ASCII); também impede repetição.
        if index and advisory_id <= last:
            raise _fail(f"$.advisories[{index}].advisory_id")
        last = advisory_id


def validate_authorization_payload(payload: object) -> None:
    """Payload `VERITY-ADVISORY-KEY-AUTHORIZATION-v1` (ADR-0034 §2, D12)."""
    data = _object(payload, "$", AUTHORIZATION_FIELDS)
    if data["schema_version"] != SCHEMA_VERSION:
        raise _fail("$.schema_version")
    _pattern(data["registry_id"], "$.registry_id", _REGISTRY_ID)
    _member(data["environment"], "$.environment", ENVIRONMENTS)
    signer = _key_id(data["key_id"], "$.key_id")
    _positive_int(data["registry_trust_epoch"], "$.registry_trust_epoch")
    _positive_int(data["advisory_trust_epoch"], "$.advisory_trust_epoch")
    advisory_key_id = _key_id(data["advisory_key_id"], "$.advisory_key_id")
    raw = _public_key(data["advisory_public_key"], "$.advisory_public_key")
    if key_id(raw) != advisory_key_id:
        raise _fail("$.advisory_key_id")
    # A chave de comunicados é distinta da chave do registro que a autoriza (§2).
    if advisory_key_id == signer:
        raise _fail("$.advisory_key_id")
    if data["purpose"] != AUTHORIZATION_PURPOSE:
        raise _fail("$.purpose")
    _timestamp(data["issued_at"], "$.issued_at")
    _timestamp(data["not_before"], "$.not_before")


def validate_envelope(envelope: object) -> Mapping[str, object]:
    """Envelope `{payload, key_id, signature}`; devolve o payload, ainda não validado.

    O `key_id` do envelope precisa ser igual ao do payload (D-F2-2, D12). Assinatura fora do
    base64url canônico ou com tamanho diferente de 64 bytes é `ADVISORY_SIGNATURE_INVALID`.
    """
    data = _object(envelope, "$envelope", ENVELOPE_FIELDS)
    payload = data["payload"]
    if not isinstance(payload, Mapping):
        raise _fail("$envelope.payload")
    envelope_key_id = _key_id(data["key_id"], "$envelope.key_id")
    if payload.get("key_id") != envelope_key_id:
        raise _fail("$envelope.key_id")
    signature = data["signature"]
    if not isinstance(signature, str):
        raise _fail("$envelope.signature", SIGNATURE_INVALID)
    try:
        raw = b64url_decode(signature)
    except EnvelopeError as error:
        raise _fail("$envelope.signature", SIGNATURE_INVALID) from error
    if len(raw) != SIGNATURE_SIZE:
        raise _fail("$envelope.signature", SIGNATURE_INVALID)
    return payload


def validate_feed_envelope(envelope: object) -> None:
    validate_feed_payload(validate_envelope(envelope))


def validate_authorization_envelope(envelope: object) -> None:
    validate_authorization_payload(validate_envelope(envelope))


def validate_anchors(anchors: object) -> None:
    """Âncoras de comunicados (ADR-0034 §2). Só estrutura: a autorização de cada chave é verificada
    na Etapa 3."""
    data = _object(anchors, "$", ANCHORS_FIELDS)
    _pattern(data["registry_id"], "$.registry_id", _REGISTRY_ID)
    _member(data["environment"], "$.environment", ENVIRONMENTS)
    _positive_int(data["trust_epoch"], "$.trust_epoch")
    keys = _list(data["keys"], "$.keys")
    if not keys:
        raise _fail("$.keys")
    seen: set[str] = set()
    for index, raw in enumerate(keys):
        where = f"$.keys[{index}]"
        item = _object(raw, where, ANCHOR_KEY_FIELDS)
        declared = _key_id(item["key_id"], f"{where}.key_id")
        if key_id(_public_key(item["public_key"], f"{where}.public_key")) != declared \
                or declared in seen:
            raise _fail(f"{where}.key_id")
        seen.add(declared)
        _member(item["status"], f"{where}.status", KEY_STATUSES)
    for index, raw in enumerate(_list(data["authorizations"], "$.authorizations")):
        try:
            validate_authorization_envelope(raw)
        except AdvisoryFormatError as error:
            raise AdvisoryFormatError(error.code, f"$.authorizations[{index}]") from error
