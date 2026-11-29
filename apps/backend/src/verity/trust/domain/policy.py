"""VerificationPolicy (specs/trust-verification/design.md §7; I-TR-06 a I-TR-08).

Função pura. `RECOGNIZED` só com documento aceito e entrada `ACTIVE` vigente com
igualdade exata do valor normalizado e do tipo.
"""

from datetime import datetime
from typing import Final

from verity.trust.domain.model import (
    AcceptedDocument,
    EntryStatus,
    NormalizedIdentifier,
    RegistryVersion,
    VerificationResult,
)
from verity.trust.domain.reason_codes import ReasonCode, VerificationState

# Textos sem afirmar fraude (I-TR-08) e com confirmação independente (FR-TR-06).
NEXT_SAFE_ACTION: Final = {
    VerificationState.RECOGNIZED:
        "O canal consta do registro vigente. Mesmo assim, nunca informe senhas ou códigos "
        "de acesso.",
    VerificationState.NOT_RECOGNIZED:
        "O canal não consta do registro vigente. Antes de agir, confirme pelo canal oficial "
        "obtido de forma independente.",
    VerificationState.UNABLE_TO_CONFIRM:
        "Não foi possível confirmar agora. Não aja com base nesta comunicação até confirmar "
        "pelo canal oficial obtido de forma independente.",
}


def build_result(state: VerificationState, reasons: tuple[ReasonCode, ...],
                 version: RegistryVersion | None, now: datetime) -> VerificationResult:
    return VerificationResult(state, reasons, version, now, NEXT_SAFE_ACTION[state])


def unable(reasons: tuple[ReasonCode, ...], now: datetime,
           version: RegistryVersion | None = None) -> VerificationResult:
    return build_result(VerificationState.UNABLE_TO_CONFIRM, reasons, version, now)


def decide(document: AcceptedDocument, identifier: NormalizedIdentifier,
           now: datetime) -> VerificationResult:
    payload = document.payload
    version = RegistryVersion(payload.trust_epoch, payload.sequence)
    matches = [e for e in payload.entries
               if e.channel_type is identifier.channel_type
               and e.normalized_value == identifier.value]
    if any(e.status is EntryStatus.ACTIVE and e.not_before <= now < e.expires_at
           for e in matches):
        return build_result(VerificationState.RECOGNIZED, (ReasonCode.EXACT_MATCH,), version, now)
    if not matches:
        return build_result(VerificationState.NOT_RECOGNIZED, (ReasonCode.NO_MATCH,), version, now)
    # Entrada presente mas revogada ou fora da vigência individual (Q-TR-1).
    if any(e.status is EntryStatus.REVOKED for e in matches):
        reason = ReasonCode.CHANNEL_REVOKED
    elif any(now >= e.expires_at for e in matches):
        reason = ReasonCode.ENTRY_EXPIRED
    else:
        reason = ReasonCode.ENTRY_NOT_YET_VALID
    return build_result(VerificationState.NOT_RECOGNIZED, (reason,), version, now)
