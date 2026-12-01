"""Rate limiting em memória, por janela deslizante (P-TR-11, SC-15).

**Instância única.** O estado vive no processo: com mais de uma instância do backend, cada uma
teria o seu próprio contador e o limite efetivo seria multiplicado. O projeto roda com uma
instância (ADR-0004, ADR-0018); um limite compartilhado exigiria armazenamento adicional.
"""

import math
import threading
from collections import OrderedDict, deque
from dataclasses import dataclass

from verity.shared.kernel.clock import ClockPort


@dataclass(frozen=True)
class RateLimitDecision:
    allowed: bool
    retry_after_seconds: int  # 0 quando permitido; senão, segundos até liberar uma vaga
    limit: int
    remaining: int


class SlidingWindowRateLimiter:
    """Permite até `limit` eventos por chave em qualquer janela de `window_seconds`.

    Eventos recusados não são registrados, então quem insiste não prolonga o próprio bloqueio.
    O número de chaves é limitado: acima de `max_keys`, as menos recentes são descartadas,
    para que um volume de origens diferentes não esgote a memória.
    """

    def __init__(self, clock: ClockPort, limit: int, window_seconds: int = 60,
                 max_keys: int = 10_000) -> None:
        if limit < 1 or window_seconds < 1 or max_keys < 1:
            raise ValueError("limit, window_seconds and max_keys must be positive")
        self._clock = clock
        self._limit = limit
        self._window = float(window_seconds)
        self._max_keys = max_keys
        self._hits: OrderedDict[str, deque[float]] = OrderedDict()
        self._lock = threading.Lock()

    @property
    def limit(self) -> int:
        return self._limit

    def check(self, key: str) -> RateLimitDecision:
        now = self._clock.now().timestamp()
        with self._lock:
            hits = self._hits.pop(key, None) or deque()
            while hits and hits[0] <= now - self._window:
                hits.popleft()
            if len(hits) >= self._limit:
                retry = max(1, math.ceil(hits[0] + self._window - now))
                decision = RateLimitDecision(False, retry, self._limit, 0)
            else:
                hits.append(now)
                decision = RateLimitDecision(True, 0, self._limit, self._limit - len(hits))
            self._hits[key] = hits  # reinsere no fim: a ordem do dicionário é a da atividade
            while len(self._hits) > self._max_keys:
                self._hits.popitem(last=False)
            return decision

    def tracked_keys(self) -> int:
        with self._lock:
            return len(self._hits)
