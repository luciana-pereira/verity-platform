"""Validação, decodificação e RuleSet v1.0.0 (AC-TX-01 a AC-TX-04, AC-TX-08, AC-TX-11 a
AC-TX-15, AC-TX-20; design §4 e §6). Somente análise estática, sem rede."""

import ast
from pathlib import Path

import pytest

from tests.support import SRC_DIR
from tests.unit.transaction_intelligence.support import (
    OTHER,
    SENDER,
    TOKEN,
    ZERO,
    approve,
    calldata,
    set_approval_for_all,
    transfer,
    transfer_from,
    word_address,
    word_uint,
)
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.domain.model import (
    UINT256_MAX,
    Analysis,
    DecodingStatus,
    Limitation,
    Outcome,
    RejectionReason,
    SemanticType,
    SimulationStatus,
)
from verity.transaction_intelligence.domain.rules import RULES
from verity.transaction_intelligence.domain.validation import TransactionRejectedError
from verity.transaction_intelligence.infrastructure.keccak import keccak256

USE_CASE = AnalyzeTransaction(keccak256)


def run(data: str = "0x", value: str = "0", to: str = TOKEN, sender: str = SENDER,
        chain_id: int = 31337, simulate: bool = False) -> Analysis:
    return USE_CASE.execute(chain_id=chain_id, sender=sender, to=to, value=value, data=data,
                            simulate=simulate)


def outcome(analysis: Analysis, rule_id: str) -> Outcome:
    return next(f.outcome for f in analysis.findings if f.rule_id == rule_id)


def triggered(analysis: Analysis) -> set[str]:
    return {f.rule_id for f in analysis.findings if f.outcome is Outcome.TRIGGERED}


def rejected(**kwargs: object) -> TransactionRejectedError:
    with pytest.raises(TransactionRejectedError) as caught:
        run(**kwargs)  # type: ignore[arg-type]
    return caught.value


# ------------------------------------------------------------------ validação (§4, 2 a 5)

def test_only_the_local_anvil_and_the_d3_networks_are_accepted() -> None:
    # ADR-0005, emenda D3: Anvil local e as cinco redes públicas; Sepolia e o resto, não.
    for chain in (11155111, 31338, 0, 10, 43114):
        assert rejected(chain_id=chain).reason is RejectionReason.CHAIN_NOT_ALLOWED
    assert run().transaction.chain_id == 31337
    for chain in (1, 137, 56, 42161, 8453):
        assert run(chain_id=chain).transaction.chain_id == chain


@pytest.mark.parametrize(("value", "ok"), [
    ("0", True), ("1", True), (str(2**53 + 1), True), (str(UINT256_MAX), True),
    (str(2**256), False), ("-1", False), ("01", False), ("1.5", False), ("1e18", False),
    ("", False), (" 1", False), ("0x10", False),
])
def test_value_is_a_decimal_integer_within_uint256(value: str, ok: bool) -> None:
    if ok:
        assert run(value=value).transaction.value == int(value)
    else:
        failure = rejected(value=value)
        assert (failure.reason, failure.field) == (RejectionReason.INPUT_INVALID, "value")


@pytest.mark.parametrize(("data", "ok"), [
    ("0x", True), ("0x00", True), ("0xAbCd", True), ("0x" + "00" * 4096, True),
    ("0x" + "00" * 4097, False), ("", False), ("00", False), ("0x0", False), ("0xzz", False),
])
def test_calldata_is_even_length_hex_up_to_4096_bytes(data: str, ok: bool) -> None:
    if ok:
        assert len(run(data=data).transaction.data) == (len(data) - 2) // 2
    else:
        assert rejected(data=data).field == "data"


def test_addresses_must_be_eip55() -> None:
    assert rejected(to=TOKEN.lower()).reason is RejectionReason.ADDRESS_CHECKSUM_INVALID
    assert rejected(sender="0x1234").reason is RejectionReason.INPUT_INVALID


# ------------------------------------------------------------- semântica (AC-TX-01 a 04)

def test_unlimited_approve_is_a_permission_not_a_transfer() -> None:
    analysis = run(data=approve(OTHER, UINT256_MAX))
    assert analysis.call.semantic_type is SemanticType.ALLOWANCE_SET
    assert {"R-TX-001", "R-TX-013"} <= triggered(analysis)
    assert outcome(analysis, "R-TX-008") is Outcome.NOT_TRIGGERED  # nada se move agora
    assert analysis.summary.highest_level == "HIGH"


