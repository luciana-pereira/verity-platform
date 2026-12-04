"""Tipos da leitura on-chain (ADR-0020), compartilhados pela porta e pelos adaptadores."""

from dataclasses import dataclass
from enum import StrEnum

from verity.transaction_intelligence.domain.events import RawLog


class ReadFailure(StrEnum):
    NOT_CONFIGURED = "RPC_NOT_CONFIGURED"
    CHAIN_ID_MISMATCH = "RPC_CHAIN_ID_MISMATCH"
    UNAVAILABLE = "RPC_UNAVAILABLE"
    CIRCUIT_OPEN = "RPC_TEMPORARILY_DISABLED"
    INVALID_RESPONSE = "RPC_INVALID_RESPONSE"


class ChainReadError(Exception):
    def __init__(self, failure: ReadFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure


class ReadAvailability(StrEnum):
    AVAILABLE = "AVAILABLE"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    TEMPORARILY_UNAVAILABLE = "TEMPORARILY_UNAVAILABLE"


class EndpointRole(StrEnum):
    PRIMARY = "PRIMARY"
    SECONDARY = "SECONDARY"


@dataclass(frozen=True)
class OnChainTransaction:
    sender: bytes
    to: bytes | None  # None: criação de contrato
    value: int
    data: bytes
    nonce: int
    block_number: int | None  # None: pendente


@dataclass(frozen=True)
class OnChainReceipt:
    succeeded: bool
    block_number: int
    gas_used: int
    logs: tuple[RawLog, ...]


@dataclass(frozen=True)
class ContractState:
    """Código e slots de armazenamento lidos no bloco mais recente (somente leitura)."""
    address: bytes
    code: bytes
    slots: tuple[tuple[bytes, bytes], ...]  # (slot, valor de 32 bytes)
    role: EndpointRole

    def slot(self, key: bytes) -> bytes | None:
        return next((value for slot, value in self.slots if slot == key), None)


@dataclass(frozen=True)
class ChainRead:
    transaction: OnChainTransaction
    receipt: OnChainReceipt | None
    destination_code_size: int | None  # tamanho do código no destino, no bloco mais recente
    latest_block: int
    role: EndpointRole
    attempts: int
    duration_ms: int
