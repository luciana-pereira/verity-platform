"""API de Transaction Intelligence (design §11; P-TX-10; AC-TX-08, AC-TX-15, AC-TX-19)."""

import sqlite3
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from tests.unit.transaction_intelligence.support import OTHER, SENDER, TOKEN, approve, transfer
from verity.main import create_app
from verity.shared.config import Settings

ANALYSES = "/api/v1/transactions/analyses"
MAX = 2**256 - 1

ClientFactory = Callable[..., TestClient]


@pytest.fixture
def db_path(tmp_path: Path) -> Path:
    path = tmp_path / "tx.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{path}"
    command.upgrade(config, "head")
    return path


@pytest.fixture
def make_client(db_path: Path) -> Iterator[ClientFactory]:
    def factory(**overrides: Any) -> TestClient:
        settings = Settings(app_env=overrides.pop("app_env", "test"),
                            database_url=f"sqlite:///{db_path}", **overrides)
        return TestClient(create_app(settings, FixedClock()), raise_server_exceptions=False)

    yield factory


def body(**overrides: Any) -> dict[str, Any]:
    payload: dict[str, Any] = {"chain_id": 31337, "from": SENDER, "to": TOKEN, "value": "0",
                               "data": approve(OTHER, MAX)}
    payload.update(overrides)
    return payload


def test_an_unlimited_approve_is_analyzed_statically(make_client: ClientFactory) -> None:
    response = make_client().post(ANALYSES, json=body())
    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-store"
    result = response.json()
    assert result["result"] == "ANALYZED"
    assert result["mode"] == "STATIC"
    assert result["simulation"] == "NOT_REQUESTED"
    assert result["call"]["semantic_type"] == "ALLOWANCE_SET"
    assert result["call"]["semantics_confirmed"] is False
    params = {p["name"]: p["value"] for p in result["call"]["params"]}
    assert params == {"spender": OTHER, "amount": str(MAX)}  # inteiro exato, como texto
    by_rule = {f["rule_id"]: f for f in result["findings"]}
    assert by_rule["R-TX-001"]["outcome"] == "TRIGGERED"
    assert by_rule["R-TX-001"]["level"] == "HIGH"
    assert by_rule["R-TX-001"]["evidence"][0]["source"] == "STATIC_DECODE"
    assert result["summary"]["highest_level"] == "HIGH"
    assert "NO_CONTRACT_PROFILES" in result["limitations"]
    assert result["checked_at"] == "2026-11-28T12:00:00Z"


def test_public_demo_never_simulates(make_client: ClientFactory) -> None:
    result = make_client(app_env="demo-public").post(ANALYSES, json=body(simulate=True)).json()
    assert result["simulation"] == "SIMULATION_UNAVAILABLE"
    assert result["mode"] == "STATIC"
    assert {f["rule_id"]: f["outcome"] for f in result["findings"]}["R-TX-020"] == "TRIGGERED"


@pytest.mark.parametrize(("overrides", "reason", "field"), [
    ({"chain_id": 11155111}, "CHAIN_NOT_ALLOWED", "chain_id"),
    ({"to": TOKEN.lower()}, "ADDRESS_CHECKSUM_INVALID", "to"),
    ({"value": "1.5"}, "INPUT_INVALID", "value"),
    ({"data": "0x" + "00" * 4097}, "INPUT_INVALID", "data"),
])
def test_invalid_input_is_rejected_without_echo(make_client: ClientFactory,
                                                overrides: dict[str, Any], reason: str,
                                                field: str) -> None:
    response = make_client().post(ANALYSES, json=body(**overrides))
    assert response.status_code == 200
    assert response.json() == {"result": "REJECTED", "reason_codes": [reason], "field": field,
                               "checked_at": "2026-11-28T12:00:00Z"}


@pytest.mark.parametrize("payload", [
    {"chain_id": "31337", "from": SENDER, "to": TOKEN},  # tipo estrito
    {"chain_id": True, "from": SENDER, "to": TOKEN},
    {"chain_id": 31337, "from": SENDER, "to": TOKEN, "extra": "SEGREDO-ECO"},
    {"chain_id": 31337, "to": TOKEN},
])
def test_schema_errors_are_422_without_echo(make_client: ClientFactory,
                                            payload: dict[str, Any]) -> None:
    response = make_client().post(ANALYSES, json=payload)
    assert response.status_code == 422
    assert "SEGREDO-ECO" not in response.text
    assert SENDER not in response.text


