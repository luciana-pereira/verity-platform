"""Execução isolada de uma transação sintética no Anvil local.

Cada simulação: fila limitada, lock exclusivo, snapshot, leitura do estado anterior, transação
real (`eth_sendTransaction`, receipt e hash do Anvil), leitura do estado posterior, revert do
snapshot e conferência de que o estado voltou ao anterior. Se o revert falhar ou o estado não
voltar, o Anvil é recriado do zero antes de responder (falha segura).

Contrato da resposta: `simulation-evidence-v1` (ADR-0024, emenda de 2026-12-06). Além do antes e
depois, a resposta traz o preço efetivo do gás e a taxa (`fee_wei` = `gas_used` *
`effective_gas_price`), o hash do código do destino lido antes da execução e o hash do código do
contrato cujo estado foi lido. São dados de uma simulação local, nunca de rede pública.
"""

from __future__ import annotations

import asyncio
import contextlib
from collections.abc import AsyncIterator
from dataclasses import dataclass
from typing import Any

from .abi import (
    EXECUTABLE_SELECTORS,
    MAX_UINT256,
    SIGNATURES,
    TOPIC_APPROVAL,
    TOPIC_TRANSFER,
    decode_uint,
    word_to_address,
)
from .anvil import (
    GAS_LIMIT,
    PARTICIPANTS,
    AnvilManager,
    InitializationError,
    Token,
    code_hash,
    wait_receipt,
)
from .anvil import token_allowance as read_allowance
from .anvil import token_balance as read_balance
from .config import CHAIN_ID
from .rpc import RpcError

MAX_NATIVE_VALUE = 10 * 10**18
EVIDENCE_VERSION = "simulation-evidence-v1"


