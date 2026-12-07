"""Adaptador HTTP do simulador isolado (ADR-0024, emenda de 2026-12-06; D-TX-5). Sem rede: o
transporte é substituído por respostas sintéticas no formato `simulation-evidence-v1`."""

import copy
import json
import logging
from typing import Any

import pytest

from tests.unit.transaction_intelligence.simulation_support import ANA, OPERATOR, UNIT
from tests.unit.transaction_intelligence.support import DEMO_TOKEN, approve, to_checksum_bytes
from verity.transaction_intelligence.application.ports import SimulationError
from verity.transaction_intelligence.domain.catalog import DEMO_TOKEN as PROFILE
from verity.transaction_intelligence.domain.model import TransactionInput
from verity.transaction_intelligence.domain.simulation import SimEventKind, SimulationFailure
from verity.transaction_intelligence.domain.validation import validate
from verity.transaction_intelligence.infrastructure.evm_rpc import _Invalid, _Transient
from verity.transaction_intelligence.infrastructure.keccak import keccak256
from verity.transaction_intelligence.infrastructure.simulator_client import (
    HttpSimulator,
    SimulatorConfigError,
    build_simulator,
    parse_simulator_url,
)

ANA_ADDR, OPERATOR_ADDR = to_checksum_bytes(ANA), to_checksum_bytes(OPERATOR)
DATA = approve(OPERATOR_ADDR, 100 * UNIT)
TX = validate(31337, ANA_ADDR, DEMO_TOKEN, "0", DATA, keccak256)
CODE = "0x" + PROFILE.runtime_code_hash.hex()
ISSUER_ADDR = to_checksum_bytes(bytes.fromhex("f39fd6e51aad88f6f4ce6ab8827279cfffb92266"))


def state(allowance: int) -> dict[str, Any]:
    return {"accounts": [
        {"address": ISSUER_ADDR, "label": "Emissor", "native_wei": str(100 * UNIT),
         "token_units": str(999_000 * UNIT)},
        {"address": ANA_ADDR, "label": "Ana", "native_wei": str(100 * UNIT),
         "token_units": str(1_000 * UNIT)},
        {"address": OPERATOR_ADDR, "label": "Operador", "native_wei": str(100 * UNIT),
         "token_units": "0"}],
        "allowances": [{"owner": ANA_ADDR, "spender": OPERATOR_ADDR,
                        "token_units": str(allowance), "unlimited": "false"}]}


def response(**changes: Any) -> dict[str, Any]:
    gas, price = 46_000, 10**9
    body: dict[str, Any] = {
        "evidence_version": "simulation-evidence-v1",
        "environment": {"network": "Anvil local de demonstração", "chain_id": 31337,
                        "public_blockchain": False, "state_restored": True},
        "transaction": {"hash": "0x" + "ab" * 32, "from": ANA_ADDR, "to": DEMO_TOKEN,
                        "value": "0", "data": DATA, "function": "approve(address,uint256)",
                        "executed_on": "ANVIL_LOCAL"},
        "receipt": {"status": "SUCCESS", "block_number": "9", "gas_used": str(gas),
                    "effective_gas_price": str(price), "fee_wei": str(gas * price),
                    "logs": [{"event": "Approval", "owner": ANA_ADDR, "spender": OPERATOR_ADDR,
                              "value": str(100 * UNIT)}]},
        "target": {"address": DEMO_TOKEN, "code_hash": CODE},
        "token": {"address": DEMO_TOKEN, "symbol": "VDT", "decimals": 18, "code_hash": CODE,
                  "role": "DEMO_TOKEN"},
        "before": state(200 * UNIT), "after": state(100 * UNIT), "changes": [],
        "limitations": [],
    }
    for path, value in changes.items():
        target = body
        keys = path.split("__")
        for key in keys[:-1]:
            target = target[key]
        target[keys[-1]] = value
    return body


class Transport:
    def __init__(self, *replies: tuple[int, Any] | Exception) -> None:
        self.replies = list(replies)
        self.bodies: list[dict[str, Any]] = []

    def __call__(self, body: bytes, timeout_ms: int) -> tuple[int, bytes]:
        self.bodies.append(json.loads(body))
        reply = self.replies.pop(0) if len(self.replies) > 1 else self.replies[0]
        if isinstance(reply, Exception):
            raise reply
        status, payload = reply
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        return status, data


