"""API de consulta on-chain e de redes (ADR-0020, emenda D3), com RPC simulado e com Anvil real.

O teste com Anvil só roda com `VERITY_TEST_EVM_RPC_URL` (um Anvil iniciado com `--chain-id 1`,
como no CI). Nenhum teste fala com rede pública.
"""

import json
import os
import urllib.request
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from tests.unit.transaction_intelligence.fake_rpc import TX_HASH, FakeNode, Router
from verity.main import create_app
from verity.shared.config import Settings
from verity.transaction_intelligence.application.chain_types import ChainReadError, ReadFailure
from verity.transaction_intelligence.infrastructure.evm_rpc import (
    Endpoint,
    MultiChainReader,
    build_chain_reader,
)

LOOKUPS = "/api/v1/transactions/lookups"
SECRET = "SEGREDO-CHAVE-DO-PROVEDOR-123"
Factory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> Iterator[Factory]:
    url = f"sqlite:///{tmp_path / 'chain.db'}"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = url
    command.upgrade(config, "head")

    def factory(reader: MultiChainReader | None = None, **overrides: Any) -> TestClient:
        settings = Settings(app_env="test", database_url=url, **overrides)
        return TestClient(create_app(settings, FixedClock(), chain_reader=reader),
                          raise_server_exceptions=False)

    yield factory


def fake_reader(node: FakeNode) -> MultiChainReader:
    return build_chain_reader({"ETHEREUM": (f"https://rpc.example/{SECRET}", None)},
                              frozenset({"rpc.example"}), Router({"rpc.example": node}),
                              lambda: 0)


def test_lookup_returns_on_chain_facts_and_the_static_analysis(make_client: Factory) -> None:
    body = make_client(fake_reader(FakeNode())).post(
        LOOKUPS, json={"chain_id": 1, "tx_hash": TX_HASH}).json()
    assert body["result"] == "FOUND" and body["source"] == "PUBLIC_NETWORK_READ"
    assert body["network"]["name"] == "Ethereum"
    chain = body["on_chain"]
    assert chain["status"] == "SUCCESS" and chain["block_number"] == "100"
    assert chain["confirmations"] == str(0x70 - 100 + 1)
    assert chain["destination_has_code"] is True and chain["rpc_role"] == "PRIMARY"
    assert body["events"][0]["kind"] == "APPROVAL"
    assert body["analysis"]["call"]["signature"] == "approve(address,uint256)"
    assert "NO_SIGNING_OR_BROADCAST" in body["limitations"]
    assert SECRET not in json.dumps(body) and "rpc.example" not in json.dumps(body)
    # Leitura, decodificação e simulação separadas: a consulta nunca se declara simulação.
    assert "NOT_A_SIMULATION" in body["limitations"]
    assert body["analysis"]["mode"] == "STATIC"
    assert body["analysis"]["simulation"] == "NOT_REQUESTED"


def test_lookup_without_configuration_is_unavailable_not_inferred(make_client: Factory) -> None:
    body = make_client().post(LOOKUPS, json={"chain_id": 8453, "tx_hash": TX_HASH}).json()
    assert body["result"] == "UNAVAILABLE"
    assert body["reason_codes"] == [ReadFailure.NOT_CONFIGURED.value]
    assert "on_chain" not in body and "analysis" not in body


@pytest.mark.parametrize(("payload", "field"), [
    ({"chain_id": 31337, "tx_hash": TX_HASH}, "chain_id"),
    ({"chain_id": 11155111, "tx_hash": TX_HASH}, "chain_id"),
    ({"chain_id": 1, "tx_hash": "0x1234"}, "tx_hash"),
])
def test_lookup_rejections(make_client: Factory, payload: dict[str, Any], field: str) -> None:
    body = make_client(fake_reader(FakeNode())).post(LOOKUPS, json=payload).json()
    assert body["result"] == "REJECTED" and body["field"] == field


@pytest.mark.parametrize("payload", [
    {"chain_id": "1", "tx_hash": TX_HASH}, {"chain_id": 1}, {"chain_id": 1, "tx_hash": TX_HASH,
                                                             "rpc_url": "https://evil.example"},
])
def test_lookup_payload_is_strict_and_has_no_rpc_parameter(make_client: Factory,
                                                           payload: dict[str, Any]) -> None:
    response = make_client(fake_reader(FakeNode())).post(LOOKUPS, json=payload)
    assert response.status_code == 422
    assert "evil.example" not in response.text


def test_networks_report_read_availability_without_endpoints(make_client: Factory) -> None:
    body = make_client(fake_reader(FakeNode())).get("/api/v1/transactions/networks").json()
    reads = {n["chain_id"]: n["read"] for n in body["networks"]}
    assert reads == {31337: "LOCAL_ONLY", 1: "AVAILABLE", 137: "NOT_CONFIGURED",
                     56: "NOT_CONFIGURED", 42161: "NOT_CONFIGURED", 8453: "NOT_CONFIGURED"}
    assert SECRET not in json.dumps(body) and "rpc.example" not in json.dumps(body)


