"""Perfil técnico do DemoToken pela API e no contexto da Lina (ADR-0016; design §2.5)."""

import json
from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient

from tests.support import BACKEND_DIR, FixedClock
from tests.unit.transaction_intelligence.support import (
    DEMO_TOKEN,
    OTHER,
    SENDER,
    TOKEN,
    approve,
    transfer,
)
from verity.lina_chat.domain.analysis_context import project
from verity.main import create_app
from verity.shared.config import Settings
from verity.transaction_intelligence.domain.catalog import DEMO_TOKEN as PROFILE

ANALYSES = "/api/v1/transactions/analyses"
TODAY = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
ClientFactory = Callable[[datetime], TestClient]


@pytest.fixture
def make_client(tmp_path: Path) -> ClientFactory:
    path = tmp_path / "profile.db"
    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.attributes["database_url"] = f"sqlite:///{path}"
    command.upgrade(config, "head")

    def factory(now: datetime = TODAY) -> TestClient:
        settings = Settings(app_env="test", database_url=f"sqlite:///{path}")
        return TestClient(create_app(settings, FixedClock(now)))
    return factory


def analyze(client: TestClient, data: str, *, to: str = DEMO_TOKEN,
            chain_id: int = 31337) -> dict[str, Any]:
    response = client.post(ANALYSES, json={"chain_id": chain_id, "from": SENDER, "to": to,
                                           "value": "0", "data": data})
    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert body["result"] == "ANALYZED"
    return body


def test_static_analysis_of_the_demo_token_does_not_apply_the_profile(
        make_client: ClientFactory) -> None:
    # A API não lê a rede 31337: o código não é conferido e o perfil não é aplicado (D-TX-4).
    result = analyze(make_client(TODAY), transfer(OTHER, 50 * 10**18))
    assert (result["contract"]["profile_status"], result["contract"]["profile"]) == \
        ("PROFILE_NOT_CHECKED", None)
    assert result["call"]["semantics_confirmed"] is False
    assert result["movements"][0]["amount"] == {"raw": str(50 * 10**18), "display": None,
                                                "unit": None}
    assert result["movements"][0]["confirmed"] is False
    assert {"PROFILE_CODE_NOT_CHECKED", "NO_CONTRACT_PROFILES"} <= set(result["limitations"])
    assert next(f for f in result["findings"]
                if f["rule_id"] == "R-TX-013")["outcome"] == "TRIGGERED"
    assert "VDT" not in json.dumps(result)


def test_matched_profile_is_presented_as_technical_only() -> None:
    # PROFILE_MATCHED exige o hash do código lido; a API não lê a rede local, então a
    # apresentação é conferida com uma análise que recebeu esse hash.
    from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
    from verity.transaction_intelligence.infrastructure.keccak import keccak256
    from verity.transaction_intelligence.presentation.api import _analysis

    use_case = AnalyzeTransaction(keccak256, clock=lambda: TODAY)
    static = use_case.execute(chain_id=31337, sender=SENDER, to=DEMO_TOKEN, value="0",
                              data=transfer(OTHER, 50 * 10**18), simulate=False)
    matched = use_case.analyze_input(static.transaction,
                                     runtime_code_hash=PROFILE.runtime_code_hash)

    class Api:
        keccak = staticmethod(keccak256)

        @staticmethod
        def clock() -> datetime:
            return TODAY

    result = _analysis(matched, Api())  # type: ignore[arg-type]
    assert result["contract"]["profile_status"] == "PROFILE_MATCHED"
    assert result["contract"]["profile"] == {
        "profile_id": "DEMO_TOKEN_31337", "profile_version": "1.0.0", "chain_id": 31337,
        "standard": "ERC20", "symbol": "VDT", "decimals": 18, "origin": "SYNTHETIC_FIXTURE",
        "source": PROFILE.source, "reviewed_at": "2026-12-06T00:00:00Z",
        "review_valid_until": "2027-06-04T00:00:00Z", "legitimacy": "NOT_ASSESSED",
        "code_checked": True}
    assert result["movements"][0]["amount"] == {"raw": str(50 * 10**18), "display": "50",
                                                "unit": "VDT"}
    assert "PROFILE_CODE_NOT_CHECKED" not in result["limitations"]
    assert "NO_CONTRACT_PROFILES" not in result["limitations"]
    facts = project("TRANSACTION_ANALYSIS", result)["facts"]
    assert facts["contract_profile"] == {"standard": "ERC20", "symbol": "VDT",
                                         "origin": "SYNTHETIC_FIXTURE", "code_checked": True,
                                         "legitimacy": "NOT_ASSESSED"}


@pytest.mark.parametrize(("to", "chain_id"), [(TOKEN, 31337), (DEMO_TOKEN, 1),
                                              (DEMO_TOKEN, 137), (DEMO_TOKEN, 56),
                                              (DEMO_TOKEN, 42161), (DEMO_TOKEN, 8453)])
def test_wrong_address_or_network_has_no_profile(make_client: ClientFactory, to: str,
                                                 chain_id: int) -> None:
    result = analyze(make_client(TODAY), approve(OTHER, 1), to=to, chain_id=chain_id)
    assert result["network"]["chain_id"] == chain_id
    assert (result["contract"]["profile_status"], result["contract"]["profile"]) == \
        ("NO_PROFILE", None)
    assert result["call"]["semantics_confirmed"] is False
    assert "NO_CONTRACT_PROFILES" in result["limitations"]


def test_stale_review_is_shown_and_not_applied(make_client: ClientFactory) -> None:
    later = PROFILE.review_valid_until + timedelta(days=1)
    result = analyze(make_client(later), transfer(OTHER, 1))
    assert (result["contract"]["profile_status"], result["contract"]["profile"]) == \
        ("PROFILE_STALE", None)
    assert result["call"]["semantics_confirmed"] is False
    assert result["movements"][0]["amount"]["unit"] is None


def test_catalog_lists_only_the_local_synthetic_profile(make_client: ClientFactory) -> None:
    body = make_client(TODAY).get("/api/v1/transactions/catalog").json()
    assert body["profiles"] == 2
    profile = next(p for p in body["contract_profiles"] if p["profile_id"] == "DEMO_TOKEN_31337")
    assert (profile["chain_id"], profile["address"], profile["origin"], profile["legitimacy"]) \
        == (31337, DEMO_TOKEN, "SYNTHETIC_FIXTURE", "NOT_ASSESSED")
    assert {p["chain_id"] for p in body["contract_profiles"]} == {31337}


def test_lina_receives_only_allowed_profile_facts(make_client: ClientFactory) -> None:
    result = analyze(make_client(TODAY), approve(OTHER, 10))
    facts = project("TRANSACTION_ANALYSIS", result)["facts"]
    # Sem código conferido, a Lina não recebe padrão, símbolo nem decimais do DemoToken.
    assert facts["contract_profile_status"] == "PROFILE_NOT_CHECKED"
    assert facts["contract_profile"] is None
    text = json.dumps(facts).lower()
    for forbidden in (DEMO_TOKEN[2:].lower(), PROFILE.runtime_code_hash.hex(), "demotoken.sol",
                      "2027-06-04", "vdt", "erc20"):
        assert forbidden not in text