@pytest.mark.parametrize(("amount", "unlimited"), [
    (2**255 - 1, False), (2**255, True), (UINT256_MAX, True), (0, False),
])
def test_the_unlimited_threshold_is_2_pow_255(amount: int, unlimited: bool) -> None:
    analysis = run(data=approve(OTHER, amount))
    assert (outcome(analysis, "R-TX-001") is Outcome.TRIGGERED) is unlimited
    # Precisão inteira preservada, sem float (AC-TX-08).
    assert analysis.call.param("amount") == amount


def test_transfer_and_approve_with_the_same_value_are_different_things() -> None:
    moved, allowed = run(data=transfer(OTHER, 10**18)), run(data=approve(OTHER, 10**18))
    assert moved.call.semantic_type is SemanticType.TOKEN_TRANSFER
    assert allowed.call.semantic_type is SemanticType.ALLOWANCE_SET
    assert "R-TX-008" in triggered(moved)
    assert "R-TX-008" not in triggered(allowed)


def test_operator_approval_true_is_high_and_false_is_info() -> None:
    on = run(data=set_approval_for_all(OTHER, True))
    off = run(data=set_approval_for_all(OTHER, False))
    assert "R-TX-003" in triggered(on) and on.summary.highest_level == "HIGH"
    assert "R-TX-004" in triggered(off) and "R-TX-003" not in triggered(off)
    # setApprovalForAll tem a mesma semântica em ERC-721 e ERC-1155: não exige perfil.
    assert on.call.semantics_confirmed and "R-TX-013" not in triggered(on)


def test_unknown_selector_returns_no_parameters_and_is_undetermined() -> None:
    increase = keccak256(b"increaseAllowance(address,uint256)")[:4].hex()
    analysis = run(data=calldata(increase, word_address(OTHER), word_uint(5)))
    assert analysis.call.status is DecodingStatus.UNKNOWN_FUNCTION
    assert analysis.call.params == ()
    assert triggered(analysis) == {"R-TX-012"}
    assert analysis.summary.undetermined is True
    # Sem entender a chamada, nada vira resultado favorável (I-TX-14).
    for rule_id in ("R-TX-001", "R-TX-003", "R-TX-008", "R-TX-016"):
        assert outcome(analysis, rule_id) is Outcome.NOT_EVALUATED


def test_without_a_contract_profile_semantics_are_not_confirmed() -> None:
    analysis = run(data=approve(OTHER, 1))
    assert analysis.call.semantics_confirmed is False
    assert "R-TX-013" in triggered(analysis)
    assert Limitation.NO_CONTRACT_PROFILES in analysis.limitations


# ------------------------------------------------------------ decodificação (§4, 6 a 9)

def test_short_calldata_fails_decoding() -> None:
    for data in ("0xa9", approve(OTHER, 1)[:-2]):
        analysis = run(data=data)
        assert analysis.call.status is DecodingStatus.DECODING_FAILED
        assert "R-TX-014" in triggered(analysis)


@pytest.mark.parametrize("extra", ["00", "00" * 32])
def test_trailing_bytes_are_flagged_and_not_decoded(extra: str) -> None:
    analysis = run(data=transfer(OTHER, 1) + extra)
    assert analysis.call.status is DecodingStatus.CALLDATA_TRAILING_BYTES
    assert analysis.call.params == ()
    assert "R-TX-015" in triggered(analysis)


def test_non_canonical_address_and_bool_encodings_are_detected() -> None:
    dirty_address = calldata("095ea7b3", "ff" + word_address(OTHER)[2:], word_uint(1))
    bool_two = calldata("a22cb465", word_address(OTHER), word_uint(2))
    for data in (dirty_address, bool_two):
        analysis = run(data=data)
        assert analysis.call.status is DecodingStatus.NON_CANONICAL_ENCODING
        assert "R-TX-014" in triggered(analysis)


# ---------------------------------------------------------------- demais regras do v1.0.0

def test_third_party_delegated_transfer() -> None:
    own = run(data=transfer_from(SENDER, OTHER, 7))
    third = run(data=transfer_from(OTHER, SENDER, 7))
    assert "R-TX-009" not in triggered(own)
    assert {"R-TX-008", "R-TX-009"} <= triggered(third)


