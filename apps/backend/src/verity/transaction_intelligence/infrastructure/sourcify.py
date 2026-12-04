"""Adaptador do Sourcify API v2 (ADR-0021), cliente de saída do ADR-0020.

Rede só pelo transporte fixado de `evm_rpc` (IP público validado e fixado, TLS com certificado e
hostname verificados, sem redirecionamento, sem proxy e com limite de resposta): este módulo
não abre conexão por conta própria.

- Destino fixo: `https://sourcify.dev/server/v2/contract/{chainId}/{address}`. O caminho é
  montado só com o chain ID e o endereço já validados; nada da resposta escolhe destino.
- Campos pedidos: só `abi` e `runtimeBytecode.onchainBytecode` (nunca `fields=all`). Os campos
  base (`match`, `creationMatch`, `runtimeMatch`, `chainId`, `address`) vêm sempre.
- Uso justo (documentação oficial): `User-Agent` com nome, versão e endereço do projeto; sem
  varredura; respostas reaproveitadas pelo cache da aplicação; espera depois de 429 ou 5xx,
  respeitando `Retry-After`, com backoff exponencial.
- Dados enviados: só rede e endereço do contrato, ambos públicos. Nada vai ao log além do
  resultado e da duração.
"""

from __future__ import annotations

import json
import logging
import re
import threading
from collections import deque
from collections.abc import Callable, Mapping
from typing import Any, Final

from verity.transaction_intelligence.application.ports import (
    AbiSourceError,
    AbiSourceFailure,
    SourceMatch,
    SourcifyContract,
)
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    CircuitBreaker,
    PinnedHttpsTransport,
    _Invalid,
    _Transient,
    monotonic_ms,
)

SOURCIFY_HOST: Final = "sourcify.dev"
ALLOWED_HOSTS: Final = frozenset({SOURCIFY_HOST})
CONTRACT_PATH: Final = "/server/v2/contract/{chain_id}/{address}?fields={fields}"
FIELDS: Final = "abi,runtimeBytecode.onchainBytecode"
USER_AGENT: Final = ("VERITY-transaction-intelligence/1.0 "
                     "(+https://github.com/luciana-pereira/verity-platform)")
MAX_CODE_BYTES: Final = 49_152  # dobro do limite do EIP-170, folga para redes compatíveis
CALLS_PER_MINUTE: Final = 30
MAX_CONCURRENT: Final = 2
BACKOFF_MIN_MS: Final = 30_000
BACKOFF_MAX_MS: Final = 300_000
_HEX = re.compile(r"0x(?:[0-9a-fA-F]{2})*")
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_DIGITS = re.compile(r"[0-9]{1,20}")
_MATCHES: Final = {m.value: m for m in SourceMatch}

HttpsGet = Callable[[str, str, Mapping[str, str], int], tuple[int, str | None, bytes]]
log = logging.getLogger("verity.transaction_intelligence.sourcify")


def _match(value: object) -> SourceMatch | None:
    if value is None:
        return None
    if not isinstance(value, str) or value not in _MATCHES:
        raise _Invalid("match")
    return _MATCHES[value]


def parse_contract(data: bytes) -> SourcifyContract:
    """Confere o formato da resposta 200. Coerência (rede, endereço, bytecode) fica na aplicação."""
    try:
        payload: Any = json.loads(data)
    except ValueError as error:
        raise _Invalid("json") from error
    if not isinstance(payload, dict):
        raise _Invalid("object")
    chain_id, address = payload.get("chainId"), payload.get("address")
    if not isinstance(chain_id, str) or not _DIGITS.fullmatch(chain_id):
        raise _Invalid("chainId")
    if not isinstance(address, str) or not _ADDRESS.fullmatch(address):
        raise _Invalid("address")
    for key in ("match", "creationMatch", "runtimeMatch"):
        if key not in payload:
            raise _Invalid(key)
    runtime = payload.get("runtimeBytecode")
    bytecode: bytes | None = None
    if runtime is not None:
        onchain = runtime.get("onchainBytecode") if isinstance(runtime, dict) else None
        if not isinstance(onchain, str) or not _HEX.fullmatch(onchain) \
                or (len(onchain) - 2) // 2 > MAX_CODE_BYTES:
            raise _Invalid("runtimeBytecode")
        bytecode = bytes.fromhex(onchain[2:])
    return SourcifyContract(
        chain_id=chain_id, address=address, match=_match(payload["match"]),
        creation_match=_match(payload["creationMatch"]),
        runtime_match=_match(payload["runtimeMatch"]),
        abi=payload.get("abi"), runtime_bytecode=bytecode)