def test_analysis_has_its_own_rate_limit_bucket(make_client: ClientFactory) -> None:
    client = make_client(rate_limit_verification_per_minute=2)
    assert [client.post(ANALYSES, json=body()).status_code for _ in range(3)] == [200, 200, 429]
    verification = client.post("/api/v1/verifications",
                               json={"input_type": "DOMAIN", "value": "exemplo.test"})
    assert verification.status_code != 429  # baldes independentes


def test_analysis_writes_nothing_to_the_database(make_client: ClientFactory,
                                                 db_path: Path) -> None:
    def snapshot() -> dict[str, int]:
        with sqlite3.connect(db_path) as connection:
            tables = [row[0] for row in connection.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table'")]
            return {t: connection.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
                    for t in tables}

    before = snapshot()
    client = make_client()
    client.post(ANALYSES, json=body())
    client.post(ANALYSES, json=body(data=transfer(OTHER, 1)))
    assert snapshot() == before


def test_the_catalog_lists_functions_rules_and_versions(make_client: ClientFactory) -> None:
    result = make_client().get("/api/v1/transactions/catalog").json()
    # RuleSet 1.1.0: a raiz de composição liga o reconhecimento de contrapartes (design §7).
    assert (result["abi_catalog_version"], result["ruleset_version"]) == ("1.0.0", "1.1.0")
    assert result["chain_id"] == 31337
    assert [f["function_id"] for f in result["functions"]] == ["F-01", "F-02", "F-03", "F-06"]
    assert len(result["rules"]) == 23
    assert result["profiles"] == 2  # DemoToken e fixture divergente, só na rede local


def test_response_lists_network_contract_permissions_and_amounts(
        make_client: ClientFactory) -> None:
    result = make_client().post(ANALYSES, json=body(value="1500000000000000000")).json()
    assert result["network"] == {"chain_id": 31337, "name": "Anvil (rede local de teste)",
                                 "native_symbol": "ETH", "native_decimals": 18,
                                 "environment": "LOCAL_TEST"}
    assert (result["transaction"]["value_display"], result["transaction"]["value_unit"]) == \
        ("1.5", "ETH")
    assert result["contract"] == {"address": TOKEN, "profile_status": "NO_PROFILE",
                                  "profile": None}
    [permission] = result["permissions"]
    assert permission == {"kind": "TOKEN_ALLOWANCE", "owner": SENDER, "grantee": OTHER,
                          "contract": TOKEN,
                          "amount": {"raw": str(MAX), "display": None, "unit": None},
                          "unlimited": True, "confirmed": False}
    [native] = result["movements"]
    assert (native["kind"], native["from"], native["to"], native["amount"]["display"]) == \
        ("NATIVE", SENDER, TOKEN, "1.5")


def test_transfer_reports_the_token_movement_in_minimal_units(make_client: ClientFactory) -> None:
    result = make_client().post(ANALYSES, json=body(data=transfer(OTHER, 25 * 10**18))).json()
    assert result["permissions"] == []
    assert result["movements"] == [{
        "kind": "TOKEN", "from": SENDER, "to": OTHER, "contract": TOKEN,
        "amount": {"raw": str(25 * 10**18), "display": None, "unit": None},
        "confirmed": False}]


def test_unknown_function_has_no_effects(make_client: ClientFactory) -> None:
    data = "0x39509351" + "00" * 64
    result = make_client().post(ANALYSES, json=body(data=data)).json()
    assert result["call"]["decoding_status"] == "UNKNOWN_FUNCTION"
    assert result["permissions"] == [] and result["movements"] == []
    assert result["summary"]["undetermined"] is True


@pytest.mark.parametrize("chain_id", [1, 137, 56, 42161, 8453])
def test_d3_networks_are_analyzed_statically(make_client: ClientFactory, chain_id: int) -> None:
    result = make_client().post(ANALYSES, json=body(chain_id=chain_id)).json()
    assert result["result"] == "ANALYZED" and result["mode"] == "STATIC"
    assert result["network"]["chain_id"] == chain_id
    assert result["network"]["environment"] == "PUBLIC_MAINNET"


@pytest.mark.parametrize("chain_id", [11155111, 10, 43114, 31338])
def test_networks_outside_d3_are_rejected(make_client: ClientFactory, chain_id: int) -> None:
    result = make_client().post(ANALYSES, json=body(chain_id=chain_id)).json()
    assert (result["result"], result["reason_codes"]) == ("REJECTED", ["CHAIN_NOT_ALLOWED"])


def test_the_catalog_lists_the_accepted_networks(make_client: ClientFactory) -> None:
    result = make_client().get("/api/v1/transactions/catalog").json()
    assert [n["chain_id"] for n in result["networks"]] == [31337, 1, 137, 56, 42161, 8453]
