"""Laço periódico do despachante da outbox (ADR-0015): uma thread por processo.

O executor recebe um despachante já construído. Como `OutboxDispatcher` recusa nascer sem
handler para cada tipo do seu escopo, não é possível iniciar o laço com um tipo obrigatório
sem consumidor. Instância única: com várias instâncias, a idempotência por `event_id` e a
transação do handler evitam efeito duplicado, mas o intervalo e a carga não são coordenados.
"""

import logging
import threading
from typing import Protocol

logger = logging.getLogger(__name__)


class _Dispatcher(Protocol):
    def dispatch_pending(self, limit: int = 100) -> object: ...


class OutboxRunner:
    def __init__(self, dispatcher: _Dispatcher, interval_seconds: float) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval must be positive")
        self._dispatcher = dispatcher
        self._interval = interval_seconds
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.running:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._loop, name="outbox-dispatcher", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 10.0) -> None:
        self._stop.set()
        thread, self._thread = self._thread, None
        if thread is not None:
            thread.join(timeout)

    def _loop(self) -> None:
        while True:
            try:
                self._dispatcher.dispatch_pending()
            except Exception:  # um ciclo com erro não derruba o laço; o evento segue pendente
                logger.exception("outbox dispatch cycle failed")
            if self._stop.wait(self._interval):
                return
