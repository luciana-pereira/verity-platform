"""Caso de uso do resumo explicativo opcional por IA (ADR-0008 e ADR-0020, emendas de 2026-12-04).

Etapa separada e posterior à verificação: recebe só os códigos já calculados, nunca altera o
resultado e falha de forma isolada. O provedor fica atrás de `EvidenceSummaryPort`; esta camada
não abre rede nem conhece o provedor concreto.

Tempo: o provedor recebe no máximo `PROVIDER_TIMEOUT_S` (2 s) e a operação inteira tem prazo
absoluto de `ABSOLUTE_DEADLINE_S` (2,5 s), contando a validação. Sem nova tentativa. Passado o
prazo, o resultado é descartado e a chamada em andamento fica isolada na thread de trabalho
(o adaptador também para em 2 s).
"""

from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict, deque
from collections.abc import Callable
from concurrent.futures import Future, ThreadPoolExecutor
from concurrent.futures import TimeoutError as FutureTimeoutError
from dataclasses import dataclass
from enum import StrEnum
from typing import Final

from verity.trust.application.ports import (
    EvidenceSummaryPort,
    ProviderFailure,
    SummaryPrompt,
    SummaryProviderError,
)
from verity.trust.domain.evidence_summary import (
    EvidenceCodes,
    EvidenceSummary,
    SummaryRejectedError,
    validate_summary,
)

PROVIDER_TIMEOUT_S: Final = 2.0
ABSOLUTE_DEADLINE_S: Final = 2.5
PROMPT_VERSION: Final = "lina-evidence-summary-v1"
# Proteção do Free Tier e do próprio serviço: chamadas ao provedor por minuto, no processo
# inteiro (o rate limit por cliente fica no middleware), e chamadas simultâneas.
PROVIDER_CALLS_PER_MINUTE: Final = 10
MAX_CONCURRENT_CALLS: Final = 2
CACHE_MAX_ENTRIES: Final = 256

SYSTEM_INSTRUCTION: Final = (
    "Você reescreve, em português do Brasil e em linguagem simples, um resultado que a VERITY "
    "já calculou de forma determinística. Você não decide nada e não muda o resultado.\n"
    "Regras obrigatórias:\n"
    "1. Use só os códigos recebidos. Não invente motivos, fatos, números, nomes, links nem "
    "exemplos.\n"
    "2. O campo status é o estado calculado. RECOGNIZED: diga que o identificador foi "
    "reconhecido no registro assinado. NOT_RECOGNIZED: diga que não foi reconhecido no registro "
    "assinado, sem afirmar fraude ou golpe. UNABLE_TO_CONFIRM: diga que não foi possível "
    "confirmar, sem dizer se é ou não reconhecido.\n"
    "3. Não recomende ações, não dê instruções, não peça dados e não use as palavras oficial, "
    "seguro, garantido, verificado, legítimo, fraude ou golpe.\n"
    "4. Não escreva os códigos no texto, não use números, links, endereços, e-mails nem "
    "formatação.\n"
    "5. Responda só com JSON, neste formato exato: {\"language\": <igual ao recebido>, "
    "\"status\": <igual ao recebido>, \"overview\": <uma ou duas frases, até 400 caracteres>, "
    "\"points\": [{\"code\": <um código recebido>, \"text\": <uma frase sobre esse código, até "
    "280 caracteres>}]}. Inclua exatamente um item em points para cada código de reason_codes e "
    "de signals, sem repetir."
)


class SummaryOutcome(StrEnum):
    OK = "OK"
    DISABLED = "DISABLED"
    MISCONFIGURED = "MISCONFIGURED"
    CIRCUIT_OPEN = "CIRCUIT_OPEN"
    RATE_LIMITED = "RATE_LIMITED"
    BUSY = "BUSY"
    TIMEOUT = "TIMEOUT"
    AUTH_FAILED = "AUTH_FAILED"
    MODEL_UNAVAILABLE = "MODEL_UNAVAILABLE"
    QUOTA_EXCEEDED = "QUOTA_EXCEEDED"
    PROVIDER_UNAVAILABLE = "PROVIDER_UNAVAILABLE"
    INVALID_RESPONSE = "INVALID_RESPONSE"
    REJECTED_OUTPUT = "REJECTED_OUTPUT"


@dataclass(frozen=True)
class SummaryResult:
    outcome: SummaryOutcome
    summary: EvidenceSummary | None = None
    cached: bool = False


