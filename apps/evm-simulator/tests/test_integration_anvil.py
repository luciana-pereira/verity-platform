"""Integração API + Anvil real (sem mocks). Cada teste parte do estado inicial determinístico."""

from __future__ import annotations

import concurrent.futures
from pathlib import Path
from typing import Any

import httpx
import pytest
from Crypto.Hash import keccak
from fastapi.testclient import TestClient

from verity_evm_simulator import abi
from verity_evm_simulator.anvil import (
    EXPECTED_TOKEN,
    INITIAL_OPERATOR_ALLOWANCE,
    INVESTOR,
    INVESTOR_TOKENS,
    OPERATOR,
    RECIPIENT,
    TOKEN_UNIT,
    anvil_args,
)
from verity_evm_simulator.config import ANVIL_HOST, ANVIL_PORT

from .conftest import ORIGIN, needs_anvil

pytestmark = needs_anvil


def scenario(client: TestClient, scenario_id: str) -> dict[str, Any]:
    body = client.get("/api/v1/scenarios").json()
    return next(s["transaction"] for s in body["scenarios"] if s["scenario_id"] == scenario_id)


def simulate(client: TestClient, tx: dict[str, Any]) -> dict[str, Any]:
    response = client.post("/api/v1/simulations", json=tx)
    assert response.status_code == 200, response.text
    return response.json()


def account(state: dict[str, Any], address: str) -> dict[str, str]:
    return next(a for a in state["accounts"] if a["address"] == address)


def allowance(state: dict[str, Any], owner: str, spender: str) -> int:
    for item in state["allowances"]:
        if item["owner"] == owner and item["spender"] == spender:
            return int(item["token_units"])
    return 0


def test_startup_validates_chain_id_and_deploys_the_token(client: TestClient) -> None:
    health = client.get("/health")
    assert health.status_code == 200
    assert health.json() == {"status": "OK", "anvil": "OK", "chain_id": 31337}
    body = client.get("/api/v1/scenarios").json()
    assert body["token"] == {"address": EXPECTED_TOKEN, "symbol": "VDT", "decimals": 18}
    assert body["environment"]["public_blockchain"] is False


# Hash do código de runtime registrado no perfil técnico do DemoToken em Transaction Intelligence
# (`apps/backend/.../domain/catalog.py`, ADR-0016). Um teste do backend confere este valor.
DEMO_TOKEN_RUNTIME_CODE_HASH = "0x0122b31d8bf9bfb9038458128ee31044b9dff4ce566bcbceca9732af571deb4d"


def test_deployed_token_code_matches_the_backend_profile(client: TestClient) -> None:
    assert client.get("/health").status_code == 200
    response = httpx.post(f"http://{ANVIL_HOST}:{ANVIL_PORT}", timeout=5, json={
        "jsonrpc": "2.0", "id": 1, "method": "eth_getCode", "params": [EXPECTED_TOKEN, "latest"]})
    code = bytes.fromhex(response.json()["result"][2:])
    assert code, "token sem código"
    assert "0x" + keccak.new(digest_bits=256, data=code).hexdigest() == DEMO_TOKEN_RUNTIME_CODE_HASH


def test_initial_balance_and_allowance_come_from_the_contract(client: TestClient) -> None:
    result = simulate(client, scenario(client, "TOKEN_TRANSFER"))
    assert int(account(result["before"], INVESTOR)["token_units"]) == INVESTOR_TOKENS
    assert allowance(result["before"], INVESTOR, OPERATOR) == INITIAL_OPERATOR_ALLOWANCE


def test_limited_approval_executes_a_real_transaction(client: TestClient) -> None:
    result = simulate(client, scenario(client, "APPROVE_LIMITED"))
    tx = result["transaction"]
    assert tx["function"] == "approve(address,uint256)" and tx["executed_on"] == "ANVIL_LOCAL"
    assert tx["hash"].startswith("0x") and len(tx["hash"]) == 66
    assert result["receipt"]["status"] == "SUCCESS"
    assert int(result["receipt"]["block_number"]) > 0 and int(result["receipt"]["gas_used"]) > 0
    assert result["receipt"]["logs"] == [{"event": "Approval", "owner": INVESTOR,
                                          "spender": OPERATOR, "value": str(100 * TOKEN_UNIT)}]
    assert allowance(result["before"], INVESTOR, OPERATOR) == 200 * TOKEN_UNIT
    assert allowance(result["after"], INVESTOR, OPERATOR) == 100 * TOKEN_UNIT
    assert {"kind": "ALLOWANCE", "account": INVESTOR, "spender": OPERATOR,
            "before": str(200 * TOKEN_UNIT), "after": str(100 * TOKEN_UNIT)} in result["changes"]


