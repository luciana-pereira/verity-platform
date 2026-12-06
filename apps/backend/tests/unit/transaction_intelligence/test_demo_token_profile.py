"""Perfil técnico do DemoToken na rede local 31337 (ADR-0016, nota de 2026-12-06; design §2.5).
Sem rede: a análise estática não lê o código; a leitura é simulada pelo hash informado."""

import inspect
import re
import sys
from datetime import UTC, datetime, timedelta

import pytest
from Crypto.Hash import keccak

from tests.support import BACKEND_DIR
from tests.unit.transaction_intelligence.support import (
    DEMO_TOKEN,
    OTHER,
    SENDER,
    TOKEN,
    approve,
    transfer,
)
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.domain import catalog
from verity.transaction_intelligence.domain.catalog import (
    DEMO_TOKEN as PROFILE,
)
from verity.transaction_intelligence.domain.catalog import (
    ProfileOrigin,
    ProfileStatus,
    check_profile,
)
from verity.transaction_intelligence.domain.model import Analysis, Limitation, Outcome
from verity.transaction_intelligence.infrastructure.keccak import keccak256

REPO = BACKEND_DIR.parents[1]
SIMULATOR = REPO / "apps" / "evm-simulator"
TODAY = datetime(2026, 12, 7, 12, 0, tzinfo=UTC)
EXPIRED = PROFILE.review_valid_until + timedelta(seconds=1)
CODE_HASH = PROFILE.runtime_code_hash
OTHER_CODE = keccak.new(digest_bits=256, data=b"outro contrato").digest()
DEMO = bytes.fromhex(DEMO_TOKEN[2:])
PUBLIC = (1, 137, 56, 42161, 8453)


def analyze(data: str, *, to: str = DEMO_TOKEN, chain_id: int = 31337, now: datetime = TODAY,
            code: bytes | None = None, value: str = "0") -> Analysis:
    use_case = AnalyzeTransaction(keccak256, clock=lambda: now)
    tx = use_case.execute(chain_id=chain_id, sender=SENDER, to=to, value=value, data=data,
                          simulate=False).transaction
    return use_case.analyze_input(tx, runtime_code_hash=code)


def status(analysis: Analysis) -> ProfileStatus:
    assert analysis.profile_check is not None
    return analysis.profile_check.status


def outcome(analysis: Analysis, rule_id: str) -> Outcome:
    return next(f.outcome for f in analysis.findings if f.rule_id == rule_id)


# ------------------------------------------------------------------ dados do perfil


def test_profile_records_network_address_standard_units_origin_and_review() -> None:
    # D-TX-5: além do DemoToken, só a fixture divergente de teste do simulador.
    assert {p.profile_id for p in catalog.PROFILES} == {"DEMO_TOKEN_31337",
                                                       "DIVERGENT_TOKEN_31337"}
    assert PROFILE in catalog.PROFILES
    assert (PROFILE.chain_id, PROFILE.address, PROFILE.standard, PROFILE.display_symbol,
            PROFILE.decimals) == (31337, DEMO, "ERC20", "VDT", 18)
    assert PROFILE.origin is ProfileOrigin.SYNTHETIC_FIXTURE
    assert (PROFILE.profile_id, PROFILE.profile_version) == ("DEMO_TOKEN_31337", "1.0.0")
    assert PROFILE.supported_functions == frozenset({"F-01", "F-02", "F-03"})
    assert PROFILE.reviewed_at == datetime(2026, 12, 6, tzinfo=UTC)
    assert PROFILE.review_valid_until - PROFILE.reviewed_at == timedelta(days=180)
    assert PROFILE.source.startswith("apps/evm-simulator/contracts/DemoToken.sol")
    assert len(PROFILE.runtime_code_hash) == 32


def test_no_public_network_has_a_profile() -> None:
    assert {p.chain_id for p in catalog.PROFILES} == {31337}


def test_profile_matches_the_simulator_fixture_and_build() -> None:
    # O perfil descreve exatamente o contrato que o simulador implanta e compila.
    anvil = (SIMULATOR / "src" / "verity_evm_simulator" / "anvil.py").read_text("utf-8")
    expected = re.search(r'EXPECTED_TOKEN = to_checksum\("(0x[0-9a-f]{40})"\)', anvil)
    assert expected is not None and bytes.fromhex(expected.group(1)[2:]) == PROFILE.address
    source = (SIMULATOR / "contracts" / "DemoToken.sol").read_text("utf-8")
    assert 'symbol = "VDT"' in source and "decimals = 18" in source
    assert "pragma solidity 0.8.28;" in source
    dockerfile = (SIMULATOR / "Dockerfile").read_text("utf-8")
    for flag in ('"--optimize-runs", "200"', '"--evm-version", "cancun"'):
        assert flag in dockerfile
    # O teste do simulador com Anvil real confere o mesmo hash em `eth_getCode`.
    simulator_test = (SIMULATOR / "tests" / "test_integration_anvil.py").read_text("utf-8")
    assert f'DEMO_TOKEN_RUNTIME_CODE_HASH = "0x{CODE_HASH.hex()}"' in simulator_test


# ------------------------------------------------------------------ estados


