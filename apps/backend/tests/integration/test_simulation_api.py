"""Simulação pela API principal (D-TX-5; ADR-0024, emenda de 2026-12-06).

- Com porta sintética: contrato da resposta, origem das evidências, Lina e recusa de evidência
  enviada pelo cliente.
- Integração real backend → simulador → análise: com `VERITY_TEST_SIMULATOR_URL` apontando para
  um simulador local (Anvil real, loopback). Sem a variável, esses testes são ignorados.
"""

import json
import logging
import os
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from tests.unit.transaction_intelligence.simulation_support import (
    ANA,
    BRUNO,
    OPERATOR,
    TODAY,
    UNIT,
    FakeSimulator,
    approval_event,
    evidence,
    to_checksum_bytes,
    transfer_event,
)
from tests.unit.transaction_intelligence.support import DEMO_TOKEN, approve, transfer
from verity.lina_chat.domain.analysis_context import project
from verity.main import create_app
from verity.shared.config import Settings
from verity.transaction_intelligence.domain.simulation import SimulationFailure

ANALYSES = "/api/v1/transactions/analyses"
ANA_ADDR, BRUNO_ADDR, OPERATOR_ADDR = (to_checksum_bytes(a) for a in (ANA, BRUNO, OPERATOR))
ClientFactory = Callable[..., TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> ClientFactory:
    path = tmp_path / "simulation.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{path}"
    command.upgrade(config, "head")

    def factory(port: FakeSimulator | None = None, **settings: Any) -> TestClient:
        app = create_app(Settings(app_env="test", database_url=f"sqlite:///{path}", **settings),
                         FixedClock(TODAY), simulation_port=port)
        return TestClient(app)
    return factory


def body(data: str, **extra: Any) -> dict[str, Any]:
    return {"chain_id": 31337, "from": ANA_ADDR, "to": DEMO_TOKEN, "value": "0", "data": data,
            "simulate": True, **extra}


def outcome(result: dict[str, Any], rule_id: str) -> str:
    value: str = next(f["outcome"] for f in result["findings"] if f["rule_id"] == rule_id)
    return value


def test_simulated_analysis_is_labelled_as_local_simulation(make_client: ClientFactory) -> None:
    port = FakeSimulator(evidence(token={ANA: -50 * UNIT, BRUNO: 50 * UNIT},
                                  events=(transfer_event(ANA, BRUNO, 50 * UNIT),)))
    result = make_client(port).post(ANALYSES, json=body(transfer(BRUNO_ADDR, 50 * UNIT))).json()
    assert (result["mode"], result["simulation"], result["simulation_reason"]) == \
        ("SIMULATED", "COMPLETED", None)
    assert result["ruleset_version"] == "1.2.0"
    sim = result["simulation_evidence"]
    assert (sim["origin"], sim["executed_on"], sim["real_execution"],
            sim["on_chain_observation"], sim["state_restored"]) == \
        ("SIMULATION", "ANVIL_LOCAL_SIMULATOR", False, False, True)
    assert sim["receipt"]["fee_wei"] == str(int(sim["receipt"]["gas_used"])
                                            * int(sim["receipt"]["effective_gas_price"]))
    assert {(c["role"], c["delta"]) for c in sim["token_changes"]} == {
        ("sender", str(-50 * UNIT)), ("recipient", str(50 * UNIT))}
    assert result["contract"]["profile_status"] == "PROFILE_MATCHED"
    r017 = next(f for f in result["findings"] if f["rule_id"] == "R-TX-017")
    assert r017["evidence"][0]["origin"] == "SIMULATION"
    r001 = next(f for f in result["findings"] if f["rule_id"] == "R-TX-001")
    assert r001["evidence"][0]["origin"] == "STATIC_ANALYSIS"
    assert "SIMULATED_LOCAL_STATE_ONLY" in result["limitations"]


def test_divergent_evidence_triggers_r018_and_r019(make_client: ClientFactory) -> None:
    port = FakeSimulator(evidence(token={ANA: -100 * UNIT, OPERATOR: 100 * UNIT},
                                  allowances={(ANA, OPERATOR): 100 * UNIT},
                                  events=(approval_event(ANA, OPERATOR, 100 * UNIT),)))
    result = make_client(port).post(ANALYSES, json=body(approve(OPERATOR_ADDR, 100 * UNIT))).json()
    assert (outcome(result, "R-TX-018"), outcome(result, "R-TX-019")) == ("TRIGGERED",
                                                                          "TRIGGERED")
    assert result["summary"]["highest_level"] == "HIGH"


@pytest.mark.parametrize("failure", [SimulationFailure.SIMULATOR_TIMEOUT,
                                     SimulationFailure.SIMULATOR_UNAVAILABLE,
                                     SimulationFailure.SIMULATOR_INVALID_RESPONSE])
def test_unavailable_simulator_keeps_the_static_analysis(make_client: ClientFactory,
                                                         failure: SimulationFailure) -> None:
    result = make_client(FakeSimulator(failure)).post(
        ANALYSES, json=body(approve(OPERATOR_ADDR, 2**256 - 1))).json()
    assert (result["mode"], result["simulation"], result["simulation_reason"]) == \
        ("STATIC", "SIMULATION_UNAVAILABLE", failure.value)
    assert result["simulation_evidence"] is None
    assert outcome(result, "R-TX-020") == "TRIGGERED"
    assert outcome(result, "R-TX-001") == "TRIGGERED"
    assert result["call"]["function_id"] == "F-03" and result["permissions"]


def test_without_simulator_url_simulation_is_not_configured(make_client: ClientFactory) -> None:
    result = make_client().post(ANALYSES, json=body(transfer(BRUNO_ADDR, 1))).json()
    assert result["simulation_reason"] == "SIMULATOR_NOT_CONFIGURED"
    assert result["ruleset_version"] == "1.1.0"  # simulador não ligado: RuleSet 1.1.0
    assert result["mode"] == "STATIC"


@pytest.mark.parametrize("injected", [
    {"simulation_evidence": {"receipt": {"status": "SUCCESS"}}},
    {"simulation_result": "COMPLETED"},
    {"mode": "SIMULATED"},
    {"runtime_code_hash": "0x" + "00" * 32},
])
def test_client_cannot_inject_simulation_evidence(make_client: ClientFactory,
                                                  injected: dict[str, Any]) -> None:
    port = FakeSimulator(evidence())
    response = make_client(port).post(ANALYSES, json=body(transfer(BRUNO_ADDR, 1), **injected))
    assert response.status_code == 422
    assert port.calls == []


@pytest.mark.parametrize("chain_id", [1, 137, 56, 42161, 8453])
def test_public_networks_stay_static(make_client: ClientFactory, chain_id: int) -> None:
    port = FakeSimulator(evidence())
    result = make_client(port).post(ANALYSES, json=body(transfer(BRUNO_ADDR, 1),
                                                        chain_id=chain_id)).json()
    assert (result["mode"], result["simulation_reason"]) == ("STATIC", "SIMULATION_NOT_SUPPORTED")
    assert result["network"]["chain_id"] == chain_id
    assert port.calls == []


def test_lina_gets_only_codes_and_counts(make_client: ClientFactory) -> None:
    port = FakeSimulator(evidence(token={ANA: -50 * UNIT, BRUNO: 50 * UNIT},
                                  events=(transfer_event(ANA, BRUNO, 100 * UNIT),)))
    result = make_client(port).post(ANALYSES, json=body(transfer(BRUNO_ADDR, 50 * UNIT))).json()
    facts = project("TRANSACTION_ANALYSIS", result)["facts"]
    assert facts["simulation_evidence"] == {
        "origin": "SIMULATION", "real_execution": False, "on_chain_observation": False,
        "receipt_status": "SUCCESS", "token_changes": 2, "allowance_changes": 0,
        "native_changes": 1, "events": 1}
    text = json.dumps(facts).lower()
    # Os números dos parâmetros já iam à Lina antes; ficam de fora endereços e hashes.
    for forbidden in (ANA_ADDR[2:].lower(), BRUNO_ADDR[2:].lower(), "00" * 32):
        assert forbidden not in text


# ------------------------------------------------ integração real: backend → simulador → análise

SIMULATOR_URL = os.environ.get("VERITY_TEST_SIMULATOR_URL")
needs_simulator = pytest.mark.skipif(not SIMULATOR_URL,
                                     reason="VERITY_TEST_SIMULATOR_URL não definida")

# Resultado esperado por cenário do simulador (Anvil real, fixtures sintéticas).
EXPECTED: dict[str, dict[str, str]] = {
    "APPROVE_LIMITED": {"R-TX-017": "NOT_TRIGGERED", "R-TX-018": "NOT_TRIGGERED",
                        "R-TX-019": "NOT_TRIGGERED", "R-TX-002": "NOT_TRIGGERED"},
    "APPROVE_UNLIMITED": {"R-TX-001": "TRIGGERED", "R-TX-002": "NOT_TRIGGERED",
                          "R-TX-018": "NOT_TRIGGERED", "R-TX-019": "NOT_TRIGGERED"},
    "APPROVE_ABOVE_BALANCE": {"R-TX-002": "TRIGGERED", "R-TX-018": "NOT_TRIGGERED",
                              "R-TX-019": "NOT_TRIGGERED"},
    "TOKEN_TRANSFER": {"R-TX-017": "NOT_TRIGGERED", "R-TX-018": "NOT_TRIGGERED",
                       "R-TX-019": "NOT_TRIGGERED"},
    "TRANSFER_FROM": {"R-TX-018": "NOT_TRIGGERED", "R-TX-019": "NOT_TRIGGERED"},
    "TRANSFER_FROM_REJECTED": {"R-TX-017": "TRIGGERED", "R-TX-018": "NOT_EVALUATED",
                               "R-TX-019": "NOT_EVALUATED"},
    "NATIVE_TRANSFER": {"R-TX-018": "NOT_TRIGGERED", "R-TX-022": "NOT_TRIGGERED",
                        "R-TX-023": "NOT_TRIGGERED"},
    "DIVERGENT_APPROVE": {"R-TX-018": "TRIGGERED", "R-TX-019": "TRIGGERED"},
    "DIVERGENT_TRANSFER_EVENT": {"R-TX-018": "NOT_TRIGGERED", "R-TX-019": "TRIGGERED"},
}


@needs_simulator
def test_every_simulator_scenario_through_the_real_simulator(
        make_client: ClientFactory, caplog: pytest.LogCaptureFixture) -> None:
    assert SIMULATOR_URL is not None
    caplog.set_level(logging.DEBUG)
    scenarios = httpx.get(SIMULATOR_URL + "/api/v1/scenarios", timeout=30).json()["scenarios"]
    assert {s["scenario_id"] for s in scenarios} == set(EXPECTED)
    client = make_client(evm_simulator_api_url=SIMULATOR_URL)
    for scenario in scenarios:
        tx = scenario["transaction"]
        result = client.post(ANALYSES, json={**tx, "simulate": True}).json()
        name = scenario["scenario_id"]
        assert (result["mode"], result["simulation"]) == ("SIMULATED", "COMPLETED"), \
            (name, result.get("simulation_reason"))
        sim = result["simulation_evidence"]
        assert sim["real_execution"] is False and sim["on_chain_observation"] is False
        for rule_id, expected in EXPECTED[name].items():
            assert outcome(result, rule_id) == expected, (name, rule_id)
        if tx["data"] != "0x":
            assert result["contract"]["profile_status"] == "PROFILE_MATCHED", name
        else:
            native = next(c for c in sim["native_changes"] if c["role"] == "sender")
            assert int(native["delta"]) == -(int(tx["value"]) + int(sim["receipt"]["fee_wei"]))
    logs = " ".join(str(vars(r)) for r in caplog.records).lower()
    assert ANA_ADDR[2:].lower() not in logs


@needs_simulator
def test_real_simulator_rejects_transactions_outside_its_catalog(
        make_client: ClientFactory) -> None:
    client = make_client(evm_simulator_api_url=SIMULATOR_URL)
    outside = body(approve(OPERATOR_ADDR, 1), to="0x" + "12" * 20)
    outside["to"] = to_checksum_bytes(bytes.fromhex("12" * 20))
    result = client.post(ANALYSES, json=outside).json()
    assert (result["mode"], result["simulation_reason"]) == ("STATIC", "SIMULATION_NOT_SUPPORTED")
