"""RuleSet 1.2.0 com evidência de simulação (D-TX-5; design §6.1, §8.3 e §9): R-TX-002,
R-TX-017, R-TX-018, R-TX-019, R-TX-020, R-TX-022 e R-TX-023. Sem rede."""

import pytest

from tests.unit.transaction_intelligence.simulation_support import (
    ANA,
    BRUNO,
    GAS,
    OPERATOR,
    PRICE,
    UNIT,
    FakeSimulator,
    analyze,
    approval_event,
    evidence,
    outcomes,
    to_checksum_bytes,
    transfer_event,
)
from tests.unit.transaction_intelligence.support import approve, transfer, transfer_from
from verity.transaction_intelligence.domain.catalog import ProfileStatus
from verity.transaction_intelligence.domain.model import (
    UINT256_MAX,
    Analysis,
    AnalysisMode,
    Level,
    Limitation,
    Outcome,
    RiskFinding,
    SimulationStatus,
    TransactionInput,
)
from verity.transaction_intelligence.domain.simulation import SimulationEvidence, SimulationFailure

T, N, E = Outcome.TRIGGERED, Outcome.NOT_TRIGGERED, Outcome.NOT_EVALUATED
BRUNO_ADDR, OPERATOR_ADDR = to_checksum_bytes(BRUNO), to_checksum_bytes(OPERATOR)
SIM_RULES = ("R-TX-017", "R-TX-018", "R-TX-019")


def finding(result: Analysis, rule_id: str) -> RiskFinding:
    return next(f for f in result.findings if f.rule_id == rule_id)


def fields(result: Analysis, rule_id: str) -> dict[str, str]:
    return dict(finding(result, rule_id).evidence[0].fields)


# ------------------------------------------------------------------ cenários normais


def test_normal_transfer_is_simulated_and_consistent() -> None:
    port = FakeSimulator(evidence(token={ANA: -50 * UNIT, BRUNO: 50 * UNIT},
                                  events=(transfer_event(ANA, BRUNO, 50 * UNIT),)))
    result = analyze(transfer(BRUNO_ADDR, 50 * UNIT), port)
    assert (result.mode, result.simulation) == (AnalysisMode.SIMULATED, SimulationStatus.COMPLETED)
    assert result.ruleset_version == "1.2.0"
    assert result.profile_check is not None
    assert result.profile_check.status is ProfileStatus.PROFILE_MATCHED  # hash lido na simulação
    assert outcomes(result, *SIM_RULES, "R-TX-020") == (N, N, N, N)
    assert Limitation.SIMULATED_LOCAL_STATE_ONLY in result.limitations
    assert Limitation.STATIC_ONLY not in result.limitations
    assert {f.rule_version for f in result.findings if f.rule_id in SIM_RULES} == {"1.2.0"}
    assert len(port.calls) == 1


def test_limited_approval_and_delegated_transfer_are_consistent() -> None:
    approved = analyze(approve(OPERATOR_ADDR, 100 * UNIT), FakeSimulator(evidence(
        allowances={(ANA, OPERATOR): 100 * UNIT},
        events=(approval_event(ANA, OPERATOR, 100 * UNIT),))))
    assert outcomes(approved, *SIM_RULES, "R-TX-002") == (N, N, N, N)
    # transferFrom reduz a autorização sem evento Approval: permitido pelo ERC-20.
    moved = analyze(transfer_from(to_checksum_bytes(ANA), OPERATOR_ADDR, 20 * UNIT),
                    FakeSimulator(evidence(
                        sender=OPERATOR, token={ANA: -20 * UNIT, OPERATOR: 20 * UNIT},
                        allowances={(ANA, OPERATOR): 180 * UNIT},
                        events=(transfer_event(ANA, OPERATOR, 20 * UNIT),))),
                    sender=OPERATOR_ADDR)
    assert outcomes(moved, *SIM_RULES) == (N, N, N)


def test_revert_triggers_r017_only_and_has_no_delta() -> None:
    result = analyze(transfer_from(to_checksum_bytes(ANA), OPERATOR_ADDR, 500 * UNIT),
                     FakeSimulator(evidence(sender=OPERATOR, reverted=True)),
                     sender=OPERATOR_ADDR)
    assert outcomes(result, *SIM_RULES) == (T, E, E)
    r017 = finding(result, "R-TX-017")
    assert r017.level is Level.INFO
    assert fields(result, "R-TX-017")["receipt_status"] == "REVERTED"


# ------------------------------------------------------------------ cenários divergentes