def simulator(transport: Transport, clock: list[int] | None = None) -> HttpSimulator:
    ticks = clock if clock is not None else [0]
    return HttpSimulator(transport, 15, lambda a: to_checksum_bytes(a), clock=lambda: ticks[0])


def failure_of(transport: Transport, tx: TransactionInput = TX) -> SimulationFailure:
    with pytest.raises(SimulationError) as caught:
        simulator(transport).simulate(tx)
    return caught.value.failure


# ------------------------------------------------------------------ configuração


@pytest.mark.parametrize(("url", "env", "ok"), [
    ("https://verity-evm-simulator.onrender.com", "demo-public", True),
    ("https://verity-evm-simulator.onrender.com/", "demo-public", True),
    ("http://127.0.0.1:7860", "test", True),
    ("http://localhost:7860", "local-dev", True),
    ("http://127.0.0.1:7860", "demo-public", False),
    ("http://sim.example", "test", False),
    ("https://sim.example:8443", "demo-public", False),
    ("https://sim.example/api", "demo-public", False),
    ("https://sim.example?x=1", "demo-public", False),
    ("https://user:pass@sim.example", "demo-public", False),
    ("ftp://sim.example", "test", False),
])
def test_only_https_origins_or_local_loopback_are_accepted(url: str, env: str, ok: bool) -> None:
    if ok:
        assert parse_simulator_url(url, env).host in {"verity-evm-simulator.onrender.com",
                                                      "127.0.0.1", "localhost"}
    else:
        with pytest.raises(SimulatorConfigError) as caught:
            parse_simulator_url(url, env)
        assert url not in str(caught.value)


