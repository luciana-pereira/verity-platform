"""Checkpoint da auditoria encadeada (perfil AUDIT_CHECKPOINT; ADR-0012 e ADR-0013).

Pedido exportado pelo backend (`scripts/audit-checkpoint.py export`):
`{"schema_version": "1", "audit_log_id", "sequence", "entry_hash", "exported_at"}`.

O signer monta o payload assinado acrescentando o `key_id` da chave de auditoria e o
`previous_checkpoint_hash` (hash do checkpoint assinado anterior, ou "" no primeiro), e assina
`VERITY-AUDIT-CHECKPOINT-v1\\n` + JCS(payload). Separação de funções (SoD-05): a chave de
auditoria nunca pode ser uma chave das âncoras do registro.
"""

import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Final

from trust_core import (
    AUDIT_CHECKPOINT_PREFIX,
    CanonicalizationError,
    EnvelopeError,
    b64url_decode,
    b64url_encode,
    canonicalize,
    document_hash,
    signing_input,
)
from trust_core.ed25519 import verify

REQUEST_FIELDS: Final = frozenset({"schema_version", "audit_log_id", "sequence", "entry_hash",
                                   "exported_at"})
PAYLOAD_FIELDS: Final = REQUEST_FIELDS | {"key_id", "previous_checkpoint_hash"}
MAX_REQUEST_AGE: Final = timedelta(hours=24)
CLOCK_SKEW: Final = timedelta(seconds=60)
_HEX64: Final = re.compile(r"[0-9a-f]{64}")
_IDENTIFIER: Final = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]{0,127}")
_TIMESTAMP: Final = re.compile(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z")


@dataclass(frozen=True)
class SignedCheckpoint:
    payload: Mapping[str, Any]
    signature: str
    key_id: str
    document_hash: str

    def to_json(self) -> dict[str, Any]:
        return {"payload": dict(self.payload), "signature": self.signature,
                "key_id": self.key_id}


def request_problems(request: object, *, now: datetime) -> list[str]:
    if not isinstance(request, dict) or set(request) != REQUEST_FIELDS:
        return [f"o pedido de checkpoint precisa ter exatamente {sorted(REQUEST_FIELDS)}"]
    problems = []
    if request["schema_version"] != "1":
        problems.append("schema_version desconhecida")
    if not isinstance(request["audit_log_id"], str) or \
            not _IDENTIFIER.fullmatch(request["audit_log_id"]):
        problems.append("audit_log_id inválido")
    sequence = request["sequence"]
    if not isinstance(sequence, int) or isinstance(sequence, bool) or sequence < 1:
        problems.append("sequence precisa ser inteiro >= 1")
    if not isinstance(request["entry_hash"], str) or not _HEX64.fullmatch(request["entry_hash"]):
        problems.append("entry_hash precisa ser SHA-256 em hex minúsculo")
    exported = request["exported_at"]
    if not isinstance(exported, str) or not _TIMESTAMP.fullmatch(exported):
        problems.append("exported_at precisa ser YYYY-MM-DDTHH:MM:SSZ")
    else:
        moment = datetime.strptime(exported, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=UTC)
        if moment > now + CLOCK_SKEW:
            problems.append("exported_at no futuro")
        elif now - moment > MAX_REQUEST_AGE:
            problems.append("pedido de checkpoint com mais de 24 h; exporte de novo")
    try:
        canonicalize(request)
    except CanonicalizationError as error:
        problems.append(f"pedido fora do modelo JCS: {error}")
    return problems


def checkpoint_valid(envelope: Mapping[str, Any], public_key: bytes) -> bool:
    try:
        signed = signing_input(AUDIT_CHECKPOINT_PREFIX, envelope["payload"])
        signature = b64url_decode(envelope["signature"])
    except (CanonicalizationError, EnvelopeError, KeyError, TypeError):
        return False
    return verify(public_key, signed, signature)


def previous_problems(request: Mapping[str, Any], previous: object, key_id: str,
                      public_key: bytes) -> list[str]:
    if not isinstance(previous, dict) or set(previous) != {"payload", "signature", "key_id"} \
            or not isinstance(previous["payload"], dict):
        return ["checkpoint anterior fora do formato {payload, signature, key_id}"]
    prev = previous["payload"]
    if previous["key_id"] != key_id or prev.get("key_id") != key_id:
        return ["checkpoint anterior assinado por outra chave de auditoria"]
    if not checkpoint_valid(previous, public_key):
        return ["assinatura do checkpoint anterior inválida"]
    if prev.get("audit_log_id") != request["audit_log_id"]:
        return ["checkpoint anterior é de outra auditoria"]
    if not isinstance(prev.get("sequence"), int) or request["sequence"] <= prev["sequence"]:
        return ["a sequência do checkpoint precisa ser maior que a do anterior"]
    return []


def build_payload(request: Mapping[str, Any], key_id: str,
                  previous: Mapping[str, Any] | None) -> dict[str, Any]:
    previous_hash = "" if previous is None else document_hash(
        signing_input(AUDIT_CHECKPOINT_PREFIX, previous["payload"]))
    return {**request, "key_id": key_id, "previous_checkpoint_hash": previous_hash}


def separation_problems(key_id: str, registry_anchors: object) -> list[str]:
    """SoD-05: a chave de auditoria não pode ser chave do registro."""
    if not isinstance(registry_anchors, dict) or not isinstance(registry_anchors.get("keys"),
                                                                list):
        return ["âncoras do registro fora do formato; a separação de chaves não pode ser "
                "conferida"]
    registry_keys = {k.get("key_id") for k in registry_anchors["keys"] if isinstance(k, dict)}
    if key_id in registry_keys:
        return ["a chave carregada é uma chave do registro; checkpoints exigem a chave "
                "própria de auditoria (SoD-05)"]
    return []


def sign_checkpoint(payload: Mapping[str, Any], private_sign: Callable[[bytes], bytes],
                    key_id: str) -> SignedCheckpoint:
    signed = signing_input(AUDIT_CHECKPOINT_PREFIX, payload)
    return SignedCheckpoint(payload, b64url_encode(private_sign(signed)), key_id,
                            document_hash(signed))
