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
    # ADR-0026: rede fora de EVM_RPC_ENABLED_CHAINS; nenhuma chamada sai, mesmo com RPC definido.
    NETWORK_DISABLED = "RPC_NETWORK_DISABLED"


class ChainReadError(Exception):
    def __init__(self, failure: ReadFailure) -> None:
        super().__init__(failure.value)
        self.failure = failure


class ReadAvailability(StrEnum):
    AVAILABLE = "AVAILABLE"
    NOT_CONFIGURED = "NOT_CONFIGURED"
    TEMPORARILY_UNAVAILABLE = "TEMPORARILY_UNAVAILABLE"
    DISABLED = "DISABLED"  # ADR-0026: fora de EVM_RPC_ENABLED_CHAINS


@dataclass(frozen=True)
class ReadConfiguration:
    """ADR-0026: rede habilitada (EVM_RPC_ENABLED_CHAINS) e com RPC primário definido. Os dois
    são independentes; só habilitada e configurada recebe consultas. Nunca contém endpoint."""
    enabled: bool
    configured: bool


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
    # ADR-0026. Inteiros em wei; None quando o campo não existe no tipo de transação.
    gas_limit: int | None = None
    gas_price: int | None = None
    max_fee_per_gas: int | None = None  # EIP-1559
    max_priority_fee_per_gas: int | None = None  # EIP-1559
    tx_type: int | None = None
    block_hash: bytes | None = None


@dataclass(frozen=True)
class OnChainReceipt:
    # None: o receipt não informa o resultado da execução. Receipts anteriores à atualização
    # Byzantium (Ethereum, 2017) trazem `root` em vez de `status`; nada é presumido.
    succeeded: bool | None
    block_number: int
    gas_used: int
    logs: tuple[RawLog, ...]
    block_hash: bytes | None = None
    effective_gas_price: int | None = None  # wei por unidade de gás efetivamente cobrado
    l1_fee: int | None = None  # rollups OP Stack (Base): taxa de dados na L1, em wei


@dataclass(frozen=True)
class OnChainBlock:
    """Cabeçalho do bloco da transação (ADR-0026), lido com `eth_getBlockByNumber(n, false)`."""
    number: int
    hash: bytes
    timestamp: int  # segundos desde a época Unix, como informado pelo bloco
    gas_used: int
    gas_limit: int
    transaction_count: int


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
    # ADR-0026: None quando pendente ou quando o cabeçalho não pôde ser lido; a transação continua.
    block: OnChainBlock | None = None


class TransactionStatus(StrEnum):
    """Situação da transação lida, só com o que a rede informou."""

    SUCCESS = "SUCCESS"
    REVERTED = "REVERTED"
    PENDING = "PENDING"  # sem bloco: ainda não incluída
    RECEIPT_UNAVAILABLE = "RECEIPT_UNAVAILABLE"  # com bloco, sem receipt fornecido
    STATUS_NOT_REPORTED = "STATUS_NOT_REPORTED"  # receipt sem `status` (pré-Byzantium)


def transaction_status(read: ChainRead) -> TransactionStatus:
    receipt = read.receipt
    if receipt is None:
        return (TransactionStatus.PENDING if read.transaction.block_number is None
                else TransactionStatus.RECEIPT_UNAVAILABLE)
    if receipt.succeeded is None:
        return TransactionStatus.STATUS_NOT_REPORTED
    return TransactionStatus.SUCCESS if receipt.succeeded else TransactionStatus.REVERTED
