"""Cliente JSON-RPC interno, só para o Anvil do loopback.

A API pública nunca escolhe o método: os métodos vêm do código do simulador e passam por esta
allowlist. Métodos administrativos (`anvil_*`, `hardhat_*`, `debug_*`, `personal_*`,
`eth_sign*`, `evm_setAccount*` e afins) não podem ser chamados nem internamente; `evm_snapshot` e
`evm_revert` são os únicos de controle de estado, usados para isolar cada simulação.
"""

from __future__ import annotations

from typing import Any

import httpx

from .config import require_loopback_rpc_url

ALLOWED_METHODS = frozenset({
    "eth_chainId",
    "eth_blockNumber",
    "eth_call",
    "eth_getBalance",
    "eth_getCode",
    "eth_sendTransaction",
    "eth_getTransactionReceipt",
    "evm_snapshot",
    "evm_revert",
})


class RpcError(Exception):
    """O nó respondeu com erro JSON-RPC."""


class RpcUnavailableError(RpcError):
    """O nó não respondeu (conexão recusada, timeout ou resposta inválida)."""


class MethodNotAllowedError(RpcError):
    pass


class RpcClient:
    def __init__(self, url: str, timeout_s: float = 3.0,
                 transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._url = require_loopback_rpc_url(url)
        self._client = httpx.AsyncClient(timeout=timeout_s, trust_env=False,
                                         follow_redirects=False, transport=transport)
        self._next_id = 0

    async def aclose(self) -> None:
        await self._client.aclose()

    async def call(self, method: str, params: list[Any]) -> Any:
        if method not in ALLOWED_METHODS:
            raise MethodNotAllowedError(method)
        self._next_id += 1
        body = {"jsonrpc": "2.0", "id": self._next_id, "method": method, "params": params}
        try:
            response = await self._client.post(self._url, json=body)
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            raise RpcUnavailableError(type(exc).__name__) from exc
        if not isinstance(payload, dict):
            raise RpcUnavailableError("resposta fora do formato JSON-RPC")
        if payload.get("error") is not None:
            error = payload["error"]
            message = error.get("message", "") if isinstance(error, dict) else ""
            raise RpcError(str(message)[:200])
        if "result" not in payload:
            raise RpcUnavailableError("resposta sem result")
        return payload["result"]
