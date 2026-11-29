"""Adaptadores de verificação de assinatura e de contadores agregados."""

import logging

from sqlalchemy.orm import Session, sessionmaker
from trust_core.ed25519 import verify

from verity.shared.infrastructure.metrics_store import increment
from verity.shared.kernel.clock import ClockPort
from verity.trust.domain.reason_codes import ReasonCode, VerificationState

logger = logging.getLogger(__name__)


def verify_signature(public_key: bytes, message: bytes, signature: bytes) -> bool:
    """Implementa `SignatureVerifierPort` (trust/domain/ports.py), via trust-core (Q-DEP-3)."""
    return verify(public_key, message, signature)


class SqlVerificationCounter:
    """Contador por estado e motivo principal (D-F2-5), sem identificador (CN-31)."""

    def __init__(self, sessions: sessionmaker[Session], clock: ClockPort) -> None:
        self._sessions = sessions
        self._clock = clock

    def record(self, state: VerificationState, primary_reason: ReasonCode) -> None:
        try:
            with self._sessions.begin() as session:
                increment(session, self._clock, "verification_completed",
                          {"state": state.value, "reason_code": primary_reason.value})
        except Exception:  # o contador nunca altera o resultado entregue
            logger.warning("verification counter not recorded")
