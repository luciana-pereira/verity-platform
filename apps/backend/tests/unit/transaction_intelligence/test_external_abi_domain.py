"""ADR-0021, domínio: validação da ABI externa, decodificação canônica e slots EIP-1967."""

from typing import Any

import pytest

from verity.transaction_intelligence.domain.external_abi import (
    EIP1967_ADMIN_SLOT,
    EIP1967_BEACON_SLOT,
    EIP1967_IMPLEMENTATION_SLOT,
    AuxStatus,
    InvalidAbiError,
    decode_with_abi,
    diverges_from_catalog,
    parse_abi,
    slot_address,
    slot_is_malformed,
)
from verity.transaction_intelligence.domain.model import DecodedCall, DecodingStatus, Param
from verity.transaction_intelligence.infrastructure.keccak import keccak256

SPENDER = bytes.fromhex("70997970c51812dc3a010c7d01b50e0d17dc79c8")
APPROVE_ABI: list[dict[str, Any]] = [{
    "type": "function", "name": "approve", "stateMutability": "nonpayable",
    "inputs": [{"name": "spender", "type": "address"}, {"name": "amount", "type": "uint256"}],
    "outputs": [{"name": "", "type": "bool"}]}]
STAKE_ABI: list[dict[str, Any]] = [
    {"type": "function", "name": "stake",
     "inputs": [{"name": "pool", "type": "uint8"}, {"name": "delta", "type": "int16"},
                {"name": "flag", "type": "bool"}, {"name": "tag", "type": "bytes4"}]},
    {"type": "event", "name": "Staked", "inputs": [{"name": "who", "type": "address"}]},
    {"type": "constructor", "inputs": []},
]


def word(value: int | bytes, *, left: bool = True) -> bytes:
    if isinstance(value, int):
        return value.to_bytes(32, "big", signed=value < 0)
    return value.rjust(32, b"\0") if left else value.ljust(32, b"\0")


def calldata(abi: list[dict[str, Any]], *words: bytes) -> bytes:
    function = next(f for f in parse_abi(abi, keccak256))
    return function.selector + b"".join(words)


# ------------------------------------------------------------------- ABI

def test_a_well_formed_abi_keeps_only_functions_with_their_real_selector() -> None:
    functions = parse_abi(APPROVE_ABI + STAKE_ABI, keccak256)
    assert [f.signature for f in functions] == ["approve(address,uint256)",
                                                "stake(uint8,int16,bool,bytes4)"]
    assert functions[0].selector.hex() == "095ea7b3"


def test_uint_and_int_aliases_use_the_canonical_signature() -> None:
    abi = [{"type": "function", "name": "f", "inputs": [{"name": "a", "type": "uint"},
                                                       {"name": "b", "type": "int"}]}]
    assert parse_abi(abi, keccak256)[0].signature == "f(uint256,int256)"


@pytest.mark.parametrize("abi", [
    "not a list", {"type": "function"}, [1], [{"type": "function"}],
    [{"type": "function", "name": "a b", "inputs": []}],
    [{"type": "function", "name": "f", "inputs": "x"}],
    [{"type": "function", "name": "f", "inputs": [{"name": "x", "type": "uint256;drop"}]}],
    [{"type": "function", "name": "f", "inputs": [{"name": "<script>", "type": "address"}]}],
    [{"type": "function", "name": "f", "stateMutability": "evil", "inputs": []}],
    [{"type": "function", "name": "f", "inputs": [{"name": "t", "type": "tuple"}]}],
    [{"type": "unknown", "name": "f"}],
    [{"type": "function", "name": "f", "inputs": [{"type": "address"}] * 33}],
    [{"type": "function", "name": "f", "inputs": []}] * 2001,
])
def test_malformed_abis_are_rejected_entirely(abi: object) -> None:
    with pytest.raises(InvalidAbiError):
        parse_abi(abi, keccak256)


# ------------------------------------------------------------------- decodificação

def test_static_parameters_are_decoded_only_in_canonical_form() -> None:
    data = calldata(STAKE_ABI, word(255), word(-2), word(1), word(b"\xde\xad\xbe\xef", left=False))
    aux = decode_with_abi(data, parse_abi(STAKE_ABI, keccak256))
    assert aux.status is AuxStatus.DECODED
    assert [(p.name, p.value) for p in aux.params] == [
        ("pool", 255), ("delta", -2), ("flag", True), ("tag", b"\xde\xad\xbe\xef")]


