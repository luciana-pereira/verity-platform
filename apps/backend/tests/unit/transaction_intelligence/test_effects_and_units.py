"""Rede, unidades, permissões e movimentações derivadas da chamada decodificada."""
import dataclasses
from datetime import UTC, datetime

import pytest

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
)
from verity.transaction_intelligence.application.analysis import AnalyzeTransaction
from verity.transaction_intelligence.domain import catalog
from verity.transaction_intelligence.domain.effects import MovementKind, PermissionKind
from verity.transaction_intelligence.domain.model import (
    UINT256_MAX,
    Analysis,
    DecodingStatus,
    Limitation,
    RejectionReason,
)
from verity.transaction_intelligence.domain.networks import LOCAL_CHAIN_ID, NETWORKS
from verity.transaction_intelligence.domain.units import format_units
from verity.transaction_intelligence.domain.validation import TransactionRejectedError
from verity.transaction_intelligence.infrastructure.keccak import keccak256

USE_CASE = AnalyzeTransaction(keccak256)


def run(*, to: str = TOKEN, value: str = "0", data: str = "0x",
        chain_id: int = LOCAL_CHAIN_ID) -> Analysis:
    return USE_CASE.execute(chain_id=chain_id, sender=SENDER, to=to, value=value, data=data,
                            simulate=False)


def addr(text: str) -> bytes:
    return bytes.fromhex(text[2:])


# ---------------------------------------------------------------- redes ----------------------
def test_the_local_and_d3_networks_are_listed() -> None:
    assert [n.chain_id for n in NETWORKS] == [31337, 1, 137, 56, 42161, 8453]
    assert [n.public for n in NETWORKS] == [False, True, True, True, True, True]
    network = run().network
    assert network is not None
    assert (network.name, network.native_symbol, network.native_decimals) == \
        ("Anvil (rede local de teste)", "ETH", 18)


@pytest.mark.parametrize(("chain_id", "name", "symbol"), [
    (1, "Ethereum", "ETH"), (137, "Polygon PoS", "POL"), (56, "BNB Smart Chain", "BNB"),
    (42161, "Arbitrum One", "ETH"), (8453, "Base", "ETH"),
])
def test_d3_networks_get_static_analysis_with_their_native_unit(
        chain_id: int, name: str, symbol: str) -> None:
    # ADR-0005, emenda D3: a análise estática vale para as redes públicas; nada é lido nem
    # enviado à rede aqui.
    result = run(chain_id=chain_id, to=OTHER, value=str(10**18))
    assert result.network is not None
    assert (result.network.name, result.network.native_symbol) == (name, symbol)
    assert result.call.status is DecodingStatus.NATIVE_VALUE


@pytest.mark.parametrize("chain_id", [0, -1, 31338, 11155111, 2**63])
def test_unsupported_networks_are_rejected(chain_id: int) -> None:
    with pytest.raises(TransactionRejectedError) as caught:
        run(chain_id=chain_id)
    assert caught.value.reason is RejectionReason.CHAIN_NOT_ALLOWED


# ---------------------------------------------------------------- unidades -------------------
@pytest.mark.parametrize(("amount", "decimals", "expected"), [
    (0, 18, "0"), (1, 18, "0.000000000000000001"), (10**18, 18, "1"),
    (1_500_000_000_000_000_000, 18, "1.5"), (123_456_789, 6, "123.456789"),
    (100, 0, "100"), (1_000_000, 6, "1"), (UINT256_MAX, 0, str(UINT256_MAX)),
    (UINT256_MAX, 18,
     "115792089237316195423570985008687907853269984665640564039457.584007913129639935"),
])
def test_format_units_is_exact(amount: int, decimals: int, expected: str) -> None:
    assert format_units(amount, decimals) == expected


@pytest.mark.parametrize(("amount", "decimals"), [
    (-1, 18), (UINT256_MAX + 1, 18), (1, -1), (1, 78), (True, 18), (1, True),
])
def test_format_units_refuses_out_of_range_values(amount: int, decimals: int) -> None:
    with pytest.raises(ValueError):
        format_units(amount, decimals)


def test_native_value_is_shown_in_the_network_unit() -> None:
    analysis = run(to=OTHER, value=str(2 * 10**18 + 5))
    assert analysis.effects is not None
    [movement] = analysis.effects.movements
    assert movement.kind is MovementKind.NATIVE
    assert (movement.amount.display, movement.amount.unit) == ("2.000000000000000005", "ETH")
    assert (movement.source, movement.destination) == (addr(SENDER), addr(OTHER))


def test_token_amount_without_profile_stays_in_minimal_units() -> None:
    analysis = run(data=transfer(OTHER, 25 * 10**18))
    assert analysis.effects is not None
    [movement] = analysis.effects.movements
    assert movement.amount.raw == 25 * 10**18
    assert movement.amount.display is None and movement.amount.unit is None
    assert movement.confirmed is False  # sem perfil (ADR-0016)


