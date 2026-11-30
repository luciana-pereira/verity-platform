"""Sinais `LOOKALIKE_SUSPECTED` e `MIXED_SCRIPT` (ADR-0010; D-2B-4, D-2B-5).

Sinais adicionais: nunca mudam o estado, não são emitidos para `RECOGNIZED` e não
afirmam fraude. Ausência de sinal não indica segurança. A resposta não revela qual
entrada do registro é parecida (T-19).
"""

from dataclasses import dataclass

from verity.trust.domain.model import (
    HOST_TYPES,
    AcceptedDocument,
    ChannelType,
    EntryStatus,
    NormalizedIdentifier,
)
from verity.trust.domain.ports import UnicodeSecurityPort, UrlParserPort
from verity.trust.domain.reason_codes import ReasonCode, VerificationState


def host_of(channel_type: ChannelType, value: str) -> str | None:
    """Host em A-label de um valor normalizado de URL_ORIGIN, DOMAIN ou EMAIL."""
    if channel_type is ChannelType.URL_ORIGIN:
        return value.removeprefix("https://").split(":", 1)[0]
    if channel_type is ChannelType.DOMAIN:
        return value
    if channel_type is ChannelType.EMAIL:
        return value.rpartition("@")[2]
    return None


@dataclass(frozen=True)
class HostIndex:
    """Hosts de entradas ACTIVE do documento aceito e seus skeletons. Um por documento."""

    document_hash: str
    hosts: frozenset[str]
    skeletons: frozenset[str]


def build_host_index(document: AcceptedDocument, parser: UrlParserPort,
                     unicode: UnicodeSecurityPort) -> HostIndex:
    hosts = frozenset(
        host for entry in document.payload.entries
        if entry.channel_type in HOST_TYPES and entry.status is EntryStatus.ACTIVE
        and (host := host_of(entry.channel_type, entry.normalized_value)) is not None
    )
    skeletons = frozenset(unicode.skeleton(parser.to_unicode(host)) for host in hosts)
    return HostIndex(document.document_hash, hosts, skeletons)


def unicode_signals(identifier: NormalizedIdentifier, state: VerificationState,
                    index: HostIndex | None, parser: UrlParserPort,
                    unicode: UnicodeSecurityPort) -> tuple[ReasonCode, ...]:
    if state is VerificationState.RECOGNIZED:
        return ()
    host = host_of(identifier.channel_type, identifier.value)
    if host is None:
        return ()
    display = parser.to_unicode(host)
    signals: list[ReasonCode] = []
    if index is not None and host not in index.hosts \
            and unicode.skeleton(display) in index.skeletons:
        signals.append(ReasonCode.LOOKALIKE_SUSPECTED)
    if not all(unicode.is_highly_restrictive(label) for label in display.split(".")):
        signals.append(ReasonCode.MIXED_SCRIPT)
    return tuple(signals)