def test_states_of_the_profile_check() -> None:
    assert check_profile(31337, DEMO, TODAY, CODE_HASH).status is ProfileStatus.PROFILE_MATCHED
    assert check_profile(31337, DEMO, TODAY).status is ProfileStatus.PROFILE_NOT_CHECKED
    assert check_profile(31337, DEMO, TODAY, OTHER_CODE).status is \
        ProfileStatus.PROFILE_CODE_MISMATCH
    assert check_profile(31337, DEMO, EXPIRED).status is ProfileStatus.PROFILE_STALE
    before = PROFILE.reviewed_at - timedelta(seconds=1)
    assert check_profile(31337, DEMO, before).status is ProfileStatus.PROFILE_STALE
    # Código divergente prevalece sobre a revisão vencida.
    assert check_profile(31337, DEMO, EXPIRED, OTHER_CODE).status is \
        ProfileStatus.PROFILE_CODE_MISMATCH
    assert check_profile(31337, bytes.fromhex(TOKEN[2:]), TODAY).status is \
        ProfileStatus.NO_PROFILE


@pytest.mark.parametrize("status_", list(ProfileStatus))
def test_only_a_matched_code_applies_the_profile(status_: ProfileStatus) -> None:
    applied = catalog.ProfileCheck(status_, PROFILE).applied
    assert (applied is PROFILE) is (status_ is ProfileStatus.PROFILE_MATCHED)


def test_matching_code_applies_the_profile_and_converts_amounts() -> None:
    result = analyze(transfer(OTHER, 50 * 10**18), code=CODE_HASH)
    assert status(result) is ProfileStatus.PROFILE_MATCHED
    assert result.call.semantics_confirmed is True
    assert outcome(result, "R-TX-013") is Outcome.NOT_TRIGGERED
    assert result.effects is not None
    [movement] = result.effects.movements
    assert (movement.amount.display, movement.amount.unit, movement.confirmed) == \
        ("50", "VDT", True)
    assert Limitation.PROFILE_CODE_NOT_CHECKED not in result.limitations
    assert Limitation.NO_CONTRACT_PROFILES not in result.limitations


def test_matched_approve_also_uses_the_profile_units() -> None:
    result = analyze(approve(OTHER, 100 * 10**18), code=CODE_HASH)
    assert result.effects is not None
    [permission] = result.effects.permissions
    assert permission.amount is not None
    assert (permission.amount.display, permission.amount.unit) == ("100", "VDT")


def test_not_checked_does_not_apply_the_profile_nor_convert_amounts() -> None:
    # Rede e endereço batem, mas sem o código lido nada do DemoToken é afirmado (D-TX-4).
    result = analyze(transfer(OTHER, 50 * 10**18))
    assert status(result) is ProfileStatus.PROFILE_NOT_CHECKED
    assert result.profile_check is not None and result.profile_check.applied is None
    _assert_not_applied(result)
    assert result.effects is not None
    [movement] = result.effects.movements
    assert (movement.amount.raw, movement.confirmed) == (50 * 10**18, False)
    assert Limitation.PROFILE_CODE_NOT_CHECKED in result.limitations


def test_static_analysis_never_reads_the_chain_and_stays_not_checked() -> None:
    # O caso de uso não tem leitor de rede: sem hash informado, o código não é conferido.
    use_case = AnalyzeTransaction(keccak256, clock=lambda: TODAY)
    result = use_case.execute(chain_id=31337, sender=SENDER, to=DEMO_TOKEN, value="0",
                              data=approve(OTHER, 10), simulate=False)
    assert status(result) is ProfileStatus.PROFILE_NOT_CHECKED
    _assert_not_applied(result)
    # O caso de uso não tem leitor de rede; a simulação só existe com a porta ligada.
    assert set(inspect.signature(AnalyzeTransaction).parameters) == {"keccak", "recognition",
                                                                     "clock", "simulator"}


def _assert_not_applied(result: Analysis) -> None:
    assert result.call.semantics_confirmed is False
    assert outcome(result, "R-TX-013") is Outcome.TRIGGERED
    assert Limitation.NO_CONTRACT_PROFILES in result.limitations
    assert result.effects is not None
    for movement in result.effects.movements:
        if movement.kind.value == "TOKEN":
            assert movement.amount.display is None and movement.amount.unit is None
    for permission in result.effects.permissions:
        assert permission.amount is None or permission.amount.unit is None


def test_code_mismatch_does_not_apply_the_profile() -> None:
    result = analyze(transfer(OTHER, 1), code=OTHER_CODE)
    assert status(result) is ProfileStatus.PROFILE_CODE_MISMATCH
    _assert_not_applied(result)


def test_stale_review_does_not_apply_the_profile() -> None:
    result = analyze(transfer(OTHER, 1), now=EXPIRED)
    assert status(result) is ProfileStatus.PROFILE_STALE
    _assert_not_applied(result)


def test_wrong_address_has_no_profile() -> None:
    result = analyze(transfer(OTHER, 1), to=TOKEN)
    assert status(result) is ProfileStatus.NO_PROFILE
    _assert_not_applied(result)


