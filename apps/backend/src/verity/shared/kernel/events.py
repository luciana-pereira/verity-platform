"""Envelope de eventos de integração (ADR-0015, nota do Lote 7; CN-32).

Somente os eventos de integração do Context Map podem ser publicados. Fatos locais
(auditoria, timeline) e contadores não passam por aqui.
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from trust_core import canonicalize

INTEGRATION_EVENT_TYPES: frozenset[str] = frozenset(
    {
        "RegistryPublished",
        "ChannelRevoked",
        "SigningKeyRevoked",
        "SigningKeyRotated",
        "RollbackDetected",
        "SecurityFindingRecorded",
        "FindingRemediated",
        "IncidentDeclared",
        "IncidentClosed",
    }
)

# Eventos não carregam segredos, tokens, chaves nem conteúdo de mensagens (Context Map).
FORBIDDEN_PAYLOAD_KEYS: frozenset[str] = frozenset(
    {"password", "token", "secret", "private_key", "api_key", "authorization", "cookie",
     "session", "message_text", "raw_identifier"}
)


class EventValidationError(ValueError):
    pass


@dataclass(frozen=True)
class EventEnvelope:
    event_id: str
    event_type: str
    event_version: int
    occurred_at: str
    payload: Mapping[str, object] = field(default_factory=dict)
    correlation_id: str | None = None


def _forbidden_keys(value: object) -> set[str]:
    found: set[str] = set()
    if isinstance(value, Mapping):
        for key, item in value.items():
            if str(key).lower() in FORBIDDEN_PAYLOAD_KEYS:
                found.add(str(key))
            found |= _forbidden_keys(item)
    elif isinstance(value, list | tuple):
        for item in value:
            found |= _forbidden_keys(item)
    return found


def _has_float(value: object) -> bool:
    if isinstance(value, float):
        return True
    if isinstance(value, Mapping):
        return any(_has_float(item) for item in value.values())
    if isinstance(value, list | tuple):
        return any(_has_float(item) for item in value)
    return False


def integration_event(
    *,
    event_id: str,
    event_type: str,
    event_version: int,
    occurred_at: str,
    payload: Mapping[str, object],
    correlation_id: str | None = None,
) -> EventEnvelope:
    if event_type not in INTEGRATION_EVENT_TYPES:
        raise EventValidationError(f"{event_type} is not an integration event (CN-32)")
    if event_version < 1:
        raise EventValidationError("event_version must be >= 1")
    forbidden = _forbidden_keys(payload)
    if forbidden:
        raise EventValidationError(f"payload contains forbidden keys: {sorted(forbidden)}")
    # Política de payload: sem float (valores exatos viajam como inteiro ou string).
    if _has_float(payload):
        raise EventValidationError("payload must not contain float values")
    canonicalize(dict(payload))  # rejeita tipos fora do modelo JSON e inteiros inseguros
    return EventEnvelope(
        event_id=event_id,
        event_type=event_type,
        event_version=event_version,
        occurred_at=occurred_at,
        payload=MappingProxyType(dict(payload)),
        correlation_id=correlation_id,
    )
