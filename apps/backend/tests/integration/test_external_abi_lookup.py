"""ADR-0021 de ponta a ponta: leitura de estado por RPC (simulado e Anvil) e a consulta com ABI
externa. O Sourcify é sempre simulado (respostas gravadas); nenhum teste chama o serviço real.
"""

import json
from collections.abc import Callable, Iterator, Mapping
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.integration.test_chain_lookup_api import _anvil, _anvil_transport, needs_anvil
from tests.support import BACKEND_DIR, FixedClock
from tests.unit.transaction_intelligence.fake_rpc import TOKEN, TX_HASH, FakeNode, Router
from verity.main import create_app
from verity.shared.config import Settings
from verity.transaction_intelligence.application.chain_types import ChainReadError, ReadFailure
from verity.transaction_intelligence.domain.external_abi import (
    EIP1967_ADMIN_SLOT,
    EIP1967_IMPLEMENTATION_SLOT,
    EIP1967_SLOTS,
)
from verity.transaction_intelligence.infrastructure import evm_rpc
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    MultiChainReader,
    build_chain_reader,
)

LOOKUPS = "/api/v1/transactions/lookups"
ADDRESS = bytes.fromhex(TOKEN[2:])
APPROVE_ABI = [{"type": "function", "name": "approve", "stateMutability": "nonpayable",
                "inputs": [{"name": "spender", "type": "address"},
                           {"name": "amount", "type": "uint256"}]}]
SOURCIFY_OK = {"match": "exact_match", "creationMatch": "exact_match",
               "runtimeMatch": "exact_match", "chainId": "1", "address": TOKEN,
               "abi": APPROVE_ABI, "runtimeBytecode": {"onchainBytecode": "0x6080"}}
Factory = Callable[..., TestClient]


def reader_for(node: FakeNode) -> MultiChainReader:
    return build_chain_reader({"ETHEREUM": ("https://rpc.example/", None)},
                              frozenset({"rpc.example"}), Router({"rpc.example": node}),
                              lambda: 0)


# ------------------------------------------------------------------- leitura de estado (RPC)

def test_contract_state_reads_code_and_eip1967_slots_through_the_existing_adapter() -> None:
    node = FakeNode()
    impl = "0x" + "e7" * 20
    node.storage[(TOKEN, "0x" + EIP1967_IMPLEMENTATION_SLOT.hex())] = "0x" + "0" * 24 + impl[2:]
    state = reader_for(node).read_contract_state(1, ADDRESS, EIP1967_SLOTS, 3000)
    assert state.code == bytes.fromhex("6080")
    assert state.slot(EIP1967_IMPLEMENTATION_SLOT) == bytes(12) + bytes.fromhex(impl[2:])
    assert state.slot(EIP1967_ADMIN_SLOT) == bytes(32)
    assert set(node.calls) <= evm_rpc.READ_METHODS
    assert node.calls.count("eth_getStorageAt") == 3


@pytest.mark.parametrize("bad", ["0x1234", "0x" + "0" * 66, "not hex", None])
def test_an_invalid_storage_answer_is_rejected(bad: Any) -> None:
    node = FakeNode()
    node.fail = lambda method: ((200, json.dumps({"jsonrpc": "2.0", "id": len(node.calls),
                                                  "result": bad}).encode())
                                if method == "eth_getStorageAt" else None)
    with pytest.raises(ChainReadError) as error:
        reader_for(node).read_contract_state(1, ADDRESS, EIP1967_SLOTS, 3000)
    assert error.value.failure is ReadFailure.INVALID_RESPONSE


def test_the_state_read_refuses_odd_requests_before_any_call() -> None:
    node = FakeNode()
    reader = reader_for(node)
    for address, slots in ((ADDRESS[:19], ()), (ADDRESS, (*EIP1967_SLOTS, bytes(32))),
                           (ADDRESS, (b"\x01",))):
        with pytest.raises(ChainReadError):
            reader.read_contract_state(1, address, slots, 3000)
    with pytest.raises(ChainReadError) as error:
        reader.read_contract_state(137, ADDRESS, (), 3000)
    assert error.value.failure is ReadFailure.NOT_CONFIGURED
    assert node.calls == []