@pytest.mark.parametrize("chain_id", PUBLIC)
def test_same_address_on_a_public_network_has_no_profile(chain_id: int) -> None:
    result = analyze(transfer(OTHER, 1), chain_id=chain_id)
    assert result.network is not None and result.network.chain_id == chain_id
    assert status(result) is ProfileStatus.NO_PROFILE
    _assert_not_applied(result)


def test_native_value_to_the_profiled_contract_is_value_to_contract() -> None:
    applied = analyze("0x", value="1", code=CODE_HASH)
    assert outcome(applied, "R-TX-022") is Outcome.TRIGGERED
    assert outcome(applied, "R-TX-023") is Outcome.NOT_TRIGGERED
    for not_applied in (analyze("0x", value="1"), analyze("0x", value="1", now=EXPIRED)):
        assert outcome(not_applied, "R-TX-022") is Outcome.NOT_EVALUATED
        assert outcome(not_applied, "R-TX-023") is Outcome.TRIGGERED


def test_profile_is_independent_from_recognition() -> None:
    # O perfil técnico não altera o reconhecimento da contraparte (Trust) nem o RuleSet.
    result = analyze(approve(OTHER, 1))
    assert result.counterparties is None and result.ruleset_version == "1.0.0"


# ------------------------------------------------------------ cenários do simulador


def _simulator_scenarios() -> list[dict[str, object]]:
    sys.path.insert(0, str(SIMULATOR / "src"))
    try:
        from verity_evm_simulator.scenarios import SCENARIOS  # type: ignore[import-not-found]
    finally:
        sys.path.remove(str(SIMULATOR / "src"))
    return [s.as_dict() for s in SCENARIOS]


SCENARIO_RESULTS: dict[str, tuple[str, str | None]] = {
    # cenário: (permissão ou movimento conferido, quantidade esperada com o código conferido)
    "APPROVE_LIMITED": ("TOKEN_ALLOWANCE", "100"),
    "APPROVE_UNLIMITED": ("TOKEN_ALLOWANCE", None),
    "TOKEN_TRANSFER": ("TOKEN", "50"),
    "TRANSFER_FROM": ("TOKEN", "20"),
    "TRANSFER_FROM_REJECTED": ("TOKEN", "500"),
    "NATIVE_TRANSFER": ("NATIVE", "0.1"),
    "APPROVE_ABOVE_BALANCE": ("TOKEN_ALLOWANCE", "5000"),
    "DIVERGENT_APPROVE": ("TOKEN_ALLOWANCE", "100"),
    "DIVERGENT_TRANSFER_EVENT": ("TOKEN", "50"),
}


def _amount(result: Analysis, kind: str) -> object:
    assert result.effects is not None
    amounts = [(p.kind.value, p.amount) for p in result.effects.permissions] + \
        [(m.kind.value, m.amount) for m in result.effects.movements]
    return next(a for k, a in amounts if k == kind)


def test_every_simulator_scenario_gets_the_expected_profile() -> None:
    scenarios = _simulator_scenarios()
    assert {s["scenario_id"] for s in scenarios} == set(SCENARIO_RESULTS)
    use_case = AnalyzeTransaction(keccak256, clock=lambda: TODAY)
    for scenario in scenarios:
        tx = scenario["transaction"]
        assert isinstance(tx, dict)
        name = str(scenario["scenario_id"])
        kind, display = SCENARIO_RESULTS[name]
        static = use_case.execute(chain_id=tx["chain_id"], sender=tx["from"], to=tx["to"],
                                  value=tx["value"], data=tx["data"], simulate=False)
        profile = catalog.profile_for(31337, static.transaction.to)
        checked = use_case.analyze_input(
            static.transaction,
            runtime_code_hash=CODE_HASH if profile is None else profile.runtime_code_hash)
        if kind == "NATIVE":  # destino é uma conta: nunca há perfil
            assert status(static) is status(checked) is ProfileStatus.NO_PROFILE, name
            native = _amount(checked, kind)
            assert getattr(native, "display", None) == display
            continue
        # Análise estática (como na API): perfil não aplicado, só unidades mínimas.
        assert status(static) is ProfileStatus.PROFILE_NOT_CHECKED, name
        assert static.call.semantics_confirmed is False
        assert getattr(_amount(static, kind), "unit", None) is None
        # Com o código conferido: perfil aplicado, quantidades na unidade do perfil.
        assert profile is not None
        assert status(checked) is ProfileStatus.PROFILE_MATCHED, name
        assert checked.call.semantics_confirmed is True
        amount = _amount(checked, kind)
        assert getattr(amount, "unit", None) == profile.display_symbol
        if display is not None:
            assert getattr(amount, "display", None) == display
        if name == "APPROVE_UNLIMITED":  # o perfil não reduz o risco
            assert outcome(checked, "R-TX-001") is Outcome.TRIGGERED


def test_no_profile_file_or_hash_reaches_the_simulator_source() -> None:
    # O simulador não depende do backend: o perfil vive só em Transaction Intelligence.
    for path in (SIMULATOR / "src").rglob("*.py"):
        assert "verity.transaction_intelligence" not in path.read_text("utf-8")
