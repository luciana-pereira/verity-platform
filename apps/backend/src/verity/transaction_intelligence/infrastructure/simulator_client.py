"""Adaptador HTTP do simulador isolado (ADR-0024, emenda de 2026-12-06; D-TX-5).

Implementa `SimulationPort`. Contrato `simulation-evidence-v1`:
- destino único: o host de `EVM_SIMULATOR_API_URL`, rota fixa `POST /api/v1/simulations`;
- `https` pelo transporte fixado do ADR-0020 (IP público validado e fixado, TLS verificado, sem
  redirecionamento, sem proxy, limite de resposta); `http` só no loopback e só em `local-dev` e
  `test`;
- envia só a transação sintética já validada (rede 31337); nenhum cookie, credencial ou dado do
  usuário;
- a resposta só vira evidência depois de conferida: versão, rede, ambiente restaurado, eco da
  transação, inteiros, endereços, hashes, taxa = gás x preço e o mesmo conjunto de contas antes
  e depois. Qualquer divergência é `SIMULATOR_INVALID_RESPONSE`;
- falhas viram `SimulationError` com motivo explícito; circuit breaker e limite de saída locais
  protegem o simulador e a cota compartilhada. Nada da transação vai para o log.
"""

from __future__ import annotations

import http.client
import ipaddress
import json
import logging
import re
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any, Final
from urllib.parse import urlsplit

from verity.transaction_intelligence.application.chain_types import EndpointRole
from verity.transaction_intelligence.application.ports import SimulationError
from verity.transaction_intelligence.domain.model import ALLOWED_CHAIN_ID, TransactionInput
from verity.transaction_intelligence.domain.simulation import (
    SimAccount,
    SimAllowance,
    SimEvent,
    SimEventKind,
    SimulationEvidence,
    SimulationFailure,
)
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    CircuitBreaker,
    Endpoint,
    OutboundRateLimiter,
    PinnedHttpsTransport,
    _Invalid,
    _Transient,
    monotonic_ms,
)

log = logging.getLogger("verity.transaction_intelligence.simulator")

EVIDENCE_VERSION: Final = "simulation-evidence-v1"
SIMULATIONS_PATH: Final = "/api/v1/simulations"
MAX_RESPONSE_BYTES: Final = 256 * 1024
MAX_ACCOUNTS: Final = 16
MAX_ALLOWANCES: Final = 64
MAX_LOGS: Final = 32
# Limite local de saída: 10 por minuto, o mesmo padrão do simulador (todas as chamadas do backend
# saem do mesmo IP e dividem o limite dele).
OUTBOUND_BURST: Final = 10
OUTBOUND_REFILL_MS: Final = 6_000

_DECIMAL = re.compile(r"0|[1-9][0-9]{0,77}")
_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_HASH = re.compile(r"0x[0-9a-f]{64}")
_LOCAL_ENVS: Final = frozenset({"local-dev", "test"})

# (corpo, timeout em ms) -> (status HTTP, corpo). Os testes injetam um simulador fictício.
Transport = Callable[[bytes, int], tuple[int, bytes]]


class SimulatorConfigError(ValueError):
    """Configuração inválida. A mensagem cita a variável, nunca o valor."""


@dataclass(frozen=True)
class SimulatorEndpoint:
    scheme: str
    host: str
    port: int


def parse_simulator_url(url: str, app_env: str) -> SimulatorEndpoint:
    parts = urlsplit(url.strip())
    host = (parts.hostname or "").lower()
    bad = (not host or parts.username or parts.password or parts.query or parts.fragment
           or parts.path not in {"", "/"})
    if parts.scheme == "https" and not bad and parts.port in (None, 443):
        return SimulatorEndpoint("https", host, 443)
    if parts.scheme == "http" and not bad and app_env in _LOCAL_ENVS and _is_loopback(host):
        return SimulatorEndpoint("http", host, parts.port or 80)
    raise SimulatorConfigError(
        "EVM_SIMULATOR_API_URL must be an https origin on port 443 (http only on loopback in "
        "local-dev or test), without path, query or credentials")


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def https_transport(endpoint: SimulatorEndpoint) -> Transport:
    pinned = PinnedHttpsTransport()
    target = Endpoint(endpoint.host, SIMULATIONS_PATH, EndpointRole.PRIMARY)
    return lambda body, timeout_ms: pinned.post(target, body, timeout_ms)