def test_approval_that_moves_balance_triggers_r018_and_r019() -> None:
    port = FakeSimulator(evidence(token={ANA: -100 * UNIT, OPERATOR: 100 * UNIT},
                                  allowances={(ANA, OPERATOR): 100 * UNIT},
                                  events=(approval_event(ANA, OPERATOR, 100 * UNIT),)))
    result = analyze(approve(OPERATOR_ADDR, 100 * UNIT), port)
    assert outcomes(result, *SIM_RULES) == (N, T, T)
    r018 = fields(result, "R-TX-018")
    assert set(r018.values()) == {f"TOKEN_BALANCE:sender:{-100 * UNIT:+d}",
                                  f"TOKEN_BALANCE:spender:{100 * UNIT:+d}"}
    assert finding(result, "R-TX-018").level is Level.HIGH
    assert result.summary.highest_level == "HIGH"


def test_event_declaring_another_amount_triggers_r019_only() -> None:
    port = FakeSimulator(evidence(token={ANA: -50 * UNIT, BRUNO: 50 * UNIT},
                                  events=(transfer_event(ANA, BRUNO, 100 * UNIT),)))
    result = analyze(transfer(BRUNO_ADDR, 50 * UNIT), port)
    assert outcomes(result, *SIM_RULES) == (N, N, T)
    assert f"TRANSFER_EVENTS:recipient:measured={50 * UNIT:+d}:events={100 * UNIT:+d}" \
        in fields(result, "R-TX-019").values()


def test_wrong_allowance_and_unrelated_changes_are_unexpected() -> None:
    port = FakeSimulator(evidence(allowances={(ANA, OPERATOR): 7}, token={BRUNO: 1},
                                  events=(approval_event(ANA, OPERATOR, 100 * UNIT),)))
    result = analyze(approve(OPERATOR_ADDR, 100 * UNIT), port)
    assert outcomes(result, "R-TX-018", "R-TX-019") == (T, T)


# ------------------------------------------------------------------ R-TX-002


@pytest.mark.parametrize(("amount", "expected"), [
    (5_000 * UNIT, T), (1_000 * UNIT, N), (1, N), (UINT256_MAX, N)])
def test_r002_compares_the_allowance_with_the_balance_before(amount: int,
                                                            expected: Outcome) -> None:
    port = FakeSimulator(evidence(allowances={(ANA, OPERATOR): amount},
                                  events=(approval_event(ANA, OPERATOR, amount),)))
    result = analyze(approve(OPERATOR_ADDR, amount), port)
    assert outcomes(result, "R-TX-002") == (expected,)
    r002 = finding(result, "R-TX-002")
    assert r002.level is Level.CAUTION  # Q-TX-7 em aberto
    if amount == UINT256_MAX:  # a ilimitada continua coberta por R-TX-001 (HIGH)
        assert outcomes(result, "R-TX-001") == (T,)


def test_r002_is_not_evaluated_without_simulation() -> None:
    assert outcomes(analyze(approve(OPERATOR_ADDR, 5_000 * UNIT), None, simulate=False),
                    "R-TX-002") == (E,)


# ------------------------------------------------------------------ gás nativo


def test_native_transfer_separates_value_and_gas() -> None:
    value = 10**17
    port = FakeSimulator(evidence(native={ANA: -value, BRUNO: value}, target_code=None))
    result = analyze("0x", port, to=BRUNO_ADDR, value=str(value))
    assert outcomes(result, "R-TX-018", "R-TX-019", "R-TX-022", "R-TX-023") == (N, E, N, N)
    assert result.simulation_evidence is not None
    assert result.simulation_evidence.fee_wei == GAS * PRICE


def test_native_transfer_with_wrong_gas_accounting_is_unexpected() -> None:
    value = 10**17
    port = FakeSimulator(evidence(native={ANA: -value - 1, BRUNO: value}, target_code=None))
    result = analyze("0x", port, to=BRUNO_ADDR, value=str(value))
    assert outcomes(result, "R-TX-018") == (T,)
    assert any(v.startswith("NATIVE_BALANCE:sender:")
               for v in fields(result, "R-TX-018").values())


def test_token_change_in_native_transfer_is_unexpected() -> None:
    port = FakeSimulator(evidence(native={ANA: -1, BRUNO: 1}, token={ANA: -5, BRUNO: 5},
                                  target_code=None))
    assert outcomes(analyze("0x", port, to=BRUNO_ADDR, value="1"), "R-TX-018") == (T,)


# ------------------------------------------------------------------ hash e perfil


