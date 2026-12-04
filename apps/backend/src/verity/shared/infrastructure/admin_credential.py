"""Credencial administrativa provisória para as escritas de incidentes (ADR-0025, Proposed).

Não é o ADR-0011: não há sessão, cookie, CSRF, MFA nem papéis. É um segredo compartilhado
(token aleatório de alta entropia) enviado em `Authorization: Bearer`. O backend guarda só o
SHA-256 do token (`INCIDENT_ADMIN_TOKEN_SHA256`), compara em tempo constante e nunca registra,
devolve ou repete o token. O frontend nunca recebe nem guarda a credencial.
"""

from __future__ import annotations

import hashlib
import hmac
from enum import StrEnum

MIN_TOKEN_LENGTH = 32
MAX_TOKEN_LENGTH = 256


class CredentialCheck(StrEnum):
    OK = "OK"
    NOT_CONFIGURED = "NOT_CONFIGURED"  # escrita desligada: 503
    MISSING = "MISSING"  # sem cabeçalho: 403
    INVALID = "INVALID"  # cabeçalho presente e errado: 403


class AdminCredential:
    def __init__(self, token_sha256_hex: str | None) -> None:
        self._digest = bytes.fromhex(token_sha256_hex) if token_sha256_hex else None

    @property
    def configured(self) -> bool:
        return self._digest is not None

    def check(self, authorization: str | None) -> CredentialCheck:
        if self._digest is None:
            return CredentialCheck.NOT_CONFIGURED
        if not authorization:
            return CredentialCheck.MISSING
        scheme, _, token = authorization.partition(" ")
        token = token.strip()
        if scheme.lower() != "bearer" or not MIN_TOKEN_LENGTH <= len(token) <= MAX_TOKEN_LENGTH:
            # Formato errado também calcula um hash, para não diferenciar pelo tempo.
            hmac.compare_digest(hashlib.sha256(b"-").digest(), self._digest)
            return CredentialCheck.INVALID
        candidate = hashlib.sha256(token.encode("utf-8", "surrogatepass")).digest()
        return CredentialCheck.OK if hmac.compare_digest(candidate, self._digest) \
            else CredentialCheck.INVALID