@pytest.mark.parametrize("words", [
    (word(256), word(0), word(0), word(0)),                       # uint8 com bits acima de 8
    (word(0), word(1 << 20), word(0), word(0)),                   # int16 fora da faixa
    (word(0), word(0), word(2), word(0)),                         # bool diferente de 0 ou 1
    (word(0), word(0), word(0), word(b"\xff" * 5, left=False)),   # bytes4 com sobra à direita
])
def test_non_canonical_words_discard_the_decoding(words: tuple[bytes, ...]) -> None:
    aux = decode_with_abi(calldata(STAKE_ABI, *words), parse_abi(STAKE_ABI, keccak256))
    assert aux.status is AuxStatus.NON_CANONICAL_ENCODING and aux.params == ()


def test_an_address_with_dirty_high_bytes_is_not_canonical() -> None:
    data = calldata(APPROVE_ABI, b"\x01" + bytes(11) + SPENDER, word(1))
    assert decode_with_abi(data, parse_abi(APPROVE_ABI, keccak256)).status is \
        AuxStatus.NON_CANONICAL_ENCODING


@pytest.mark.parametrize("extra", [b"", b"\0" * 31, b"\0" * 33])
def test_calldata_length_must_match_the_abi_exactly(extra: bytes) -> None:
    data = calldata(APPROVE_ABI, word(SPENDER)) + extra  # falta ou sobra
    aux = decode_with_abi(data, parse_abi(APPROVE_ABI, keccak256))
    assert aux.status is AuxStatus.CALLDATA_LENGTH_MISMATCH and aux.params == ()


def test_an_unknown_selector_is_not_guessed() -> None:
    aux = decode_with_abi(bytes.fromhex("deadbeef") + word(1), parse_abi(APPROVE_ABI, keccak256))
    assert aux.status is AuxStatus.SELECTOR_NOT_IN_ABI and aux.function is None


def test_dynamic_or_tuple_parameters_are_reported_as_unsupported() -> None:
    abi = [{"type": "function", "name": "multicall", "inputs": [{"name": "d", "type": "bytes[]"}]}]
    data = parse_abi(abi, keccak256)[0].selector + word(32) + word(0)
    assert decode_with_abi(data, parse_abi(abi, keccak256)).status is \
        AuxStatus.UNSUPPORTED_PARAMETER_TYPES


def test_colliding_selectors_with_different_signatures_are_ambiguous() -> None:
    functions = parse_abi(APPROVE_ABI, keccak256)
    forged = type(functions[0])("other", (), functions[0].selector)
    data = functions[0].selector + word(SPENDER) + word(1)
    assert decode_with_abi(data, (*functions, forged)).status is AuxStatus.AMBIGUOUS_SELECTOR


def test_no_calldata_is_reported() -> None:
    assert decode_with_abi(b"\x01", ()).status is AuxStatus.NO_CALLDATA


# ------------------------------------------------------------------- catálogo prevalece

def _catalog_call(amount: int) -> DecodedCall:
    return DecodedCall(status=DecodingStatus.DECODED, signature="approve(address,uint256)",
                       params=(Param("spender", "address", SPENDER),
                               Param("amount", "uint256", amount)))


def test_agreement_with_the_catalog_is_not_a_divergence() -> None:
    aux = decode_with_abi(calldata(APPROVE_ABI, word(SPENDER), word(5)),
                          parse_abi(APPROVE_ABI, keccak256))
    assert not diverges_from_catalog(aux, _catalog_call(5))


def test_a_different_value_or_signature_is_a_divergence() -> None:
    aux = decode_with_abi(calldata(APPROVE_ABI, word(SPENDER), word(5)),
                          parse_abi(APPROVE_ABI, keccak256))
    assert diverges_from_catalog(aux, _catalog_call(6))
    other = DecodedCall(status=DecodingStatus.DECODED, signature="transfer(address,uint256)",
                        params=_catalog_call(5).params)
    assert diverges_from_catalog(aux, other)
    assert not diverges_from_catalog(aux, DecodedCall(status=DecodingStatus.UNKNOWN_FUNCTION))


# ------------------------------------------------------------------- EIP-1967

def test_the_eip1967_slots_are_keccak_of_the_label_minus_one() -> None:
    for slot, label in ((EIP1967_IMPLEMENTATION_SLOT, b"eip1967.proxy.implementation"),
                        (EIP1967_BEACON_SLOT, b"eip1967.proxy.beacon"),
                        (EIP1967_ADMIN_SLOT, b"eip1967.proxy.admin")):
        expected = (int.from_bytes(keccak256(label), "big") - 1).to_bytes(32, "big")
        assert slot == expected


def test_slot_addresses_reject_empty_zero_and_malformed_words() -> None:
    assert slot_address(word(SPENDER)) == SPENDER
    assert slot_address(None) is None
    assert slot_address(bytes(32)) is None                  # endereço zero não é implementação
    assert slot_address(b"\x01" + bytes(11) + SPENDER) is None
    assert slot_is_malformed(b"\x01" + bytes(11) + SPENDER)
    assert not slot_is_malformed(bytes(32))
    assert slot_address(SPENDER) is None                    # tamanho errado
