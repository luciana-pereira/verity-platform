"""Validação do payload antes de assinar e montagem do envelope (key-management.md §5, §6).

O signer não confia em quem preparou o payload: confere o schema v1
(specs/trust-verification/design.md §4), a vigência (P-TR-01, P-TR-03), o `key_id` da chave
carregada e, quando há documento anterior, a assinatura dele, a sequência e o
`previous_document_hash`. Bytes assinados, hash e envelope vêm de `trust_core` (D-F2-2);
nada aqui define formato próprio.
"""

import re
from collections import Counter
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from trust_core import (
    REGISTRY_PREFIX,
    CanonicalizationError,
    EnvelopeError,
    b64url_decode,
    b64url_encode,
    canonicalize,
    document_hash,
    is_key_id,
    signing_input,
)
from trust_core.ed25519 import verify

MAX_VALIDITY: Final = timedelta(hours=24)  # P-TR-01
CLOCK_SKEW: Final = timedelta(seconds=60)  # P-TR-03
PAYLOAD_FIELDS: Final = frozenset({
    "schema_version", "registry_id", "trust_epoch", "sequence", "issued_at", "not_before",
    "expires_at", "key_id", "previous_document_hash", "code_prefixes", "entries",
})
ENTRY_FIELDS: Final = frozenset({
    "entry_id", "channel_type", "normalized_value", "status", "not_before", "expires_at",
    "display_label",
})
CHANNEL_TYPES: Final = frozenset({"URL_ORIGIN", "DOMAIN", "EMAIL", "PHONE_TEST", "WALLET",
                                  "INSTITUTION_REFERENCE_CODE"})
_TIMESTAMP: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")
_IDENTIFIER: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
_PREFIX: Final = re.compile(r"[A-Z0-9]{1,32}")
_CODE: Final = re.compile(r"[A-Z0-9]{6,32}")
# D-2B-7 (revisada em 2026-12-06): mesmo formato que o backend exige ao ler o registro
# (`trust/domain/schema.py`). Endereço EVM normalizado: 0x e 40 dígitos hexadecimais minúsculos.
_WALLET: Final = re.compile(r"0x[0-9a-f]{40}")


class InvalidDocumentError(Exception):
    def __init__(self, problems: list[str]) -> None:
        super().__init__("; ".join(problems))
        self.problems = problems


@dataclass(frozen=True)
class SignedEnvelope:
    payload: Mapping[str, Any]
    signature: str
    key_id: str
    document_hash: str

    def to_json(self) -> dict[str, Any]:
        """Formato distribuído `{payload, signature, key_id}` lido pelo backend (D-F2-3)."""
        return {"payload": dict(self.payload), "signature": self.signature,
                "key_id": self.key_id}


def _time(value: object) -> datetime | None:
    if not isinstance(value, str) or not _TIMESTAMP.fullmatch(value):
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
    except ValueError:
        return None


