"""Selo de canal (`SealCredential`, ADR-0028): credencial compacta assinada localmente.

Formato: `VSEAL1.<base64url(JCS do payload)>.<base64url(assinatura Ed25519)>`, com payload
`{"v": 1, "registry_id", "key_id", "entry_id", "issued_at", "expires_at"}`.

O selo só aponta para uma entrada do registro assinado. A assinatura é conferida contra as
âncoras de confiança (as mesmas do registro), e o estado vem da própria entrada no registro
vigente (`policy.decide`). O selo nunca cria reconhecimento por conta própria. A emissão de
selos (perfil do Offline Signer) não existe nesta versão.
"""

import re
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from typing import Final

from trust_core import EnvelopeError, b64url_decode
from trust_core.jcs import canonicalize, loads_strict

SEAL_PREFIX: Final = "VSEAL1."
MAX_SEAL: Final = 2048
_PART: Final = re.compile(r"[A-Za-z0-9_-]+")
_FIELDS: Final = frozenset({"v", "registry_id", "key_id", "entry_id", "issued_at",
                            "expires_at"})


class SealError(StrEnum):
    FORMAT = "SEAL_FORMAT"
    PAYLOAD = "SEAL_PAYLOAD"


class SealParseError(ValueError):
    def __init__(self, reason: SealError) -> None:
        super().__init__(reason.value)
        self.reason = reason


@dataclass(frozen=True)
class SealCredential:
    registry_id: str
    key_id: str
    entry_id: str
    issued_at: datetime
    expires_at: datetime
    signed_bytes: bytes  # JCS do payload, exatamente o que foi assinado
    signature: bytes


def _time(value: object) -> datetime:
    if not isinstance(value, str) or not value.endswith("Z"):
        raise SealParseError(SealError.PAYLOAD)
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise SealParseError(SealError.PAYLOAD) from error


def parse_seal(text: str) -> SealCredential:
    raw = text.strip()
    if len(raw) > MAX_SEAL or not raw.startswith(SEAL_PREFIX):
        raise SealParseError(SealError.FORMAT)
    parts = raw[len(SEAL_PREFIX):].split(".")
    if len(parts) != 2 or not all(_PART.fullmatch(p) for p in parts):
        raise SealParseError(SealError.FORMAT)
    try:
        payload_bytes, signature = b64url_decode(parts[0]), b64url_decode(parts[1])
        payload = loads_strict(payload_bytes)
    except (EnvelopeError, ValueError) as error:
        raise SealParseError(SealError.FORMAT) from error
    if not isinstance(payload, dict) or set(payload) != _FIELDS or payload["v"] != 1:
        raise SealParseError(SealError.PAYLOAD)
    if canonicalize(payload) != payload_bytes:  # só a forma canônica é aceita
        raise SealParseError(SealError.PAYLOAD)
    texts = [payload[k] for k in ("registry_id", "key_id", "entry_id")]
    if not all(isinstance(t, str) and 0 < len(t) <= 128 for t in texts):
        raise SealParseError(SealError.PAYLOAD)
    issued, expires = _time(payload["issued_at"]), _time(payload["expires_at"])
    if expires <= issued:
        raise SealParseError(SealError.PAYLOAD)
    return SealCredential(str(payload["registry_id"]), str(payload["key_id"]),
                          str(payload["entry_id"]), issued, expires, payload_bytes, signature)
