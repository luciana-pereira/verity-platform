import json
from pathlib import Path
from typing import Any

import pytest

from trust_core.ed25519 import verify

VECTORS = Path(__file__).resolve().parents[1] / "test-vectors" / "ed25519"
RFC8032 = json.loads((VECTORS / "rfc8032-section-7.1.json").read_text(encoding="utf-8"))["tests"]
WYCHEPROOF = json.loads(
    (VECTORS / "wycheproof" / "ed25519_test.json").read_text(encoding="utf-8")
)


def _wycheproof(result: str) -> list[tuple[str, dict[str, Any]]]:
    return [
        (group["publicKey"]["pk"], test)
        for group in WYCHEPROOF["testGroups"]
        for test in group["tests"]
        if test["result"] == result
    ]


def _id(case: tuple[str, dict[str, Any]]) -> str:
    return f"tc{case[1]['tcId']}"


@pytest.mark.parametrize("case", RFC8032, ids=lambda case: case["name"])
def test_rfc8032_signatures_verify(case: dict[str, str]) -> None:
    public_key = bytes.fromhex(case["public_key_hex"])
    message = bytes.fromhex(case["message_hex"])
    signature = bytes.fromhex(case["signature_hex"])
    assert verify(public_key, message, signature)
    assert not verify(public_key, message + b"\x00", signature)
    assert not verify(public_key, message, signature[:-1] + bytes([signature[-1] ^ 0x01]))


def test_wycheproof_vector_counts() -> None:
    assert WYCHEPROOF["numberOfTests"] == 210
    assert len(_wycheproof("valid")) == 117
    assert len(_wycheproof("invalid")) == 64


@pytest.mark.parametrize("case", _wycheproof("valid"), ids=_id)
def test_wycheproof_valid(case: tuple[str, dict[str, Any]]) -> None:
    public_key, test = case
    assert verify(bytes.fromhex(public_key), bytes.fromhex(test["msg"]),
                  bytes.fromhex(test["sig"]))


@pytest.mark.parametrize("case", _wycheproof("invalid"), ids=_id)
def test_wycheproof_invalid(case: tuple[str, dict[str, Any]]) -> None:
    # Inclui maleabilidade, codificação inválida, assinatura truncada e com lixo.
    public_key, test = case
    assert not verify(bytes.fromhex(public_key), bytes.fromhex(test["msg"]),
                      bytes.fromhex(test["sig"]))


@pytest.mark.parametrize("case", _wycheproof("acceptable"), ids=_id)
def test_wycheproof_acceptable_never_raises(case: tuple[str, dict[str, Any]]) -> None:
    # "acceptable" (p.ex. chave de ordem pequena) depende da implementação; o contrato
    # do VERITY só aceita chaves das âncoras, então basta não lançar exceção.
    public_key, test = case
    result = verify(bytes.fromhex(public_key), bytes.fromhex(test["msg"]),
                    bytes.fromhex(test["sig"]))
    assert isinstance(result, bool)


@pytest.mark.parametrize(
    ("public_key", "signature"),
    [(b"\x00" * 31, b"\x00" * 64), (b"\x00" * 32, b"\x00" * 63), (b"", b"")],
)
def test_wrong_sizes_are_rejected(public_key: bytes, signature: bytes) -> None:
    assert not verify(public_key, b"message", signature)