def build_prompt(codes: EvidenceCodes) -> SummaryPrompt:
    payload = json.dumps(codes.payload(), sort_keys=True, separators=(",", ":"))
    return SummaryPrompt(SYSTEM_INSTRUCTION, payload, PROMPT_VERSION)


def cache_key(codes: EvidenceCodes, model: str, prompt_version: str = PROMPT_VERSION) -> str:
    """Códigos, idioma, versão do prompt e modelo: mudar qualquer um invalida a entrada."""
    material = json.dumps({"codes": codes.payload(), "language": codes.language.value,
                           "prompt_version": prompt_version, "model": model},
                          sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(material.encode("utf-8")).hexdigest()


class SummaryCache:
    """Só em memória, com TTL e limite de entradas. Guarda apenas resumos já validados."""

    def __init__(self, ttl_s: float, monotonic: Callable[[], float],
                 max_entries: int = CACHE_MAX_ENTRIES) -> None:
        self._ttl_s = ttl_s
        self._monotonic = monotonic
        self._max = max_entries
        self._items: OrderedDict[str, tuple[float, EvidenceSummary]] = OrderedDict()
        self._lock = threading.Lock()

    def get(self, key: str) -> EvidenceSummary | None:
        with self._lock:
            item = self._items.get(key)
            if item is None:
                return None
            if self._monotonic() >= item[0]:
                del self._items[key]
                return None
            return item[1]

    def put(self, key: str, summary: EvidenceSummary) -> None:
        if self._ttl_s <= 0:
            return
        with self._lock:
            self._items[key] = (self._monotonic() + self._ttl_s, summary)
            self._items.move_to_end(key)
            while len(self._items) > self._max:
                self._items.popitem(last=False)


class _Breaker:
    """Abre depois de falhas do provedor; credencial e modelo inválidos abrem por mais tempo."""

    LONG_OPEN_S: Final = 300.0
    QUOTA_OPEN_S: Final = 60.0
    SHORT_OPEN_S: Final = 30.0
    THRESHOLD: Final = 3

    def __init__(self, monotonic: Callable[[], float]) -> None:
        self._monotonic = monotonic
        self._failures = 0
        self._open_until = 0.0
        self._lock = threading.Lock()

    def allows(self) -> bool:
        with self._lock:
            return self._monotonic() >= self._open_until

    def success(self) -> None:
        with self._lock:
            self._failures = 0

    def failure(self, outcome: SummaryOutcome) -> None:
        with self._lock:
            now = self._monotonic()
            if outcome in {SummaryOutcome.AUTH_FAILED, SummaryOutcome.MODEL_UNAVAILABLE}:
                self._open_until = now + self.LONG_OPEN_S
            elif outcome is SummaryOutcome.QUOTA_EXCEEDED:
                self._open_until = now + self.QUOTA_OPEN_S
            else:
                self._failures += 1
                if self._failures >= self.THRESHOLD:
                    self._open_until = now + self.SHORT_OPEN_S
                    self._failures = 0


class _CallBudget:
    def __init__(self, per_minute: int, monotonic: Callable[[], float]) -> None:
        self._per_minute = per_minute
        self._monotonic = monotonic
        self._calls: deque[float] = deque()
        self._lock = threading.Lock()

    def take(self) -> bool:
        with self._lock:
            now = self._monotonic()
            while self._calls and now - self._calls[0] >= 60.0:
                self._calls.popleft()
            if len(self._calls) >= self._per_minute:
                return False
            self._calls.append(now)
            return True


# ADR-0027: a Lina conversacional reaproveita os mesmos controles do provedor (breaker e
# orçamento de chamadas), com instâncias próprias, pelo caso de uso público desta camada.
ProviderBreaker = _Breaker
ProviderCallBudget = _CallBudget


_FAILURE_OUTCOME: Final = {
    ProviderFailure.AUTH_FAILED: SummaryOutcome.AUTH_FAILED,
    ProviderFailure.MODEL_UNAVAILABLE: SummaryOutcome.MODEL_UNAVAILABLE,
    ProviderFailure.QUOTA_EXCEEDED: SummaryOutcome.QUOTA_EXCEEDED,
    ProviderFailure.PROVIDER_UNAVAILABLE: SummaryOutcome.PROVIDER_UNAVAILABLE,
    ProviderFailure.TIMEOUT: SummaryOutcome.TIMEOUT,
    ProviderFailure.INVALID_RESPONSE: SummaryOutcome.INVALID_RESPONSE,
}

FAILURE_OUTCOME: Final = _FAILURE_OUTCOME

_log = logging.getLogger("verity.trust.evidence_summary")


class SummarizeEvidence:
    """Gera o resumo opcional. Sem provedor configurado, responde DISABLED ou MISCONFIGURED."""

    def __init__(self, provider: EvidenceSummaryPort | None, *, model: str | None = None,
                 unavailable: SummaryOutcome = SummaryOutcome.DISABLED,
                 cache_ttl_s: float = 600, provider_timeout_s: float = PROVIDER_TIMEOUT_S,
                 deadline_s: float = ABSOLUTE_DEADLINE_S,
                 monotonic: Callable[[], float] = time.monotonic,
                 calls_per_minute: int = PROVIDER_CALLS_PER_MINUTE,
                 max_concurrent: int = MAX_CONCURRENT_CALLS) -> None:
        if provider is not None and not model:
            raise ValueError("model is required when a provider is configured")
        self._provider = provider
        self._model = model or ""
        self._unavailable = unavailable
        self._timeout_s = min(provider_timeout_s, PROVIDER_TIMEOUT_S)
        self._deadline_s = min(deadline_s, ABSOLUTE_DEADLINE_S)
        self._monotonic = monotonic
        self._cache = SummaryCache(cache_ttl_s, monotonic)
        self._breaker = _Breaker(monotonic)
        self._budget = _CallBudget(calls_per_minute, monotonic)
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._executor = (None if provider is None else ThreadPoolExecutor(
            max_workers=max_concurrent, thread_name_prefix="evidence-summary"))

    @property
    def enabled(self) -> bool:
        return self._provider is not None

    def close(self) -> None:
        if self._executor is not None:
            self._executor.shutdown(wait=False, cancel_futures=True)

    def execute(self, codes: EvidenceCodes) -> SummaryResult:
        started = self._monotonic()
        result = self._run(codes, started)
        # Log só com códigos fixos e duração: nunca chave, prompt, payload ou resposta.
        _log.info("evidence_summary outcome=%s cached=%s duration_ms=%d", result.outcome.value,
                  result.cached, int((self._monotonic() - started) * 1000))
        return result

    def _run(self, codes: EvidenceCodes, started: float) -> SummaryResult:
        if self._provider is None or self._executor is None:
            return SummaryResult(self._unavailable)
        key = cache_key(codes, self._model)
        hit = self._cache.get(key)
        if hit is not None:
            return SummaryResult(SummaryOutcome.OK, hit, cached=True)
        if not self._breaker.allows():
            return SummaryResult(SummaryOutcome.CIRCUIT_OPEN)
        if not self._budget.take():
            return SummaryResult(SummaryOutcome.RATE_LIMITED)
        if not self._slots.acquire(blocking=False):
            return SummaryResult(SummaryOutcome.BUSY)
        provider, timeout_s = self._provider, self._timeout_s
        try:
            future: Future[str] = self._executor.submit(provider.generate, build_prompt(codes),
                                                        timeout_s)
        except RuntimeError:  # executor encerrado
            self._slots.release()
            return SummaryResult(SummaryOutcome.PROVIDER_UNAVAILABLE)
        future.add_done_callback(lambda _done: self._slots.release())
        remaining = self._deadline_s - (self._monotonic() - started)
        try:
            raw = future.result(timeout=max(remaining, 0.0))
        except FutureTimeoutError:
            future.cancel()
            return self._fail(SummaryOutcome.TIMEOUT)
        except SummaryProviderError as error:
            return self._fail(_FAILURE_OUTCOME[error.failure])
        except Exception:  # qualquer falha inesperada do adaptador fica isolada aqui
            return self._fail(SummaryOutcome.PROVIDER_UNAVAILABLE)
        try:
            summary = validate_summary(raw, codes)
        except SummaryRejectedError as error:
            _log.info("evidence_summary rejected reason=%s", error.reason)
            self._breaker.success()  # o provedor respondeu; a saída é que não serve
            return SummaryResult(SummaryOutcome.REJECTED_OUTPUT)
        if self._monotonic() - started > self._deadline_s:
            return SummaryResult(SummaryOutcome.TIMEOUT)
        self._breaker.success()
        self._cache.put(key, summary)
        return SummaryResult(SummaryOutcome.OK, summary)

    def _fail(self, outcome: SummaryOutcome) -> SummaryResult:
        self._breaker.failure(outcome)
        return SummaryResult(outcome)