def test_native_value_with_an_approval_is_unexpected() -> None:
    analysis = run(data=approve(OTHER, 1), value="1")
    assert {"R-TX-010", "R-TX-011"} <= triggered(analysis)
    plain = run(data=transfer(OTHER, 1), value="1")
    assert "R-TX-010" in triggered(plain) and "R-TX-011" not in triggered(plain)


def test_zero_address_counterparty() -> None:
    assert "R-TX-016" in triggered(run(data=transfer(ZERO, 1)))
    assert "R-TX-016" in triggered(run(data=approve(ZERO, 1)))
    assert "R-TX-016" not in triggered(run(data=transfer(OTHER, 1)))


def test_empty_calldata_without_value_is_no_operation() -> None:
    analysis = run()
    assert analysis.call.status is DecodingStatus.NO_OPERATION
    assert triggered(analysis) == {"R-TX-021"}


def test_native_value_without_profile_never_claims_a_simple_transfer() -> None:
    analysis = run(value=str(10**18), to=OTHER)
    assert analysis.call.status is DecodingStatus.NATIVE_VALUE
    assert analysis.call.semantic_type is None  # nem NATIVE_TRANSFER nem VALUE_CALL
    assert {"R-TX-010", "R-TX-023"} <= triggered(analysis)
    assert outcome(analysis, "R-TX-022") is Outcome.NOT_EVALUATED
    assert analysis.summary.undetermined is True


def test_simulation_dependent_rules_are_not_evaluated_in_static_mode() -> None:
    analysis = run(data=approve(OTHER, 1))
    for rule_id in ("R-TX-002", "R-TX-017", "R-TX-018", "R-TX-019"):
        assert outcome(analysis, rule_id) is Outcome.NOT_EVALUATED
        assert rule_id in analysis.summary.not_evaluated
    assert analysis.mode.value == "STATIC"


def test_recognition_rules_are_not_evaluated_because_wallets_are_not_in_trust() -> None:
    analysis = run(data=transfer(OTHER, 1))
    for rule_id in ("R-TX-005", "R-TX-006", "R-TX-007"):
        assert outcome(analysis, rule_id) is Outcome.NOT_EVALUATED
    assert Limitation.WALLET_RECOGNITION_NOT_AVAILABLE in analysis.limitations


def test_a_simulation_request_is_unavailable_and_nothing_is_inferred() -> None:
    analysis = run(data=approve(OTHER, 1), simulate=True)
    assert analysis.simulation is SimulationStatus.SIMULATION_UNAVAILABLE
    assert "R-TX-020" in triggered(analysis)
    assert analysis.mode.value == "STATIC"
    assert run(data=approve(OTHER, 1)).simulation is SimulationStatus.NOT_REQUESTED


# --------------------------------------------------------------- propriedades do resultado

def test_every_rule_of_the_ruleset_appears_with_versions_and_evidence() -> None:
    analysis = run(data=approve(OTHER, UINT256_MAX))
    assert [f.rule_id for f in analysis.findings] == [r.rule_id for r in RULES]
    assert len(RULES) == 23
    assert analysis.ruleset_version == analysis.abi_catalog_version == "1.0.0"
    for finding in analysis.findings:
        assert finding.rule_version == "1.0.0"
        if finding.outcome is Outcome.TRIGGERED:
            assert finding.evidence and finding.evidence[0].fields


def test_the_same_input_gives_the_same_findings() -> None:
    data = transfer_from(OTHER, SENDER, 3)
    assert run(data=data).findings == run(data=data).findings  # I-TX-09


def test_no_level_or_summary_ever_says_safe() -> None:
    samples = [run(), run(data=transfer(OTHER, 1)), run(data=set_approval_for_all(OTHER, False))]
    for analysis in samples:
        assert analysis.summary.highest_level in {"INFO", "CAUTION", "HIGH", "NONE_TRIGGERED"}
        assert all("SAFE" not in f.level.value for f in analysis.findings)


def test_the_domain_never_uses_float() -> None:
    domain = SRC_DIR / "verity" / "transaction_intelligence"
    for path in domain.rglob("*.py"):
        tree = ast.parse(Path(path).read_text(encoding="utf-8"))
        names = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
        floats = [n for n in ast.walk(tree) if isinstance(n, ast.Constant)
                  and isinstance(n.value, float)]
        assert "float" not in names and not floats, path.name