def test_unlimited_approval_sets_max_uint256(client: TestClient) -> None:
    result = simulate(client, scenario(client, "APPROVE_UNLIMITED"))
    assert allowance(result["after"], INVESTOR, OPERATOR) == abi.MAX_UINT256
    item = next(a for a in result["after"]["allowances"] if a["spender"] == OPERATOR)
    assert item["unlimited"] == "true"
    # Autorizar não move tokens.
    assert not [c for c in result["changes"] if c["kind"] == "TOKEN_BALANCE"]


def test_token_transfer_moves_balances(client: TestClient) -> None:
    result = simulate(client, scenario(client, "TOKEN_TRANSFER"))
    remaining = INVESTOR_TOKENS - 50 * TOKEN_UNIT
    assert int(account(result["after"], INVESTOR)["token_units"]) == remaining
    assert int(account(result["after"], RECIPIENT)["token_units"]) == 50 * TOKEN_UNIT
    assert result["receipt"]["logs"][0]["event"] == "Transfer"


def test_transfer_from_consumes_the_existing_allowance(client: TestClient) -> None:
    result = simulate(client, scenario(client, "TRANSFER_FROM"))
    assert result["receipt"]["status"] == "SUCCESS"
    assert allowance(result["after"], INVESTOR, OPERATOR) == 180 * TOKEN_UNIT
    assert int(account(result["after"], OPERATOR)["token_units"]) == 20 * TOKEN_UNIT


def test_transfer_from_above_the_allowance_is_rejected_by_the_contract(
        client: TestClient) -> None:
    result = simulate(client, scenario(client, "TRANSFER_FROM_REJECTED"))
    assert result["receipt"]["status"] == "REVERTED"
    assert result["receipt"]["logs"] == []
    assert not [c for c in result["changes"] if c["kind"] != "NATIVE_BALANCE"]


def test_native_transfer(client: TestClient) -> None:
    result = simulate(client, scenario(client, "NATIVE_TRANSFER"))
    assert result["transaction"]["function"] == "NATIVE_TRANSFER"
    before = int(account(result["before"], RECIPIENT)["native_wei"])
    assert int(account(result["after"], RECIPIENT)["native_wei"]) == before + 10**17


def test_state_is_restored_after_each_simulation(client: TestClient) -> None:
    first = simulate(client, scenario(client, "APPROVE_UNLIMITED"))
    second = simulate(client, scenario(client, "TOKEN_TRANSFER"))
    assert second["before"] == first["before"]
    assert first["environment"]["state_restored"] is True
    # O revert também desfaz o bloco: a transação repetida entra no mesmo número de bloco.
    again = simulate(client, scenario(client, "TOKEN_TRANSFER"))
    assert again["receipt"]["block_number"] == second["receipt"]["block_number"]
    # Saldos de token e autorizações iguais; o gás em ETH de teste pode variar com a taxa base.
    tokens = lambda s: [a["token_units"] for a in s["accounts"]]  # noqa: E731
    assert tokens(again["after"]) == tokens(second["after"])
    assert again["after"]["allowances"] == second["after"]["allowances"]


def test_concurrent_simulations_do_not_leak_state(client: TestClient) -> None:
    ids = ["APPROVE_UNLIMITED", "TOKEN_TRANSFER", "TRANSFER_FROM", "NATIVE_TRANSFER"] * 2
    txs = [scenario(client, i) for i in ids]
    baseline = simulate(client, txs[0])["before"]
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(lambda tx: client.post("/api/v1/simulations", json=tx), txs))
    ok = [r.json() for r in results if r.status_code == 200]
    busy = [r for r in results if r.status_code == 503]
    assert len(ok) + len(busy) == len(txs) and ok
    assert all(r.json()["error"] == "SIMULATOR_BUSY" for r in busy)
    assert all(result["before"] == baseline for result in ok)