def loopback_transport(endpoint: SimulatorEndpoint) -> Transport:
    """Só para `local-dev` e `test` (validado em `parse_simulator_url`)."""
    def post(body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        connection = http.client.HTTPConnection(endpoint.host, endpoint.port,
                                                timeout=timeout_ms / 1000)
        try:
            connection.request("POST", SIMULATIONS_PATH, body=body, headers={
                "Content-Type": "application/json", "Accept": "application/json"})
            response = connection.getresponse()
            data = response.read(MAX_RESPONSE_BYTES + 1)
            if len(data) > MAX_RESPONSE_BYTES:
                raise _Invalid("too large")
            return response.status, data
        except (OSError, http.client.HTTPException) as error:
            raise _Transient(type(error).__name__) from error
        finally:
            connection.close()
    return post


class _Bad(Exception):  # noqa: N818 - resposta fora do contrato
    pass


class HttpSimulator:
    """`SimulationPort` sobre o simulador isolado."""

    def __init__(self, transport: Transport, timeout_s: int, to_checksum: Callable[[bytes], str],
                 clock: Callable[[], int] = monotonic_ms) -> None:
        self._transport = transport
        self._timeout_ms = timeout_s * 1000
        self._checksum = to_checksum
        self._breaker = CircuitBreaker(clock)
        self._limiter = OutboundRateLimiter(clock, burst=OUTBOUND_BURST,
                                            refill_ms=OUTBOUND_REFILL_MS)

    def simulate(self, tx: TransactionInput) -> SimulationEvidence:
        if tx.chain_id != ALLOWED_CHAIN_ID:
            raise SimulationError(SimulationFailure.SIMULATION_NOT_SUPPORTED)
        if not self._breaker.allows():
            raise SimulationError(SimulationFailure.SIMULATOR_TEMPORARILY_DISABLED)
        if not self._limiter.acquire():
            raise SimulationError(SimulationFailure.SIMULATOR_RATE_LIMITED)
        body = json.dumps({"chain_id": tx.chain_id, "from": self._checksum(tx.sender),
                           "to": self._checksum(tx.to), "value": str(tx.value),
                           "data": "0x" + tx.data.hex()}).encode()
        try:
            status, data = self._transport(body, self._timeout_ms)
        except _Transient as error:
            timeout = str(error) in {"TimeoutError", "timeout"}
            return self._fail(SimulationFailure.SIMULATOR_TIMEOUT if timeout
                              else SimulationFailure.SIMULATOR_UNAVAILABLE)
        except _Invalid as error:  # resposta grande demais ou destino não público
            return self._fail(SimulationFailure.SIMULATOR_INVALID_RESPONSE
                              if str(error) == "too large"
                              else SimulationFailure.SIMULATOR_UNAVAILABLE)
        if status == 200:
            try:
                evidence = parse_evidence(data, tx)
            except _Bad:
                return self._fail(SimulationFailure.SIMULATOR_INVALID_RESPONSE)
            self._breaker.success()
            return evidence
        if status == 422:  # transação fora do catálogo de cenários do simulador
            self._breaker.success()
            raise SimulationError(SimulationFailure.SIMULATION_NOT_SUPPORTED)
        if status == 429:
            raise SimulationError(SimulationFailure.SIMULATOR_RATE_LIMITED)
        if status == 503 and _error_code(data) == "SIMULATOR_BUSY":
            raise SimulationError(SimulationFailure.SIMULATOR_BUSY)
        return self._fail(SimulationFailure.SIMULATOR_UNAVAILABLE)

    def _fail(self, failure: SimulationFailure) -> SimulationEvidence:
        self._breaker.failure()
        log.warning("simulation unavailable", extra={"reason": failure.value})
        raise SimulationError(failure)


def _error_code(data: bytes) -> str | None:
    try:
        payload = json.loads(data)
    except ValueError:
        return None
    code = payload.get("error") if isinstance(payload, dict) else None
    return code if isinstance(code, str) else None


# ------------------------------------------------------------------ conferência da resposta


def _obj(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise _Bad("object")
    return value


def _list(value: Any, limit: int) -> list[Any]:
    if not isinstance(value, list) or len(value) > limit:
        raise _Bad("list")
    return value


def _int(value: Any) -> int:
    if not isinstance(value, str) or not _DECIMAL.fullmatch(value):
        raise _Bad("decimal")
    number = int(value)
    if number >= 2**256:
        raise _Bad("uint256")
    return number


def _addr(value: Any) -> bytes:
    if not isinstance(value, str) or not _ADDRESS.fullmatch(value):
        raise _Bad("address")
    return bytes.fromhex(value[2:])


def _hash(value: Any) -> bytes:
    if not isinstance(value, str) or not _HASH.fullmatch(value.lower()):
        raise _Bad("hash")
    return bytes.fromhex(value[2:])


def _accounts(state: Any) -> tuple[tuple[SimAccount, ...], tuple[SimAllowance, ...]]:
    state = _obj(state)
    accounts = tuple(SimAccount(_addr(_obj(a).get("address")), _int(a.get("native_wei")),
                                _int(a.get("token_units")))
                     for a in _list(state.get("accounts"), MAX_ACCOUNTS))
    known = {a.address for a in accounts}
    if len(known) != len(accounts) or not accounts:
        raise _Bad("accounts")
    allowances = tuple(SimAllowance(_addr(_obj(a).get("owner")), _addr(a.get("spender")),
                                    _int(a.get("token_units")))
                       for a in _list(state.get("allowances"), MAX_ALLOWANCES))
    if any(a.owner not in known or a.spender not in known for a in allowances) \
            or len({(a.owner, a.spender) for a in allowances}) != len(allowances):
        raise _Bad("allowances")
    return accounts, allowances


def _events(logs: Any) -> tuple[SimEvent, ...]:
    events = []
    for raw in _list(logs, MAX_LOGS):
        item = _obj(raw)
        if item.get("event") == "Transfer":
            events.append(SimEvent(SimEventKind.TRANSFER, _addr(item.get("from")),
                                   _addr(item.get("to")), _int(item.get("value"))))
        elif item.get("event") == "Approval":
            events.append(SimEvent(SimEventKind.APPROVAL, _addr(item.get("owner")),
                                   _addr(item.get("spender")), _int(item.get("value"))))
        else:
            raise _Bad("event")
    return tuple(events)


def parse_evidence(data: bytes, tx: TransactionInput) -> SimulationEvidence:
    """Formato e coerência do contrato `simulation-evidence-v1`. Lança `_Bad`."""
    try:
        payload = _obj(json.loads(data))
    except ValueError as error:
        raise _Bad("json") from error
    if payload.get("evidence_version") != EVIDENCE_VERSION:
        raise _Bad("version")
    env = _obj(payload.get("environment"))
    if (env.get("chain_id") != ALLOWED_CHAIN_ID or env.get("public_blockchain") is not False
            or env.get("state_restored") is not True):
        raise _Bad("environment")
    echo = _obj(payload.get("transaction"))
    if (_addr(echo.get("from")) != tx.sender or _addr(echo.get("to")) != tx.to
            or _int(echo.get("value")) != tx.value or echo.get("executed_on") != "ANVIL_LOCAL"
            or not isinstance(echo.get("data"), str)
            or str(echo["data"]).lower() != "0x" + tx.data.hex()):
        raise _Bad("transaction echo")
    receipt = _obj(payload.get("receipt"))
    if receipt.get("status") not in {"SUCCESS", "REVERTED"}:
        raise _Bad("receipt status")
    gas, price = _int(receipt.get("gas_used")), _int(receipt.get("effective_gas_price"))
    if gas == 0 or _int(receipt.get("fee_wei")) != gas * price:
        raise _Bad("fee")
    target = _obj(payload.get("target"))
    if _addr(target.get("address")) != tx.to:
        raise _Bad("target")
    target_hash = None if target.get("code_hash") is None else _hash(target.get("code_hash"))
    token = _obj(payload.get("token"))
    state_contract, state_hash = _addr(token.get("address")), _hash(token.get("code_hash"))
    decimals, symbol = token.get("decimals"), token.get("symbol")
    if (isinstance(decimals, bool) or not isinstance(decimals, int) or not 0 <= decimals <= 36
            or not isinstance(symbol, str) or not re.fullmatch(r"[A-Z0-9]{1,11}", symbol)):
        raise _Bad("token")
    if state_contract == tx.to and target_hash != state_hash:
        raise _Bad("code hash incoherent")
    if tx.data and state_contract != tx.to:
        raise _Bad("state contract")
    before, allowances_before = _accounts(payload.get("before"))
    after, allowances_after = _accounts(payload.get("after"))
    if [a.address for a in before] != [a.address for a in after]:
        raise _Bad("accounts differ")
    return SimulationEvidence(
        reverted=receipt["status"] == "REVERTED",
        block_number=_int(receipt.get("block_number")),
        gas_used=gas,
        effective_gas_price=price,
        local_tx_hash=_hash(echo.get("hash")),
        target_code_hash=target_hash,
        state_contract=state_contract,
        state_contract_code_hash=state_hash,
        state_contract_symbol=symbol,
        state_contract_decimals=decimals,
        before=before,
        after=after,
        allowances_before=allowances_before,
        allowances_after=allowances_after,
        events=_events(receipt.get("logs")),
    )


def build_simulator(url: str | None, app_env: str, timeout_s: int,
                    to_checksum: Callable[[bytes], str]) -> HttpSimulator | None:
    """None sem URL ou com URL inválida (a análise estática continua; o motivo é registrado)."""
    if url is None or not url.strip():
        return None
    try:
        endpoint = parse_simulator_url(url, app_env)
    except SimulatorConfigError as error:
        log.error("simulator disabled: %s", error)
        return None
    transport = https_transport(endpoint) if endpoint.scheme == "https" \
        else loopback_transport(endpoint)
    return HttpSimulator(transport, timeout_s, to_checksum)


