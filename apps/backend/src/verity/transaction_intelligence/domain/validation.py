"""Validação da entrada (design §4, passos 2 a 5) e endereços EIP-55 (ADR-0010).

A primeira falha encerra a análise. Checksum inválido nunca é corrigido (I-TX-02); endereço sem
checksum (todo em minúsculas ou maiúsculas) também é recusado, porque o ADR-0010 exige EIP-55.
"""

import re

from verity.transaction_intelligence.domain.model import (
    MAX_CALLDATA_BYTES,
    UINT256_MAX,
    RejectionReason,
    TransactionInput,
)
from verity.transaction_intelligence.domain.networks import network_for
from verity.transaction_intelligence.domain.ports import Keccak256Port

_ADDRESS = re.compile(r"0x[0-9a-fA-F]{40}")
_DECIMAL = re.compile(r"0|[1-9][0-9]{0,77}")
_HEX = re.compile(r"0x(?:[0-9a-fA-F]{2})*")


class TransactionRejectedError(ValueError):
    def __init__(self, reason: RejectionReason, field: str) -> None:
        super().__init__(f"{reason.value}: {field}")
        self.reason = reason
        self.field = field


def to_checksum(address: bytes, keccak: Keccak256Port) -> str:
    """Forma EIP-55 de um endereço de 20 bytes."""
    if len(address) != 20:
        raise ValueError("an address has 20 bytes")
    lower = address.hex()
    digest = keccak(lower.encode("ascii")).hex()
    return "0x" + "".join(c.upper() if c.isalpha() and int(digest[i], 16) >= 8 else c
                          for i, c in enumerate(lower))


def parse_address(text: str, field: str, keccak: Keccak256Port) -> bytes:
    if not _ADDRESS.fullmatch(text):
        raise TransactionRejectedError(RejectionReason.INPUT_INVALID, field)
    address = bytes.fromhex(text[2:])
    if to_checksum(address, keccak) != text:
        raise TransactionRejectedError(RejectionReason.ADDRESS_CHECKSUM_INVALID, field)
    return address


def validate(chain_id: int, sender: str, to: str, value: str, data: str,
             keccak: Keccak256Port) -> TransactionInput:
    if network_for(chain_id) is None:  # só redes de `networks.py` (ADR-0005)
        raise TransactionRejectedError(RejectionReason.CHAIN_NOT_ALLOWED, "chain_id")
    sender_bytes = parse_address(sender, "from", keccak)
    to_bytes = parse_address(to, "to", keccak)
    if not _DECIMAL.fullmatch(value) or int(value) > UINT256_MAX:  # P-TX-04, sem float
        raise TransactionRejectedError(RejectionReason.INPUT_INVALID, "value")
    if not _HEX.fullmatch(data) or (len(data) - 2) // 2 > MAX_CALLDATA_BYTES:  # P-TX-02
        raise TransactionRejectedError(RejectionReason.INPUT_INVALID, "data")
    return TransactionInput(chain_id=chain_id, sender=sender_bytes, to=to_bytes,
                            value=int(value), data=bytes.fromhex(data[2:]))
