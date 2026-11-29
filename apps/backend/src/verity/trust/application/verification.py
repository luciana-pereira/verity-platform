"""UC-TR-01 (verificar identificador) e UC-TR-08 (registro público e âncoras).

Falha não prevista resulta em `UNABLE_TO_CONFIRM` (I-TR-07). O identificador consultado
não é registrado em log, evento nem banco.
"""

import logging

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import (
    SourceUnavailableError,
    TrustAnchorSource,
    VerificationCounter,
)
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.domain.model import ChannelType, TrustAnchors, VerificationResult
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.policy import decide, unable
from verity.trust.domain.ports import UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import SchemaError

logger = logging.getLogger(__name__)


class VerifyIdentifier:
    def __init__(self, state: TrustRegistryState, parser: UrlParserPort, clock: ClockPort,
                 counter: VerificationCounter) -> None:
        self._state = state
        self._parser = parser
        self._clock = clock
        self._counter = counter

    def execute(self, input_type: str, value: str) -> VerificationResult:
        now = self._clock.now()
        try:
            result = self._verify(input_type, value)
        except Exception as error:
            logger.error("verification failed", extra={"error_type": type(error).__name__})
            result = unable((ReasonCode.REGISTRY_UNAVAILABLE,), now)
        self._counter.record(result.state, result.reason_codes[0])
        return result

    def _verify(self, input_type: str, value: str) -> VerificationResult:
        now = self._clock.now()
        if input_type not in ChannelType.__members__:
            return unable((ReasonCode.INPUT_INVALID,), now)
        try:
            identifier = normalize(ChannelType(input_type), value, self._parser)
        except NormalizationError as error:
            return unable((error.reason,), now)
        status = self._state.current()
        if status.document is None:
            return unable(status.reasons, now)
        return decide(status.document, identifier, now)


class PublicRegistry:
    def __init__(self, state: TrustRegistryState, anchors: TrustAnchorSource) -> None:
        self._state = state
        self._anchors = anchors

    def current(self) -> RegistryStatus:
        return self._state.current()

    def trust_anchors(self) -> TrustAnchors | None:
        try:
            return self._anchors.load()
        except (SourceUnavailableError, SchemaError):
            return None