def test_invalid_url_disables_simulation_without_logging_the_value(
        caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    assert build_simulator("https://segredo.example/caminho", "demo-public", 15, str) is None
    assert build_simulator(None, "demo-public", 15, str) is None
    assert "segredo.example" not in " ".join(str(vars(r)) for r in caplog.records)


# ------------------------------------------------------------------ resposta válida


def test_valid_response_becomes_evidence_and_request_carries_only_the_transaction() -> None:
    transport = Transport((200, response()))
    evidence = simulator(transport).simulate(TX)
    assert transport.bodies == [{"chain_id": 31337, "from": ANA_ADDR, "to": DEMO_TOKEN,
                                 "value": "0", "data": DATA}]
    assert (evidence.reverted, evidence.gas_used, evidence.fee_wei) == (False, 46_000,
                                                                        46_000 * 10**9)
    assert evidence.target_code_hash == PROFILE.runtime_code_hash
    assert [e.kind for e in evidence.events] == [SimEventKind.APPROVAL]
    assert evidence.allowance_after(ANA, OPERATOR) == 100 * UNIT


# ------------------------------------------------------------------ falhas


@pytest.mark.parametrize(("reply", "failure"), [
    (_Transient("TimeoutError"), SimulationFailure.SIMULATOR_TIMEOUT),
    (_Transient("ConnectionRefusedError"), SimulationFailure.SIMULATOR_UNAVAILABLE),
    (_Invalid("too large"), SimulationFailure.SIMULATOR_INVALID_RESPONSE),
    ((503, {"error": "SIMULATOR_BUSY"}), SimulationFailure.SIMULATOR_BUSY),
    ((503, {"error": "SIMULATION_UNAVAILABLE"}), SimulationFailure.SIMULATOR_UNAVAILABLE),
    ((502, b"<html>Render</html>"), SimulationFailure.SIMULATOR_UNAVAILABLE),
    ((429, {"error": "RATE_LIMITED"}), SimulationFailure.SIMULATOR_RATE_LIMITED),
    ((422, {"error": "TARGET_NOT_IN_DEMO_CATALOG"}), SimulationFailure.SIMULATION_NOT_SUPPORTED),
    ((200, b"<html>acordando</html>"), SimulationFailure.SIMULATOR_INVALID_RESPONSE),
])
def test_failures_are_explicit(reply: tuple[int, Any] | Exception,
                               failure: SimulationFailure) -> None:
    assert failure_of(Transport(reply)) is failure


@pytest.mark.parametrize("change", [
    {"evidence_version": "simulation-evidence-v0"},
    {"environment__chain_id": 1},
    {"environment__public_blockchain": True},
    {"environment__state_restored": False},
    {"transaction__value": "1"},
    {"transaction__to": OPERATOR_ADDR},
    {"transaction__data": "0x"},
    {"transaction__executed_on": "MAINNET"},
    {"receipt__status": "PENDING"},
    {"receipt__fee_wei": "1"},
    {"receipt__gas_used": "0"},
    {"receipt__effective_gas_price": "1.5"},
    {"target__address": OPERATOR_ADDR},
    {"target__code_hash": "0x" + "11" * 32},
    {"token__code_hash": "nao-hash"},
    {"token__decimals": 99},
    {"after": {"accounts": [], "allowances": []}},
    {"receipt__logs": [{"event": "Mint", "value": "1"}]},
    {"before__accounts": [{"address": ANA_ADDR, "native_wei": "-1", "token_units": "0"}]},
])
def test_incoherent_or_malformed_responses_are_rejected(change: dict[str, Any]) -> None:
    assert failure_of(Transport((200, response(**change)))) is \
        SimulationFailure.SIMULATOR_INVALID_RESPONSE


def test_legacy_simulator_response_without_the_evidence_contract_is_rejected() -> None:
    # Formato do simulador anterior ao contrato `simulation-evidence-v1` (observado no serviço
    # publicado em 2026-12-06): sem versão, sem `target`, sem preço efetivo, sem taxa e sem o
    # hash do código do token. Nunca vira evidência.
    legacy = response()
    for key in ("evidence_version", "target"):
        del legacy[key]
    for key in ("effective_gas_price", "fee_wei"):
        del legacy["receipt"][key]
    for key in ("code_hash", "role"):
        del legacy["token"][key]
    assert failure_of(Transport((200, legacy))) is SimulationFailure.SIMULATOR_INVALID_RESPONSE


def test_public_networks_are_never_sent() -> None:
    transport = Transport((200, response()))
    public = validate(1, ANA_ADDR, DEMO_TOKEN, "0", DATA, keccak256)
    assert failure_of(transport, public) is SimulationFailure.SIMULATION_NOT_SUPPORTED
    assert transport.bodies == []


def test_breaker_opens_after_repeated_failures() -> None:
    clock = [0]
    transport = Transport(_Transient("ConnectionRefusedError"))
    port = simulator(transport, clock)
    for _ in range(3):
        with pytest.raises(SimulationError):
            port.simulate(TX)
    with pytest.raises(SimulationError) as caught:
        port.simulate(TX)
    assert caught.value.failure is SimulationFailure.SIMULATOR_TEMPORARILY_DISABLED
    assert len(transport.bodies) == 3
    clock[0] = 31_000  # depois do resfriamento, uma tentativa volta a sair
    transport.replies = [(200, response())]
    assert port.simulate(TX).gas_used == 46_000


def test_local_outbound_limit_protects_the_shared_simulator_quota() -> None:
    transport = Transport((200, response()))
    port = simulator(transport)
    for _ in range(10):
        port.simulate(TX)
    with pytest.raises(SimulationError) as caught:
        port.simulate(TX)
    assert caught.value.failure is SimulationFailure.SIMULATOR_RATE_LIMITED
    assert len(transport.bodies) == 10


def test_failures_never_log_the_transaction(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.DEBUG)
    failure_of(Transport(_Transient("TimeoutError")))
    failure_of(Transport((200, response(receipt__fee_wei="1"))))
    dumped = " ".join(str(vars(r)) for r in caplog.records).lower()
    assert ANA_ADDR[2:].lower() not in dumped and DATA[2:12] not in dumped
    assert "simulator_timeout" in dumped


def test_response_is_not_mutated_by_the_parser() -> None:
    body = response()
    original = copy.deepcopy(body)
    simulator(Transport((200, body))).simulate(TX)
    assert body == original
