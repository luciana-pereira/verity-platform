"""Codificação ABI mínima do token de demonstração. Inteiros sempre `int`, nunca `float`."""

from __future__ import annotations

import re

from Crypto.Hash import keccak

MAX_UINT256 = 2**256 - 1

SEL_BALANCE_OF = "70a08231"
SEL_ALLOWANCE = "dd62ed3e"
SEL_APPROVE = "095ea7b3"
SEL_TRANSFER = "a9059cbb"
SEL_TRANSFER_FROM = "23b872dd"
TOPIC_TRANSFER = "0xddf252ad1be2c89b69c2b068fc378daa952ba7f163c4a11628f55a4df523b3ef"
TOPIC_APPROVAL = "0x8c5be1e5ebec7d5bd14f71427d1e84f3dd0314c0f7b2291e5b200ac8c7c3b925"

SIGNATURES = {
    SEL_BALANCE_OF: "balanceOf(address)",
    SEL_ALLOWANCE: "allowance(address,address)",
    SEL_APPROVE: "approve(address,uint256)",
    SEL_TRANSFER: "transfer(address,uint256)",
    SEL_TRANSFER_FROM: "transferFrom(address,address,uint256)",
}
EXECUTABLE_SELECTORS = frozenset({SEL_APPROVE, SEL_TRANSFER, SEL_TRANSFER_FROM})

_ADDRESS = re.compile(r"^0x[0-9a-fA-F]{40}$")


def keccak_hex(data: bytes) -> str:
    return keccak.new(digest_bits=256, data=data).hexdigest()


def selector(signature: str) -> str:
    return keccak_hex(signature.encode("ascii"))[:8]


def is_address(value: str) -> bool:
    return bool(_ADDRESS.fullmatch(value))


def to_checksum(address: str) -> str:
    """EIP-55."""
    if not is_address(address):
        raise ValueError("endereço inválido")
    lower = address[2:].lower()
    digest = keccak_hex(lower.encode("ascii"))
    return "0x" + "".join(c.upper() if int(digest[i], 16) >= 8 else c for i, c in enumerate(lower))


def has_valid_checksum(address: str) -> bool:
    body = address[2:]
    if body == body.lower() or body == body.upper():
        return True
    return to_checksum(address) == address


def _word_address(address: str) -> str:
    return address[2:].lower().rjust(64, "0")


def _word_uint(value: int) -> str:
    if not 0 <= value <= MAX_UINT256:
        raise ValueError("uint256 fora do intervalo")
    return format(value, "064x")


def encode_call(sel: str, *args: str | int) -> str:
    words = [_word_address(a) if isinstance(a, str) else _word_uint(a) for a in args]
    return "0x" + sel + "".join(words)


def decode_uint(result: str) -> int:
    if not isinstance(result, str) or not result.startswith("0x"):
        raise ValueError("resultado inválido")
    return int(result, 16) if len(result) > 2 else 0


def word_to_address(word: str) -> str:
    return to_checksum("0x" + word[-40:])
