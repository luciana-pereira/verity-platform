"""Adaptadores de leitura EVM para redes públicas (ADR-0020; ADR-0005, emenda D3).

Um adaptador independente por rede, cada um com RPC primário e opcionalmente secundário:
- destino só por configuração do backend, HTTPS na porta 443, host em allowlist
  (`EVM_RPC_ALLOWED_HOSTS`), sem credenciais na URL de usuário e sem proxy do ambiente;
- todos os endereços resolvidos precisam ser públicos; a conexão vai ao endereço validado, com SNI
  e certificado do nome original (sem nova resolução: impede DNS rebinding);
- sem redirecionamento, limite de tamanho da resposta e timeout por pedido dentro de um prazo
  total por consulta;
- `eth_chainId` conferido antes de ler e de novo a cada `CHAIN_ID_TTL_SECONDS`;
- no máximo uma nova tentativa (no secundário, se houver) e circuit breaker por endpoint;
- só métodos de leitura em allowlist. Envio, assinatura e simulação não existem aqui;
- Blockchain Reader (ADR-0026): taxas, cabeçalho do bloco e consistência entre transação, receipt
  e bloco; limite de chamadas de saída por endpoint; só redes em `EVM_RPC_ENABLED_CHAINS` leem.

A URL configurada pode conter chave do provedor: ela nunca é registrada, devolvida nem repetida em
mensagem de erro. Só o papel (`PRIMARY` ou `SECONDARY`) aparece fora deste módulo.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import time
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from enum import StrEnum
from typing import Any
from urllib.parse import urlsplit, urlunsplit

from verity.transaction_intelligence.application.chain_types import (
    ChainRead,
    ChainReadError,
    ContractState,
    EndpointRole,
    OnChainBlock,
    OnChainReceipt,
    OnChainTransaction,
    ReadAvailability,
    ReadConfiguration,
    ReadFailure,
)
from verity.transaction_intelligence.domain.events import RawLog
from verity.transaction_intelligence.domain.networks import (
    DEFAULT_ENABLED_CHAIN_IDS,
    PUBLIC_NETWORKS,
    Network,
)

log = logging.getLogger("verity.transaction_intelligence.evm_rpc")

READ_METHODS = frozenset({
    "eth_chainId", "eth_blockNumber", "eth_getTransactionByHash", "eth_getTransactionReceipt",
    "eth_getCode",
    # ADR-0021 (proxies EIP-1967): leitura de armazenamento, permitida pela emenda D3, item 4.
    "eth_getStorageAt",
    # ADR-0026: cabeçalho do bloco da transação, sempre com `false` (sem transações completas).
    "eth_getBlockByNumber",
})
MAX_STORAGE_SLOTS = 3
# Tempos em milissegundos inteiros (o contexto não usa ponto flutuante).
REQUEST_TIMEOUT_MS = 2500  # ADR-0020: 2 a 3 s por fonte
LOOKUP_DEADLINE_MS = 7500  # ADR-0020: prazo global da API
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
CHAIN_ID_TTL_MS = 300_000
BREAKER_THRESHOLD = 3
BREAKER_COOLDOWN_MS = 30_000
# ADR-0026: limite de saída por endpoint (token bucket). Uma consulta usa até 6 chamadas; a rajada
# cobre 5 consultas seguidas e a reposição é de 10 chamadas por segundo. Protege a cota do
# provedor; não substitui o limite por cliente da API.
OUTBOUND_BURST = 30
OUTBOUND_REFILL_MS = 100
# Maior timestamp que cabe numa data (31/12/9999); acima disso o bloco é inválido.
MAX_BLOCK_TIMESTAMP = 253_402_300_799

Clock = Callable[[], int]  # milissegundos monotônicos


def monotonic_ms() -> int:
    return time.monotonic_ns() // 1_000_000
USER_AGENT = "verity-evm-reader/1"

_HEX_QUANTITY = re.compile(r"0x(0|[1-9a-f][0-9a-f]*)")
_HEX_DATA = re.compile(r"0x([0-9a-f]{2})*")
_ADDRESS = re.compile(r"0x[0-9a-f]{40}")
_HASH = re.compile(r"0x[0-9a-f]{64}")


class EndpointConfigError(ValueError):
    """Configuração inválida. A mensagem cita a variável, nunca o valor."""


class _Transient(Exception):  # noqa: N818 - sinal interno de falha retentável
    pass


class _Invalid(Exception):  # noqa: N818 - resposta fora do formato
    pass


class _RateLimited(_Transient):
    """Limite local de saída esgotado: nenhuma chamada saiu e o breaker não conta falha."""


# ---------------------------------------------------------------- endpoints e transporte


@dataclass(frozen=True)
class Endpoint:
    host: str
    path: str  # inclui a query; pode conter a chave do provedor
    role: EndpointRole


def parse_endpoint(url: str, allowed_hosts: frozenset[str], role: EndpointRole,
                   variable: str) -> Endpoint:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    if (parts.scheme != "https" or not host or host not in allowed_hosts
            or parts.username or parts.password or parts.port not in (None, 443)
            or parts.fragment):
        raise EndpointConfigError(
            f"{variable} must be an https URL on port 443 whose host is in EVM_RPC_ALLOWED_HOSTS")
    return Endpoint(host, urlunsplit(("", "", parts.path or "/", parts.query, "")), role)


def is_public_address(value: str) -> bool:
    """Mesmo critério do cliente de saída regulatório (ADR-0020)."""
    try:
        address = ipaddress.ip_address(value)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv6Address) and address.ipv4_mapped is not None:
        address = address.ipv4_mapped
    return address.is_global and not address.is_multicast


Resolver = Callable[[str, int], list[str]]


def system_resolver(host: str, port: int) -> list[str]:
    try:
        infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError as error:
        raise _Transient("resolution") from error
    return sorted({str(info[4][0]) for info in infos})


# Transporte: (endpoint, corpo, timeout em ms) -> (status HTTP, corpo). Os testes injetam um RPC
# simulado; em produção é `PinnedHttpsTransport.post`.
PostTransport = Callable[[Endpoint, bytes, int], tuple[int, bytes]]


def tls_context(cafile: str | None = None) -> ssl.SSLContext:
    """Contexto TLS do cliente RPC: certificado e nome do servidor sempre verificados.

    Cadeia validada contra o repositório de CAs do sistema (ou só `cafile`, usado nos testes),
    `CERT_REQUIRED`, conferência do hostname e TLS 1.2 ou superior. Não existe opção para
    desligar a verificação.
    """
    context = ssl.create_default_context(cafile=cafile)
    context.verify_mode = ssl.CERT_REQUIRED
    context.check_hostname = True
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


class _PinnedHttpsConnection(http.client.HTTPSConnection):
    """Conecta ao endereço já validado, mas confere o certificado do nome original (SNI)."""

    def __init__(self, host: str, address: str, timeout_ms: int, context: ssl.SSLContext,
                 port: int = 443) -> None:
        super().__init__(host, port, timeout=timeout_ms / 1000, context=context)
        self._address = address
        self._tls = context

    def connect(self) -> None:
        raw = socket.create_connection((self._address, self.port), self.timeout)
        try:
            self.sock = self._tls.wrap_socket(raw, server_hostname=self.host)
        except BaseException:
            raw.close()
            raise


class PinnedHttpsTransport:
    def __init__(self, resolver: Resolver = system_resolver,
                 context: ssl.SSLContext | None = None) -> None:
        self._resolver = resolver
        self._tls = context or tls_context()

    def post(self, endpoint: Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        addresses = self._resolver(endpoint.host, 443)
        if not addresses or not all(is_public_address(a) for a in addresses):
            raise _Invalid("address not public")
        connection = _PinnedHttpsConnection(endpoint.host, addresses[0], timeout_ms,
                                            self._tls)
        try:
            connection.request("POST", endpoint.path, body=body, headers={
                "Host": endpoint.host, "User-Agent": USER_AGENT,
                "Content-Type": "application/json", "Accept": "application/json",
                "Accept-Encoding": "identity"})
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise _Invalid("too large")
            return response.status, data
        except (OSError, http.client.HTTPException, ssl.SSLError) as error:
            raise _Transient(type(error).__name__) from error
        finally:
            connection.close()

    def get(self, host: str, path: str, headers: Mapping[str, str],
            timeout_ms: int) -> tuple[int, str | None, bytes]:
        """GET HTTPS com os mesmos controles do `post` (IP público fixado, TLS verificado, sem
        redirecionamento, limite de resposta). Devolve (status, Retry-After, corpo). Usado pelo
        adaptador do Sourcify (ADR-0021), que fixa o host; nada vindo da resposta escolhe destino.
        """
        addresses = self._resolver(host, 443)
        if not addresses or not all(is_public_address(a) for a in addresses):
            raise _Invalid("address not public")
        connection = _PinnedHttpsConnection(host, addresses[0], timeout_ms, self._tls)
        try:
            connection.request("GET", path, headers={
                "Host": host, "Accept": "application/json", "Accept-Encoding": "identity",
                **headers})
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise _Invalid("too large")
            return response.status, response.getheader("Retry-After"), data
        except (OSError, http.client.HTTPException, ssl.SSLError) as error:
            raise _Transient(type(error).__name__) from error
        finally:
            connection.close()


# ---------------------------------------------------------------- circuit breaker


class BreakerState(StrEnum):
    CLOSED = "CLOSED"
    OPEN = "OPEN"
    HALF_OPEN = "HALF_OPEN"


class CircuitBreaker:
    def __init__(self, clock: Clock, threshold: int = BREAKER_THRESHOLD,
                 cooldown_ms: int = BREAKER_COOLDOWN_MS) -> None:
        self._clock = clock
        self._threshold = threshold
        self._cooldown = cooldown_ms
        self._failures = 0
        self._opened_at: int | None = None

    @property
    def state(self) -> BreakerState:
        if self._opened_at is None:
            return BreakerState.CLOSED
        if self._clock() - self._opened_at >= self._cooldown:
            return BreakerState.HALF_OPEN
        return BreakerState.OPEN

    def allows(self) -> bool:
        return self.state is not BreakerState.OPEN

    def success(self) -> None:
        self._failures = 0
        self._opened_at = None

    def failure(self) -> None:
        self._failures += 1
        if self.state is BreakerState.HALF_OPEN or self._failures >= self._threshold:
            self._opened_at = self._clock()


# ---------------------------------------------------------------- limite de saída


class OutboundRateLimiter:
    """Token bucket em inteiros: `burst` fichas, uma reposta a cada `refill_ms`. Local ao processo
    (instância única), como o limite da API."""

    def __init__(self, clock: Clock, burst: int = OUTBOUND_BURST,
                 refill_ms: int = OUTBOUND_REFILL_MS) -> None:
        self._clock = clock
        self._burst = burst
        self._refill = refill_ms
        self._tokens = burst
        self._updated = clock()

    def acquire(self) -> bool:
        now = self._clock()
        gained = (now - self._updated) // self._refill
        if gained > 0:
            self._tokens = min(self._burst, self._tokens + gained)
            self._updated = now if self._tokens == self._burst else \
                self._updated + gained * self._refill
        if self._tokens <= 0:
            return False
        self._tokens -= 1
        return True


# ---------------------------------------------------------------- cliente por endpoint


def _quantity(value: Any) -> int:
    if not isinstance(value, str) or not _HEX_QUANTITY.fullmatch(value.lower()):
        raise _Invalid("quantity")
    return int(value, 16)


def _data(value: Any) -> bytes:
    if not isinstance(value, str) or not _HEX_DATA.fullmatch(value.lower()):
        raise _Invalid("data")
    return bytes.fromhex(value[2:])


def _addr(value: Any) -> bytes:
    if not isinstance(value, str) or not _ADDRESS.fullmatch(value.lower()):
        raise _Invalid("address")
    return bytes.fromhex(value[2:])


class EndpointClient:
    def __init__(self, network: Network, endpoint: Endpoint, transport: PostTransport,
                 clock: Clock) -> None:
        self.network = network
        self.endpoint = endpoint
        self._transport = transport
        self._clock = clock
        self.breaker = CircuitBreaker(clock)
        self.limiter = OutboundRateLimiter(clock)
        self._chain_checked_at: int | None = None
        self._next_id = 0

    def call(self, method: str, params: list[Any], deadline: int) -> Any:
        if method not in READ_METHODS:  # nenhum método de escrita, mesmo internamente
            raise ChainReadError(ReadFailure.INVALID_RESPONSE)
        remaining = deadline - self._clock()
        if remaining <= 0:
            raise _Transient("deadline")
        if not self.limiter.acquire():
            raise _RateLimited("outbound")
        self._next_id += 1
        body = json.dumps({"jsonrpc": "2.0", "id": self._next_id, "method": method,
                           "params": params}).encode()
        status, raw = self._transport(self.endpoint, body, min(REQUEST_TIMEOUT_MS, remaining))
        if status == 429 or status >= 500:
            raise _Transient(f"http {status}")
        if status != 200:  # inclui 3xx: redirecionamento não é seguido
            raise _Invalid(f"http {status}")
        try:
            payload = json.loads(raw)
        except ValueError as error:
            raise _Invalid("json") from error
        if not isinstance(payload, dict) or payload.get("id") != self._next_id:
            raise _Invalid("envelope")
        if payload.get("error") is not None:
            raise _Transient("rpc error")
        if "result" not in payload:
            raise _Invalid("result")
        return payload["result"]

    def ensure_chain(self, deadline: int) -> None:
        now = self._clock()
        if self._chain_checked_at is not None and now - self._chain_checked_at \
                < CHAIN_ID_TTL_MS:
            return
        if _quantity(self.call("eth_chainId", [], deadline)) != self.network.chain_id:
            self._chain_checked_at = None
            raise ChainReadError(ReadFailure.CHAIN_ID_MISMATCH)
        self._chain_checked_at = now

    def read(self, tx_hash: bytes, deadline: int) -> ChainRead | None:
        started = self._clock()
        self.ensure_chain(deadline)
        hex_hash = "0x" + tx_hash.hex()
        raw_tx = self.call("eth_getTransactionByHash", [hex_hash], deadline)
        if raw_tx is None:
            return None
        tx = _transaction(raw_tx, hex_hash)
        raw_receipt = self.call("eth_getTransactionReceipt", [hex_hash], deadline)
        receipt = None if raw_receipt is None else _receipt(raw_receipt, hex_hash)
        _check_receipt(tx, receipt)
        code_size = None
        if tx.to is not None:
            code = _data(self.call("eth_getCode", ["0x" + tx.to.hex(), "latest"], deadline))
            code_size = len(code)
        block = self._block(tx, receipt, hex_hash, deadline)
        latest = _quantity(self.call("eth_blockNumber", [], deadline))
        return ChainRead(transaction=tx, receipt=receipt, destination_code_size=code_size,
                         latest_block=latest, role=self.endpoint.role, attempts=1,
                         duration_ms=max(0, self._clock() - started), block=block)

    def _block(self, tx: OnChainTransaction, receipt: OnChainReceipt | None, hex_hash: str,
               deadline: int) -> OnChainBlock | None:
        """Cabeçalho do bloco. Indisponível (falha transitória ou bloco ainda não servido) não
        impede a leitura; bloco divergente da transação ou do receipt invalida a resposta."""
        if tx.block_number is None:
            return None
        try:
            raw = self.call("eth_getBlockByNumber", [hex(tx.block_number), False], deadline)
        except _RateLimited:
            raise
        except _Transient:
            return None
        if raw is None:
            return None
        block = _block_header(raw, hex_hash)
        expected = {h for h in (tx.block_hash, receipt.block_hash if receipt else None) if h}
        if block.number != tx.block_number or (expected and expected != {block.hash}):
            raise _Invalid("block mismatch")
        return block

    def read_state(self, address: bytes, slots: tuple[bytes, ...],
                   deadline: int) -> ContractState:
        self.ensure_chain(deadline)
        hex_address = "0x" + address.hex()
        code = _data(self.call("eth_getCode", [hex_address, "latest"], deadline))
        values = []
        for slot in slots:
            value = _data(self.call("eth_getStorageAt", [hex_address, "0x" + slot.hex(),
                                                         "latest"], deadline))
            if len(value) != 32:  # o nó devolve sempre 32 bytes; outro tamanho é inválido
                raise _Invalid("storage")
            values.append((slot, value))
        return ContractState(address, code, tuple(values), self.endpoint.role)


def _transaction(raw: Any, expected_hash: str) -> OnChainTransaction:
    if not isinstance(raw, dict) or str(raw.get("hash", "")).lower() != expected_hash.lower():
        raise _Invalid("tx hash")  # o provedor devolveu outra transação
    to = raw.get("to")
    block = raw.get("blockNumber")
    block_hash = raw.get("blockHash")
    return OnChainTransaction(
        sender=_addr(raw.get("from")), to=None if to is None else _addr(to),
        value=_quantity(raw.get("value")), data=_data(raw.get("input")),
        nonce=_quantity(raw.get("nonce")), block_number=None if block is None
        else _quantity(block),
        gas_limit=_quantity(raw.get("gas")),
        gas_price=_optional_quantity(raw, "gasPrice"),
        max_fee_per_gas=_optional_quantity(raw, "maxFeePerGas"),
        max_priority_fee_per_gas=_optional_quantity(raw, "maxPriorityFeePerGas"),
        tx_type=_optional_quantity(raw, "type"),
        block_hash=None if block_hash is None or block is None else _hash(block_hash))


def _optional_quantity(raw: dict[str, Any], key: str) -> int | None:
    """Campo ausente ou nulo vira None; presente, precisa ser uma quantidade válida."""
    value = raw.get(key)
    return None if value is None else _quantity(value)


def _hash(value: Any) -> bytes:
    if not isinstance(value, str) or not _HASH.fullmatch(value.lower()):
        raise _Invalid("hash")
    return bytes.fromhex(value[2:])


def _check_receipt(tx: OnChainTransaction, receipt: OnChainReceipt | None) -> None:
    """Transação e receipt precisam descrever a mesma inclusão e o mesmo gás."""
    if receipt is None:
        return
    if tx.block_number is None or receipt.block_number != tx.block_number:
        raise _Invalid("receipt block")
    if tx.block_hash and receipt.block_hash and tx.block_hash != receipt.block_hash:
        raise _Invalid("receipt block hash")
    if tx.gas_limit is not None and receipt.gas_used > tx.gas_limit:
        raise _Invalid("gas used above limit")


def _block_header(raw: Any, expected_tx: str) -> OnChainBlock:
    if not isinstance(raw, dict) or not isinstance(raw.get("transactions"), list):
        raise _Invalid("block")
    hashes = raw["transactions"]
    if not all(isinstance(h, str) and _HASH.fullmatch(h.lower()) for h in hashes):
        raise _Invalid("block transactions")  # com `false`, só hashes
    if expected_tx.lower() not in {h.lower() for h in hashes}:
        raise _Invalid("transaction not in block")
    timestamp = _quantity(raw.get("timestamp"))
    gas_used, gas_limit = _quantity(raw.get("gasUsed")), _quantity(raw.get("gasLimit"))
    if timestamp > MAX_BLOCK_TIMESTAMP or gas_used > gas_limit:
        raise _Invalid("block header")
    return OnChainBlock(number=_quantity(raw.get("number")), hash=_hash(raw.get("hash")),
                        timestamp=timestamp, gas_used=gas_used, gas_limit=gas_limit,
                        transaction_count=len(hashes))


def _receipt(raw: Any, expected_hash: str) -> OnChainReceipt:
    if not isinstance(raw, dict) or \
            str(raw.get("transactionHash", "")).lower() != expected_hash.lower():
        raise _Invalid("receipt hash")
    # Receipts anteriores à atualização Byzantium não têm `status`, só `root` (raiz de estado
    # após a transação). É o formato legítimo da época: o resultado fica "não informado" e o
    # provedor não é penalizado. Sem `status` e sem `root` válido, a resposta é inválida.
    succeeded: bool | None
    if raw.get("status") is None:
        root = raw.get("root")
        if not isinstance(root, str) or not _HASH.fullmatch(root.lower()):
            raise _Invalid("status")
        succeeded = None
    else:
        status = _quantity(raw.get("status"))
        if status not in (0, 1):
            raise _Invalid("status")
        succeeded = status == 1
    logs = []
    for entry in raw.get("logs") or []:
        if not isinstance(entry, dict) or not isinstance(entry.get("topics"), list):
            raise _Invalid("log")
        topics = []
        for topic in entry["topics"]:
            if not isinstance(topic, str) or not _HASH.fullmatch(topic.lower()):
                raise _Invalid("topic")
            topics.append(bytes.fromhex(topic[2:]))
        logs.append(RawLog(_addr(entry.get("address")), tuple(topics), _data(entry.get("data"))))
    block_hash = raw.get("blockHash")
    return OnChainReceipt(succeeded=succeeded, block_number=_quantity(raw.get("blockNumber")),
                          gas_used=_quantity(raw.get("gasUsed")), logs=tuple(logs),
                          block_hash=None if block_hash is None else _hash(block_hash),
                          effective_gas_price=_optional_quantity(raw, "effectiveGasPrice"),
                          l1_fee=_optional_quantity(raw, "l1Fee"))


# ---------------------------------------------------------------- adaptador por rede


class NetworkReader:
    """Adaptador independente de uma rede: falha aqui não afeta as outras."""

    def __init__(self, network: Network, clients: list[EndpointClient],
                 clock: Clock, *, enabled: bool = True, configured: bool | None = None) -> None:
        self.network = network
        # Rede desabilitada (ADR-0026) não guarda cliente: nenhuma chamada pode sair.
        self._clients = clients if enabled else []
        self._clock = clock
        self.enabled = enabled
        self.configured = bool(clients) if configured is None else configured

    def configuration(self) -> ReadConfiguration:
        return ReadConfiguration(enabled=self.enabled, configured=self.configured)

    def availability(self) -> ReadAvailability:
        if not self.enabled:
            return ReadAvailability.DISABLED
        if not self._clients:
            return ReadAvailability.NOT_CONFIGURED
        if not any(c.breaker.allows() for c in self._clients):
            return ReadAvailability.TEMPORARILY_UNAVAILABLE
        return ReadAvailability.AVAILABLE

    def read_transaction(self, tx_hash: bytes) -> ChainRead | None:
        if not self.enabled:
            raise ChainReadError(ReadFailure.NETWORK_DISABLED)
        if not self._clients:
            raise ChainReadError(ReadFailure.NOT_CONFIGURED)
        open_clients = [c for c in self._clients if c.breaker.allows()]
        if not open_clients:
            raise ChainReadError(ReadFailure.CIRCUIT_OPEN)
        # Primeira tentativa no primeiro endpoint liberado; no máximo UMA nova tentativa, no
        # outro endpoint se houver, senão no mesmo.
        plan = [open_clients[0], open_clients[1] if len(open_clients) > 1 else open_clients[0]]
        deadline = self._clock() + LOOKUP_DEADLINE_MS
        last = ReadFailure.UNAVAILABLE
        for attempt, client in enumerate(plan, start=1):
            started = self._clock()
            try:
                result = client.read(tx_hash, deadline)
            except _RateLimited:  # nada saiu: o endpoint não é penalizado
                last = ReadFailure.UNAVAILABLE
                outcome = "RATE_LIMITED"
            except _Transient:
                client.breaker.failure()
                last = ReadFailure.UNAVAILABLE
                outcome = "TRANSIENT"
            except _Invalid:
                client.breaker.failure()
                last = ReadFailure.INVALID_RESPONSE
                outcome = "INVALID"
            except ChainReadError as error:
                client.breaker.failure()
                last = error.failure
                outcome = error.failure.value
            else:
                client.breaker.success()
                log.info("evm_read network=%s role=%s attempt=%d outcome=OK duration_ms=%d",
                         self.network.key, client.endpoint.role.value, attempt,
                         self._clock() - started)
                if result is None:
                    return None
                return replace(result, attempts=attempt)
            log.warning("evm_read network=%s role=%s attempt=%d outcome=%s duration_ms=%d",
                        self.network.key, client.endpoint.role.value, attempt, outcome,
                        self._clock() - started)
            if self._clock() >= deadline:
                break
        raise ChainReadError(last)


    def read_contract_state(self, address: bytes, slots: tuple[bytes, ...],
                            budget_ms: int) -> ContractState:
        if len(address) != 20 or len(slots) > MAX_STORAGE_SLOTS \
                or any(len(slot) != 32 for slot in slots):
            raise ChainReadError(ReadFailure.INVALID_RESPONSE)
        if not self.enabled:
            raise ChainReadError(ReadFailure.NETWORK_DISABLED)
        if not self._clients:
            raise ChainReadError(ReadFailure.NOT_CONFIGURED)
        open_clients = [c for c in self._clients if c.breaker.allows()]
        if not open_clients:
            raise ChainReadError(ReadFailure.CIRCUIT_OPEN)
        plan = [open_clients[0], open_clients[1] if len(open_clients) > 1 else open_clients[0]]
        deadline = self._clock() + min(budget_ms, LOOKUP_DEADLINE_MS)
        last = ReadFailure.UNAVAILABLE
        for client in plan:
            if self._clock() >= deadline:
                break
            try:
                state = client.read_state(address, slots, deadline)
            except _RateLimited:
                last = ReadFailure.UNAVAILABLE
            except _Transient:
                client.breaker.failure()
                last = ReadFailure.UNAVAILABLE
            except _Invalid:
                client.breaker.failure()
                last = ReadFailure.INVALID_RESPONSE
            except ChainReadError as error:
                client.breaker.failure()
                last = error.failure
            else:
                client.breaker.success()
                return state
        log.warning("evm_state network=%s outcome=%s", self.network.key, last.value)
        raise ChainReadError(last)


class MultiChainReader:
    """Implementa `ChainReaderPort`: um `NetworkReader` por rede pública da D3."""

    def __init__(self, readers: Mapping[int, NetworkReader]) -> None:
        self._readers = dict(readers)

    def availability(self, chain_id: int) -> ReadAvailability:
        reader = self._readers.get(chain_id)
        return ReadAvailability.NOT_CONFIGURED if reader is None else reader.availability()

    def configuration(self, chain_id: int) -> ReadConfiguration:
        reader = self._readers.get(chain_id)
        return ReadConfiguration(False, False) if reader is None else reader.configuration()

    def read_transaction(self, chain_id: int, tx_hash: bytes) -> ChainRead | None:
        reader = self._readers.get(chain_id)
        if reader is None:
            raise ChainReadError(ReadFailure.NOT_CONFIGURED)
        return reader.read_transaction(tx_hash)

    def read_contract_state(self, chain_id: int, address: bytes, slots: tuple[bytes, ...],
                            budget_ms: int) -> ContractState:
        reader = self._readers.get(chain_id)
        if reader is None:
            raise ChainReadError(ReadFailure.NOT_CONFIGURED)
        return reader.read_contract_state(address, slots, budget_ms)


def build_chain_reader(urls: Mapping[str, tuple[str | None, str | None]],
                       allowed_hosts: frozenset[str],
                       transport: PostTransport | None = None,
                       clock: Clock = monotonic_ms,
                       enabled_chains: frozenset[int] = DEFAULT_ENABLED_CHAIN_IDS,
                       ) -> MultiChainReader:
    """`urls`: chave da rede (`ETHEREUM`, ...) para (primário, secundário). Rede sem primário
    fica `NOT_CONFIGURED`; secundário sem primário é erro de configuração.

    `enabled_chains` (ADR-0026, `EVM_RPC_ENABLED_CHAINS`): só essas redes leem. As URLs das demais
    continuam validadas na inicialização, mas nenhum cliente é criado para elas."""
    public_ids = {network.chain_id for network in PUBLIC_NETWORKS}
    if not enabled_chains <= public_ids:
        raise EndpointConfigError(
            "EVM_RPC_ENABLED_CHAINS must list only public chain IDs accepted by decision D3")
    transport = transport or PinnedHttpsTransport().post
    readers: dict[int, NetworkReader] = {}
    for network in PUBLIC_NETWORKS:
        primary, secondary = urls.get(network.key, (None, None))
        if not primary and secondary:
            raise EndpointConfigError(
                f"EVM_RPC_{network.key}_SECONDARY requires EVM_RPC_{network.key}_PRIMARY")
        clients = []
        for value, role in ((primary, EndpointRole.PRIMARY), (secondary, EndpointRole.SECONDARY)):
            if value:
                endpoint = parse_endpoint(value, allowed_hosts, role,
                                          f"EVM_RPC_{network.key}_{role.value}")
                clients.append(EndpointClient(network, endpoint, transport, clock))
        readers[network.chain_id] = NetworkReader(
            network, clients, clock, enabled=network.chain_id in enabled_chains)
    return MultiChainReader(readers)
