"""Contrato `simulation-evidence-v1` com Anvil real (ADR-0024, emenda de 2026-12-06; D-TX-5).

Gás e taxa efetivos, hash do código do destino e do contrato lido, e a fixture divergente usada
para validar R-TX-018 e R-TX-019 no backend."""

from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from verity_evm_simulator.anvil import (
    EXPECTED_DIVERGENT,
    EXPECTED_TOKEN,
    INVESTOR,
    OPERATOR,
    RECIPIENT,
    TOKEN_UNIT,
)

from .conftest import needs_anvil
from .test_integration_anvil import DEMO_TOKEN_RUNTIME_CODE_HASH

pytestmark = needs_anvil

# Keccak-256 do código de runtime da fixture divergente (solc fixado no Dockerfile). O perfil
# técnico do backend (`DIVERGENT_TOKEN_31337`) registra o mesmo valor.
DIVERGENT_RUNTIME_CODE_HASH = "0xcb39769e089ffae5e565119190927bb01b958719a9ad658c5c2778766df542de"


def scenario(client: TestClient, scenario_id: str) -> dict[str, Any]:
    body = client.get("/api/v1/scenarios").json()
    tx: dict[str, Any] = next(s["transaction"] for s in body["scenarios"]
                              if s["scenario_id"] == scenario_id)
    return tx


def simulate(client: TestClient, scenario_id: str) -> dict[str, Any]:
    response = client.post("/api/v1/simulations", json=scenario(client, scenario_id))
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


def account(state: dict[str, Any], address: str) -> dict[str, str]:
    return next(a for a in state["accounts"] if a["address"] == address)


def test_scenarios_list_the_divergent_fixture_with_its_role(client: TestClient) -> None:
    body = client.get("/api/v1/scenarios").json()
    assert {f["role"]: f["address"] for f in body["fixtures"]} == {
        "DEMO_TOKEN": EXPECTED_TOKEN, "DIVERGENT_TEST_CONTRACT": EXPECTED_DIVERGENT}
    ids = [s["scenario_id"] for s in body["scenarios"]]
    assert {"APPROVE_ABOVE_BALANCE", "DIVERGENT_APPROVE", "DIVERGENT_TRANSFER_EVENT"} <= set(ids)


def test_evidence_has_version_gas_price_fee_and_code_hashes(client: TestClient) -> None:
    result = simulate(client, "TOKEN_TRANSFER")
    assert result["evidence_version"] == "simulation-evidence-v1"
    receipt = result["receipt"]
    gas, price = int(receipt["gas_used"]), int(receipt["effective_gas_price"])
    assert gas > 0 and price > 0 and int(receipt["fee_wei"]) == gas * price
    assert result["target"] == {"address": EXPECTED_TOKEN,
                                "code_hash": DEMO_TOKEN_RUNTIME_CODE_HASH}
    assert result["token"]["code_hash"] == DEMO_TOKEN_RUNTIME_CODE_HASH
    assert result["token"]["role"] == "DEMO_TOKEN"


def test_native_transfer_separates_value_and_fee(client: TestClient) -> None:
    result = simulate(client, "NATIVE_TRANSFER")
    assert result["target"] == {"address": RECIPIENT, "code_hash": None}  # conta, sem código
    fee = int(result["receipt"]["fee_wei"])
    sender = int(account(result["after"], INVESTOR)["native_wei"]) \
        - int(account(result["before"], INVESTOR)["native_wei"])
    recipient = int(account(result["after"], RECIPIENT)["native_wei"]) \
        - int(account(result["before"], RECIPIENT)["native_wei"])
    assert (sender, recipient) == (-(10**17 + fee), 10**17)


def test_divergent_approve_moves_balance_without_transfer_event(client: TestClient) -> None:
    result = simulate(client, "DIVERGENT_APPROVE")
    assert result["receipt"]["status"] == "SUCCESS"
    assert result["target"]["code_hash"] == DIVERGENT_RUNTIME_CODE_HASH
    assert (result["token"]["address"], result["token"]["symbol"], result["token"]["role"]) == \
        (EXPECTED_DIVERGENT, "VXT", "DIVERGENT_TEST_CONTRACT")
    before, after = result["before"], result["after"]
    moved = int(account(before, INVESTOR)["token_units"]) \
        - int(account(after, INVESTOR)["token_units"])
    assert moved == 100 * TOKEN_UNIT
    assert int(account(after, OPERATOR)["token_units"]) == 100 * TOKEN_UNIT
    assert [log["event"] for log in result["receipt"]["logs"]] == ["Approval"]


def test_divergent_transfer_event_declares_twice_the_amount(client: TestClient) -> None:
    result = simulate(client, "DIVERGENT_TRANSFER_EVENT")
    [log] = result["receipt"]["logs"]
    assert (log["event"], log["value"]) == ("Transfer", str(100 * TOKEN_UNIT))
    received = int(account(result["after"], RECIPIENT)["token_units"]) \
        - int(account(result["before"], RECIPIENT)["token_units"])
    assert received == 50 * TOKEN_UNIT


def test_divergent_scenarios_also_restore_the_state(client: TestClient) -> None:
    first = simulate(client, "DIVERGENT_APPROVE")
    second = simulate(client, "DIVERGENT_APPROVE")
    assert first["before"] == second["before"]
    assert first["environment"]["state_restored"] is True


def test_above_balance_approval_runs_on_the_demo_token(client: TestClient) -> None:
    result = simulate(client, "APPROVE_ABOVE_BALANCE")
    assert result["receipt"]["status"] == "SUCCESS"
    assert int(account(result["before"], INVESTOR)["token_units"]) < 5_000 * TOKEN_UNIT
