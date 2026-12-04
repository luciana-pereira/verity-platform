"""Repositório da auditoria encadeada (ADR-0012).

O registro é gravado na sessão do chamador: a ação administrativa e a auditoria
entram na mesma transação, e falha em qualquer uma desfaz as duas (security-lab §G).
"""

from sqlalchemy import select
from sqlalchemy.orm import Session

from verity.shared.infrastructure.db import AuditCheckpointRow, AuditLogRow
from verity.shared.kernel.audit import (
    AuditEntry,
    ChainVerification,
    Checkpoint,
    build_entry,
    verify_chain,
)
from verity.shared.kernel.clock import ClockPort, to_rfc3339


def _to_entry(row: AuditLogRow) -> AuditEntry:
    return AuditEntry(
        row.sequence, row.prev_hash, row.actor, row.action, row.target,
        row.context, row.occurred_at, row.entry_hash,
    )


class SqlAuditLog:
    def __init__(self, session: Session, clock: ClockPort) -> None:
        self._session = session
        self._clock = clock

    def _head(self) -> AuditEntry | None:
        row = self._session.scalars(
            select(AuditLogRow).order_by(AuditLogRow.sequence.desc()).limit(1)
        ).first()
        return None if row is None else _to_entry(row)

    def append(self, *, actor: str, action: str, target: str, context: str) -> AuditEntry:
        entry = build_entry(
            self._head(), actor=actor, action=action, target=target, context=context,
            occurred_at=to_rfc3339(self._clock.now()),
        )
        self._session.add(AuditLogRow(
            sequence=entry.sequence, prev_hash=entry.prev_hash, entry_hash=entry.entry_hash,
            actor=entry.actor, action=entry.action, target=entry.target,
            context=entry.context, occurred_at=entry.occurred_at,
        ))
        self._session.flush()  # sequência duplicada falha aqui (PK), sem bifurcar a cadeia
        return entry

    def record_checkpoint(self) -> Checkpoint | None:
        """Registra a cabeça atual. A assinatura é feita fora do backend (perfil AUDIT_CHECKPOINT
        do Offline Signer) e verificada por `audit_checkpoints.verify_signed_checkpoint`."""
        head = self._head()
        if head is None:
            return None
        self._session.add(AuditCheckpointRow(
            sequence=head.sequence, entry_hash=head.entry_hash,
            created_at=to_rfc3339(self._clock.now()),
        ))
        self._session.flush()
        return Checkpoint(head.sequence, head.entry_hash)

    def entries(self) -> list[AuditEntry]:
        rows = self._session.scalars(select(AuditLogRow).order_by(AuditLogRow.sequence))
        return [_to_entry(row) for row in rows]

    def checkpoints(self) -> list[Checkpoint]:
        rows = self._session.scalars(
            select(AuditCheckpointRow).order_by(AuditCheckpointRow.sequence)
        )
        return [Checkpoint(row.sequence, row.entry_hash) for row in rows]

    def verify(self) -> ChainVerification:
        return verify_chain(self.entries(), self.checkpoints())
