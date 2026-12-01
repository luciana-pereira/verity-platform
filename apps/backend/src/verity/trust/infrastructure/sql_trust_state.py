"""Marca d'água persistida e sinais de segurança (auditoria + outbox na mesma transação)."""

import functools
from collections.abc import Callable

from sqlalchemy import update
from sqlalchemy.exc import IntegrityError, SQLAlchemyError
from sqlalchemy.orm import Session, sessionmaker

from verity.shared.infrastructure.audit_log import SqlAuditLog
from verity.shared.infrastructure.outbox import add_to_outbox
from verity.shared.kernel.clock import ClockPort, to_rfc3339
from verity.shared.kernel.events import integration_event
from verity.shared.kernel.ids import new_id
from verity.trust.application.ports import StateStoreUnavailableError
from verity.trust.domain.model import Watermark
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.infrastructure.orm import TrustWatermarkRow

SYSTEM_ACTOR = "system:trust-verifier"


def _unavailable_on_database_error[**P, R](method: Callable[P, R]) -> Callable[P, R]:
    """Falha do banco (conexão, timeout, driver) vira `StateStoreUnavailableError`.

    A mensagem original não é repetida: ela pode conter host e nome do banco.
    """
    @functools.wraps(method)
    def wrapper(*args: P.args, **kwargs: P.kwargs) -> R:
        try:
            return method(*args, **kwargs)
        except SQLAlchemyError as error:
            raise StateStoreUnavailableError("trust state store unavailable") from error
    return wrapper


class SqlTrustStateStore:
    def __init__(self, sessions: sessionmaker[Session], clock: ClockPort) -> None:
        self._sessions = sessions
        self._clock = clock

    @_unavailable_on_database_error
    def watermark(self, registry_id: str, trust_epoch: int) -> Watermark | None:
        with self._sessions() as session:
            row = session.get(TrustWatermarkRow, (registry_id, trust_epoch))
            if row is None:
                return None
            return Watermark(row.registry_id, row.trust_epoch, row.sequence, row.document_hash)

    @_unavailable_on_database_error
    def advance(self, mark: Watermark) -> bool:
        now = to_rfc3339(self._clock.now())
        key = (TrustWatermarkRow.registry_id == mark.registry_id,
               TrustWatermarkRow.trust_epoch == mark.trust_epoch)
        with self._sessions.begin() as session:
            # UPDATE condicional e atômico: a marca nunca diminui, mesmo com concorrência.
            result = session.execute(
                update(TrustWatermarkRow)
                .where(*key, TrustWatermarkRow.sequence < mark.sequence)
                .values(sequence=mark.sequence, document_hash=mark.document_hash, updated_at=now)
            )
            if result.rowcount:  # type: ignore[attr-defined]
                return True
            row = session.get(TrustWatermarkRow, (mark.registry_id, mark.trust_epoch))
            if row is not None:
                return row.sequence == mark.sequence and row.document_hash == mark.document_hash
        try:
            with self._sessions.begin() as session:
                session.add(TrustWatermarkRow(
                    registry_id=mark.registry_id, trust_epoch=mark.trust_epoch,
                    sequence=mark.sequence, document_hash=mark.document_hash, updated_at=now,
                ))
        except IntegrityError:
            return False  # outra transação criou a marca; o chamador revalida
        return True

    @_unavailable_on_database_error
    def report_rejection(self, reason: ReasonCode, registry_id: str, trust_epoch: int,
                         presented_sequence: int, high_water_mark: int) -> None:
        with self._sessions.begin() as session:
            SqlAuditLog(session, self._clock).append(
                actor=SYSTEM_ACTOR, action="REGISTRY_DOCUMENT_REJECTED",
                target=f"{registry_id}/epoch-{trust_epoch}/sequence-{presented_sequence}",
                context=f"trust:{reason.value}:high_water_mark-{high_water_mark}",
            )
            if reason is ReasonCode.ROLLBACK_DETECTED:
                add_to_outbox(session, integration_event(
                    event_id=new_id(), event_type="RollbackDetected", event_version=1,
                    occurred_at=to_rfc3339(self._clock.now()),
                    payload={"registry_id": registry_id, "trust_epoch": trust_epoch,
                             "presented_sequence": presented_sequence,
                             "high_water_mark": high_water_mark},
                ))
