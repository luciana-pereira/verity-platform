"""UC-TR-10: verificar texto de mensagem (design §3.1, SQ-02; I-TR-17).

O texto não é persistido nem registrado em log, métrica, evento ou exceção. Não há estado
para a mensagem inteira: só cada identificador recebe estado.
"""

import logging
import time
from collections.abc import Callable
from dataclasses import replace
from datetime import datetime
from typing import Final

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.ports import LatencyRecorder, VerificationCounter
from verity.trust.application.registry_state import RegistryStatus, TrustRegistryState
from verity.trust.application.verification import VerifyIdentifier
from verity.trust.domain.extraction import ExtractedIdentifier, extract
from verity.trust.domain.model import (
    HOST_TYPES,
    ChannelType,
    MessageItem,
    MessageVerificationResult,
)
from verity.trust.domain.normalization import NormalizationError, normalize
from verity.trust.domain.phishing import PhishingAnalyzer
from verity.trust.domain.phishing_model import PhishingAnalysis
from verity.trust.domain.policy import MESSAGE_ACTION, NO_IDENTIFIER_ACTION, unable
from verity.trust.domain.ports import UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode, VerificationState

logger = logging.getLogger(__name__)

MAX_MESSAGE_LENGTH: Final = 10_000  # P-TR-05 (D-2B-2)
MAX_IDENTIFIERS: Final = 20  # P-TR-06 (D-2B-2)
_CHANNEL_TYPES: Final = HOST_TYPES | {ChannelType.PHONE_TEST}
MESSAGE_INPUT_TYPE: Final = "MESSAGE_TEXT"  # rótulo da métrica de latência


class VerifyMessage:
    def __init__(self, verifier: VerifyIdentifier, state: TrustRegistryState,
                 parser: UrlParserPort, clock: ClockPort, counter: VerificationCounter,
                 latency: LatencyRecorder | None = None,
                 timer: Callable[[], float] = time.perf_counter,
                 analyzer: PhishingAnalyzer | None = None) -> None:
        self._analyzer = analyzer
        self._verifier = verifier
        self._state = state
        self._parser = parser
        self._clock = clock
        self._counter = counter
        self._latency = latency
        self._timer = timer

    def execute(self, text: str) -> MessageVerificationResult:
        started = self._timer()
        now = self._clock.now()
        try:
            result = self._verify(text, now)
        except Exception as error:
            logger.error("message verification failed",
                         extra={"error_type": type(error).__name__})
            result = self._empty((ReasonCode.REGISTRY_UNAVAILABLE,), now)
            if self._latency is not None:
                self._latency.record_error(MESSAGE_INPUT_TYPE)
        # D-2B-11: um incremento por item; sem itens, um pelo aviso principal.
        for item in result.items:
            self._counter.record(item.result.state, item.result.reason_codes[0])
        if not result.items and result.state is not None:
            self._counter.record(result.state, result.notices[0])
        if self._latency is not None:
            self._latency.record(MESSAGE_INPUT_TYPE, self._timer() - started)
        return result

    @staticmethod
    def _empty(notices: tuple[ReasonCode, ...], now: datetime,
               analysis: PhishingAnalysis | None = None) -> MessageVerificationResult:
        return MessageVerificationResult((), notices, VerificationState.UNABLE_TO_CONFIRM, now,
                                         NO_IDENTIFIER_ACTION, analysis)

    def _verify(self, text: str, now: datetime) -> MessageVerificationResult:
        if len(text) > MAX_MESSAGE_LENGTH:
            return self._empty((ReasonCode.INPUT_INVALID,), now)
        status = self._state.current()
        prefixes = status.document.payload.code_prefixes if status.document else ()
        items: list[MessageItem] = []
        seen: set[tuple[ChannelType, str]] = set()
        truncated = False
        for candidate in extract(text, prefixes):
            key, item = self._item(candidate, status, now)
            if key in seen:
                continue
            seen.add(key)
            if len(items) == MAX_IDENTIFIERS:
                truncated = True
                break
            items.append(item)
        analysis = self._analyze(text, items, status)
        if not items:
            return self._empty((ReasonCode.NO_IDENTIFIER_FOUND,), now, analysis)
        notices = (ReasonCode.IDENTIFIERS_TRUNCATED,) if truncated else ()
        return MessageVerificationResult(tuple(_mark_code_mismatch(items)), notices, None, now,
                                         MESSAGE_ACTION, analysis)

    def _analyze(self, text: str, items: list[MessageItem],
                 status: RegistryStatus) -> PhishingAnalysis | None:
        """Falha da análise complementar nunca derruba nem altera a verificação."""
        if self._analyzer is None:
            return None
        try:
            return self._analyzer.analyze(text, items, status.document is not None)
        except Exception as error:
            logger.error("phishing analysis failed", extra={"error_type": type(error).__name__})
            return None

    def _item(self, candidate: ExtractedIdentifier, status: RegistryStatus,
              now: datetime) -> tuple[tuple[ChannelType, str], MessageItem]:
        kind = candidate.input_type
        extra = (ReasonCode.SCHEME_ASSUMED,) if candidate.scheme_assumed else ()
        raw = f"https://{candidate.raw}" if candidate.scheme_assumed else candidate.raw
        try:
            # Carteira numa mensagem não traz a rede: com EIP-55 válido, o item fica
            # `CHAIN_ID_REQUIRED`; sem checksum, `ADDRESS_CHECKSUM_INVALID` (D-2B-7 revisada).
            identifier = normalize(kind, raw, self._parser, keccak=self._verifier.keccak)
        except NormalizationError as error:
            result = unable((error.reason, *extra), now)
            key = (kind, candidate.raw.lower() if kind is ChannelType.WALLET else candidate.raw)
            return key, MessageItem(kind, None, candidate.start, candidate.end, result)
        result = self._verifier.check(identifier, status, now)
        if extra:
            result = replace(result, reason_codes=result.reason_codes + extra)
        return (kind, identifier.value), MessageItem(kind, identifier.value, candidate.start,
                                                     candidate.end, result)


def _mark_code_mismatch(items: list[MessageItem]) -> list[MessageItem]:
    """`CODE_CHANNEL_MISMATCH` no código reconhecido quando um canal da mensagem não está
    entre os vinculados ao código (design §3.1). Não muda o estado."""
    channels = {(i.input_type, i.value_normalized) for i in items
                if i.input_type in _CHANNEL_TYPES and i.value_normalized is not None}
    marked = []
    for item in items:
        details = item.result.reference_code
        if item.result.state is VerificationState.RECOGNIZED and details is not None:
            bound = {(c.channel_type, c.value) for c in details.bound_channels}
            if channels - bound:
                reasons = (*item.result.reason_codes, ReasonCode.CODE_CHANNEL_MISMATCH)
                item = replace(item, result=replace(item.result, reason_codes=reasons))
        marked.append(item)
    return marked
