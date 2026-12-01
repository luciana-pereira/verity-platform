"""Vetores de Keccak-256, seletores, tópicos e EIP-55 (AC-TX-12, I-TX-02, design §2)."""

import pytest

from verity.transaction_intelligence.domain.catalog import (
    ACTIONS,
    BY_SELECTOR,
    EVENT_TOPIC_PREFIXES,
    READS,
    FunctionSpec,
)
from verity.transaction_intelligence.domain.model import RejectionReason
from verity.transaction_intelligence.domain.validation import (
    TransactionRejectedError,
    parse_address,
    to_checksum,
)
from verity.transaction_intelligence.infrastructure.keccak import keccak256


def test_keccak256_is_the_ethereum_variant_not_nist_sha3() -> None:
    # Vetores conhecidos: Keccak-256("") e Keccak-256("abc"); SHA3-256("") seria a7ffc6f8...
    assert keccak256(b"").hex() == \
        "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"
    assert keccak256(b"abc").hex() == \
        "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"


@pytest.mark.parametrize("spec", ACTIONS, ids=lambda s: s.function_id)
def test_every_action_selector_is_recomputed_from_its_signature(spec: FunctionSpec) -> None:
    assert spec.selector == keccak256(spec.signature.encode())[:4]


@pytest.mark.parametrize("function_id", sorted(READS))
def test_every_read_selector_is_recomputed(function_id: str) -> None:
    signature, selector = READS[function_id]
    assert selector == keccak256(signature.encode())[:4]


@pytest.mark.parametrize("signature", sorted(EVENT_TOPIC_PREFIXES))
def test_every_event_topic_is_recomputed(signature: str) -> None:
    assert keccak256(signature.encode()).hex().startswith(EVENT_TOPIC_PREFIXES[signature])


@pytest.mark.parametrize("signature", [
    "increaseAllowance(address,uint256)",  # 0x39509351, F-04 reservado (Q-TX-2)
    "decreaseAllowance(address,uint256)",  # 0xa457c2d7, F-05 reservado (Q-TX-2)
    "permit(address,address,uint256,uint256,uint8,bytes32,bytes32)",  # v2 (Q-TX-6)
    "safeTransferFrom(address,address,uint256)",
    "multicall(bytes[])",
])
def test_functions_outside_catalog_v1_are_not_supported(signature: str) -> None:
    assert keccak256(signature.encode())[:4] not in BY_SELECTOR


def test_catalog_v1_has_exactly_the_decided_functions() -> None:
    assert [s.function_id for s in ACTIONS] == ["F-01", "F-02", "F-03", "F-06"]
    assert {s.function_id: s.calldata_length for s in ACTIONS} == \
        {"F-01": 68, "F-02": 100, "F-03": 68, "F-06": 68}
    assert {s.function_id for s in ACTIONS if s.requires_profile} == {"F-01", "F-02", "F-03"}


# Vetores do próprio EIP-55 (https://eips.ethereum.org/EIPS/eip-55).
EIP55_VECTORS = [
    "0x52908400098527886E0F7030069857D2E4169EE7",
    "0x8617E340B3D01FA5F11F306F4090FD50E238070D",
    "0xde709f2102306220921060314715629080e2fb77",
    "0x27b1fdb04752bbc536007a920d24acb045561c26",
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
    "0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
    "0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
    "0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
]


@pytest.mark.parametrize("vector", EIP55_VECTORS)
def test_eip55_official_vectors(vector: str) -> None:
    assert to_checksum(bytes.fromhex(vector[2:]), keccak256) == vector
    assert parse_address(vector, "to", keccak256) == bytes.fromhex(vector[2:])


@pytest.mark.parametrize("text", [
    "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed",  # sem checksum: não é corrigido nem aceito
    "0x5AAEB6053F3E94C9B9A09F33669435E7EF1BEAED",
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD",  # uma letra trocada
])
def test_an_invalid_or_missing_checksum_is_rejected_without_correction(text: str) -> None:
    with pytest.raises(TransactionRejectedError) as caught:
        parse_address(text, "to", keccak256)
    assert caught.value.reason is RejectionReason.ADDRESS_CHECKSUM_INVALID


@pytest.mark.parametrize("text", [
    "", "0x", "5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAe",
    "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAedd", "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeg",
    " 0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
])
def test_malformed_addresses_are_input_invalid(text: str) -> None:
    with pytest.raises(TransactionRejectedError) as caught:
        parse_address(text, "from", keccak256)
    assert caught.value.reason is RejectionReason.INPUT_INVALID
    assert caught.value.field == "from"