def test_token_amount_with_profile_uses_the_profile_decimals(
        monkeypatch: pytest.MonkeyPatch) -> None:
    # Revisão sem vencimento: o teste não depende da data do sistema.
    profile = dataclasses.replace(catalog.DEMO_TOKEN, address=addr(TOKEN), decimals=6,
                                  display_symbol="TST",
                                  review_valid_until=datetime.max.replace(tzinfo=UTC))
    monkeypatch.setattr(catalog, "PROFILES", (profile,))
    # Só o código conferido aplica o perfil (D-TX-4): a leitura é representada pelo hash.
    analysis = USE_CASE.analyze_input(run(data=transfer(OTHER, 1_234_567)).transaction,
                                      runtime_code_hash=profile.runtime_code_hash)
    assert analysis.call.semantics_confirmed is True
    assert analysis.effects is not None
    [movement] = analysis.effects.movements
    assert (movement.amount.display, movement.amount.unit, movement.confirmed) == \
        ("1.234567", "TST", True)


# ---------------------------------------------------------------- permissões e movimentos -----
def test_transfer_moves_tokens_and_grants_nothing() -> None:
    analysis = run(data=transfer(OTHER, 7))
    assert analysis.effects is not None
    assert analysis.effects.permissions == ()
    [movement] = analysis.effects.movements
    assert (movement.kind, movement.source, movement.destination, movement.contract) == \
        (MovementKind.TOKEN, addr(SENDER), addr(OTHER), addr(TOKEN))


def test_limited_approve_is_a_permission_and_moves_nothing() -> None:
    analysis = run(data=approve(OTHER, 1000))
    assert analysis.effects is not None
    assert analysis.effects.movements == ()
    [permission] = analysis.effects.permissions
    assert (permission.kind, permission.owner, permission.grantee, permission.contract) == \
        (PermissionKind.TOKEN_ALLOWANCE, addr(SENDER), addr(OTHER), addr(TOKEN))
    assert permission.amount is not None and permission.amount.raw == 1000
    assert permission.unlimited is False


@pytest.mark.parametrize(("amount", "unlimited"), [
    (UINT256_MAX, True), (2**255, True), (2**255 - 1, False),
])
def test_unlimited_approve_is_flagged_in_the_permission(amount: int, unlimited: bool) -> None:
    analysis = run(data=approve(OTHER, amount))
    assert analysis.effects is not None
    assert analysis.effects.permissions[0].unlimited is unlimited
    r001 = next(f for f in analysis.findings if f.rule_id == "R-TX-001")
    assert (r001.outcome.value == "TRIGGERED") is unlimited


def test_transfer_from_moves_third_party_tokens_and_consumes_an_allowance() -> None:
    analysis = run(data=transfer_from(OTHER, SENDER, 50))
    assert analysis.effects is not None
    [movement] = analysis.effects.movements
    assert (movement.source, movement.destination) == (addr(OTHER), addr(SENDER))
    [permission] = analysis.effects.permissions
    assert (permission.kind, permission.owner, permission.grantee) == \
        (PermissionKind.ALLOWANCE_CONSUMED, addr(OTHER), addr(SENDER))


def test_operator_approval_and_revocation() -> None:
    granted = run(data=set_approval_for_all(OTHER, True)).effects
    revoked = run(data=set_approval_for_all(OTHER, False)).effects
    assert granted is not None and revoked is not None
    assert (granted.permissions[0].kind, granted.permissions[0].unlimited) == \
        (PermissionKind.OPERATOR_FOR_ALL, True)
    assert revoked.permissions[0].kind is PermissionKind.OPERATOR_REVOKED
    assert granted.permissions[0].confirmed is True  # F-06 não exige perfil


def test_approve_with_native_value_lists_both_effects() -> None:
    analysis = run(data=approve(OTHER, 1), value="1")
    assert analysis.effects is not None
    assert [m.kind for m in analysis.effects.movements] == [MovementKind.NATIVE]
    assert [p.kind for p in analysis.effects.permissions] == [PermissionKind.TOKEN_ALLOWANCE]


# ---------------------------------------------------------------- dados insuficientes --------
@pytest.mark.parametrize(("data", "status"), [
    ("0x095ea7", DecodingStatus.DECODING_FAILED),  # menos de 4 bytes
    (calldata("095ea7b3", word_address(OTHER)), DecodingStatus.DECODING_FAILED),  # incompleta
    (approve(OTHER, 1) + "00", DecodingStatus.CALLDATA_TRAILING_BYTES),
    (calldata("095ea7b3", "11" * 12 + OTHER[2:].lower(), "00" * 32),
     DecodingStatus.NON_CANONICAL_ENCODING),
    (calldata("39509351", word_address(OTHER), "00" * 32), DecodingStatus.UNKNOWN_FUNCTION),
])
def test_calldata_not_understood_yields_no_effects_and_stays_undetermined(
        data: str, status: DecodingStatus) -> None:
    analysis = run(data=data)
    assert analysis.call.status is status
    assert analysis.call.params == ()
    assert analysis.effects is not None
    assert analysis.effects.permissions == () and analysis.effects.movements == ()
    assert analysis.summary.undetermined is True
    assert analysis.summary.highest_level != "NONE_TRIGGERED" or analysis.summary.not_evaluated


def test_unknown_contract_is_never_confirmed_by_being_on_a_known_network() -> None:
    analysis = run(data=approve(OTHER, 1))
    assert analysis.call.semantics_confirmed is False
    assert Limitation.NO_CONTRACT_PROFILES in analysis.limitations
    r013 = next(f for f in analysis.findings if f.rule_id == "R-TX-013")
    assert r013.outcome.value == "TRIGGERED"


def test_zero_address_spender_is_reported_in_the_permission() -> None:
    analysis = run(data=approve(ZERO, 1))
    assert analysis.effects is not None
    assert analysis.effects.permissions[0].grantee == bytes(20)
