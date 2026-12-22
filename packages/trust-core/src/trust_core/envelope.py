"""Formato dos documentos assinados (ADR-0010, D-F2-2), compartilhado por backend e signer.

- Bytes assinados: prefixo de domínio ASCII + 0x0A + JCS do payload.
- `key_id`: "ed25519:" + 32 hex minúsculos (16 primeiros bytes do SHA-256 da chave pública).
- `document_hash`: SHA-256 hex dos bytes assinados (não inclui a assinatura).
- Assinaturas e chaves em base64url sem padding, forma canônica.
"""

import base64
import binascii
import hashlib
import re
from collections.abc import Mapping
from typing import Final

from trust_core.jcs import canonicalize

REGISTRY_PREFIX: Final = "VERITY-REGISTRY-v1"
# Checkpoint da auditoria encadeada (ADR-0012), assinado pelo perfil de auditoria (ADR-0013).
AUDIT_CHECKPOINT_PREFIX: Final = "VERITY-AUDIT-CHECKPOINT-v1"
# Comunicados oficiais (ADR-0034): o feed e a autorização da chave de comunicados pela chave do
# registro. Só o formato; nenhum perfil do Offline Signer assina estes prefixos ainda.
ADVISORY_PREFIX: Final = "VERITY-ADVISORY-v1"
ADVISORY_KEY_AUTHORIZATION_PREFIX: Final = "VERITY-ADVISORY-KEY-AUTHORIZATION-v1"
KEY_ID_PREFIX: Final = "ed25519:"
_PREFIX_PATTERN: Final = re.compile(r"VERITY-[A-Z]+(-[A-Z]+)*-v[1-9][0-9]*")
_KEY_ID_PATTERN: Final = re.compile(r"ed25519:[0-9a-f]{32}")
_B64URL_PATTERN: Final = re.compile(r"[A-Za-z0-9_-]*")


class EnvelopeError(ValueError):
    """Entrada fora do formato do envelope."""


def signing_input(prefix: str, payload: Mapping[str, object]) -> bytes:
    if not _PREFIX_PATTERN.fullmatch(prefix):
        raise EnvelopeError("invalid domain separation prefix")
    return prefix.encode("ascii") + b"\n" + canonicalize(payload)


def key_id(public_key: bytes) -> str:
    if len(public_key) != 32:
        raise EnvelopeError("Ed25519 public key must have 32 bytes")
    return KEY_ID_PREFIX + hashlib.sha256(public_key).digest()[:16].hex()


def is_key_id(value: str) -> bool:
    return bool(_KEY_ID_PATTERN.fullmatch(value))


def document_hash(signed_bytes: bytes) -> str:
    return hashlib.sha256(signed_bytes).hexdigest()


def b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def b64url_decode(text: str) -> bytes:
    """Decodifica base64url sem padding; recusa padding, outros caracteres e forma não canônica."""
    if not _B64URL_PATTERN.fullmatch(text) or len(text) % 4 == 1:
        raise EnvelopeError("invalid base64url")
    try:
        data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    except (binascii.Error, ValueError) as error:
        raise EnvelopeError("invalid base64url") from error
    if b64url_encode(data) != text:
        raise EnvelopeError("non-canonical base64url")
    return data
