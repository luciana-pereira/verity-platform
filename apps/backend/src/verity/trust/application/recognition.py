"""RecognitionQuery: consulta somente leitura de carteiras e contratos reconhecidos (context map;
`specs/transaction-intelligence/design.md` §7; Q-TX-5 e D-2B-7 decididas em 2026-12-06).

- Fonte única: entradas `WALLET` do registro institucional assinado, vigente e validado. Nenhuma
  lista externa, reputação, nome inferido ou modelo de IA.
- O resultado usa o vocabulário de Trust (ADR-0009). A tradução para `KNOWN`, `UNKNOWN`,
  `REVOKED` e `UNAVAILABLE` é feita pela ACL do consumidor (Transaction Intelligence).
- O rótulo só aparece com `RECOGNIZED` e é o texto assinado pela instituição na entrada.
- O endereço consultado não vai para log, evento, banco nem métrica.
"""

import logging
from dataclasses import dataclass
from datetime import datetime
from typing import Final

from verity.shared.kernel.clock import ClockPort
from verity.trust.application.registry_state import TrustRegistryState
from verity.trust.domain.model import ChannelType, NormalizedIdentifier, RegistryVersion
from verity.trust.domain.normalization import MAX_CHAIN_ID
from verity.trust.domain.policy import match_entry
from verity.trust.domain.reason_codes import ReasonCode, VerificationState

logger = logging.getLogger(__name__)

RECOGNITION_QUERY_VERSION: Final = "recognition-query-v1"


@dataclass(frozen=True)
class WalletRecognition:
    """DTO versionado da consulta (somente leitura)."""

    version: str
    chain_id: int
    state: VerificationState
    reason: ReasonCode
    registry_version: RegistryVersion | None
    checked_at: datetime
    # Texto assinado pela instituição na entrada `WALLET`; None sem reconhecimento.
    display_label: str | None = None


class RecognitionQuery:
    def __init__(self, state: TrustRegistryState, clock: ClockPort) -> None:
        self._state = state
        self._clock = clock

    def lookup(self, chain_id: int, address: bytes) -> WalletRecognition:
        """Endereço em bytes canônicos (20 bytes), como o consumidor já o decodificou: não há
        checksum a conferir. Qualquer falha resulta em `UNABLE_TO_CONFIRM`, nunca em
        reconhecimento."""
        now = self._clock.now()

        def unable(reason: ReasonCode,
                   version: RegistryVersion | None = None) -> WalletRecognition:
            return WalletRecognition(RECOGNITION_QUERY_VERSION, chain_id,
                                     VerificationState.UNABLE_TO_CONFIRM, reason, version, now)

        if isinstance(chain_id, bool) or not isinstance(chain_id, int) \
                or not 1 <= chain_id <= MAX_CHAIN_ID \
                or not isinstance(address, bytes) or len(address) != 20:
            return unable(ReasonCode.INPUT_INVALID)
        try:
            status = self._state.current()
        except Exception as error:  # defesa: o estado já converte falhas previstas
            logger.error("recognition failed", extra={"error_type": type(error).__name__})
            return unable(ReasonCode.REGISTRY_UNAVAILABLE)
        document = status.document
        if document is None:
            return unable(status.reasons[0] if status.reasons
                          else ReasonCode.REGISTRY_UNAVAILABLE)
        payload = document.payload
        version = RegistryVersion(payload.trust_epoch, payload.sequence)
        identifier = NormalizedIdentifier(ChannelType.WALLET, "0x" + address.hex(), chain_id)
        state, reason, current = match_entry(payload, identifier, now)
        return WalletRecognition(RECOGNITION_QUERY_VERSION, chain_id, state, reason, version,
                                 now, None if current is None else current.display_label)
