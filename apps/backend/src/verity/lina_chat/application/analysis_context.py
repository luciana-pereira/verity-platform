"""Contextos de análise emitidos pelo VERITY para a Lina (ADR-0027, emenda da Fase 4).

Quando a Lina conversacional está ligada, as rotas de verificação e de transação entregam aqui
a própria resposta determinística. A projeção autorizada (`domain/analysis_context.py`) fica em
memória, sob um identificador aleatório devolvido na resposta da análise. O chat só usa o
contexto por esse identificador, e o primeiro uso o prende à conversa: outra conversa não lê.

Nada é executado de novo e nada vem do navegador além do identificador.
"""

from __future__ import annotations

import logging
import secrets
import threading
from collections import OrderedDict
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any, Final

from verity.lina_chat.domain.analysis_context import ContextRejectedError, project

CONTEXT_TTL_S: Final = 1800.0
MAX_CONTEXTS: Final = 1000

_log = logging.getLogger("verity.lina_chat.analysis_context")


@dataclass
class _Entry:
    context: dict[str, Any]
    created: float
    conversation_id: str | None = None


class AnalysisContextStore:
    def __init__(self, monotonic: Callable[[], float], ttl_s: float = CONTEXT_TTL_S,
                 max_entries: int = MAX_CONTEXTS) -> None:
        self._monotonic = monotonic
        self._ttl_s = ttl_s
        self._max = max_entries
        self._items: OrderedDict[str, _Entry] = OrderedDict()
        self._lock = threading.Lock()

    def publish(self, kind: str, body: Mapping[str, Any]) -> str | None:
        """Projeta e guarda. Falha aqui nunca afeta a análise: devolve None e a rota segue."""
        try:
            context = project(kind, body)
        except ContextRejectedError as error:
            _log.info("analysis_context rejected kind=%s reason=%s", kind, error.reason)
            return None
        context_id = secrets.token_urlsafe(24)
        with self._lock:
            self._expire(self._monotonic())
            self._items[context_id] = _Entry(context, self._monotonic())
            while len(self._items) > self._max:
                self._items.popitem(last=False)
        return context_id

    def claim(self, context_id: str, conversation_id: str) -> dict[str, Any] | None:
        """O contexto, se existir, não tiver expirado e não pertencer a outra conversa."""
        with self._lock:
            self._expire(self._monotonic())
            entry = self._items.get(context_id)
            if entry is None:
                return None
            if entry.conversation_id is None:
                entry.conversation_id = conversation_id
            if entry.conversation_id != conversation_id:
                return None
            return entry.context

    def __len__(self) -> int:
        with self._lock:
            return len(self._items)

    def _expire(self, now: float) -> None:
        for key in [k for k, e in self._items.items() if now - e.created >= self._ttl_s]:
            del self._items[key]