def test_wrong_code_hash_is_a_profile_mismatch_and_nothing_is_compared() -> None:
    port = FakeSimulator(evidence(token={ANA: -100 * UNIT, OPERATOR: 100 * UNIT},
                                  target_code=b"\x01" * 32))
    result = analyze(approve(OPERATOR_ADDR, 100 * UNIT), port)
    assert result.profile_check is not None
    assert result.profile_check.status is ProfileStatus.PROFILE_CODE_MISMATCH
    assert result.call.semantics_confirmed is False
    assert outcomes(result, "R-TX-013", "R-TX-002", "R-TX-018", "R-TX-019") == (T, E, E, E)


def test_static_analysis_keeps_the_profile_not_checked() -> None:
    result = analyze(approve(OPERATOR_ADDR, 100 * UNIT), FakeSimulator(evidence()),
                     simulate=False)
    assert result.profile_check is not None
    assert result.profile_check.status is ProfileStatus.PROFILE_NOT_CHECKED
    assert outcomes(result, *SIM_RULES, "R-TX-002") == (E, E, E, E)


# ------------------------------------------------------------------ indisponibilidade


@pytest.mark.parametrize("failure", list(SimulationFailure))
def test_every_failure_keeps_the_static_analysis(failure: SimulationFailure) -> None:
    data = approve(OPERATOR_ADDR, UINT256_MAX)
    failed = analyze(data, FakeSimulator(failure))
    static = analyze(data, FakeSimulator(failure), simulate=False)
    assert (failed.mode, failed.simulation) == (AnalysisMode.STATIC,
                                                SimulationStatus.SIMULATION_UNAVAILABLE)
    assert failed.simulation_failure is failure and failed.simulation_evidence is None
    assert outcomes(failed, "R-TX-020", *SIM_RULES) == (T, E, E, E)
    assert fields(failed, "R-TX-020")["reason"] == failure.value
    same = {f.rule_id: f.outcome for f in static.findings if f.rule_id != "R-TX-020"}
    assert {f.rule_id: f.outcome for f in failed.findings if f.rule_id != "R-TX-020"} == same
    assert outcomes(failed, "R-TX-001") == (T,)


def test_unexpected_port_exception_is_unavailable() -> None:
    def boom(_tx: TransactionInput) -> SimulationEvidence:
        raise RuntimeError("bug")

    result = analyze(transfer(BRUNO_ADDR, 1), FakeSimulator(boom))
    assert result.simulation_failure is SimulationFailure.SIMULATOR_UNAVAILABLE


def test_without_port_simulation_is_not_configured() -> None:
    result = analyze(transfer(BRUNO_ADDR, 1), None)
    assert result.simulation_failure is SimulationFailure.SIMULATOR_NOT_CONFIGURED
    assert result.ruleset_version == "1.0.0"  # sem simulador nem reconhecimento ligados


@pytest.mark.parametrize("chain_id", [1, 137, 56, 42161, 8453])
def test_public_networks_are_never_simulated(chain_id: int) -> None:
    port = FakeSimulator(evidence())
    result = analyze(transfer(BRUNO_ADDR, 1), port, chain_id=chain_id)
    assert port.calls == []
    assert result.simulation_failure is SimulationFailure.SIMULATION_NOT_SUPPORTED
    assert result.mode is AnalysisMode.STATIC and result.network is not None
    assert result.network.chain_id == chain_id


# ------------------------------------------------------------------ não reduz risco


def test_successful_simulation_does_not_change_static_rules() -> None:
    data = approve(OPERATOR_ADDR, UINT256_MAX)
    static = analyze(data, None, simulate=False)
    simulated = analyze(data, FakeSimulator(evidence(
        allowances={(ANA, OPERATOR): UINT256_MAX},
        events=(approval_event(ANA, OPERATOR, UINT256_MAX),))))
    assert simulated.simulation is SimulationStatus.COMPLETED
    # Só mudam as regras que dependem de simulação ou do perfil conferido pelo código lido.
    evidence_based = {"R-TX-002", "R-TX-013", "R-TX-017", "R-TX-018", "R-TX-019", "R-TX-020",
                      "R-TX-022", "R-TX-023"}
    before = {f.rule_id: f.outcome for f in static.findings if f.rule_id not in evidence_based}
    after = {f.rule_id: f.outcome for f in simulated.findings if f.rule_id not in evidence_based}
    assert before == after
    assert outcomes(simulated, "R-TX-001") == (T,) and simulated.summary.highest_level == "HIGH"
