"""Checkpoints assinados da auditoria (ADR-0012; ADR-0013, emenda de 2026-12-04).

O backend só exporta o pedido e verifica o checkpoint assinado; ele nunca recebe a chave de
auditoria (Q-KM-1). O checkpoint assinado fica fora do banco, num arquivo somente acrescentável
ou outro armazenamento independente, porque `shared_audit_checkpoints` é somente inserção.

Formato assinado pelo perfil AUDIT_CHECKPOINT do Offline Signer:
`VERITY-AUDIT-CHECKPOINT-v1\\n` + JCS({schema_version, audit_log_id, sequence, entry_hash,
exported_at, key_id, previous_checkpoint_hash}).
"""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from trust_core import (
    AUDIT_CHECKPOINT_PREFIX,
    CanonicalizationError,
    EnvelopeError,
    b64url_decode,
    signing_input,
)
from trust_core.ed25519 import verify

from verity.shared.kernel.audit import AuditEntry, Checkpoint, verify_chain

REQUEST_SCHEMA_VERSION = "1"
PAYLOAD_FIELDS = frozenset({"schema_version", "audit_log_id", "sequence", "entry_hash",
                            "exported_at", "key_id", "previous_checkpoint_hash"})


class CheckpointProblem(StrEnum):
    MALFORMED = "CHECKPOINT_MALFORMED"
    WRONG_KEY = "CHECKPOINT_WRONG_KEY"
    SIGNATURE_INVALID = "CHECKPOINT_SIGNATURE_INVALID"
    OTHER_AUDIT_LOG = "CHECKPOINT_OTHER_AUDIT_LOG"
    CHAIN_INVALID = "AUDIT_CHAIN_INVALID"


@dataclass(frozen=True)
class CheckpointVerification:
    valid: bool
    problem: CheckpointProblem | None = None
    chain_reason: str | None = None


def build_request(checkpoint: Checkpoint, *, audit_log_id: str,
                  exported_at: str) -> dict[str, Any]:
    """Pedido que o signer de auditoria assina. Só identificadores e o hash da cabeça."""
    return {"schema_version": REQUEST_SCHEMA_VERSION, "audit_log_id": audit_log_id,
            "sequence": checkpoint.sequence, "entry_hash": checkpoint.entry_hash,
            "exported_at": exported_at}


def verify_signed_checkpoint(envelope: object, *, public_key: bytes, audit_key_id: str,
                             audit_log_id: str,
                             entries: Sequence[AuditEntry]) -> CheckpointVerification:
    """Assinatura com a chave de auditoria e conferência contra a cadeia gravada."""
    if not isinstance(envelope, Mapping) or set(envelope) != {"payload", "signature", "key_id"}:
        return CheckpointVerification(False, CheckpointProblem.MALFORMED)
    payload = envelope["payload"]
    if not isinstance(payload, Mapping) or set(payload) != PAYLOAD_FIELDS \
            or not isinstance(payload.get("sequence"), int) \
            or not isinstance(payload.get("entry_hash"), str):
        return CheckpointVerification(False, CheckpointProblem.MALFORMED)
    if envelope["key_id"] != audit_key_id or payload["key_id"] != audit_key_id:
        return CheckpointVerification(False, CheckpointProblem.WRONG_KEY)
    try:
        signed = signing_input(AUDIT_CHECKPOINT_PREFIX, payload)
        signature = b64url_decode(str(envelope["signature"]))
    except (CanonicalizationError, EnvelopeError):
        return CheckpointVerification(False, CheckpointProblem.MALFORMED)
    if not verify(public_key, signed, signature):
        return CheckpointVerification(False, CheckpointProblem.SIGNATURE_INVALID)
    if payload["audit_log_id"] != audit_log_id:
        return CheckpointVerification(False, CheckpointProblem.OTHER_AUDIT_LOG)
    chain = verify_chain(entries, [Checkpoint(payload["sequence"], payload["entry_hash"])])
    if not chain.valid:
        return CheckpointVerification(False, CheckpointProblem.CHAIN_INVALID, chain.reason)
    return CheckpointVerification(True)
