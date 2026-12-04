"""Auditoria encadeada por hash (ADR-0012, CN-14). Lógica pura, sem banco.

entry_hash = SHA-256("VERITY-AUDIT-v1\\n" + JCS(registro sem entry_hash)), com JCS de
`packages/trust-core` (ADR-0010, ADR-0013).
A cadeia detecta alteração e truncamento até o último checkpoint conhecido; registros
posteriores ao último checkpoint podem ser removidos sem detecção (limite do ADR-0012).
Checkpoints assinados: exportados e verificados por `shared/infrastructure/audit_checkpoints.py`;
a assinatura é do Offline Signer, perfil AUDIT_CHECKPOINT (ADR-0013, emenda de 2026-12-04).
"""

import hashlib
from collections.abc import Sequence
from dataclasses import dataclass

from trust_core import canonicalize

DOMAIN_PREFIX = b"VERITY-AUDIT-v1\n"
GENESIS_HASH = "0" * 64
MAX_FIELD_LENGTH = 256


class AuditValidationError(ValueError):
    pass


@dataclass(frozen=True)
class AuditEntry:
    sequence: int
    prev_hash: str
    actor: str
    action: str
    target: str
    context: str
    occurred_at: str
    entry_hash: str


@dataclass(frozen=True)
class Checkpoint:
    sequence: int
    entry_hash: str


@dataclass(frozen=True)
class ChainVerification:
    valid: bool
    first_divergent_sequence: int | None = None
    reason: str | None = None


def _validate_field(name: str, value: str) -> None:
    if not value or len(value) > MAX_FIELD_LENGTH:
        raise AuditValidationError(f"{name} must have 1..{MAX_FIELD_LENGTH} characters")
    if any(ord(char) < 0x20 or ord(char) == 0x7F for char in value):
        raise AuditValidationError(f"{name} must not contain control characters")


def compute_entry_hash(
    *,
    sequence: int,
    prev_hash: str,
    actor: str,
    action: str,
    target: str,
    context: str,
    occurred_at: str,
) -> str:
    body = {
        "sequence": sequence,
        "prev_hash": prev_hash,
        "actor": actor,
        "action": action,
        "target": target,
        "context": context,
        "occurred_at": occurred_at,
    }
    return hashlib.sha256(DOMAIN_PREFIX + canonicalize(body)).hexdigest()


def build_entry(
    previous: AuditEntry | None,
    *,
    actor: str,
    action: str,
    target: str,
    context: str,
    occurred_at: str,
) -> AuditEntry:
    for name, value in (("actor", actor), ("action", action), ("target", target),
                        ("context", context), ("occurred_at", occurred_at)):
        _validate_field(name, value)
    sequence = 1 if previous is None else previous.sequence + 1
    prev_hash = GENESIS_HASH if previous is None else previous.entry_hash
    entry_hash = compute_entry_hash(
        sequence=sequence, prev_hash=prev_hash, actor=actor, action=action,
        target=target, context=context, occurred_at=occurred_at,
    )
    return AuditEntry(sequence, prev_hash, actor, action, target, context, occurred_at, entry_hash)


def verify_chain(
    entries: Sequence[AuditEntry], checkpoints: Sequence[Checkpoint] = ()
) -> ChainVerification:
    """Recalcula a cadeia e confere checkpoints; aponta o primeiro ponto divergente."""
    expected_sequence = 1
    prev_hash = GENESIS_HASH
    hashes: dict[int, str] = {}
    for entry in entries:
        if entry.sequence != expected_sequence:
            return ChainVerification(False, expected_sequence, "SEQUENCE_GAP")
        if entry.prev_hash != prev_hash:
            return ChainVerification(False, entry.sequence, "PREV_HASH_MISMATCH")
        recomputed = compute_entry_hash(
            sequence=entry.sequence, prev_hash=entry.prev_hash, actor=entry.actor,
            action=entry.action, target=entry.target, context=entry.context,
            occurred_at=entry.occurred_at,
        )
        if recomputed != entry.entry_hash:
            return ChainVerification(False, entry.sequence, "ENTRY_HASH_MISMATCH")
        hashes[entry.sequence] = entry.entry_hash
        prev_hash = entry.entry_hash
        expected_sequence += 1
    for checkpoint in sorted(checkpoints, key=lambda item: item.sequence):
        if checkpoint.sequence not in hashes:
            return ChainVerification(False, checkpoint.sequence, "TRUNCATED_BEFORE_CHECKPOINT")
        if hashes[checkpoint.sequence] != checkpoint.entry_hash:
            return ChainVerification(False, checkpoint.sequence, "CHECKPOINT_MISMATCH")
    return ChainVerification(True)
