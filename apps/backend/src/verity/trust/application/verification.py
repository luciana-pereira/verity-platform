"""UC-TR-01 (verificar identificador) e UC-TR-08 (registro público e âncoras).

Falha não prevista resulta em `UNABLE_TO_CONFIRM` (I-TR-07). O identificador consultado
não é registrado em log, evento nem banco.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import (
    LatencyRecorder,
    SourceUnavailableError,
    TrustAnchorSource,
    VerificationCounter,
)
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.domain.model import (
    ChannelType,
    NormalizedIdentifier,
    TrustAnchors,
    VerificationResult,
)
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.policy import decide, unable
from verity.trust.domain.ports import Keccak256Port, UnicodeSecurityPort, UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode
from verity.trust.domain.schema import SchemaError
from verity.trust.domain.signals import HostIndex, build_host_index, unicode_signals

logger = logging.getLogger(__name__)


class VerifyIdentifier:
    def __init__(self, state: TrustRegistryState, parser: UrlParserPort,
                 unicode: UnicodeSecurityPort, clock: ClockPort,
                 counter: VerificationCounter, latency: LatencyRecorder | None = None,
                 timer: Callable[[], float] = time.perf_counter,
                 keccak: Keccak256Port | None = None) -> None:
        self._state = state
        self._parser = parser
        self._unicode = unicode
        self._clock = clock
        self._counter = counter
        self._latency = latency
        self._timer = timer
        # Sem Keccak-256, WALLET continua `INPUT_TYPE_NOT_SUPPORTED` (composição incompleta).
        self.keccak = keccak
        self._index: HostIndex | None = None

    def execute(self, input_type: str, value: str,
                chain_id: int | None = None) -> VerificationResult:
        """`chain_id` só é usado para WALLET, que exige a rede (D-2B-7 revisada)."""
        started = self._timer()
        now = self._clock.now()
        try:
            result = self._verify(input_type, value, chain_id)
        except Exception as error:
            logger.error("verification failed", extra={"error_type": type(error).__name__})
            result = unable((ReasonCode.REGISTRY_UNAVAILABLE,), now)
            if self._latency is not None:
                self._latency.record_error(input_type)
        self._counter.record(result.state, result.reason_codes[0])
        if self._latency is not None:
            self._latency.record(input_type, self._timer() - started)
        return result

    def _verify(self, input_type: str, value: str, chain_id: int | None) -> VerificationResult:
        now = self._clock.now()
        if input_type not in ChannelType.__members__:
            return unable((ReasonCode.INPUT_INVALID,), now)
        try:
            identifier = normalize(ChannelType(input_type), value, self._parser,
                                   chain_id=chain_id, keccak=self.keccak)
        except NormalizationError as error:
            return unable((error.reason,), now)
        return self.check(identifier, self._state.current(), now)

    def check(self, identifier: NormalizedIdentifier, status: RegistryStatus,
              now: datetime) -> VerificationResult:
        """Estado do identificador normalizado, com os sinais Unicode depois do motivo."""
        if status.document is None:
            base, index = unable(status.reasons, now), None
        else:
            base, index = decide(status.document, identifier, now), self._host_index(status)
        signals = unicode_signals(identifier, base.state, index, self._parser, self._unicode)
        return replace(base, reason_codes=base.reason_codes + signals) if signals else base

    def _host_index(self, status: RegistryStatus) -> HostIndex | None:
        document = status.document
        if document is None:
            return None
        if self._index is None or self._index.document_hash != document.document_hash:
            self._index = build_host_index(document, self._parser, self._unicode)
        return self._index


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
