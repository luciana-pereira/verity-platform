"""Construção de calldata e endereços sintéticos para os testes (nenhum dado real)."""

from verity.transaction_intelligence.domain.validation import to_checksum
from verity.transaction_intelligence.infrastructure.keccak import keccak256

# Contas padrão do Anvil (sintéticas, só rede local 31337).
SENDER = to_checksum(bytes.fromhex("f39fd6e51aad88f6f4ce6ab8827279cfffb92266"), keccak256)
OTHER = to_checksum(bytes.fromhex("70997970c51812dc3a010c7d01b50e0d17dc79c8"), keccak256)
# Contrato sintético sem perfil (segundo endereço de implantação da conta 0 do Anvil). Desde
# 2026-12-06 o primeiro endereço é o DemoToken, que tem perfil na rede 31337 (ADR-0016).
TOKEN = to_checksum(bytes.fromhex("e7f1725e7734ce288f8367e1bb143e90bb3f0512"), keccak256)
DEMO_TOKEN = to_checksum(bytes.fromhex("5fbdb2315678afecb367f032d93f642f64180aa3"), keccak256)
ZERO = "0x" + "0" * 40


def to_checksum_bytes(address: bytes) -> str:
    return to_checksum(address, keccak256)


def word_address(address: str) -> str:
    return "00" * 12 + address[2:].lower()


def word_uint(value: int) -> str:
    return f"{value:064x}"


def calldata(selector: str, *words: str) -> str:
    return "0x" + selector + "".join(words)


def approve(spender: str, amount: int) -> str:
    return calldata("095ea7b3", word_address(spender), word_uint(amount))


def transfer(to: str, amount: int) -> str:
    return calldata("a9059cbb", word_address(to), word_uint(amount))


def transfer_from(source: str, to: str, amount: int) -> str:
    return calldata("23b872dd", word_address(source), word_address(to), word_uint(amount))


def set_approval_for_all(operator: str, approved: bool) -> str:
    return calldata("a22cb465", word_address(operator), word_uint(1 if approved else 0))