def _positive_int(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def _entry_problems(entries: list[Any], prefixes: list[Any]) -> list[str]:
    problems: list[str] = []
    ids = [e.get("entry_id") for e in entries if isinstance(e, dict)]
    types = {e.get("entry_id"): e.get("channel_type") for e in entries if isinstance(e, dict)}
    if len(ids) != len(set(ids)):
        problems.append("entry_id duplicado")
    # A rede faz parte da chave: a mesma carteira pode estar ativa em redes diferentes, como no
    # backend (`consistency_problem`).
    active = Counter((e.get("channel_type"), e.get("normalized_value"), e.get("chain_id"))
                     for e in entries if isinstance(e, dict) and e.get("status") == "ACTIVE")
    if any(count > 1 for count in active.values()):
        problems.append("duas entradas ACTIVE com o mesmo valor normalizado")
    for index, entry in enumerate(entries):
        where = f"entries[{index}]"
        if not isinstance(entry, dict):
            problems.append(f"{where} não é objeto")
            continue
        kind = entry.get("channel_type")
        allowed = set(ENTRY_FIELDS) | ({"bound_channels"} if kind == "INSTITUTION_REFERENCE_CODE"
                                       else {"chain_id"} if kind == "WALLET" else set())
        if not set(entry).issuperset(ENTRY_FIELDS) or not set(entry) <= allowed:
            problems.append(f"{where} tem campos ausentes ou não previstos")
            continue
        if kind not in CHANNEL_TYPES or entry["status"] not in {"ACTIVE", "REVOKED"}:
            problems.append(f"{where} tem channel_type ou status desconhecido")
        if not isinstance(entry["entry_id"], str) or not _IDENTIFIER.fullmatch(entry["entry_id"]):
            problems.append(f"{where}.entry_id inválido")
        for name, limit in (("normalized_value", 2048), ("display_label", 256)):
            if not isinstance(entry[name], str) or not 0 < len(entry[name]) <= limit:
                problems.append(f"{where}.{name} inválido")
        start, end = _time(entry["not_before"]), _time(entry["expires_at"])
        if start is None or end is None or end <= start:
            problems.append(f"{where} tem vigência inválida")
        if "chain_id" in entry and not _positive_int(entry["chain_id"]):
            problems.append(f"{where}.chain_id inválido")
        if kind == "WALLET":
            if "chain_id" not in entry:
                problems.append(f"{where}.chain_id ausente: carteira exige a rede")
            value = entry["normalized_value"]
            if not isinstance(value, str) or not _WALLET.fullmatch(value):
                problems.append(f"{where}.normalized_value: carteira precisa ser 0x e 40 "
                                "dígitos hexadecimais minúsculos")
        if kind == "INSTITUTION_REFERENCE_CODE":
            value, bound = entry["normalized_value"], entry.get("bound_channels", [])
            if not isinstance(value, str) or not _CODE.fullmatch(value) \
                    or not value.startswith(tuple(p for p in prefixes if isinstance(p, str))):
                problems.append(f"{where} código fora do formato ou sem prefixo declarado")
            if not isinstance(bound, list) or any(
                    types.get(b) in (None, "INSTITUTION_REFERENCE_CODE") for b in bound):
                problems.append(f"{where}.bound_channels deve apontar para canais existentes")
    return problems


def payload_problems(payload: object, *, now: datetime, signer_key_id: str) -> list[str]:
    """Problemas que impedem a assinatura. Lista vazia: payload apto."""
    if not isinstance(payload, dict):
        return ["o payload precisa ser um objeto JSON"]
    if set(payload) != PAYLOAD_FIELDS:
        missing, extra = PAYLOAD_FIELDS - set(payload), set(payload) - PAYLOAD_FIELDS
        return [f"campos do schema v1 não conferem (ausentes: {sorted(missing)}, "
                f"extras: {sorted(extra)})"]
    problems: list[str] = []
    if payload["schema_version"] != "1":
        problems.append("schema_version desconhecida")
    if not isinstance(payload["registry_id"], str) or not _IDENTIFIER.fullmatch(
            payload["registry_id"]):
        problems.append("registry_id inválido")
    for name in ("trust_epoch", "sequence"):
        if not _positive_int(payload[name]):
            problems.append(f"{name} precisa ser inteiro >= 1")
    if payload["key_id"] != signer_key_id or not is_key_id(str(payload["key_id"])):
        problems.append("key_id do payload não corresponde à chave carregada")
    previous = payload["previous_document_hash"]
    if not isinstance(previous, str) or (previous and not _HEX64.fullmatch(previous)):
        problems.append("previous_document_hash inválido")
    prefixes = payload["code_prefixes"]
    if not isinstance(prefixes, list) or any(
            not isinstance(p, str) or not _PREFIX.fullmatch(p) for p in prefixes):
        problems.append("code_prefixes inválido")
        prefixes = []
    issued, start, end = (_time(payload[n]) for n in ("issued_at", "not_before", "expires_at"))
    if issued is None or start is None or end is None:
        problems.append("issued_at, not_before e expires_at precisam ser YYYY-MM-DDTHH:MM:SSZ")
    else:
        if end <= start:
            problems.append("expires_at precisa ser posterior a not_before")
        if end - start > MAX_VALIDITY:
            problems.append("validade acima do máximo de 24 h (P-TR-01)")
        if issued > now + CLOCK_SKEW:
            problems.append("issued_at no futuro além da tolerância de 60 s")
        if start < now - CLOCK_SKEW:
            problems.append("not_before anterior ao relógio local menos 60 s")
        if now >= end:
            problems.append("documento já expirado")
    entries = payload["entries"]
    if not isinstance(entries, list):
        problems.append("entries precisa ser lista")
    else:
        problems += _entry_problems(entries, prefixes)
    try:
        canonicalize(payload)
    except CanonicalizationError as error:
        problems.append(f"payload fora do modelo JCS: {error}")
    return problems


def previous_problems(payload: Mapping[str, Any], previous: object,
                      public_key: bytes) -> list[str]:
    """Documento anterior: assinatura válida, mesmo registro e época, sequência e hash."""
    envelope_problems = envelope_structure_problems(previous)
    if envelope_problems or not isinstance(previous, dict):
        return [f"documento anterior: {p}" for p in envelope_problems]
    prev = previous["payload"]
    if not signature_valid(previous, public_key):
        return ["assinatura do documento anterior inválida para a chave carregada"]
    problems = []
    if (prev.get("registry_id"), prev.get("trust_epoch")) != (payload["registry_id"],
                                                              payload["trust_epoch"]):
        problems.append("documento anterior é de outro registro ou época")
    prev_seq = prev.get("sequence")
    if not isinstance(prev_seq, int) or payload["sequence"] <= prev_seq:
        problems.append("sequence precisa ser maior que a do documento anterior")
    expected = document_hash(signing_input(REGISTRY_PREFIX, prev))
    if payload["previous_document_hash"] != expected:
        problems.append("previous_document_hash não corresponde ao documento anterior")
    return problems


def envelope_structure_problems(envelope: object) -> list[str]:
    if not isinstance(envelope, dict) or set(envelope) != {"payload", "signature", "key_id"}:
        return ["o envelope precisa ter exatamente payload, signature e key_id"]
    if not isinstance(envelope["payload"], dict) or not isinstance(envelope["signature"], str):
        return ["payload ou signature com tipo inválido"]
    if envelope["key_id"] != envelope["payload"].get("key_id"):
        return ["key_id do envelope difere do key_id do payload"]
    return []


def signature_valid(envelope: Mapping[str, Any], public_key: bytes) -> bool:
    """Verificação pelo mesmo código do backend: trust_core.signing_input + ed25519.verify."""
    try:
        signed = signing_input(REGISTRY_PREFIX, envelope["payload"])
        signature = b64url_decode(envelope["signature"])
    except (CanonicalizationError, EnvelopeError):
        return False
    return verify(public_key, signed, signature)


def sign(payload: Mapping[str, Any], private_sign: Callable[[bytes], bytes],
         signer_key_id: str) -> SignedEnvelope:
    """`private_sign` é o método `sign` da chave carregada; a chave não sai do processo."""
    signed = signing_input(REGISTRY_PREFIX, payload)
    signature = b64url_encode(private_sign(signed))
    return SignedEnvelope(payload, signature, signer_key_id, document_hash(signed))


def summary(payload: Mapping[str, Any], previous: Mapping[str, Any] | None) -> list[str]:
    """Resumo legível para o custodiante (key-management.md §5.6)."""
    entries = payload["entries"]
    by_status = Counter(e["status"] for e in entries)
    lines = [
        f"registro: {payload['registry_id']}  época: {payload['trust_epoch']}  "
        f"sequence: {payload['sequence']}",
        f"vigência: {payload['not_before']} até {payload['expires_at']}",
        f"entradas: {len(entries)} (ACTIVE {by_status['ACTIVE']}, "
        f"REVOKED {by_status['REVOKED']})",
    ]
    if previous is not None:
        old = {e["entry_id"]: e for e in previous["payload"]["entries"]}
        new = {e["entry_id"]: e for e in entries}
        added = sorted(new.keys() - old.keys())
        removed = sorted(old.keys() - new.keys())
        revoked = sorted(i for i in new.keys() & old.keys()
                         if old[i]["status"] == "ACTIVE" and new[i]["status"] == "REVOKED")
        changed = sorted(i for i in new.keys() & old.keys() if old[i] != new[i]
                         and i not in revoked)
        lines.append(f"em relação ao anterior: adicionadas {added}, revogadas {revoked}, "
                     f"alteradas {changed}, removidas {removed}")
    return lines
