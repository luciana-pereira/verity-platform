"""Caso de uso da projeção local de incidentes ativos (ADR-0017).

Aplica `IncidentDeclared` e `IncidentClosed` na projeção de Trust. Não chama Incident Response
e não conhece o modelo dele: só o contrato dos eventos. Idempotência por `event_id` e a
transação com a outbox ficam com `process_once` e o despachante (infraestrutura).
"""

from verity.shared.kernel.clock import ClockPort
from verity.shared.kernel.events import EventEnvelope
from verity.trust.application.ports import ActiveIncidentStore
from verity.trust.domain.incident_projection import (
    ProjectionOutcome,
    apply_lifecycle_event,
    parse_lifecycle_event,
)


class ProjectIncidentLifecycle:
    def __init__(self, store: ActiveIncidentStore, clock: ClockPort) -> None:
        self._store = store
        self._clock = clock

    def execute(self, envelope: EventEnvelope) -> ProjectionOutcome:
        """Evento fora do contrato levanta `InvalidIncidentEventError` e não grava nada."""
        event = parse_lifecycle_event(
            event_id=envelope.event_id,
            event_type=envelope.event_type,
            event_version=envelope.event_version,
            occurred_at=envelope.occurred_at,
            payload=dict(envelope.payload),
        )
        current = self._store.get(event.incident_id)
        updated, outcome = apply_lifecycle_event(current, event, self._clock.now())
        if updated is not None:
            self._store.save(updated, current)
        return outcome