class SimulationRejectedError(ValueError):
    """Pedido fora do catálogo de demonstração (422)."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


class SimulationUnavailableError(RuntimeError):
    """Nó indisponível, ocupado ou falha de isolamento (503). Nunca há resultado inferido."""

    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class TxRequest:
    sender: str
    to: str
    value: int
    data: str


def validate(request: TxRequest, token: Token, *fixtures: Token) -> Token:
    """Confere o catálogo e devolve o contrato cujo estado será lido (o chamado, ou o DemoToken
    numa transferência nativa)."""
    participants = {a.lower(): a for a in PARTICIPANTS}
    contracts = {t.address.lower(): t for t in (token, *fixtures)}
    if request.sender.lower() not in participants:
        raise SimulationRejectedError("SENDER_NOT_IN_DEMO_ACCOUNTS")
    if not 0 <= request.value <= MAX_NATIVE_VALUE:
        raise SimulationRejectedError("VALUE_OUT_OF_RANGE")
    if request.to.lower() in contracts:
        selector = request.data[2:10].lower()
        if selector not in EXECUTABLE_SELECTORS:
            raise SimulationRejectedError("FUNCTION_NOT_IN_DEMO_CATALOG")
        if request.value:
            raise SimulationRejectedError("VALUE_TO_TOKEN_NOT_ALLOWED")
        return contracts[request.to.lower()]
    if request.to.lower() in participants:
        if request.data not in {"0x", ""}:
            raise SimulationRejectedError("CALLDATA_TO_ACCOUNT_NOT_ALLOWED")
        return token
    raise SimulationRejectedError("TARGET_NOT_IN_DEMO_CATALOG")


async def read_state(manager: AnvilManager, token: Token) -> dict[str, Any]:
    rpc = manager.rpc
    accounts: list[dict[str, str]] = []
    allowances: list[dict[str, str]] = []
    for account, label in PARTICIPANTS.items():
        native = decode_uint(str(await rpc.call("eth_getBalance", [account, "latest"])))
        tokens = await read_balance(rpc, token.address, account)
        accounts.append({"address": account, "label": label, "native_wei": str(native),
                         "token_units": str(tokens)})
    for owner in PARTICIPANTS:
        for spender in PARTICIPANTS:
            if owner == spender:
                continue
            value = await read_allowance(rpc, token.address, owner, spender)
            if value:
                allowances.append({"owner": owner, "spender": spender,
                                   "token_units": str(value),
                                   "unlimited": str(value == MAX_UINT256).lower()})
    return {"accounts": accounts, "allowances": allowances}


def _changes(before: dict[str, Any], after: dict[str, Any]) -> list[dict[str, str]]:
    changes: list[dict[str, str]] = []
    for old, new in zip(before["accounts"], after["accounts"], strict=True):
        for field, kind in (("token_units", "TOKEN_BALANCE"), ("native_wei", "NATIVE_BALANCE")):
            if old[field] != new[field]:
                changes.append({"kind": kind, "account": old["address"],
                                "before": old[field], "after": new[field]})
    old_allow = {(a["owner"], a["spender"]): a["token_units"] for a in before["allowances"]}
    new_allow = {(a["owner"], a["spender"]): a["token_units"] for a in after["allowances"]}
    for pair in sorted(set(old_allow) | set(new_allow)):
        if old_allow.get(pair, "0") != new_allow.get(pair, "0"):
            changes.append({"kind": "ALLOWANCE", "account": pair[0], "spender": pair[1],
                            "before": old_allow.get(pair, "0"), "after": new_allow.get(pair, "0")})
    return changes


def _logs(receipt: dict[str, Any], token: Token) -> list[dict[str, str]]:
    decoded: list[dict[str, str]] = []
    for entry in receipt.get("logs") or []:
        topics = entry.get("topics") or []
        if str(entry.get("address", "")).lower() != token.address.lower() or len(topics) != 3:
            continue
        name = {TOPIC_TRANSFER: "Transfer", TOPIC_APPROVAL: "Approval"}.get(topics[0])
        if name is None:
            continue
        first, second = word_to_address(topics[1]), word_to_address(topics[2])
        roles = ("from", "to") if name == "Transfer" else ("owner", "spender")
        decoded.append({"event": name, roles[0]: first, roles[1]: second,
                        "value": str(decode_uint(str(entry.get("data", "0x"))))})
    return decoded


class Simulator:
    def __init__(self, manager: AnvilManager, max_waiting: int, timeout_s: float,
                 queue_timeout_s: float | None = None) -> None:
        self.manager = manager
        self._max_waiting = max_waiting
        self._timeout = timeout_s
        self._queue_timeout = timeout_s if queue_timeout_s is None else queue_timeout_s
        self._waiting = 0

    @contextlib.asynccontextmanager
    async def exclusive(self) -> AsyncIterator[None]:
        """Fila limitada e com prazo.

        Além de `max_waiting` pedidos esperando, ou depois de `queue_timeout_s` na fila, responde
        ocupado (`SIMULATOR_BUSY`). Quem desiste da fila não chegou a executar nada.
        """
        if self.manager.lock.locked() and self._waiting >= self._max_waiting:
            raise SimulationUnavailableError("SIMULATOR_BUSY")
        self._waiting += 1
        try:
            async with asyncio.timeout(self._queue_timeout):
                await self.manager.lock.acquire()
        except TimeoutError as exc:
            raise SimulationUnavailableError("SIMULATOR_BUSY") from exc
        finally:
            self._waiting -= 1
        try:
            yield
        finally:
            self.manager.lock.release()

    async def current_token(self) -> Token:
        async with self.exclusive():
            try:
                return await self.manager.ensure_ready()
            except InitializationError as exc:
                raise SimulationUnavailableError("SIMULATION_UNAVAILABLE") from exc

    async def run(self, request: TxRequest) -> dict[str, Any]:
        async with self.exclusive():
            try:
                token = await self.manager.ensure_ready()
            except InitializationError as exc:
                raise SimulationUnavailableError("SIMULATION_UNAVAILABLE") from exc
            fixtures = () if self.manager.divergent is None else (self.manager.divergent,)
            state_token = validate(request, token, *fixtures)
            try:
                return await self._isolated(request, state_token)
            except (RpcError, TimeoutError, ValueError) as exc:
                raise SimulationUnavailableError("SIMULATION_UNAVAILABLE") from exc

    async def _isolated(self, request: TxRequest, token: Token) -> dict[str, Any]:
        rpc = self.manager.rpc
        snapshot = await rpc.call("evm_snapshot", [])
        restored = False
        before: dict[str, Any] = {}
        try:
            async with asyncio.timeout(self._timeout):
                target_code = await code_hash(rpc, request.to)
                before = await read_state(self.manager, token)
                tx: dict[str, str] = {"from": request.sender, "to": request.to,
                                      "value": hex(request.value), "gas": hex(GAS_LIMIT),
                                      "data": request.data or "0x"}
                tx_hash = str(await rpc.call("eth_sendTransaction", [tx]))
                receipt = await wait_receipt(rpc, tx_hash)
                after = await read_state(self.manager, token)
        finally:
            restored = await asyncio.shield(self._restore(snapshot, token, before))
        if not restored:
            raise SimulationUnavailableError("STATE_RESTORE_FAILED")
        selector = request.data[2:10].lower() if request.data not in {"", "0x"} else ""
        gas_used = decode_uint(str(receipt.get("gasUsed", "0x0")))
        gas_price = decode_uint(str(receipt.get("effectiveGasPrice", "0x0")))
        return {
            "evidence_version": EVIDENCE_VERSION,
            "environment": {"network": "Anvil local de demonstração", "chain_id": CHAIN_ID,
                            "public_blockchain": False, "state_restored": True},
            "transaction": {"hash": tx_hash, "from": request.sender, "to": request.to,
                            "value": str(request.value), "data": request.data or "0x",
                            "function": SIGNATURES.get(selector, "NATIVE_TRANSFER"
                                                       if not selector else "UNKNOWN_FUNCTION"),
                            "executed_on": "ANVIL_LOCAL"},
            "receipt": {"status": "SUCCESS" if receipt.get("status") == "0x1" else "REVERTED",
                        "block_number": str(decode_uint(str(receipt.get("blockNumber", "0x0")))),
                        "gas_used": str(gas_used),
                        "effective_gas_price": str(gas_price),
                        "fee_wei": str(gas_used * gas_price),
                        "logs": _logs(receipt, token)},
            # Código lido no destino antes da execução; None quando o destino é uma conta.
            "target": {"address": request.to, "code_hash": target_code},
            "token": {"address": token.address, "symbol": token.symbol,
                      "decimals": token.decimals, "code_hash": token.code_hash,
                      "role": token.role},
            "before": before,
            "after": after,
            "changes": _changes(before, after),
            "limitations": ["LOCAL_DEMO_NETWORK_ONLY", "SYNTHETIC_ACCOUNTS_AND_CONTRACT",
                            "STATE_REVERTED_AFTER_SIMULATION", "NOT_A_PUBLIC_BLOCKCHAIN_RESULT"],
        }

    async def _restore(self, snapshot: object, token: Token, before: dict[str, Any]) -> bool:
        """Reverte e confere. Em qualquer divergência, recria o Anvil do zero."""
        try:
            reverted = await self.manager.rpc.call("evm_revert", [snapshot])
            if reverted is True and (not before or await read_state(self.manager, token)
                                     == before):
                return True
        except RpcError:
            pass
        try:
            await self.manager.start()
        except InitializationError:
            return False
        return False