def _retry_after_ms(value: str | None) -> int | None:
    if value is None or not value.strip().isdigit():
        return None
    return min(int(value.strip()) * 1000, BACKOFF_MAX_MS)


class SourcifyClient:
    """Implementa `ContractAbiSourcePort`. Um pedido por consulta, sem nova tentativa."""

    def __init__(self, transport: HttpsGet | None = None,
                 clock: Callable[[], int] = monotonic_ms,
                 calls_per_minute: int = CALLS_PER_MINUTE,
                 max_concurrent: int = MAX_CONCURRENT) -> None:
        self._get: HttpsGet = transport or PinnedHttpsTransport().get
        self._clock = clock
        self.breaker = CircuitBreaker(clock)
        self._backoff_until = 0
        self._backoff_ms = BACKOFF_MIN_MS
        self._calls: deque[int] = deque()
        self._per_minute = calls_per_minute
        self._slots = threading.BoundedSemaphore(max_concurrent)
        self._lock = threading.Lock()

    def fetch(self, chain_id: int, address: bytes, timeout_ms: int) -> SourcifyContract | None:
        if not 0 < chain_id < 10**20 or len(address) != 20 or timeout_ms <= 0:
            raise AbiSourceError(AbiSourceFailure.INVALID_RESPONSE)
        self._admit()
        if not self._slots.acquire(blocking=False):
            raise AbiSourceError(AbiSourceFailure.RATE_LIMITED)
        started = self._clock()
        outcome = "OK"
        try:
            return self._request(chain_id, address, timeout_ms)
        except AbiSourceError as error:
            outcome = error.failure.value
            raise
        finally:
            self._slots.release()
            log.info("sourcify_fetch chain_id=%d outcome=%s duration_ms=%d", chain_id, outcome,
                     self._clock() - started)

    def _admit(self) -> None:
        with self._lock:
            now = self._clock()
            if now < self._backoff_until:
                raise AbiSourceError(AbiSourceFailure.RATE_LIMITED)
            if not self.breaker.allows():
                raise AbiSourceError(AbiSourceFailure.CIRCUIT_OPEN)
            while self._calls and now - self._calls[0] >= 60_000:
                self._calls.popleft()
            if len(self._calls) >= self._per_minute:
                raise AbiSourceError(AbiSourceFailure.RATE_LIMITED)
            self._calls.append(now)

    def _back_off(self, retry_after: str | None) -> None:
        with self._lock:
            wait = _retry_after_ms(retry_after) or self._backoff_ms
            self._backoff_until = self._clock() + max(wait, BACKOFF_MIN_MS)
            self._backoff_ms = min(self._backoff_ms * 2, BACKOFF_MAX_MS)

    def _request(self, chain_id: int, address: bytes, timeout_ms: int) -> SourcifyContract | None:
        path = CONTRACT_PATH.format(chain_id=chain_id, address="0x" + address.hex(),
                                    fields=FIELDS)
        try:
            status, retry_after, data = self._get(SOURCIFY_HOST, path,
                                                  {"User-Agent": USER_AGENT}, timeout_ms)
        except _Transient as error:
            self.breaker.failure()
            failure = (AbiSourceFailure.TIMEOUT if "imeout" in str(error)
                       else AbiSourceFailure.UNAVAILABLE)
            raise AbiSourceError(failure) from error
        except _Invalid as error:
            self.breaker.failure()
            raise AbiSourceError(AbiSourceFailure.INVALID_RESPONSE) from error
        if status == 429:
            self._back_off(retry_after)
            raise AbiSourceError(AbiSourceFailure.RATE_LIMITED)
        if status >= 500:
            self._back_off(retry_after)
            self.breaker.failure()
            raise AbiSourceError(AbiSourceFailure.UNAVAILABLE)
        if status == 404:
            self.breaker.success()
            return None
        if status != 200:  # 3xx não é seguido; 400 (rede não suportada) e outros: inválido
            self.breaker.failure()
            raise AbiSourceError(AbiSourceFailure.INVALID_RESPONSE)
        try:
            contract = parse_contract(data)
        except _Invalid as error:
            self.breaker.failure()
            raise AbiSourceError(AbiSourceFailure.INVALID_RESPONSE) from error
        self.breaker.success()
        with self._lock:
            self._backoff_ms = BACKOFF_MIN_MS
        return contract