def test_settings_build_readers_and_reject_hosts_outside_the_allowlist(
        make_client: Factory) -> None:
    client = make_client(evm_rpc_allowed_hosts="rpc.example",
                         evm_rpc_base_primary=f"https://rpc.example/{SECRET}")
    reads = {n["chain_id"]: n["read"]
             for n in client.get("/api/v1/transactions/networks").json()["networks"]}
    assert reads[8453] == "AVAILABLE" and reads[1] == "NOT_CONFIGURED"
    with pytest.raises(ValueError) as error:
        make_client(evm_rpc_allowed_hosts="rpc.example",
                    evm_rpc_base_primary=f"https://other.example/{SECRET}")
    assert SECRET not in str(error.value)


def test_secret_rpc_url_is_masked_in_settings_repr() -> None:
    settings = Settings(app_env="test", evm_rpc_ethereum_primary=f"https://rpc.example/{SECRET}")
    assert SECRET not in repr(settings) and SECRET not in str(settings.model_dump())


def test_lookups_share_the_transaction_rate_limit(make_client: Factory) -> None:
    client = make_client(fake_reader(FakeNode()), rate_limit_verification_per_minute=2)
    codes = [client.post(LOOKUPS, json={"chain_id": 1, "tx_hash": TX_HASH}).status_code
             for _ in range(3)]
    assert codes == [200, 200, 429]


# ---------------------------------------------------------------- Anvil real (chain ID 1)

ANVIL_URL = os.environ.get("VERITY_TEST_EVM_RPC_URL")
needs_anvil = pytest.mark.skipif(not ANVIL_URL, reason="VERITY_TEST_EVM_RPC_URL não definida")
ANVIL_SENDER = "0xf39fd6e51aad88f6f4ce6ab8827279cfffb92266"
ANVIL_OTHER = "0x70997970c51812dc3a010c7d01b50e0d17dc79c8"


def _anvil_transport(endpoint: Endpoint, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
    """Só para teste: HTTP simples até o Anvil local. Em produção o transporte é o HTTPS fixado,
    que recusa loopback; aqui o restante do adaptador (JSON-RPC, chain ID, validação) é o real."""
    if not ANVIL_URL:
        raise AssertionError("anvil url")
    request = urllib.request.Request(ANVIL_URL, data=body,  # noqa: S310 - URL de teste local
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout_ms / 1000) as response:  # noqa: S310
        return response.status, response.read()


def _anvil(method: str, params: list[Any]) -> Any:
    _status, raw = _anvil_transport(Endpoint("anvil", "/", None), json.dumps(  # type: ignore[arg-type]
        {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode(), 5000)
    return json.loads(raw)["result"]


@needs_anvil
def test_reads_a_real_transaction_from_anvil_through_the_adapter(make_client: Factory) -> None:
    # Transação real minerada no Anvil (chain ID 1, contas padrão sem valor): approve ilimitado.
    data = "0x095ea7b3" + "0" * 24 + ANVIL_OTHER[2:] + "f" * 64
    tx_hash = _anvil("eth_sendTransaction", [{"from": ANVIL_SENDER, "to": ANVIL_OTHER,
                                              "data": data, "gas": "0x30000"}])
    reader = build_chain_reader({"ETHEREUM": ("https://anvil.test/", None)},
                                frozenset({"anvil.test"}), _anvil_transport)
    body = make_client(reader).post(LOOKUPS, json={"chain_id": 1, "tx_hash": tx_hash}).json()
    assert body["result"] == "FOUND", body
    assert body["on_chain"]["status"] == "SUCCESS"
    assert body["on_chain"]["destination_has_code"] is False  # destino é uma conta, não contrato
    assert body["analysis"]["call"]["signature"] == "approve(address,uint256)"
    assert body["analysis"]["call"]["params"][1]["value"] == str(2**256 - 1)


@needs_anvil
def test_anvil_with_a_different_chain_id_is_refused() -> None:
    # O mesmo nó (chain ID 1) configurado como Polygon (137): recusado antes de qualquer leitura.
    reader = build_chain_reader({"POLYGON": ("https://anvil.test/", None)},
                                frozenset({"anvil.test"}), _anvil_transport)
    with pytest.raises(ChainReadError) as error:
        reader.read_transaction(137, bytes(32))
    assert error.value.failure is ReadFailure.CHAIN_ID_MISMATCH


def test_the_read_port_has_no_write_sign_or_simulate_operation() -> None:
    from verity.transaction_intelligence.application.ports import ChainReaderPort

    operations = {name for name in vars(ChainReaderPort) if not name.startswith("_")}
    # read_contract_state: código e slots, só leitura (ADR-0021). Nada de envio ou assinatura.
    assert operations == {"availability", "read_transaction", "read_contract_state"}