@pytest.mark.parametrize(("payload", "status", "code"), [
    ({"chain_id": 1}, 422, "CHAIN_NOT_ALLOWED"),
    ({"to": EXPECTED_TOKEN.lower().replace("5fbd", "5FBd")}, 422, "ADDRESS_CHECKSUM_INVALID"),
    ({"data": "0x40c10f19" + "00" * 64}, 422, "FUNCTION_NOT_IN_DEMO_CATALOG"),
    ({"to": "0x000000000000000000000000000000000000dEaD"}, 422, "TARGET_NOT_IN_DEMO_CATALOG"),
    ({"extra": "SEGREDO-ECO"}, 422, "INVALID_REQUEST"),
    ({"chain_id": "31337"}, 422, "INVALID_REQUEST"),
    ({"value": "1.5"}, 422, "INVALID_REQUEST"),
    ({"data": "0xzz"}, 422, "INVALID_REQUEST"),
])
def test_invalid_payloads(client: TestClient, payload: dict[str, Any], status: int,
                          code: str) -> None:
    tx = {**scenario(client, "TOKEN_TRANSFER"), **payload}
    response = client.post("/api/v1/simulations", json=tx)
    assert response.status_code == status
    assert response.json()["error"] == code
    assert "SEGREDO-ECO" not in response.text and "1.5" not in response.text  # sem eco


def test_oversized_body_gets_413(client: TestClient) -> None:
    response = client.post("/api/v1/simulations", content=b"{" + b" " * 9000 + b"}",
                           headers={"content-type": "application/json"})
    assert response.status_code == 413


def test_cors_only_for_the_configured_origin(client: TestClient) -> None:
    allowed = client.get("/api/v1/scenarios", headers={"Origin": ORIGIN})
    assert allowed.headers.get("access-control-allow-origin") == ORIGIN
    other = client.get("/api/v1/scenarios", headers={"Origin": "https://evil.example"})
    assert "access-control-allow-origin" not in other.headers
    preflight = client.options("/api/v1/simulations", headers={
        "Origin": "https://evil.example", "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in preflight.headers


def test_there_is_no_rpc_proxy(client: TestClient) -> None:
    rpc_body = {"jsonrpc": "2.0", "id": 1, "method": "anvil_setBalance",
                "params": [INVESTOR, "0x1"]}
    for path in ["/", "/rpc", "/api/v1/rpc", "/api/v1/simulations"]:
        response = client.post(path, json=rpc_body)
        assert response.status_code in {404, 405, 422}
    paths = {getattr(route, "path", "") for route in client.app.routes}  # type: ignore[attr-defined]
    assert paths == {"/health", "/api/v1/scenarios", "/api/v1/simulations"}


def test_security_headers_and_no_docs(client: TestClient) -> None:
    response = client.get("/health")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert response.headers["cache-control"] == "no-store"
    for path in ["/docs", "/openapi.json", "/redoc"]:
        assert client.get(path).status_code == 404


def _listening(port: int) -> set[str]:
    """Endereços locais em LISTEN na porta, lidos de /proc/net/tcp e tcp6 (Linux)."""
    found: set[str] = set()
    for table in ("/proc/net/tcp", "/proc/net/tcp6"):
        path = Path(table)
        if not path.exists():
            continue
        for line in path.read_text().splitlines()[1:]:
            local, state = line.split()[1], line.split()[3]
            address, port_hex = local.rsplit(":", 1)
            if state == "0A" and int(port_hex, 16) == port:
                found.add(address)
    return found


def test_anvil_listens_only_on_loopback(client: TestClient) -> None:
    assert anvil_args()[:2] == ["--host", "127.0.0.1"]
    assert "--fork-url" not in anvil_args()
    addresses = _listening(8545)
    assert addresses == {"0100007F"}  # 127.0.0.1, nada em 0.0.0.0 nem em IPv6
