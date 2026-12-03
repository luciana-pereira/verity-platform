"""Adaptadores de verificação de assinatura e de contadores agregados."""

import logging

from sqlalchemy.orm import Session, sessionmaker
from trust_core.ed25519 import verify

from verity.shared.infrastructure.metrics_store import increment
from verity.shared.kernel.clock import ClockPort
from verity.shared.kernel.metrics import latency_bucket
from verity.trust.domain.model import ChannelType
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

MESSAGE_INPUT_TYPE = "MESSAGE_TEXT"
_INPUT_TYPES = frozenset({*ChannelType.__members__, MESSAGE_INPUT_TYPE})


class SqlLatencyRecorder:
    """Latência em faixas e falhas internas por tipo de entrada (sem o valor consultado).

    O tipo informado pelo cliente só vira rótulo se for um tipo conhecido; qualquer outro
    valor é agregado como `UNKNOWN`. Como o contador de estados, nunca altera o resultado.
    """

    def __init__(self, sessions: sessionmaker[Session], clock: ClockPort) -> None:
        self._sessions = sessions
        self._clock = clock

    @staticmethod
    def _label(input_type: str) -> str:
        return input_type if input_type in _INPUT_TYPES else "UNKNOWN"

    def record(self, input_type: str, seconds: float) -> None:
        try:
            with self._sessions.begin() as session:
                increment(session, self._clock, "verification_latency", {
                    "input_type": self._label(input_type), "bucket": latency_bucket(seconds)})
        except Exception:
            logger.warning("verification latency not recorded")

    def record_error(self, input_type: str) -> None:
        try:
            with self._sessions.begin() as session:
                increment(session, self._clock, "verification_internal_error",
                          {"input_type": self._label(input_type)})
        except Exception:
            logger.warning("verification error not recorded")
