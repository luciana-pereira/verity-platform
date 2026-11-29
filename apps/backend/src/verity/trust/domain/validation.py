"""Validação do documento de registro (specs/trust-verification/design.md §6).

Ordem obrigatória; a primeira falha encerra e define o motivo. Antes da assinatura
(passo 5), só `trust_epoch` e `key_id` são usados para decidir (seleção da chave).
O passo 1 (obter o documento) é da camada de aplicação.
"""

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta

from trust_core import (
    REGISTRY_PREFIX,
    CanonicalizationError,
    EnvelopeError,
    b64url_decode,
    document_hash,
    signing_input,
)

from verity.trust.domain.model import (
    AcceptedDocument,
    KeyStatus,
    SignedDocument,
    TrustAnchors,
    Watermark,
)
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import SchemaError, consistency_problem, parse_payload

SignatureVerifier = Callable[[bytes, bytes, bytes], bool]
"""(chave pública, mensagem, assinatura) -> válida. Implementada fora do domínio."""


@dataclass(frozen=True)
class ValidationParams:
    max_validity: timedelta = timedelta(hours=24)  # P-TR-01
    clock_skew: timedelta = timedelta(seconds=60)  # P-TR-03


@dataclass(frozen=True)
class ValidationOutcome:
    accepted: AcceptedDocument | None = None
    reason: ReasonCode | None = None
    presented_sequence: int | None = None


def _reject(reason: ReasonCode, sequence: int | None = None) -> ValidationOutcome:
    return ValidationOutcome(reason=reason, presented_sequence=sequence)


def validate_document(
    document: SignedDocument,
    anchors: TrustAnchors,
    now: datetime,
    watermark: Watermark | None,
    verify_signature: SignatureVerifier,
    params: ValidationParams = ValidationParams(),
) -> ValidationOutcome:
    # Passo 2: estrutura e schema_version.
    try:
        payload = parse_payload(document.payload)
    except SchemaError:
        return _reject(ReasonCode.SCHEMA_INVALID)
    if document.key_id != payload.key_id:
        return _reject(ReasonCode.SCHEMA_INVALID)
    # Passo 3: época da âncora e chave pertencente a ela (e ao registro esperado).
    key = anchors.keys.get(payload.key_id)
    if (payload.trust_epoch != anchors.trust_epoch or key is None
            or payload.registry_id != anchors.registry_id):
        return _reject(ReasonCode.KEY_UNKNOWN)
    # Passo 4: chave não revogada.
    if key.status is KeyStatus.REVOKED:
        return _reject(ReasonCode.KEY_REVOKED)
    # Passo 5: Ed25519 sobre prefixo + JCS do payload recebido.
    try:
        signed = signing_input(REGISTRY_PREFIX, document.payload)
        signature = b64url_decode(document.signature)
    except (CanonicalizationError, EnvelopeError):
        return _reject(ReasonCode.SIGNATURE_INVALID)
    if not verify_signature(key.public_key, signed, signature):
        return _reject(ReasonCode.SIGNATURE_INVALID)
    sequence = payload.sequence
    # Passo 6: validade máxima.
    if payload.expires_at - payload.not_before > params.max_validity:
        return _reject(ReasonCode.VALIDITY_TOO_LONG, sequence)
    # Passos 7 e 8: tolerância só em issued_at e not_before (I-TR-16).
    if payload.issued_at > now + params.clock_skew:
        return _reject(ReasonCode.CLOCK_SKEW_DETECTED, sequence)
    if now < payload.not_before - params.clock_skew:
        return _reject(ReasonCode.REGISTRY_NOT_YET_VALID, sequence)
    # Passo 9: expires_at estrito, sem tolerância.
    if now >= payload.expires_at:
        return _reject(ReasonCode.REGISTRY_EXPIRED, sequence)
    # Passos 10 e 11: marca d'água por (registry_id, trust_epoch).
    digest = document_hash(signed)
    if (watermark is not None and watermark.registry_id == payload.registry_id
            and watermark.trust_epoch == payload.trust_epoch):
        if sequence < watermark.sequence:
            return _reject(ReasonCode.ROLLBACK_DETECTED, sequence)
        if sequence == watermark.sequence and digest != watermark.document_hash:
            return _reject(ReasonCode.SEQUENCE_CONFLICT, sequence)
    # Passo 12: coerência das entradas.
    problem = consistency_problem(payload)
    if problem is not None:
        return _reject(problem, sequence)
    raw: Mapping[str, object] = document.payload
    return ValidationOutcome(
        accepted=AcceptedDocument(payload, raw, document.signature, digest),
        presented_sequence=sequence,
    )
