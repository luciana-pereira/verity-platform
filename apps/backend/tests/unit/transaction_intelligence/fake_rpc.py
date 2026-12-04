"""RPC EVM simulado para testes (ADR-0005, emenda D3: CI só com Anvil e RPC simulado).

Responde JSON-RPC como um nó, a partir de um dicionário de transações sintéticas. Nunca abre rede.
"""

import json
from collections.abc import Callable
from typing import Any

from verity.transaction_intelligence.infrastructure.evm_rpc import Endpoint

TX_HASH = "0x" + "ab" * 32
SENDER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
TOKEN = "0x5fbdb2315678afecb367f032d93f642f64180aa3"
SPENDER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8"
TRANSFER_TOPIC = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
APPROVAL_TOPIC = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"
MAX_HEX = "f" * 64


def word(address: str) -> str:
    return "0x" + "0" * 24 + address[2:]


def approve_input(spender: str = SPENDER, amount_hex: str = MAX_HEX) -> str:
    return "0x095ea7b3" + "0" * 24 + spender[2:] + amount_hex


def default_tx(**overrides: Any) -> dict[str, Any]:
    tx = {"hash": TX_HASH, "from": SENDER, "to": TOKEN, "value": "0x0",
          "input": approve_input(), "nonce": "0x7", "blockNumber": "0x64"}
    tx.update(overrides)
    return tx


def default_receipt(**overrides: Any) -> dict[str, Any]:
    receipt = {"transactionHash": TX_HASH, "status": "0x1", "blockNumber": "0x64",
               "gasUsed": "0xb4c8", "logs": [{
                   "address": TOKEN, "topics": [APPROVAL_TOPIC, word(SENDER), word(SPENDER)],
                   "data": "0x" + MAX_HEX}]}
    receipt.update(overrides)
    return receipt


class FakeNode:
    """Um nó por endpoint. `fail` força respostas de erro; `calls` registra os métodos."""

    def __init__(self, chain_id: int = 1, *, tx: dict[str, Any] | None = None,
                 receipt: dict[str, Any] | None = None, code: str = "0x6080",
                 latest: int = 0x70) -> None:
        self.chain_id = chain_id
        self.tx = default_tx() if tx is None else tx
        self.receipt = default_receipt() if receipt is None else receipt
        self.code = code
        self.latest = latest
        self.calls: list[str] = []
        self.fail: Callable[[str], tuple[int, bytes] | None] | None = None
        self.unknown_hash = False
        # ADR-0021: código por endereço (implementações de proxy) e slots de armazenamento.
        self.codes: dict[str, str] = {}
        self.storage: dict[tuple[str, str], str] = {}

    def __call__(self, endpoint: Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        request = json.loads(body)
        method = request["method"]
        self.calls.append(method)
        if self.fail is not None:
            forced = self.fail(method)
            if forced is not None:
                return forced
        result: Any
        if method == "eth_chainId":
            result = hex(self.chain_id)
        elif method == "eth_getTransactionByHash":
            result = None if self.unknown_hash else self.tx
        elif method == "eth_getTransactionReceipt":
            result = self.receipt
        elif method == "eth_getCode":
            result = self.codes.get(request["params"][0].lower(), self.code)
        elif method == "eth_getStorageAt":
            address, slot = request["params"][0].lower(), request["params"][1].lower()
            result = self.storage.get((address, slot), "0x" + "0" * 64)
        elif method == "eth_blockNumber":
            result = hex(self.latest)
        else:  # um nó real aceitaria; o adaptador nunca deve pedir
            raise AssertionError(f"unexpected method {method}")
        return 200, json.dumps({"jsonrpc": "2.0", "id": request["id"],
                                "result": result}).encode()


class Router:
    """Despacha por host para nós diferentes (primário e secundário)."""

    def __init__(self, nodes: dict[str, FakeNode]) -> None:
        self.nodes = nodes
        self.timeouts: list[int] = []

    def __call__(self, endpoint: Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        self.timeouts.append(timeout_ms)
        return self.nodes[endpoint.host](endpoint, body, timeout_ms)
