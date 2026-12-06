"""VerificationPolicy (specs/trust-verification/design.md §7; I-TR-06 a I-TR-08).

Função pura. `RECOGNIZED` só com documento aceito e entrada `ACTIVE` vigente com
igualdade exata do valor normalizado e do tipo.
"""

from datetime import datetime
from typing import Final

from verity.trust.domain.model import (
    AcceptedDocument,
    BoundChannel,
    ChannelType,
    EntryStatus,
    NormalizedIdentifier,
    ReferenceCodeDetails,
    RegistryEntry,
    RegistryPayload,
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


# D-2B-12: texto final aprovado. I-TR-18: o código não autentica a mensagem.
CODE_RECOGNIZED_ACTION: Final = (
    "Este código está no registro oficial, mas isso não prova que a mensagem é autêntica: "
    "qualquer pessoa pode copiar um código. Veja se a mensagem chegou por um dos canais "
    "listados. Antes de agir, confirme por um canal oficial que você encontrou de forma "
    "independente, sem usar links, telefones ou respostas da própria mensagem."
)


# D-2B-12: textos finais aprovados. A mensagem nunca recebe estado (I-TR-17).
MESSAGE_ACTION: Final = (
    "Cada resultado vale só para o item indicado, não para a mensagem inteira. Mesmo que "
    "algum item seja reconhecido, não clique em links nem responda à mensagem. Confirme o "
    "pedido por um canal oficial que você encontrou de forma independente."
)
NO_IDENTIFIER_ACTION: Final = (
    "Não encontramos nesta mensagem nenhum item que possa ser verificado. Isso não diz se "
    "a mensagem é confiável ou não. Não clique em links nem responda à mensagem; confirme "
    "por um canal oficial que você encontrou de forma independente."
)


def build_result(state: VerificationState, reasons: tuple[ReasonCode, ...],
                 version: RegistryVersion | None, now: datetime) -> VerificationResult:
    return VerificationResult(state, reasons, version, now, NEXT_SAFE_ACTION[state])


def unable(reasons: tuple[ReasonCode, ...], now: datetime,
           version: RegistryVersion | None = None) -> VerificationResult:
    return build_result(VerificationState.UNABLE_TO_CONFIRM, reasons, version, now)


def _is_current(entry: RegistryEntry, now: datetime) -> bool:
    return entry.status is EntryStatus.ACTIVE and entry.not_before <= now < entry.expires_at


def match_entry(payload: RegistryPayload, identifier: NormalizedIdentifier, now: datetime,
                ) -> tuple[VerificationState, ReasonCode, RegistryEntry | None]:
    """Igualdade exata de tipo, valor normalizado e, para WALLET, rede. Devolve a entrada
    vigente quando há reconhecimento."""
    matches = [e for e in payload.entries
               if e.channel_type is identifier.channel_type
               and e.normalized_value == identifier.value
               and e.chain_id == identifier.chain_id]
    return _match_state(matches, now)


def _match_state(matches: list[RegistryEntry], now: datetime,
                 ) -> tuple[VerificationState, ReasonCode, RegistryEntry | None]:
    current = next((e for e in matches if _is_current(e, now)), None)
    if current is not None:
        return VerificationState.RECOGNIZED, ReasonCode.EXACT_MATCH, current
    if not matches:
        return VerificationState.NOT_RECOGNIZED, ReasonCode.NO_MATCH, None
    # Entrada presente mas revogada ou fora da vigência individual (Q-TR-1).
    if any(e.status is EntryStatus.REVOKED for e in matches):
        reason = ReasonCode.CHANNEL_REVOKED
    elif any(now >= e.expires_at for e in matches):
        reason = ReasonCode.ENTRY_EXPIRED
    else:
        reason = ReasonCode.ENTRY_NOT_YET_VALID
    return VerificationState.NOT_RECOGNIZED, reason, None


def _code_details(code: RegistryEntry, entries: tuple[RegistryEntry, ...],
                  now: datetime) -> ReferenceCodeDetails:
    by_id = {entry.entry_id: entry for entry in entries}
    channels = []
    for entry_id in code.bound_channels:
        bound = by_id[entry_id]  # existência garantida pelo passo 12
        state, reason, _ = _match_state([bound], now)
        channels.append(BoundChannel(bound.channel_type, bound.normalized_value,
                                     bound.display_label, state, reason))
    return ReferenceCodeDetails(code.display_label, tuple(channels))


def decide(document: AcceptedDocument, identifier: NormalizedIdentifier,
           now: datetime) -> VerificationResult:
    payload = document.payload
    version = RegistryVersion(payload.trust_epoch, payload.sequence)
    state, reason, current = match_entry(payload, identifier, now)
    if current is not None and current.channel_type is ChannelType.INSTITUTION_REFERENCE_CODE:
        return VerificationResult(state, (reason,), version, now, CODE_RECOGNIZED_ACTION,
                                  _code_details(current, payload.entries, now))
    return build_result(state, (reason,), version, now)