@needs_anvil
def test_contract_state_against_a_real_anvil() -> None:
    target = "0x" + "c0" * 20
    impl_word = "0x" + "0" * 24 + "e7" * 20
    _anvil("anvil_setCode", [target, "0x6080604052"])
    _anvil("anvil_setStorageAt", [target, "0x" + EIP1967_IMPLEMENTATION_SLOT.hex(), impl_word])
    reader = build_chain_reader({"ETHEREUM": ("https://anvil.test/", None)},
                                frozenset({"anvil.test"}), _anvil_transport)
    state = reader.read_contract_state(1, bytes.fromhex(target[2:]), EIP1967_SLOTS, 5000)
    assert state.code == bytes.fromhex("6080604052")
    assert state.slot(EIP1967_IMPLEMENTATION_SLOT) == bytes.fromhex(impl_word[2:])
    assert state.slot(EIP1967_ADMIN_SLOT) == bytes(32)


# ------------------------------------------------------------------- consulta pela API

@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Factory]:
    url = f"sqlite:///{tmp_path / 'abi.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(node: FakeNode, **overrides: Any) -> TestClient:
        settings = Settings(app_env="test", database_url=url, **overrides)
        return TestClient(create_app(settings, FixedClock(), chain_reader=reader_for(node)),
                          raise_server_exceptions=False)
    yield factory


@pytest.fixture
def sourcify(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """Substitui o GET HTTPS fixado por respostas gravadas; registra os pedidos."""
    state: dict[str, Any] = {"status": 200, "body": SOURCIFY_OK, "calls": []}

    def fake_get(self: object, host: str, path: str, headers: Mapping[str, str],
                 timeout_ms: int) -> tuple[int, str | None, bytes]:
        state["calls"].append((host, path))
        return state["status"], None, json.dumps(state["body"]).encode()

    monkeypatch.setattr(evm_rpc.PinnedHttpsTransport, "get", fake_get)
    return state


def lookup(client: TestClient) -> dict[str, Any]:
    response = client.post(LOOKUPS, json={"chain_id": 1, "tx_hash": TX_HASH})
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    return body


def test_disabled_by_default_and_never_contacts_sourcify(make_client: Factory,
                                                         sourcify: dict[str, Any]) -> None:
    assert Settings(app_env="test").sourcify_enabled is False
    body = lookup(make_client(FakeNode()))
    assert body["external_decoding"]["status"] == "DISABLED"
    assert body["external_decoding"]["params"] == []
    assert sourcify["calls"] == []


def test_enabled_lookup_shows_the_labelled_auxiliary_decoding(make_client: Factory,
                                                              sourcify: dict[str, Any]) -> None:
    body = lookup(make_client(FakeNode(), sourcify_enabled=True))
    ext = body["external_decoding"]
    assert ext["status"] == "DECODED_WITH_EXTERNAL_ABI"
    assert ext["source"] == "SOURCIFY" and ext["label"] == "EXTERNAL_SOURCE_SOURCIFY"
    assert ext["auxiliary"] is True and ext["match"] == "exact_match"
    assert ext["contract"].lower() == TOKEN and ext["chain_id"] == 1 and ext["checked_at"]
    assert ext["function"]["signature"] == "approve(address,uint256)"
    assert [p["name"] for p in ext["params"]] == ["spender", "amount"]
    assert "EXTERNAL_ABI_NOT_PROOF_OF_LEGITIMACY" in ext["reasons"]
    assert sourcify["calls"] == [("sourcify.dev", f"/server/v2/contract/1/{TOKEN}"
                                  "?fields=abi,runtimeBytecode.onchainBytecode")]


@pytest.mark.parametrize(("status", "body", "expected"), [
    (200, SOURCIFY_OK, "DECODED_WITH_EXTERNAL_ABI"),
    (404, {**SOURCIFY_OK, "match": None, "creationMatch": None, "runtimeMatch": None},
     "NOT_VERIFIED"),
    (503, {}, "SOURCE_UNAVAILABLE"),
    (429, {}, "SOURCE_UNAVAILABLE"),
    (200, {**SOURCIFY_OK, "chainId": "137"}, "INCONCLUSIVE"),
    (200, {**SOURCIFY_OK, "abi": [{"type": "function", "name": "bad name"}]}, "INCONCLUSIVE"),
])
def test_the_deterministic_analysis_is_identical_whatever_sourcify_does(
        make_client: Factory, sourcify: dict[str, Any], status: int, body: Any,
        expected: str) -> None:
    baseline = lookup(make_client(FakeNode()))
    sourcify.update(status=status, body=body)
    enriched = lookup(make_client(FakeNode(), sourcify_enabled=True))
    assert enriched["external_decoding"]["status"] == expected
    assert enriched["analysis"] == baseline["analysis"]  # risco, nível, motivos e decodificação
    assert enriched["result"] == baseline["result"] == "FOUND"
